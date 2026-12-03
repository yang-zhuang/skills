# -*- coding: utf-8 -*-
"""同步引擎：本地树 <-> NAS 树 双向镜像。

设计要点（对应需求）：
  - 增/删/改/改名 全支持：以上次同步的清单（路径+大小+SHA256）为参照系
      改名/移动 = 旧路径消失 + 新路径出现且哈希相同 -> NAS 端直接改名，不进回收站
      修改     = 同路径哈希不同 -> 旧版先快照再覆盖
      删除     = 清单有本地无 -> 对端移入回收站（TRASH_KEEP_DAYS 天后真删）
      新增     = 本地有清单无 -> 直接复制
  - 断点续传：清单比对，内容没变的一律跳过；--refresh 强制全量哈希重扫
  - 安全：回收站缓冲，误删可救；_sync 目录双向跳过
  - 校验：复制后按大小+SHA256 抽全量核对

用法：
    python sync_engine.py pull    # NAS -> 本地
    python sync_engine.py push    # 本地 -> NAS
    python sync_engine.py push --refresh
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BLOCK = 1024 * 1024


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(BLOCK), b""):
            h.update(chunk)
    return h.hexdigest()


# 与 init_nas.py 共用同一份规则（唯一定义在 config.py，避免两处写岔）
is_meta = config.is_meta


# 扫描时逐目录枚举的并发线程数。跨 SMB 时慢的不是拿数据（Windows 的目录枚举
# 自带每个文件的大小/mtime），而是「问一次等一次」：全树 5,590 个目录串行枚举
# 要 115 秒，并发后是零头。目录之间互不依赖，天然可并发。
DIR_WORKERS = 16


def scan_tree(root, old=None, refresh=False):
    """扫一棵树，返回 {相对路径(正斜杠): (大小, sha256, mtime)}。
    old=上次清单时，大小+mtime 都没变的文件沿用旧哈希免重算；refresh=True 强制全量重算。

    实现分两层：
    - 目录枚举用 os.scandir 并发递归。Windows 上 entry.stat() 直接用枚举带回的
      属性，不产生额外网络往返；目录级并发把 115 秒压到十几秒。
    - 内容哈希只对「大小或 mtime 变了」的文件串行计算，其余沿用旧清单。"""
    results = []   # (rel, size, mtime)，sha 后补
    errors = []
    lock = threading.Lock()

    def list_dir(dirpath, prefix):
        """枚举一个目录：文件直接记录属性，子目录丢回线程池继续递归。
        prefix 是相对 root 的目录前缀（根目录为空串，子目录形如 'sub/deep'）。"""
        local = []
        subs = []
        try:
            with os.scandir(dirpath) as it:
                for entry in it:
                    name = entry.name
                    if entry.is_dir(follow_symlinks=False):
                        if not is_meta(name):
                            subs.append((os.path.join(dirpath, name),
                                         prefix + "/" + name if prefix else name))
                        continue
                    if is_meta(name):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        rel = prefix + "/" + name if prefix else name
                        local.append((rel, st.st_size, st.st_mtime))
                    except OSError as e:
                        errors.append("%s: %s" % (name, e))
        except OSError as e:
            errors.append("%s: %s" % (dirpath, e))
        if local:
            with lock:
                results.extend(local)
        return subs

    # 工作队列：外层先扫根，扫出的子目录并发派发，直到扫完。
    with ThreadPoolExecutor(max_workers=DIR_WORKERS) as pool:
        pending = [(root, "")]
        while pending:
            nxt = []
            for subs in pool.map(list_dir, *zip(*pending)):
                nxt.extend(subs)
            pending = nxt
    for msg in errors:
        print("  [跳过] 读不了 %s" % msg)

    o_of = old if old else {}
    n_reuse = 0
    out = {}
    for rel, size, mtime in results:
        o = o_of.get(rel)
        # 兼容旧版两元组清单：只有三元组才走快速路径
        if (not refresh and o and len(o) == 3
                and o[0] == size and o[2] == mtime):
            out[rel] = (size, o[1], mtime)
            n_reuse += 1
        else:
            out[rel] = (size, sha256(os.path.join(root, rel.replace("/", os.sep))), mtime)
    if old is not None and n_reuse:
        print("  [快扫] %d 个文件沿用旧哈希（大小+mtime 未变）" % n_reuse)
    return out


def manifest_path(side):
    """清单存双侧各一份：本地 _sync/manifest_local.json、NAS _sync/manifest_nas.json。
    side='local'/'nas' 表示这份清单描述的是哪一侧扫描结果。"""
    base = config.LOCAL_TREE if side == "local" else config.NAS_ROOT
    return os.path.join(base, config.SYNC_DIR_NAME, "manifest_%s.json" % side)


def load_manifest(side):
    p = manifest_path(side)
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save_manifest(side, data):
    p = manifest_path(side)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def trash_dir(root):
    return os.path.join(root, config.SYNC_DIR_NAME, config.TRASH_NAME)


def move_to_trash(root, rel):
    """对端删除缓冲：文件移入 _sync/回收站/日期/，保留相对路径结构。"""
    src = os.path.join(root, rel.replace("/", os.sep))
    if not os.path.exists(src):
        return
    stamp = datetime.date.today().strftime("%Y%m%d")
    dst = os.path.join(trash_dir(root), stamp, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    shutil.move(src, dst)
    print("  [回收站] %s" % rel)


def copy_with_verify(src, dst):
    """复制后校验大小+哈希；失败删掉半成品并抛错。"""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    if os.path.getsize(dst) != os.path.getsize(src) or sha256(dst) != sha256(src):
        os.remove(dst)
        raise IOError("复制后校验失败: %s" % dst)


def snapshot_ledger(root):
    """台账被覆盖前存版本到 _sync/台账历史/，带日期+时分。"""
    src = os.path.join(root, config.LEDGER_LATEST_NAME)
    if not os.path.exists(src):
        return
    hist = os.path.join(root, config.SYNC_DIR_NAME, config.LEDGER_HISTORY_NAME)
    os.makedirs(hist, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y.%m.%d-%H%M")
    dst = os.path.join(hist, "武汉岩联仪器设备一览表-%s.xlsx" % stamp)
    if not os.path.exists(dst):
        shutil.copy2(src, dst)
        print("  [台账历史] %s" % os.path.basename(dst))


def clean_old_trash(root):
    """回收站超过保留天数的日期文件夹整个删除。"""
    t = trash_dir(root)
    if not os.path.isdir(t):
        return
    limit = datetime.date.today() - datetime.timedelta(days=config.TRASH_KEEP_DAYS)
    for name in os.listdir(t):
        try:
            d = datetime.datetime.strptime(name, "%Y%m%d").date()
        except ValueError:
            continue
        if d < limit:
            shutil.rmtree(os.path.join(t, name))
            print("  [回收站清理] %s（超过 %d 天）" % (name, config.TRASH_KEEP_DAYS))


def diff(old, new):
    """old/new 均为 {rel: (size, sha, mtime)}，返回四类变化。renamed 用哈希配对。"""
    added, removed, changed = [], [], []
    old_by_hash = {}
    for rel in old:
        if rel not in new:
            old_by_hash.setdefault(old[rel][1], []).append(rel)
    for rel in old:
        if rel not in new:
            removed.append(rel)
    for rel in new:
        if rel not in old:
            added.append(rel)
        elif old[rel][1] != new[rel][1]:
            changed.append(rel)
    renamed = {}
    used_new = set()
    for old_rel in removed[:]:
        h = old[old_rel][1]
        for new_rel in added:
            if new_rel in used_new:
                continue
            if new[new_rel][1] == h:
                renamed[old_rel] = new_rel
                used_new.add(new_rel)
                removed.remove(old_rel)
                added.remove(new_rel)
                break
    return added, removed, changed, renamed


def plan_actions(side, new):
    """side='push'：src=本地 dst=NAS；side='pull'：NAS -> 本地。
    返回 {"copy": [...], "rename": {...}, "delete": [...]}，统一字典。"""
    old = load_manifest("local" if side == "push" else "nas")
    if old is None:
        print("  无上次清单，首趟全量复制 %d 个文件" % len(new))
        return {"copy": sorted(new), "rename": {}, "delete": []}

    added, removed, changed, renamed = diff(old, new)
    return {"copy": sorted(added + changed), "rename": renamed, "delete": sorted(removed)}


def apply_actions(src_root, dst_root, actions, new_state):
    """执行动作。复制前逐个核对对端：大小相同再比哈希，一致就跳过——
    首趟中断重跑时已复制的部分不会重传（文件级续传）。"""
    n_ok = n_fail = n_skip = 0
    for old_rel, new_rel in sorted(actions["rename"].items()):
        src = os.path.join(dst_root, old_rel.replace("/", os.sep))
        dst = os.path.join(dst_root, new_rel.replace("/", os.sep))
        if os.path.exists(src):
            # 对端还留着旧文件：直接改名最省流量
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
                print("  [改名] %s -> %s" % (old_rel, new_rel))
                n_ok += 1
            except OSError as e:
                n_fail += 1
                print("  [改名失败] %s: %s" % (old_rel, e))
            continue
        # 对端没有旧文件（上次没传成功、或旧文件被挪走）：退化成「复制源侧新路径」。
        # 没有这个兜底，归档的证书会永远停在本地，而日志还报「完成，失败 0」。
        s = os.path.join(src_root, new_rel.replace("/", os.sep))
        if not os.path.exists(s):
            n_fail += 1
            print("  [失败] 改名两端都找不到文件: %s -> %s" % (old_rel, new_rel))
            continue
        size, sha, _ = new_state[new_rel]
        if os.path.exists(dst) and os.path.getsize(dst) == size:
            try:
                if sha256(dst) == sha:
                    n_skip += 1
                    continue
            except OSError:
                pass
        try:
            copy_with_verify(s, dst)
            print("  [补传] %s（对端无旧文件，按复制处理）" % new_rel)
            n_ok += 1
        except Exception as e:
            n_fail += 1
            print("  [失败] %s: %s" % (new_rel, e))
    for rel in actions["copy"]:
        src = os.path.join(src_root, rel.replace("/", os.sep))
        dst = os.path.join(dst_root, rel.replace("/", os.sep))
        if not os.path.exists(src):
            print("  [失败] 源不见了（处理中被删）: %s" % rel)
            n_fail += 1
            continue
        size, sha, _ = new_state[rel]
        if os.path.exists(dst) and os.path.getsize(dst) == size:
            try:
                if sha256(dst) == sha:
                    n_skip += 1
                    continue
            except OSError:
                pass  # 对端读不了就当没这文件，走正常复制
        try:
            copy_with_verify(src, dst)
            n_ok += 1
        except Exception as e:
            n_fail += 1
            print("  [失败] %s: %s" % (rel, e))
    if n_skip:
        print("  [续传] %d 个文件对端已一致，跳过" % n_skip)
    for rel in actions["delete"]:
        move_to_trash(dst_root, rel)
    return n_ok, n_fail


def prune_history(root):
    """台账历史分层保留：近 HISTORY_RECENT_DAYS 天全留，更早的同月只留文件名最大（最新）的一版。"""
    hist = os.path.join(root, config.SYNC_DIR_NAME, config.LEDGER_HISTORY_NAME)
    if not os.path.isdir(hist):
        return
    limit = datetime.date.today() - datetime.timedelta(days=config.HISTORY_RECENT_DAYS)

    def file_date(fn):
        for part in fn.split("-"):
            try:
                return datetime.datetime.strptime(part[:10], "%Y.%m.%d").date()
            except ValueError:
                continue
        return None

    by_month = {}   # (年,月) -> 当前保留的文件名（更早时段）
    for fn in sorted(os.listdir(hist)):
        d = file_date(fn)
        if d is None or d >= limit:
            continue  # 近 90 天全保留；解析不出的不动
        key = (d.year, d.month)
        if key in by_month:
            os.remove(os.path.join(hist, by_month[key]))
            print("  [历史清理] %s（同月旧版）" % by_month[key])
        by_month[key] = fn


def run(side, refresh=False):
    """side='push': 本地->NAS；side='pull': NAS->本地。"""
    if side == "push":
        src_root, dst_root, src_side, dst_side = config.LOCAL_TREE, config.NAS_ROOT, "local", "nas"
    else:
        src_root, dst_root, src_side, dst_side = config.NAS_ROOT, config.LOCAL_TREE, "nas", "local"

    for root in (config.LOCAL_TREE, config.NAS_ROOT):
        os.makedirs(root, exist_ok=True)

    print("== %s：扫描 %s ==" % (side, src_root))
    old_state = load_manifest(src_side)
    t0 = datetime.datetime.now()
    new_state = scan_tree(src_root, old=old_state, refresh=refresh)
    print("  源侧 %d 个文件，扫描用时 %.1fs" % (len(new_state), (datetime.datetime.now() - t0).total_seconds()))

    actions = plan_actions(side, new_state)
    print("  计划：复制/更新 %d，改名 %d，删除 %d"
          % (len(actions["copy"]), len(actions["rename"]), len(actions["delete"])))

    ledger_rel = config.LEDGER_LATEST_NAME
    if side == "push":
        # 台账覆盖前先快照（只在确有变化时）
        if ledger_rel in actions["copy"]:
            snapshot_ledger(dst_root)
            prune_history(dst_root)
    elif ledger_rel in actions["copy"]:
        # pull 覆盖本地台账前也快照一份，防本地未推的修改丢失
        snapshot_ledger(config.LOCAL_TREE)

    if side == "push":
        # 本地改动覆盖 NAS 上的非台账文件前，旧版先送 NAS 回收站
        for rel in actions["copy"]:
            if rel == ledger_rel or rel not in new_state:
                continue
            s = os.path.join(src_root, rel.replace("/", os.sep))
            d = os.path.join(dst_root, rel.replace("/", os.sep))
            if os.path.exists(s) and os.path.exists(d):
                try:
                    if sha256(s) != sha256(d):
                        move_to_trash(dst_root, rel)
                except OSError:
                    pass

    if side == "pull":
        # 本地未推的 PDF 改动若被 NAS 覆盖，先送本地回收站，别无声丢失
        for rel in actions["copy"]:
            if rel == ledger_rel or rel not in new_state:
                continue
            s = os.path.join(src_root, rel.replace("/", os.sep))
            d = os.path.join(dst_root, rel.replace("/", os.sep))
            if os.path.exists(s) and os.path.exists(d):
                try:
                    if sha256(s) != sha256(d):
                        move_to_trash(dst_root, rel)
                except OSError:
                    pass

    n_ok, n_fail = apply_actions(src_root, dst_root, actions, new_state)

    if n_fail:
        # 有失败就不更新清单，否则失败项会被误记为已同步，下次重跑直接跳过
        print("== 有 %d 个文件失败，本轮不更新清单，下次重跑继续 ==" % n_fail)
        return n_fail

    # 保存源侧新清单（下次比对的参照系）
    save_manifest(src_side, new_state)
    # 目标侧刚被复制/改名/删除过，状态已知——顺手把对侧清单也立好，
    # 免得第一次反向同步时还要全量哈希对侧（首趟 pull/push 各等十几分钟）
    dst_state = dict(new_state)
    old_dst = load_manifest(dst_side)
    if old_dst:
        # 对侧清单里原有的、且目标侧没被动过的条目（改名/删除/新增都已处理）直接沿用
        for rel in old_dst:
            if rel not in dst_state and rel not in actions["delete"] and rel not in actions["rename"]:
                st = os.stat(os.path.join(dst_root, rel.replace("/", os.sep)))
                dst_state[rel] = (st.st_size, old_dst[rel][1], st.st_mtime)
    save_manifest(dst_side, dst_state)
    if side == "push":
        clean_old_trash(config.NAS_ROOT)
    else:
        clean_old_trash(config.LOCAL_TREE)
    print("== 完成：成功 %d，失败 %d ==" % (n_ok, n_fail))
    return n_fail


def main(argv=None):
    ap = argparse.ArgumentParser(description="本地树 <-> NAS 双向同步")
    ap.add_argument("direction", choices=["pull", "push"])
    ap.add_argument("--refresh", action="store_true",
                    help="不沿用旧哈希，强制全量重算（怀疑清单被污染时用）")
    args = ap.parse_args(argv)
    fails = run(args.direction, refresh=args.refresh)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
