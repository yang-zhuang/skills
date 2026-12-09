#!/usr/bin/env bash
# Install vLLM into an isolated venv using the Tsinghua PyPI mirror.
# Logs to $HOME/vllm_install.log; writes exit code to $HOME/vllm_install.exit
set -u

export PATH="$HOME/.local/bin:$PATH"
unset http_proxy https_proxy
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
export UV_HTTP_TIMEOUT=300

source "$VLLM_VENV/bin/activate"

echo "=== start $(date '+%F %T') ==="
uv pip install vllm
echo "=== exit=$? $(date '+%F %T') ==="
