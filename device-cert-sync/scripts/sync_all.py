# -*- coding: utf-8 -*-
"""日常入口：pull -> AI 管线 -> push，全程同一个 Python 进程。

为什么不用 subprocess 一步步起新进程：Windows 上每次启动 Python 再导入依赖
（openpyxl 一个包就有近 400 个模块文件，杀毒软件会逐个扫描）要 1~5 秒，
五步就是十几秒白等。这里改成按需加载、顺序执行，收件箱为空时连 pymupdf /
openpyxl 都不会被导入。

用法：
    python sync_all.py            # 完整流程（AI 端点不可用时自动跳过 AI 步）
    python sync_all.py --no-ai    # 只同步不跑 AI
    python sync_all.py --refresh  # 同步忽略清单强制全量比对（AI 全量重跑需另跑 01/02 --force）

顺序保证：
    1. pull   把 NAS 上行政/同事的最新改动拉到本地（台账、收件箱、类别树）
    2. AI     对收件箱里的新 PDF 提取+匹配+归档+回填（每步断点续传，只处理没做过的）
    3. push   本地全部变化推上 NAS（改名识别、删除进回收站、台账先快照）

某一步失败会立刻中止并返回非 0 退出码，不会带着半截状态继续往下跑。
需要单独定位时，直接跑对应脚本（python 01_extract.py），行为与这里一致。
"""
import argparse
import datetime
import importlib.util
import os
import sys
import traceback

import config

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = config.HERE
_LOADED = {}


def load(script_file):
    """按文件路径加载同目录脚本。

    文件名以数字开头（01_extract.py）不能直接 import，必须走 importlib。
    加载结果缓存：同一轮里 sync_engine 会被 pull / push 各用一次，只导入一次。
    """
    if script_file in _LOADED:
        return _LOADED[script_file]
    alias = "_dcs_" + os.path.splitext(script_file)[0]
    path = os.path.join(HERE, script_file)
    spec = importlib.util.spec_from_file_location(alias, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    _LOADED[script_file] = mod
    return mod


def step(label, script_file, argv=None):
    """跑一步，返回 0 成功、非 0 失败。

    sync_engine 用 sys.exit() 表达结果（成功也抛 SystemExit(0)），所以这里
    必须捕获 SystemExit 并把 code 归一化成 0/非 0，不能当成异常中止。
    """
    print("\n>>>> %s" % label)
    try:
        load(script_file).main(argv if argv is not None else [])
    except SystemExit as e:
        code = 0 if e.code is None else (e.code if isinstance(e.code, int) else 1)
        if code:
            print("!!!! 步骤失败（退出码 %d），流程中止" % code)
        return code
    except Exception:
        traceback.print_exc()
        print("!!!! 步骤异常，流程中止（可用 python %s 单独跑定位）" % script_file)
        return 1
    return 0


def endpoint_alive():
    """AI 端点探活：1 token 的 ping，3 秒超时。"""
    import requests
    try:
        r = requests.post(
            config.ENDPOINT,
            json={"model": config.MODEL, "messages": [{"role": "user", "content": "ping"}],
                  "max_tokens": 1},
            timeout=3,
        )
        return r.status_code == 200
    except Exception:
        return False


def inbox_count():
    """收件箱里待处理 PDF 数。递归统计，因为人工可能在收件箱下建子文件夹分类。"""
    d = config.PDF_DIR
    if not os.path.isdir(d):
        return 0
    n = 0
    for dirpath, dirnames, filenames in os.walk(d):
        dirnames[:] = [x for x in dirnames
                       if not x.startswith(".") and x != config.SYNC_DIR_NAME]
        n += sum(1 for fn in filenames
                 if fn.lower().endswith(".pdf") and not fn.startswith("~$"))
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ai", action="store_true", help="跳过 AI 管线，只同步")
    ap.add_argument("--refresh", action="store_true", help="同步时忽略清单，强制全量重算哈希")
    args = ap.parse_args(argv)

    # 开跑前先把两个根目录验一遍。settings.yaml 是手填的，路径写错的话
    # 与其让 pull 在半路甩 traceback，不如现在就用一句话说清楚改哪里。
    missing = [p for p in (config.LOCAL_TREE, config.NAS_ROOT) if not os.path.isdir(p)]
    if missing:
        print("配置里的路径不存在，先改 settings.yaml 再跑：")
        for p in missing:
            print("  %s" % p)
        print("settings.yaml 位置: %s" % os.path.join(config.HERE, "settings.yaml"))
        sys.exit(1)

    t0 = datetime.datetime.now()
    print("===== 设备证书同步 %s =====" % t0.strftime("%Y-%m-%d %H:%M"))

    sync_extra = ["--refresh"] if args.refresh else []

    # 1. pull：NAS -> 本地
    if step("pull（NAS -> 本地）", "sync_engine.py", ["pull"] + sync_extra):
        sys.exit(1)

    # 2. AI 管线（收件箱有 PDF 且端点在线才跑；每步自身断点续传）
    if not args.no_ai:
        n = inbox_count()
        if n == 0:
            print("\n>>>> 收件箱为空，跳过 AI 管线")
        elif not endpoint_alive():
            print("\n>>>> AI 端点不可达，跳过 AI 管线（收件箱 %d 份待处理，下次再跑）" % n)
        else:
            for script_file, label in (
                ("01_extract.py", "01 提取（PDF 图片 -> 字段）"),
                ("02_match.py", "02 匹配（字段 -> 台账行）"),
                ("03_output.py", "03 归档与回填（四份 Excel）"),
            ):
                if step(label, script_file):
                    sys.exit(1)

    # 3. push：本地 -> NAS
    if step("push（本地 -> NAS）", "sync_engine.py", ["push"] + sync_extra):
        sys.exit(1)

    print("\n===== 全部完成，用时 %.1f 分钟 =====" % ((datetime.datetime.now() - t0).total_seconds() / 60))


if __name__ == "__main__":
    main()
