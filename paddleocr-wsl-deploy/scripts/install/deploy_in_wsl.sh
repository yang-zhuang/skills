#!/usr/bin/env bash
# One-click PaddleOCR-VL-1.8 deployment inside WSL (Ubuntu).
# Detects GPU, installs the correct PaddlePaddle wheel, installs PaddleOCR,
# then runs the official demo image as an end-to-end verification.
#
# Usage (inside WSL):
#   bash /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy/scripts/install/deploy_in_wsl.sh
#
# The script is safe to re-run: it reuses the existing venv if present.

set -u

# 版本统一从 config/versions.env 读（升级时只改那个文件）
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../_versions.sh"

SKILL_DIR="/mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy"
VENV_DIR="$HOME/venvs/paddleocr"
OUTPUT_DIR="$HOME/paddleocr_output"
GPU="no"

# Non-interactive sudo: feed the password via stdin. Override with SUDO_PASS.
# WARNING: storing a password in a script is insecure; this is a local WSL
# convenience for automated deployment. Remove it after setup if desired.
SUDO_PASS="${SUDO_PASS:-yz}"
sudo_np() {
    printf '%s\n' "$SUDO_PASS" | sudo -S -p '' "$@"
}
# Prime the sudo timestamp once so later calls in this script do not block.
printf '%s\n' "$SUDO_PASS" | sudo -S -p '' -v >/dev/null 2>&1

echo "=== 1. System dependencies ==="
sudo_np apt-get update -y
# Ubuntu 26.04 ships Python 3.14; python3-venv meta may not exist, so install
# the version-specific package discovered at runtime.
PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
sudo_np apt-get install -y libgl1 libgomp1 "python3${PY_VER}-venv" python3-pip

echo ""
echo "=== 2. Detect NVIDIA GPU ==="
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
    echo "[INFO] NVIDIA GPU detected:"
    nvidia-smi --query-gpu=name,driver_version,compute_cap --format=csv,noheader
    GPU="yes"
else
    echo "[INFO] No NVIDIA GPU visible; using CPU route."
fi

echo ""
echo "=== 3. Create/activate virtual environment ==="
mkdir -p "$HOME/venvs"
if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
fi
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip

echo ""
echo "=== 4. Install PaddlePaddle ==="
if [ "$GPU" = "yes" ]; then
    python -m pip install paddlepaddle-gpu==${PADDLE_GPU_VERSION} -i ${PADDLE_GPU_INDEX}
else
    python -m pip install paddlepaddle==${PADDLE_GPU_VERSION} -i ${PADDLE_CPU_INDEX}
fi

echo ""
echo "=== 5. Install PaddleOCR doc-parser ==="
python -m pip install -U "paddleocr[doc-parser]>=3.9.0,<4.0.0"

echo ""
echo "=== 6. Collect WSL machine info ==="
python3 "$SKILL_DIR/scripts/diag/collect_machine_info.py" \
    --output-dir "$SKILL_DIR/machine_info" --side wsl --tag wsl

echo ""
echo "=== 7. End-to-end verification (official demo image) ==="
mkdir -p "$OUTPUT_DIR"
bash "$SKILL_DIR/scripts/diag/verify_deploy.sh" --output-dir "$OUTPUT_DIR"
VERIFY=$?

echo ""
if [ "$VERIFY" -eq 0 ]; then
    echo "============================================"
    echo "[PASS] PaddleOCR-VL deployment verified."
    echo "Output: $OUTPUT_DIR"
    echo "Next: send the output of 'wsl -l -v' and the verify result back."
    echo "============================================"
else
    echo "============================================"
    echo "[FAIL] Verification did not pass. See the log above."
    echo "============================================"
fi
exit "$VERIFY"
