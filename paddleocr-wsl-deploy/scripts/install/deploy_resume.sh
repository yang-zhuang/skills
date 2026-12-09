#!/usr/bin/env bash
# Resume PaddleOCR-VL deployment from the state already prepared in WSL.
# Completed before this script: WSL2 + Ubuntu installed, GPU passthrough OK,
# apt deps installed (libgl1/libgomp1), uv + Python 3.12.16 installed via uv.
#
# This script: configure proxy dynamically -> create venv with Python 3.12 ->
# install paddlepaddle-gpu 3.2.1 -> install paddleocr[doc-parser] ->
# collect machine info -> run end-to-end verification.
#
# Usage (inside Ubuntu):
#   bash /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy/scripts/install/deploy_resume.sh

set -u

# 版本统一从 config/versions.env 读（升级时只改那个文件）
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../_versions.sh"

SKILL_DIR="/mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy"
VENV_DIR="$HOME/venvs/paddleocr"
OUTPUT_DIR="$HOME/paddleocr_output"
PY312="$(find "$HOME/.local/share/uv/python" -maxdepth 3 -type f -name python3.12 2>/dev/null | head -1)"

echo "=== 0. Locate Python 3.12 ==="
if [ -z "$PY312" ]; then
    echo "[FAIL] Python 3.12 not found under ~/.local/share/uv/python"
    echo "Install it first: export PATH=\$HOME/.local/bin:\$PATH && uv python install 3.12"
    exit 1
fi
echo "Python 3.12 at: $PY312"
"$PY312" --version

echo ""
echo "=== 1. Configure proxy dynamically ==="
GATEWAY="$(grep -m1 nameserver /etc/resolv.conf | awk '{print $2}')"
if [ -z "$GATEWAY" ]; then
    echo "[FAIL] Cannot get WSL gateway IP from /etc/resolv.conf"
    exit 1
fi
PROXY="http://${GATEWAY}:7897"
export http_proxy="$PROXY" https_proxy="$PROXY" HTTP_PROXY="$PROXY" HTTPS_PROXY="$PROXY"
echo "Proxy: $PROXY"
mkdir -p "$HOME/.config/pip"
cat > "$HOME/.config/pip/pip.conf" <<EOF
[global]
index-url = https://pypi.org/simple
proxy = $PROXY
timeout = 120
retries = 5
EOF
cat "$HOME/.config/pip/pip.conf"

echo ""
echo "=== 2. Create venv with Python 3.12 ==="
# A leftover venv built by system Python 3.14 must be removed: PaddleOCR only
# supports Python 3.9-3.13 and the cu126 wheel has no 3.14 build.
VENV_VER=""
if [ -x "$VENV_DIR/bin/python" ]; then
    VENV_VER="$("$VENV_DIR/bin/python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null)"
fi
if [ "$VENV_VER" != "3.12" ]; then
    echo "[INFO] Existing venv python=${VENV_VER:-none}; rebuilding with 3.12"
    rm -rf "$VENV_DIR"
    mkdir -p "$(dirname "$VENV_DIR")"
    "$PY312" -m venv "$VENV_DIR"
else
    echo "[INFO] Reusing existing 3.12 venv"
fi
source "$VENV_DIR/bin/activate"
VENV_VER="$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
echo "venv python: $(python --version)"
if [ "$VENV_VER" != "3.12" ]; then
    echo "[FAIL] venv is not Python 3.12 (got $VENV_VER)"
    exit 1
fi

echo ""
echo "=== 3. Detect GPU ==="
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
    nvidia-smi --query-gpu=name,driver_version,compute_cap --format=csv,noheader
    GPU=yes
else
    echo "No NVIDIA GPU; falling back to CPU wheel."
    GPU=no
fi

echo ""
echo "=== 4. Install PaddlePaddle ==="
if [ "$GPU" = "yes" ]; then
    python -m pip install "paddlepaddle-gpu==${PADDLE_GPU_VERSION}" \
        -i ${PADDLE_GPU_INDEX} \
        --trusted-host www.paddlepaddle.org.cn
else
    python -m pip install "paddlepaddle==${PADDLE_GPU_VERSION}" \
        -i ${PADDLE_CPU_INDEX} \
        --trusted-host www.paddlepaddle.org.cn
fi
if [ "$?" -ne 0 ]; then
    echo "[FAIL] PaddlePaddle install failed. Check proxy and wheel availability."
    exit 1
fi

echo ""
echo "=== 5. Install PaddleOCR doc-parser ==="
# NOTE: the official VL-1.8 tutorial writes "paddleocr[doc-parser]>=3.9.0,<4.0.0",
# but PyPI's latest release as of 2026-12-07 is 3.8.0 - there is no 3.9.0.
# The VL-1.8 intro page states "PaddleOCR 3.8.0 defaults to PaddleOCR-VL-1.8",
# so 3.8.0 is the correct, verifiable version. Use >=3.8.0 to stay compatible
# with a future 3.9.x release.
python -m pip install -U "paddleocr[doc-parser]${PADDLEOCR_PKG_RANGE}"
PIP_RC=$?
if [ "$PIP_RC" -ne 0 ]; then
    echo "[FAIL] PaddleOCR install failed (exit=$PIP_RC)."
    echo "Common cause: a dependency (e.g. torch) timed out on download."
    echo "Re-run this script - pip resumes and only fetches what is missing."
    exit "$PIP_RC"
fi

echo ""
echo "=== 6. Collect WSL machine info ==="
python3 "$SKILL_DIR/scripts/diag/collect_machine_info.py" \
    --output-dir "$SKILL_DIR/machine_info" --side wsl --tag wsl-final

echo ""
echo "=== 7. End-to-end verification ==="
mkdir -p "$OUTPUT_DIR"
bash "$SKILL_DIR/scripts/diag/verify_deploy.sh" --output-dir "$OUTPUT_DIR"
VERIFY=$?

echo ""
if [ "$VERIFY" -eq 0 ]; then
    echo "============================================"
    echo "[PASS] PaddleOCR-VL deployment verified."
    echo "Output: $OUTPUT_DIR"
    echo "============================================"
else
    echo "============================================"
    echo "[FAIL] Verification failed. Send the log above back."
    echo "============================================"
fi
exit "$VERIFY"
