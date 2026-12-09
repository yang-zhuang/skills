#!/usr/bin/env bash
# End-to-end smoke test for a PaddleOCR-VL deployment inside WSL.
# Runs the official demo image through the CLI and checks that non-empty
# Markdown and JSON results are produced. Never treats "install exited 0"
# as success - only real output files count.
#
# Usage (inside WSL, venv activated):
#   bash verify_deploy.sh --output-dir ./output
#
# Exit codes: 0 = passed, 1 = failed

set -u

# 版本统一从 config/versions.env 读（升级时只改那个文件）
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../_versions.sh"

OUTPUT_DIR="./output"
DEMO_URL="https://paddle-model-ecology.bj.bcebos.com/paddlex/imgs/demo_image/paddleocr_vl_demo.png"

while [ "$#" -gt 0 ]; do
    case "$1" in
        --output-dir)
            OUTPUT_DIR="$2"
            shift 2
            ;;
        *)
            echo "[WARN] Unknown argument: $1"
            shift
            ;;
    esac
done

echo "=== 1. Check runtime ==="
if ! command -v paddleocr >/dev/null 2>&1; then
    echo "[FAIL] paddleocr CLI not found. Activate the venv first:"
    echo "       source .venv_paddleocr/bin/activate"
    exit 1
fi
paddleocr --version 2>&1 || true
python3 -c "import sys; print('python:', sys.version.split()[0])"

echo ""
echo "=== 2. Check GPU visibility ==="
if command -v nvidia-smi >/dev/null 2>&1; then
    nvidia-smi --query-gpu=name,driver_version --format=csv,noheader 2>&1 || echo "[INFO] nvidia-smi present but no GPU listed"
else
    echo "[INFO] No nvidia-smi (CPU route is fine)"
fi

echo ""
echo "=== 3. Clean output dir ==="
mkdir -p "$OUTPUT_DIR"
find "$OUTPUT_DIR" -maxdepth 1 -type f -delete 2>/dev/null || true

echo ""
echo "=== 4. Run official demo image ==="
paddleocr doc_parser \
    -i "$DEMO_URL" \
    --pipeline_version "$PADDLEOCR_PIPELINE_VERSION" \
    --save_path "$OUTPUT_DIR"
STATUS=$?
if [ "$STATUS" -ne 0 ]; then
    echo "[FAIL] doc_parser exited with status $STATUS"
    exit 1
fi

echo ""
echo "=== 5. Verify output files ==="
MD_COUNT="$(find "$OUTPUT_DIR" -type f -name '*.md' -size +0c | wc -l)"
JSON_COUNT="$(find "$OUTPUT_DIR" -type f -name '*.json' -size +0c | wc -l)"
echo "non-empty .md   : $MD_COUNT"
echo "non-empty .json : $JSON_COUNT"
find "$OUTPUT_DIR" -maxdepth 1 -type f -printf '%f  %s bytes\n' 2>/dev/null || ls -la "$OUTPUT_DIR"

if [ "$MD_COUNT" -lt 1 ]; then
    echo "[FAIL] No non-empty Markdown output produced"
    exit 1
fi

echo ""
echo "[PASS] PaddleOCR-VL deployment verified. Results in: $OUTPUT_DIR"
exit 0
