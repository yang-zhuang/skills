# -*- coding: utf-8 -*-
"""配置加载：读同目录 settings.yaml（首次使用从 settings.example.yaml 复制修改）。

所有脚本 import config 即可拿到全部配置；settings.yaml 缺失或关键字段缺失
会直接报错并提示怎么改，不会带着默认路径悄悄跑错地方。
"""
import json
import os

try:
    import yaml
except ImportError:
    raise SystemExit(
        "缺少依赖 pyyaml。\n"
        "请在命令行运行：pip install openpyxl pyyaml requests pymupdf\n"
        "注意：用哪个 python 跑本工具，就给哪个 python 装（多版本 Python 常装错地方）。"
    )

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "out")
PROMPT_DIR = os.path.join(HERE, "prompts")

SETTINGS_PATH = os.path.join(HERE, "settings.yaml")
_EXAMPLE_PATH = os.path.join(HERE, "settings.example.yaml")


def _load():
    if not os.path.exists(SETTINGS_PATH):
        raise SystemExit(
            "缺少配置文件 settings.yaml。\n"
            "首次使用请：1) 复制 settings.example.yaml 为 settings.yaml；\n"
            "           2) 改 local_tree / nas_root / endpoint / model 四项。\n"
            "文件位置: %s" % HERE
        )
    with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict):
        raise SystemExit("settings.yaml 格式错误：顶层应是「键: 值」。文件: %s" % SETTINGS_PATH)
    for key in ("local_tree", "nas_root", "endpoint", "model"):
        if not str(doc.get(key) or "").strip():
            raise SystemExit("settings.yaml 缺少必填项: %s（参照 settings.example.yaml 填写）" % key)
    return doc


_S = _load()

# ---- 目录 ----
LOCAL_TREE = os.path.abspath(os.environ.get("DEVICE_CERT_LOCAL_TREE") or _S["local_tree"])
NAS_ROOT = os.path.abspath(os.environ.get("DEVICE_CERT_NAS_ROOT") or _S["nas_root"])
FINAL_OUT_DIR = LOCAL_TREE                       # 管线产物直接进本地树
PDF_DIR = os.path.join(LOCAL_TREE, "未归档PDF")   # 人工收件箱
UNARCHIVED_DIR = PDF_DIR

# ---- 同步参数 ----
SYNC_DIR_NAME = "_sync"
TRASH_NAME = "回收站"
LEDGER_HISTORY_NAME = "台账历史"
TRASH_KEEP_DAYS = int(_S.get("trash_keep_days") or 30)
HISTORY_RECENT_DAYS = int(_S.get("history_recent_days") or 90)
LEDGER_LATEST_NAME = "武汉岩联仪器设备一览表-最新.xlsx"


# 元数据目录 / Office 临时锁文件：同步与初始上载都必须跳过。
# 这里是唯一定义处，sync_engine.py 与 init_nas.py 共用，避免两处规则写岔。
def is_meta(name):
    """名字是否属于「不该同步的东西」：_sync 元数据目录、~$ 开头的 Office 锁文件。"""
    return name == SYNC_DIR_NAME or name.startswith("~$")


# ---- 台账 ----
LEDGER_XLSX = os.path.join(LOCAL_TREE, LEDGER_LATEST_NAME)
LEDGER_SHEET = str(_S.get("ledger_sheet") or "仪器设备一览表(665)")
LEDGER_HEADER_ROW = int(_S.get("ledger_header_row") or 2)
COL_NUMBER = str(_S.get("col_number") or "编号")
COL_NAME = str(_S.get("col_name") or "仪器/设备名称")
COL_MODEL = str(_S.get("col_model") or "规格型号")
COL_SERIAL = str(_S.get("col_serial") or "出厂编号")
COL_MAKER = str(_S.get("col_maker") or "生  产  厂  家")
COL_CERT = str(_S.get("col_cert") or "检定/校准证书编号")

# ---- 大模型 ----
ENDPOINT = str(_S["endpoint"])
MODEL = str(_S["model"])
_thinking = str(_S.get("thinking") or "low").lower()
# qwen3 系列：思考档位 low/medium/xhigh；必须 enable_thinking 配合 reasoning_effort
EXTRA = {
    "reasoning_effort": _thinking,
    "chat_template_kwargs": {"enable_thinking": True},
}
TIMEOUT = 120
MAX_TOKENS = 1200
RETRIES = 2

# ---- 中间产物与映射文件（均在 scripts 目录下）----
EXTRACT_JSONL = os.path.join(OUT_DIR, "01_extract.jsonl")
MATCH_JSONL = os.path.join(OUT_DIR, "02_match.jsonl")
CATEGORY_CODES_YAML = os.path.join(HERE, "category_codes.yaml")
MAPPING_YAML = os.path.join(HERE, "device_mapping.yaml")

# ---- 产出文件名模板 ----
LEDGER_DATED = "武汉岩联仪器设备一览表-{date}.xlsx"
UNFILLED_DATED = "武汉岩联仪器设备一览表-{date}-未回填.xlsx"
BACKFILL_ONLY_XLSX = os.path.join(FINAL_OUT_DIR, "仅回填数据.xlsx")
AI_EXTRACT_XLSX = os.path.join(FINAL_OUT_DIR, "AI提取信息汇总.xlsx")


# ---- 中间产物清理 ----
# 中间产物必须由程序自己收尾，不能指望人记得删：每跑一次就多几 MB，
# 攒上几个月就没人敢动了。01/02 每轮结束都会调用这里。
def compact_jsonl(path, alive=None):
    """把 JSONL 收敛成「每个文件只留最新一条」，旧记录就此消失。

    alive 为 None：只去重，不看文件还在不在。
    alive 为集合：再丢掉不在集合里的记录（收件箱已经没有的文件，留着也用不上）。
    返回 (原行数, 保留行数)；没有变化就不重写，避免无谓的磁盘动作。
    """
    if not os.path.exists(path):
        return 0, 0
    latest, order, total = {}, [], 0
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            total += 1
            key = rec.get("source_file")
            if key in latest:
                order.remove(key)
            latest[key] = rec
            order.append(key)
    keep = [latest[k] for k in order if alive is None or k in alive]
    if len(keep) == total:
        return total, total
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for rec in keep:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp, path)
    return total, len(keep)
