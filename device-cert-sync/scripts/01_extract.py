# -*- coding: utf-8 -*-
"""步骤 1：校准证书 PDF -> 逐页渲染图片 -> 视觉模型 -> 字段 JSONL。

用法（在 example 目录下）：
    python 01_extract.py --limit 3                 # 小样本先跑 3 份
    python 01_extract.py --only 26CD11000581钢卷尺.pdf
    python 01_extract.py --force                   # 重跑全部（默认跳过已成功项）
    python 01_extract.py --dpi 200 --pages 3       # 提高分辨率 / 多看一页

收件箱允许人工建子文件夹分类，扫描是递归的；子目录里的 PDF 一样处理，
记录里的 source_file 是「相对收件箱的路径」（如 胶凝/xxx.pdf），归档时只用文件名。

**输入给模型的是 PDF 渲染出来的图片，不是文本层。** 图片落在 out/pages/<证书名>/，
可人工打开核对模型到底看到了什么。每份 PDF 一条 JSON 行，带模型原始输出和耗时。

到期日期不交给模型算，由本脚本按「发布日期 + 有效期 - 1 天」计算。
只依赖 requests / pymupdf / Pillow，不写回任何输入文件。
"""
import argparse
import base64
import calendar
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

try:
    import pymupdf
    import requests
    from PIL import Image
except ImportError as _e:
    raise SystemExit(
        "缺少依赖 %s。请在命令行运行：pip install openpyxl pyyaml requests pymupdf\n"
        "注意：用哪个 python 跑本工具，就给哪个 python 装。" % getattr(_e, "name", _e)
    )

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

FIELD_KEYS = [
    "设备名称", "型号/规格", "制造商", "出厂编号", "检定/校准证书编号",
    "接收日期", "校准日期", "发布日期", "有效期",
]


# ---------------------------------------------------------------- 工具
def parse_json(msg):
    """模型偶尔带 ```json 围栏/前后缀，只取第一个完整对象。"""
    s = (msg or "").strip()
    if "```" in s:
        m = re.search(r"```(?:json)?\s*(.*?)```", s, re.S)
        if m:
            s = m.group(1).strip()
    i = s.find("{")
    if i < 0:
        raise ValueError("输出里找不到 JSON 对象: " + repr(s[:120]))
    obj, _ = json.JSONDecoder().raw_decode(s[i:])
    return obj


def normalize_date(d):
    """把模型给的 {'年':..,'月':..,'日':..} 规范成 date；缺一即 None。"""
    if not isinstance(d, dict):
        return None
    try:
        y, m, day = int(d.get("年")), int(d.get("月")), int(d.get("日"))
        return date(y, m, day)
    except (TypeError, ValueError):
        return None


def parse_validity(text):
    """'12个月' / '12 个月' / '1年' -> 月数；解析不出来返回 None。"""
    s = re.sub(r"\s+", "", text or "")
    m = re.search(r"(\d+)(个月|月|年)", s)
    if not m:
        return None
    n = int(m.group(1))
    return n * 12 if "年" in m.group(2) else n


def add_months(d, months):
    idx = d.month - 1 + months
    y, m = d.year + idx // 12, idx % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def compute_expiry(publish, validity):
    """到期日期 = 发布日期 + 有效期 - 1 天；输出与日期字段同形的 JSON。"""
    months = parse_validity(validity)
    if publish is None or months is None:
        return None
    end = add_months(publish, months) - timedelta(days=1)
    return {"年": end.year, "月": end.month, "日": end.day}


def page_dir_name(rel):
    """渲染图片目录名。收件箱可能有子文件夹，同名 PDF 不能共用同一个目录，
    所以用「相对路径的安全化形式 + 短哈希」保证唯一，同时人还能看出来源。"""
    rel = str(rel or "").replace("\\", "/")
    stem = os.path.splitext(rel)[0]
    safe = re.sub(r"[^\w\-]+", "_", stem).strip("_")[:60] or "pdf"
    return "%s_%s" % (safe, hashlib.sha1(rel.encode("utf-8")).hexdigest()[:8])


def render_pdf_pages(pdf_path, pages_root, max_pages, dpi, quality, tag=None):
    """把 PDF 前 max_pages 页渲染成 JPEG。返回 (图片路径列表, 总页数, 图片目录)。
    图片目录一并返回，是为了用完能精确删掉自己刚生成的那一份。"""
    if tag:
        stem = page_dir_name(tag)
    else:
        stem = os.path.splitext(os.path.basename(pdf_path))[0]
    out_dir = os.path.join(pages_root, stem)
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    doc = pymupdf.open(pdf_path)
    total = len(doc)
    for i in range(min(max_pages, total)):
        pix = doc[i].get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        p = os.path.join(out_dir, "p%d.jpg" % (i + 1))
        img.save(p, "JPEG", quality=quality, optimize=True)
        paths.append(p)
    doc.close()
    return paths, total, out_dir


def dir_size(path):
    """目录占用字节数。"""
    n = 0
    for dp, _, fns in os.walk(path):
        for fn in fns:
            try:
                n += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return n


def drop_pages(page_dir):
    """删掉一份 PDF 的渲染图片。图片只是喂给模型的中间物，提取完就没有用了；
    提取失败时故意保留，能看到模型当时到底看到了什么。"""
    if page_dir:
        shutil.rmtree(page_dir, ignore_errors=True)


def sweep_pages(pages_root, keep):
    """清掉本轮没用上的渲染目录（含历次运行留下的），只留 keep 里的。

    这些都是可再生的中间物：真要再看某份证书的图片，重跑一次就会重新渲染。
    返回 (删除目录数, 释放字节数)。
    """
    if not os.path.isdir(pages_root):
        return 0, 0
    keep = set(os.path.abspath(p) for p in keep)
    n = freed = 0
    for name in os.listdir(pages_root):
        p = os.path.join(pages_root, name)
        if not os.path.isdir(p) or os.path.abspath(p) in keep:
            continue
        size = dir_size(p)
        drop_pages(p)
        if not os.path.exists(p):
            n += 1
            freed += size
    return n, freed


def call_model(system, name, image_paths, total_pages):
    """一次调用：文本说明 + 若干张图片（data URL），与 contract 项目同一后端。"""
    content = [{
        "type": "text",
        "text": (
            "【文件名】%s\n"
            "【本次任务】按 system prompt 从图片里抄写九个字段，只输出一行 JSON。\n"
            "【证书图片】共 %d 张，按顺序是证书第 1~%d 页（原件共 %d 页）。"
            % (name, len(image_paths), len(image_paths), total_pages)
        ),
    }]
    for p in image_paths:
        with open(p, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}})

    payload = {
        "model": config.MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ],
        "temperature": 0.1,
        "max_tokens": config.MAX_TOKENS,
    }
    payload.update(config.EXTRA)
    t0 = time.time()
    last_err = None
    for attempt in range(config.RETRIES + 1):
        try:
            r = requests.post(config.ENDPOINT, json=payload, timeout=config.TIMEOUT)
            if r.status_code != 200:
                raise RuntimeError("HTTP %d: %s" % (r.status_code, r.text[:160]))
            d = r.json()
            return d["choices"][0]["message"]["content"], round(time.time() - t0, 2), d.get("usage", {})
        except Exception as e:
            last_err = e
            if attempt < config.RETRIES:
                time.sleep(1.5 * (attempt + 1))
    raise last_err


# ---------------------------------------------------------------- 主流程
def process_one(pdf_path, system, max_pages, dpi, quality, pages_root, rel=None, keep_pages=False):
    # source_file 存「相对收件箱的路径」（子文件夹里的 PDF 带子目录前缀），
    # 平铺文件仍是裸文件名，老的 JSONL 记录不受影响。
    name = rel or os.path.basename(pdf_path)
    st = os.stat(pdf_path)
    image_paths, total, page_dir = render_pdf_pages(
        pdf_path, pages_root, max_pages, dpi, quality, tag=name)
    raw, elapsed, usage = call_model(system, name, image_paths, total)
    fields = parse_json(raw)

    # 只允许已知键，防止模型自作主张加字段
    cleaned = {k: fields.get(k) for k in FIELD_KEYS}
    publish = normalize_date(cleaned.get("发布日期"))
    expiry = compute_expiry(publish, cleaned.get("有效期"))

    rec = {
        "source_file": name,
        "source_size": st.st_size,
        "source_mtime_ns": st.st_mtime_ns,
        "status": "ok",
        "fields": cleaned,
        "到期日期": expiry,
        "audit": {
            "model": config.MODEL,
            "input_mode": "image",
            "images_sent": len(image_paths),
            "total_pages": total,
            "dpi": dpi,
            "image_paths": [os.path.relpath(p, os.path.dirname(pages_root)).replace("\\", "/") for p in image_paths],
            "elapsed_sec": elapsed,
            "usage": usage,
            "raw": raw,
        },
    }
    # 这一步成功之后图片就没用了，当场删掉，不留给下一轮去收拾。
    if not keep_pages:
        drop_pages(page_dir)
    return rec


def source_id(path, root=None):
    """文件身份 = 相对路径 + 大小 + 修改时间；同名 PDF 被换掉时能识别成新文件。
    相对路径用于区分不同子文件夹里的同名文件。"""
    st = os.stat(path)
    if root:
        rel = os.path.relpath(path, root).replace(os.sep, "/")
    else:
        rel = os.path.basename(path)
    return (rel, st.st_size, st.st_mtime_ns)


def iter_pdfs(root):
    """递归收集收件箱下的所有 PDF，返回 [(相对路径(posix), 绝对路径)]。
    收件箱允许人工建子文件夹归类，所以不能只看一层。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and d != config.SYNC_DIR_NAME)
        for fn in sorted(filenames):
            if fn.startswith("~$"):
                continue  # Office 临时锁文件
            full = os.path.join(dirpath, fn)
            if fn.lower().endswith(".pdf") and os.path.isfile(full):
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                out.append((rel, full))
    return out


def iter_ignored(root):
    """递归收集收件箱下的非 PDF 文件（用来给提示，避免用户以为文件被处理了）。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and d != config.SYNC_DIR_NAME)
        for fn in sorted(filenames):
            if fn.startswith("~$") or fn.lower().endswith(".pdf"):
                continue
            out.append(os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, "/"))
    return out


def load_done(path):
    done = set()
    if not os.path.exists(path):
        return done
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("status") == "ok" and rec.get("source_mtime_ns") is not None:
                done.add((rec.get("source_file"), int(rec.get("source_size") or 0),
                          int(rec["source_mtime_ns"])))
    return done


def safe_process(path, system, pages, dpi, quality, pages_root, rel=None, keep_pages=False):
    """供线程池调用：异常也转成一条结果记录，不让整批中断。"""
    try:
        return process_one(path, system, pages, dpi, quality, pages_root,
                           rel=rel, keep_pages=keep_pages)
    except Exception as e:
        st = os.stat(path) if os.path.exists(path) else None
        name = rel or os.path.basename(path)
        # 失败的这份图片保留着，并在记录里写明位置：下次跑会重新渲染，所以不担心堆积。
        page_dir = os.path.join(pages_root, page_dir_name(name))
        return {
            "source_file": name,
            "source_size": st.st_size if st else 0,
            "source_mtime_ns": st.st_mtime_ns if st else 0,
            "status": "error",
            "error": "%s: %s" % (type(e).__name__, str(e)[:200]),
            "pages_kept": os.path.relpath(page_dir, os.path.dirname(pages_root)).replace("\\", "/")
                          if os.path.isdir(page_dir) else "",
        }


def main(argv=None):
    ap = argparse.ArgumentParser(description="校准证书字段提取（图片输入）")
    ap.add_argument("--input", default=config.PDF_DIR, help="PDF 目录")
    ap.add_argument("--out", default=config.EXTRACT_JSONL, help="输出 JSONL")
    ap.add_argument("--pages-root", default=os.path.join(config.OUT_DIR, "pages"), help="渲染图片存放目录")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 份（0=全部）")
    ap.add_argument("--only", default="", help="只跑指定文件名（逗号分隔）")
    ap.add_argument("--pages", type=int, default=2, help="渲染前 N 页（有效期在第 2 页）")
    ap.add_argument("--dpi", type=int, default=150, help="渲染分辨率")
    ap.add_argument("--quality", type=int, default=85, help="JPEG 质量")
    ap.add_argument("--force", action="store_true", help="全部重跑并覆盖输出（默认断点续传：跳过已成功项）")
    ap.add_argument("--keep-pages", action="store_true",
                    help="保留渲染出来的证书图片（默认提取完就删，只在排查时用）")
    ap.add_argument("--workers", type=int, default=4, help="并发线程数（默认 4）")
    args = ap.parse_args(argv)

    with open(os.path.join(config.PROMPT_DIR, "01_extract_system.md"), "r", encoding="utf-8") as f:
        system = f.read()

    # 收件箱允许人工建子文件夹（例如先按设备大类分堆），所以要递归找 PDF。
    found = iter_pdfs(args.input)
    # 收件箱里现有全部 PDF：收敛旧记录时以它为准，去重时不能误删还在等处理的文件。
    alive = set(rel for rel, _ in found)
    ignored = iter_ignored(args.input)
    if ignored:
        shown = "、".join(ignored[:10]) + ("…" if len(ignored) > 10 else "")
        print("[提示] 收件箱有 %d 个非 PDF 文件，已忽略（本工具只处理 .pdf）：%s"
              % (len(ignored), shown))
    if args.only:
        want = set(x.strip() for x in args.only.split(",") if x.strip())
        found = [(rel, full) for rel, full in found
                 if rel in want or os.path.basename(rel) in want]
    if args.limit:
        found = found[: args.limit]
    done = set() if args.force else load_done(args.out)
    before = len(found)
    found = [(rel, full) for rel, full in found if source_id(full, args.input) not in done]

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    os.makedirs(args.pages_root, exist_ok=True)
    if args.force:
        open(args.out, "w", encoding="utf-8").close()
        print("全量重跑模式：已清空旧输出 %s" % args.out)
    print("输入模式=图片；收件箱共 %d 份 PDF；待处理 %d 份；已跳过 %d 份；输出 %s"
          % (before, len(found), len(done), args.out))

    def finish(kept_dirs):
        """收尾：删掉多余的渲染图片，收敛 JSONL。跑与不跑都要做，
        否则「这次没什么可处理」的那些旧图片会永远留在盘上。"""
        if args.keep_pages:
            print("渲染图片：--keep-pages 已开启，全部保留在 %s" % args.pages_root)
        else:
            n, freed = sweep_pages(args.pages_root, kept_dirs)
            if n:
                print("已清理渲染图片：%d 份 / %.1f MB（失败的那几份保留，便于对照）"
                      % (n, freed / 1024 / 1024))
        total, kept = config.compact_jsonl(args.out, alive)
        if kept < total:
            print("已收敛记录：%d -> %d 条（只留每个文件的最新一条）" % (total, kept))

    if not found:
        finish(set())
        return

    print("并发线程数:", args.workers)
    ok = fail = 0
    kept_dirs = set()
    write_lock = threading.Lock()
    with open(args.out, "a", encoding="utf-8") as out:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(safe_process, full, system,
                            args.pages, args.dpi, args.quality, args.pages_root, rel,
                            args.keep_pages): rel
                for rel, full in found
            }
            for i, future in enumerate(as_completed(futures), 1):
                name = futures[future]
                rec = future.result()
                with write_lock:
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    out.flush()
                if rec["status"] == "ok":
                    ok += 1
                    print("[%d/%d] %s OK %.1fs / 到期 %s" % (
                        i, len(found), name, rec["audit"]["elapsed_sec"],
                        json.dumps(rec["到期日期"], ensure_ascii=False) if rec["到期日期"] else "None",
                    ))
                else:
                    fail += 1
                    if rec.get("pages_kept"):
                        kept_dirs.add(os.path.join(os.path.dirname(args.pages_root), rec["pages_kept"]))
                    print("[%d/%d] %s FAIL %s" % (i, len(found), name, rec.get("error", "")))
    print("完成：成功 %d / 失败 %d" % (ok, fail))
    finish(kept_dirs)


if __name__ == "__main__":
    main()
