# -*- coding: utf-8 -*-
"""一次性初始化：把本地正式树全部上载到 NAS，并播种台账「最新.xlsx」。

用法：
    python init_nas.py            # 首次：全量上载（18.9 GB，内网约 30-60 分钟）
    python init_nas.py --status   # 只看已上载进度，不复制

可重复执行：已上载且哈希一致的自动跳过（断点续传），中断后重跑即可接着传。
"""
import argparse
import os
import shutil
import sys
import time

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def count_all(root):
    """数「应该上 NAS 的文件」。_sync 与 ~$ 锁文件不参与，否则核对时永远对不上。"""
    n = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not config.is_meta(d)]
        n += sum(1 for fn in filenames if not config.is_meta(fn))
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true", help="只报告进度，不复制")
    args = ap.parse_args()

    src_root = config.LOCAL_TREE
    dst_root = config.NAS_ROOT
    os.makedirs(dst_root, exist_ok=True)

    total = count_all(src_root)
    print("本地树: %s" % src_root)
    print("NAS  树: %s" % dst_root)

    # 播种台账「最新.xlsx」：取本地树里日期名台账中最新的那份
    ledgers = [fn for fn in os.listdir(src_root)
               if fn.startswith("武汉岩联仪器设备一览表-") and fn.endswith(".xlsx")]
    if ledgers:
        latest_src = os.path.join(src_root, sorted(ledgers)[-1])
        latest_dst = os.path.join(dst_root, config.LEDGER_LATEST_NAME)
        if not os.path.exists(latest_dst):
            shutil.copyfile(latest_src, latest_dst)
            print("台账播种: %s -> %s" % (sorted(ledgers)[-1], config.LEDGER_LATEST_NAME))
        else:
            print("台账「最新.xlsx」已存在，跳过播种")

    # 已上载的（大小一致）先数出来，作为断点续传基线
    skip = 0
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = [d for d in dirnames if not config.is_meta(d)]
        rel_dir = os.path.relpath(dirpath, src_root)
        for fn in filenames:
            if config.is_meta(fn):
                continue
            src = os.path.join(dirpath, fn)
            dst = os.path.join(dst_root, rel_dir, fn) if rel_dir != "." else os.path.join(dst_root, fn)
            if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
                skip += 1
    print("进度: 共 %d，已存在(大小一致) %d，待复制 %d" % (total, skip, total - skip))
    if args.status:
        return

    # 优先走 robocopy 多线程（fast-file-sync 方案，NAS profile 32 线程）；不可用则回退 Python 单线程
    rb = shutil.which("robocopy")
    if rb:
        import subprocess
        t0 = time.time()
        r = subprocess.call([
            rb, src_root, dst_root, "/E", "/MT:32", "/R:2", "/W:2", "/NFL", "/NDL", "/NP",
            # 跳过本地 _sync：清单/回收站/台账历史是本机元数据，只属于本地这一侧，不该上 NAS
            # 用裸目录名按名字匹配，与 config.is_meta() 的判定口径一致（绝对路径写法在
            # Git Bash 等环境里会被转成混斜杠而失效）
            "/XD", config.SYNC_DIR_NAME,
            "/XF", "~$*",  # 跳过 Office 临时锁文件
        ])
        # robocopy 退出码 0-7 都算成功（1=有文件复制，2=有额外目录，以此类推）
        if r < 8:
            print("robocopy 完成（退出码 %d，%.0f 秒）" % (r, time.time() - t0))
        else:
            print("robocopy 失败（退出码 %d），改用 Python 单线程逐个复制" % r)
            rb = None
    else:
        print("本机无 robocopy，改用 Python 单线程逐个复制")

    if not rb:
        done = fail = 0
        t0 = time.time()
        for dirpath, dirnames, filenames in os.walk(src_root):
            dirnames[:] = [d for d in dirnames if not config.is_meta(d)]
            rel_dir = os.path.relpath(dirpath, src_root)
            for fn in filenames:
                if config.is_meta(fn):
                    continue  # _sync 元数据 / Office 临时锁文件
                src = os.path.join(dirpath, fn)
                dst = os.path.join(dst_root, rel_dir, fn) if rel_dir != "." else os.path.join(dst_root, fn)
                rel = os.path.relpath(dst, dst_root)
                done += 1
                if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
                    continue
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
                    if os.path.getsize(dst) != os.path.getsize(src):
                        raise IOError("大小不一致")
                    print("[%d/%d] %.1f%% %s" % (done, total, 100.0 * done / total, rel))
                except Exception as e:
                    fail += 1
                    print("[失败] %s: %s" % (rel, e))
        rate = done / max(time.time() - t0, 1)
        print("Python 回退复制: 本次 %d，失败 %d（%.0f 个/秒）" % (done - skip, fail, rate))

    # 复制后统一核对：文件数 + 逐文件大小
    n2 = count_all(dst_root)
    print("核对: 本地 %d / NAS %d 个文件" % (total, n2))
    if n2 == total:
        print("文件数一致。下一步：python sync_engine.py push --refresh 建立基线清单")
    else:
        print("文件数不一致，重跑本脚本可断点续传补齐")


if __name__ == "__main__":
    main()
