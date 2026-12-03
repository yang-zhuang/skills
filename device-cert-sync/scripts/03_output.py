# -*- coding: utf-8 -*-
"""步骤 3：归档 PDF + 回填 Excel + 打印汇总。

用法（在 example 目录下）：
    python 03_output.py

产物（统一放在 config.FINAL_OUT_DIR，即「武汉岩联【设备证书】」文件夹）：
    武汉岩联仪器设备一览表-{年}.{月}.{日}.xlsx        回填后的完整一览表（根目录）
    武汉岩联仪器设备一览表-{年}.{月}.{日}-未回填.xlsx  未回填清单（含 PDF 所在文件夹列）
    仅回填数据.xlsx                                   只含已回填行的精简表
    AI提取信息汇总.xlsx                               全量 AI 提取结果
    {类别文件夹}/{设备文件夹}/{发布日期YYMMDD}/        已归档 PDF，文件名=「编号 + 空格 + 原文件名」
    未归档PDF/                                        未回填或无映射的 PDF，文件名保持原样

归档位置来自 build_mapping.py 生成的 device_mapping.yaml：
    编号 YL-XF001 -> {"类别文件夹": "16.消防设备", "设备文件夹": "1.秒表（MB-1)"}
    PDF 放进设备文件夹下按发布日期命名的子文件夹（沿用磁盘上已有的 251127/260116 惯例）。

回填行证书编号单元格带鼠标悬浮批注，内容为该行「分析」，一行只挂一个批注。
**只复制、不改动输入文件。**
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

import yaml

try:
    import openpyxl
    from openpyxl.comments import Comment
except ImportError as _e:
    raise SystemExit(
        "缺少依赖 %s。请在命令行运行：pip install openpyxl pyyaml requests pymupdf\n"
        "注意：用哪个 python 跑本工具，就给哪个 python 装。" % getattr(_e, "name", _e)
    )
from openpyxl.styles import Alignment, Font, PatternFill

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


BASE_COLS = [
    "序号", "编号", "仪器/设备名称", "规格型号", "出厂编号",
    "检定/校准证书编号", "生  产  厂  家",
    "接收日期", "校准日期", "发布日期", "到期日期",
]
EXTRACT_FIELDS = [
    "设备名称", "型号/规格", "制造商", "出厂编号", "检定/校准证书编号",
    "接收日期", "校准日期", "发布日期", "有效期",
]
DATE_FIELDS = ["接收日期", "校准日期", "发布日期", "到期日期"]


def to_date(value):
    """把提取结果（JSON 日期 / 字符串 / Excel 日期）转成 datetime。"""
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day)
    if isinstance(value, dict) and value.get("年"):
        return datetime.datetime(
            int(value["年"]), int(value.get("月") or 1), int(value.get("日") or 1)
        )
    if isinstance(value, str):
        m = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", value)
        if m:
            return datetime.datetime(*[int(x) for x in m.groups()])
    return None


def fmt_date(value):
    d = to_date(value)
    return d.strftime("%Y-%m-%d") if d else ""


def run_date():
    """运行当天，格式 2026.12.2（年.月.日，不补零）。"""
    now = datetime.date.today()
    return "%d.%d.%d" % (now.year, now.month, now.day)


def prune_dated(keep):
    """删掉按日期命名的旧副本，只留本次写出的这一批。

    这两个文件每个 0.5 MB 上下，一天一对，还会被 push 同步到 NAS——不清理的话
    一年就是几百 MB 的无用副本。它们是台账的临时快照，台账原件与 `_sync/台账历史`
    里的版本才是长期记录，所以新版一写出，旧的就可以删。
    只在本次成功写出新副本后调用，保证盘上永远有最新一份。
    """
    keep = set(os.path.abspath(p) for p in keep)
    n = freed = 0
    for tmpl in (config.LEDGER_DATED, config.UNFILLED_DATED):
        prefix, suffix = tmpl.split("{date}")
        for fn in sorted(os.listdir(config.FINAL_OUT_DIR)):
            if not (fn.startswith(prefix) and fn.endswith(suffix)):
                continue
            mid = fn[len(prefix):len(fn) - len(suffix)]
            # 只认得出日期的才算旧副本：这样「-最新」「-2026.12.2-未回填」都不会误删
            if not re.match(r"^\d{4}\.\d{1,2}\.\d{1,2}$", mid):
                continue
            p = os.path.abspath(os.path.join(config.FINAL_OUT_DIR, fn))
            if p in keep:
                continue
            size = os.path.getsize(p)
            try:
                os.chmod(p, 0o644)
                os.remove(p)
            except OSError as e:
                print("  [提示] 旧副本删不掉（可能正被 Excel 打开）：%s（%s）" % (fn, e))
                continue
            print("  [清理旧副本] %s" % fn)
            n += 1
            freed += size
    return n, freed


def date_subfolder(fields):
    """归档用的日期子文件夹名：优先发布日期 -> 261127；缺失时退回校准日期，再退回「无日期」。"""
    for key in ("发布日期", "校准日期"):
        d = to_date(fields.get(key))
        if d:
            return d.strftime("%y%m%d")
    return "无日期"


def classify(item):
    """unique=一一对应；zero=0 匹配；multi=多个候选；error=流程失败。"""
    m = item.get("match") or {}
    if item.get("status") != "ok":
        return "error"
    if m.get("匹配") is True:
        return "unique"
    kind = m.get("结果类型")
    if kind in ("多个候选", "无匹配"):
        return "multi" if kind == "多个候选" else "zero"
    reason = m.get("依据") or ""
    if "无法区分" in reason or "打平" in reason:
        return "multi"
    return "zero"


def clear_dir(path):
    """清空专用输出目录里的旧文件，避免上一轮的残留混进结果。"""
    os.makedirs(path, exist_ok=True)
    for name in os.listdir(path):
        p = os.path.join(path, name)
        if os.path.isfile(p):
            os.remove(p)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def backup_before_overwrite(dst):
    """同名归档被新证书覆盖前，旧版送本地回收站，别无声丢掉。"""
    if not os.path.exists(dst):
        return
    rel = os.path.relpath(dst, config.FINAL_OUT_DIR).replace("\\", "/")
    stamp = datetime.date.today().strftime("%Y%m%d")
    trash = os.path.join(config.FINAL_OUT_DIR, config.SYNC_DIR_NAME, config.TRASH_NAME,
                         stamp, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(trash), exist_ok=True)
    if os.path.exists(trash):
        os.remove(trash)
    shutil.move(dst, trash)
    print("  [旧版备份] %s -> _sync/回收站/%s/%s" % (rel, stamp, rel))


def inbox_path(rel):
    """收件箱里的相对路径（可能带子文件夹，如 胶凝/xxx.pdf）→ 绝对路径。"""
    return os.path.join(config.PDF_DIR, str(rel).replace("/", os.sep))


def inbox_name(rel):
    """只取文件名。归档和改名时用，避免把收件箱的子文件夹结构带进目标路径。"""
    return os.path.basename(str(rel).replace("/", os.sep))


def archived_name(number, base_name):
    """归档/改名的目标文件名 =「编号 原文件名」。

    原文件名本身已经以编号开头时（人工常这样命名，如「YL-XF008 26CD11000585游标卡尺.pdf」），
    不再重复加前缀——否则会拼成「YL-XF008 YL-XF008 26CD11000585游标卡尺.pdf」。
    编号必须后跟空格才认定为「已带前缀」，「YL-XF00」不会误判「YL-XF008 xxx.pdf」。
    """
    number = str(number).strip()
    if base_name.startswith(number + " ") or base_name.lower() == (number + ".pdf").lower():
        return base_name
    return "%s %s" % (number, base_name)


def copy_pdf(src_name, dst_dir, dst_name=None):
    src = inbox_path(src_name)
    if not os.path.exists(src):
        print("  源文件不存在，跳过:", src_name)
        return False
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, dst_name or inbox_name(src_name))
    if os.path.exists(dst):
        if sha256_file(src) == sha256_file(dst):
            return True  # 内容一样，不重复复制，也不制造无意义备份
        backup_before_overwrite(dst)
    shutil.copy2(src, dst)
    return True


def pending_path():
    return os.path.join(config.FINAL_OUT_DIR, config.SYNC_DIR_NAME, "待删原件.json")


def load_pending():
    p = pending_path()
    if not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_pending(items):
    """写清单。空清单写成 []，不删文件——少一次删除，也避免删失败反把状态搞乱。"""
    p = pending_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def remove_inbox_source(src_name, dst, digest):
    """归档成功后删收件箱原件；删不掉就记账，别让它下次被当成新证书再归档一遍。"""
    src = inbox_path(src_name)
    try:
        if os.path.exists(src):
            os.remove(src)
        return True
    except OSError as e:
        items = [x for x in load_pending() if x.get("src") != src_name]
        items.append({"src": src_name, "dst": dst, "sha256": digest})
        save_pending(items)
        print("  [待清理] 已归档但收件箱原件删不掉（%s）；已记账，下次先校验目标再删：%s"
              % (e, src_name))
        return False


def flush_pending():
    """上轮「归档成功但没删掉原件」的收件箱文件：目标在且内容一致才删，否则留给人看。"""
    items = load_pending()
    if not items:
        return 0
    keep, done = [], 0
    for x in items:
        name = str(x.get("src") or "")
        src = inbox_path(name)
        dst = str(x.get("dst") or "")
        if not os.path.exists(src):
            continue  # 原件已不在，直接销账
        if os.path.exists(dst) and sha256_file(dst) == x.get("sha256"):
            try:
                os.remove(src)
                done += 1
                continue
            except OSError as e:
                print("  [待清理] 仍删不掉 %s：%s" % (name, e))
        else:
            print("  [待清理] 归档目标已变或已不在，保留收件箱原件待人工确认：%s" % name)
        keep.append(x)
    save_pending(keep)
    if done:
        print("  收件箱补清理 %d 份（上轮归档成功但未删原件，本次未重复归档）" % done)
    return done


def style_header(ws):
    ws.freeze_panes = "A2"
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="305496")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col[:50])
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 42)


def load_mapping():
    path = config.MAPPING_YAML
    if not os.path.exists(path):
        raise SystemExit(
            "缺少归档映射文件 device_mapping.yaml。\n"
            "这个文件不随包发送，首次使用需要在 scripts 目录下生成：\n"
            "    python build_mapping.py\n"
            "它会读取本地树里的台账和类别/设备文件夹，按 category_codes.yaml 生成映射。\n"
            "期望位置: %s" % path
        )
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as exc:
        raise SystemExit("读取映射文件失败: %s\n原错误: %s" % (path, exc))
    if not isinstance(doc, dict):
        raise SystemExit(
            "映射文件格式错误：顶层应是字典，包含「映射」和「未映射」两项。\n"
            "文件: %s\n建议删除后重新运行: python build_mapping.py" % path
        )
    mapping = doc.get("映射") or {}
    unmapped = doc.get("未映射") or {}
    if not isinstance(mapping, dict) or not isinstance(unmapped, dict):
        raise SystemExit(
            "映射文件格式错误：「映射」/「未映射」都应是字典。\n"
            "文件: %s\n建议删除后重新运行: python build_mapping.py" % path
        )
    return mapping, unmapped


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def dedupe_latest(records):
    """同名 PDF 被替换后，JSONL 会有多版记录；只保留最后一次，避免旧结果混进产物。"""
    latest = {}
    order = []
    for r in records:
        key = r.get("source_file")
        if key in latest:
            order.remove(key)
        latest[key] = r
        order.append(key)
    return [latest[k] for k in order]


def main(argv=None):
    items = dedupe_latest(read_jsonl(config.MATCH_JSONL))
    extract_items = dedupe_latest(read_jsonl(config.EXTRACT_JSONL))

    # 01 提取失败不会进入 02_match；这里补回「流程失败」，否则未回填清单漏一类
    matched_names = {x.get("source_file") for x in items}
    for e in extract_items:
        if e.get("status") != "ok" and e.get("source_file") not in matched_names:
            items.append({
                "source_file": e.get("source_file"),
                "fields": e.get("fields") or {},
                "到期日期": e.get("到期日期"),
                "status": "error",
                "error": e.get("error") or "提取失败",
                "analysis": "PDF 提取阶段失败，未进入匹配；原件留在收件箱。",
            })

    # 先把上轮「归档成功但没删掉原件」的收件箱文件清掉，再决定本轮处理谁；
    # 否则这份 PDF 会被当成新证书重复归档，每次都往回收站塞一份旧版。
    flush_pending()

    # 收件箱是人工入口：只处理当下还在收件箱里的 PDF。
    # 否则下一份新证书到来时，旧 match 记录会把人工改过的台账重新覆盖一遍。
    items = [x for x in items
             if x.get("source_file") and os.path.exists(inbox_path(x["source_file"]))]

    groups = {"unique": [], "zero": [], "multi": [], "error": []}
    for item in items:
        groups[classify(item)].append(item)
    os.makedirs(config.FINAL_OUT_DIR, exist_ok=True)
    print("读入 %d 条：一一对应 %d / 0匹配 %d / 多个候选 %d / 流程失败 %d"
          % (len(items), len(groups["unique"]), len(groups["zero"]),
             len(groups["multi"]), len(groups["error"])))

    mapping, unmapped_ledger = load_mapping()
    print("映射载入：%d 条；台账中无文件夹的编号 %d 个" % (len(mapping), len(unmapped_ledger)))

    # ---- 1. PDF 归档：按映射进 类别/设备文件夹/发布日期 ----
    # 收件箱（未归档PDF）是人工入口：绝不清空；归档成功 = 复制进树后从收件箱移除
    archived = fallback = 0
    for x in groups["unique"]:
        number = str(x["match"]["编号"]).strip()
        new_name = archived_name(number, inbox_name(x["source_file"]))
        entry = mapping.get(number)
        if entry:
            sub = date_subfolder(x.get("fields", {}))
            dst = os.path.join(config.FINAL_OUT_DIR, entry["相对路径"].replace("/", os.sep), sub)
            if copy_pdf(x["source_file"], dst, new_name):
                archived += 1
                src_full = inbox_path(x["source_file"])
                digest = sha256_file(src_full) if os.path.exists(src_full) else ""
                remove_inbox_source(x["source_file"], os.path.join(dst, new_name), digest)
                print("  归档 %s -> %s/%s" % (number, entry["相对路径"], sub))
        else:
            # 已匹配但磁盘无对应文件夹：留在收件箱原目录，只改名为「编号 原文件名」
            src = inbox_path(x["source_file"])
            dst = os.path.join(os.path.dirname(src), new_name)
            if os.path.exists(src) and not os.path.exists(dst):
                os.rename(src, dst)
                fallback += 1
                print("  无映射 %s -> 收件箱内改名 %s" % (number, new_name))
    # 未匹配/多候选/失败的：原地留在收件箱，不复制不移动
    print("PDF：按映射归档 %d 份（已移出收件箱）；已匹配无映射改名 %d 份；"
          "未回填 %d 份留在收件箱"
          % (archived, fallback, len(groups["zero"]) + len(groups["multi"]) + len(groups["error"])))

    date_str = run_date()
    full_xlsx = os.path.join(config.FINAL_OUT_DIR, config.LEDGER_DATED.format(date=date_str))
    unfilled_xlsx = os.path.join(config.FINAL_OUT_DIR, config.UNFILLED_DATED.format(date=date_str))

    # ---- 2a. 完整一览表：复制原件后回填命中行 ----
    # 源台账带只读属性，copy2 会带过去导致 openpyxl 无法写回；这里用 copyfile 并显式去只读
    if os.path.exists(full_xlsx):
        os.chmod(full_xlsx, 0o644)
    shutil.copyfile(config.LEDGER_XLSX, full_xlsx)
    os.chmod(full_xlsx, 0o644)
    wb = openpyxl.load_workbook(full_xlsx)
    ws = wb[config.LEDGER_SHEET]
    header = {str(c.value).strip(): c.column for c in ws[config.LEDGER_HEADER_ROW] if c.value}
    cert_col = header["检定/校准证书编号"]
    date_cols = {name: header[name] for name in DATE_FIELDS}
    number_col = header[config.COL_NUMBER]

    # 按「编号」定位行，不按模型给的行号——人工编辑过表格后行号会漂移
    ledger_numbers = {}
    ledger_rows = {}
    for row in range(config.LEDGER_HEADER_ROW + 1, ws.max_row + 1):
        v = ws.cell(row=row, column=number_col).value
        if v not in (None, ""):
            number = str(v).strip()
            ledger_numbers[number] = row
            ledger_rows[number] = {name: ws.cell(row=row, column=col).value
                                   for name, col in header.items()}

    for x in groups["unique"]:
        number = str(x["match"]["编号"]).strip()
        row_no = ledger_numbers.get(number)
        if row_no is None:
            print("  [警告] 台账中找不到编号 %s，该行未回填" % number)
            continue
        f = x.get("fields") or {}
        cert_cell = ws.cell(row=row_no, column=cert_col)
        cert_cell.value = f.get("检定/校准证书编号")
        for name, col in date_cols.items():
            value = x.get("到期日期") if name == "到期日期" else f.get(name)
            ws.cell(row=row_no, column=col).value = to_date(value)
            # 不设 number_format：沿用原单元格的日期格式，避免改动原始外观
        note = x.get("analysis") or x["match"].get("依据") or ""
        cert_cell.comment = Comment(note, "证书匹配")
    wb.save(full_xlsx)
    print("完整一览表已回填:", full_xlsx)

    # 回填结果同步到「一览表-最新.xlsx」——行政看的是这份，不能只更新日期版
    latest = config.LEDGER_XLSX
    if os.path.abspath(full_xlsx) != os.path.abspath(latest):
        if os.path.exists(latest):
            os.chmod(latest, 0o644)
        shutil.copyfile(full_xlsx, latest)
        os.chmod(latest, 0o644)
        print("已同步到最新表:", latest)

    # ---- 2b. 只看回填行 ----
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.title = "已回填"
    head = ["证书原文件名", "新文件名"] + BASE_COLS + ["置信度", "分析"]
    ws2.append(head)
    cert_idx = head.index("检定/校准证书编号") + 1
    for x in groups["unique"]:
        number = str(x["match"]["编号"]).strip()
        # 不用 02 给的 ledger_row：台账插行后那个行号会漂，必须按编号现取
        row = ledger_rows.get(number) or x.get("ledger_row") or {}
        f = x.get("fields") or {}
        m = x["match"]
        value_map = {
            "检定/校准证书编号": f.get("检定/校准证书编号"),
            "接收日期": fmt_date(f.get("接收日期")),
            "校准日期": fmt_date(f.get("校准日期")),
            "发布日期": fmt_date(f.get("发布日期")),
            "到期日期": fmt_date(x.get("到期日期")),
        }
        ws2.append(
            [x["source_file"], archived_name(m["编号"], inbox_name(x["source_file"]))]
            + [value_map.get(c, row.get(c, "")) for c in BASE_COLS]
            + [m.get("置信度"), x.get("analysis", "")]
        )
        ws2.cell(row=ws2.max_row, column=cert_idx).comment = Comment(
            x.get("analysis") or m.get("依据") or "", "证书匹配"
        )
    style_header(ws2)
    wb2.save(config.BACKFILL_ONLY_XLSX)
    print("精简回填表已写出:", config.BACKFILL_ONLY_XLSX)

    # ---- 2c. 只看未回填行（含 PDF 所在文件夹列） ----
    wb3 = openpyxl.Workbook()
    ws3 = wb3.active
    ws3.title = "未回填"
    head3 = (
        ["证书原文件名", "PDF所在文件夹", "结果类型", "未回填原因", "分析"]
        + [name + "(提取)" for name in EXTRACT_FIELDS]
        + ["到期日期(计算)"]
    )
    ws3.append(head3)
    type_idx = head3.index("结果类型") + 1
    type_names = {"zero": "0 匹配", "multi": "多个候选", "error": "流程失败"}
    for x in groups["zero"] + groups["multi"] + groups["error"]:
        m = x.get("match") or {}
        f = x.get("fields") or {}
        reason = x.get("error") or m.get("依据") or "未回填"
        ws3.append(
            [x["source_file"],
             os.path.dirname(str(x["source_file"]).replace("\\", "/")) or "（收件箱根目录）",
             type_names.get(classify(x), "未回填"),
             reason, x.get("analysis", "")]
            + [fmt_date(f.get(name)) if name in ("接收日期", "校准日期", "发布日期")
               else f.get(name) for name in EXTRACT_FIELDS]
            + [fmt_date(x.get("到期日期"))]
        )
        ws3.cell(row=ws3.max_row, column=type_idx).comment = Comment(
            x.get("analysis") or reason, "证书匹配"
        )
    style_header(ws3)
    wb3.save(unfilled_xlsx)
    print("未回填清单已写出:", unfilled_xlsx)

    # ---- 2d. AI 提取信息全量汇总（与匹配结果无关） ----
    match_by_name = {x["source_file"]: x for x in items}
    wb4 = openpyxl.Workbook()
    ws4 = wb4.active
    ws4.title = "AI提取信息"
    head4 = (
        ["证书原文件名"]
        + [name + "(提取)" for name in EXTRACT_FIELDS]
        + ["到期日期(计算)", "匹配编号", "匹配结果类型", "匹配分析", "提取状态"]
    )
    ws4.append(head4)
    for x in extract_items:
        f = x.get("fields") or {}
        match_rec = match_by_name.get(x["source_file"], {})
        m = match_rec.get("match") or {}
        ws4.append(
            [x["source_file"]]
            + [fmt_date(f.get(name)) if name in ("接收日期", "校准日期", "发布日期")
               else f.get(name) for name in EXTRACT_FIELDS]
            + [fmt_date(x.get("到期日期")), m.get("编号"), m.get("结果类型"),
               match_rec.get("analysis", ""), x.get("status", "")]
        )
    style_header(ws4)
    wb4.save(config.AI_EXTRACT_XLSX)
    print("AI 提取汇总已写出:", config.AI_EXTRACT_XLSX)

    n, freed = prune_dated([full_xlsx, unfilled_xlsx])
    if n:
        print("已清理旧日期副本：%d 个 / %.1f MB（只留本次这一批）" % (n, freed / 1024 / 1024))

    # ---- 3. 打印汇总 ----
    print("\n=== 归档与回填汇总 ===")
    print("【一一对应，已回填 Excel】%d 份" % len(groups["unique"]))
    for x in groups["unique"]:
        print("  %s -> %s（行 %s）"
              % (x["source_file"], x["match"]["编号"], x["match"]["行号"]))
    print("\n【0 匹配，未回填】%d 份" % len(groups["zero"]))
    for x in groups["zero"]:
        print("  %s | %s" % (x["source_file"], (x.get("match") or {}).get("依据", "")))
    print("\n【匹配到多个，未回填】%d 份" % len(groups["multi"]))
    for x in groups["multi"]:
        print("  %s | %s" % (x["source_file"], (x.get("match") or {}).get("依据", "")))
    if groups["error"]:
        print("\n【流程失败，未回填】%d 份" % len(groups["error"]))
        for x in groups["error"]:
            print("  %s | %s" % (x["source_file"], x.get("error", "")))


if __name__ == "__main__":
    main()
