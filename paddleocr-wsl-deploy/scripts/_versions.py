"""读取 config/versions.env（Python 侧），供 OCR 脚本共用。

用法：
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from _versions import PIPELINE_VERSION, VLLM_SERVED_NAME, vllm_server_url

设计目标：升级 PaddleOCR / 换模型时，脚本不需要改代码。
"""

import json
import urllib.error
import urllib.request
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FILE = _ROOT / "config" / "versions.env"


def load():
    """解析 KEY=VALUE 形式的配置文件。"""
    data = {}
    if not _FILE.is_file():
        return data
    for raw in _FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


_V = load()


def get(key, default=None):
    return _V.get(key) or default


PIPELINE_VERSION = get("PADDLEOCR_PIPELINE_VERSION", "v1.8")
VL_MODEL = get("PADDLEOCR_VL_MODEL", "PaddleOCR-VL-1.8-0.9B")
VLLM_PORT = get("VLLM_PORT", "8118")
VLLM_SERVED_NAME = get("VLLM_SERVED_NAME", VL_MODEL)
VLLM_HF_MODEL = get("VLLM_HF_MODEL", "PaddlePaddle/PaddleOCR-VL")
# 客户端并发：实测 8 页 PDF，4->61.3s，8->41.4s，16->31.9s，24->29.1s
CLIENT_CONCURRENCY = int(get("VLLM_CLIENT_CONCURRENCY", "16"))

# 虚拟环境路径（供脚本拼 activate 命令时使用）
PADDLEOCR_VENV = get("PADDLEOCR_VENV", str(Path.home() / "venvs" / "paddleocr"))
VLLM_VENV = get("VLLM_VENV", str(Path.home() / "venvs" / "vllm"))

# 本地 vLLM 的 OpenAI 兼容地址
DEFAULT_SERVER = f"http://127.0.0.1:{VLLM_PORT}/v1"


def vllm_server_url():
    return DEFAULT_SERVER


def resolve_served_name(base_url=None, timeout=5):
    """查 /v1/models 拿服务端实际注册的模型名。

    这样服务端用 `--served-model-name` 起任何别名都能适配，
    不会因为硬编码模型名而 404（见 troubleshooting/04-vllm-startup.md 坑4）。
    查询失败时回退到配置值。
    """
    url = (base_url or DEFAULT_SERVER).rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        ids = [m.get("id") for m in payload.get("data", []) if m.get("id")]
        if VLLM_SERVED_NAME in ids:
            return VLLM_SERVED_NAME
        return ids[0] if ids else VLLM_SERVED_NAME
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, KeyError):
        return VLLM_SERVED_NAME
