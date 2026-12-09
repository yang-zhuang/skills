#!/usr/bin/env bash
# 所有脚本共用的版本加载器。
#
# 用法（放在脚本开头，路径按层级调整）：
#   source "$(dirname "${BASH_SOURCE[0]}")/../_versions.sh"          # scripts/xxx/ 下
#   source "$(dirname "${BASH_SOURCE[0]}")/_versions.sh"             # scripts/ 下
#
# 加载后可用变量见 config/versions.env；未配置时用下方兜底值。

_VER_SH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_ROOT="$(cd "$_VER_SH_DIR/.." && pwd)"
VERSIONS_FILE="$SKILL_ROOT/config/versions.env"

if [ -f "$VERSIONS_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$VERSIONS_FILE"
  set +a
else
  echo "[warn] 未找到 $VERSIONS_FILE，使用内置默认值" >&2
fi

# ── 兜底默认值（仅在 versions.env 缺失或该键为空时生效）──────────
: "${PADDLEOCR_PKG_RANGE:=>=3.8.0,<4.0.0}"
: "${PADDLE_GPU_INDEX:=https://www.paddlepaddle.org.cn/packages/stable/cu126/}"
: "${PADDLE_GPU_VERSION:=3.2.1}"
: "${PADDLE_CPU_INDEX:=https://www.paddlepaddle.org.cn/packages/stable/cpu/}"
: "${PYTHON_VERSION:=3.12}"
: "${PADDLEOCR_VENV:=$HOME/venvs/paddleocr}"
: "${VLLM_VENV:=$HOME/venvs/vllm}"
: "${PADDLEOCR_PIPELINE_VERSION:=v1.8}"
: "${PADDLEOCR_VL_MODEL:=PaddleOCR-VL-1.8-0.9B}"
: "${VLLM_HF_MODEL:=PaddlePaddle/PaddleOCR-VL}"
: "${VLLM_SERVED_NAME:=PaddleOCR-VL-1.8-0.9B}"
: "${VLLM_PORT:=8118}"
: "${VLLM_GPU_UTIL:=0.85}"
: "${VLLM_MAX_LEN:=4096}"
: "${VLLM_MAX_BATCHED_TOKENS:=2048}"
: "${VLLM_CLIENT_CONCURRENCY:=16}"
: "${UV_INDEX_URL:=https://pypi.tuna.tsinghua.edu.cn/simple}"
: "${HF_ENDPOINT:=https://hf-mirror.com}"

export SKILL_ROOT VERSIONS_FILE
export PADDLEOCR_PKG_RANGE PADDLE_GPU_INDEX PADDLE_GPU_VERSION PADDLE_CPU_INDEX PYTHON_VERSION
export PADDLEOCR_VENV VLLM_VENV
export PADDLEOCR_PIPELINE_VERSION PADDLEOCR_VL_MODEL
export VLLM_HF_MODEL VLLM_SERVED_NAME VLLM_PORT VLLM_GPU_UTIL VLLM_MAX_LEN VLLM_MAX_BATCHED_TOKENS
export VLLM_CLIENT_CONCURRENCY
export UV_INDEX_URL HF_ENDPOINT
