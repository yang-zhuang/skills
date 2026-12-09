#!/usr/bin/env bash
# Kill leftover paddleocr inference processes from previous timed-out runs,
# then run ONE clean end-to-end verification. RTX 3050 has only 6GB VRAM,
# so multiple concurrent 1.92GB model instances will deadlock each other.
#
# Usage (inside Ubuntu):
#   bash /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy/scripts/diag/clean_and_verify.sh

set -u
SKILL="/mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy"
OUT="$HOME/paddleocr_output"
LOG="$HOME/clean_verify.log"

echo "=== 1. Kill leftover paddleocr / verify processes ==="
PIDS="$(ps -eo pid,args | grep -E 'paddleocr doc_parser|verify_deploy.sh|deploy_resume.sh|finish_install.sh' | grep -v grep | awk '{print $1}')"
if [ -n "$PIDS" ]; then
    echo "Killing PIDs: $PIDS"
    # shellcheck disable=SC2086
    kill -9 $PIDS 2>/dev/null || true
    sleep 2
else
    echo "No leftover processes."
fi
ps -eo pid,args | grep -E 'paddleocr doc_parser' | grep -v grep || echo "[OK] no inference process running"

echo ""
echo "=== 2. Check GPU is free ==="
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader 2>&1 || echo "(nvidia-smi unavailable)"

echo ""
echo "=== 3. Clean output ==="
rm -rf "$OUT"
mkdir -p "$OUT"

echo ""
echo "=== 4. Run ONE clean verification (log: $LOG) ==="
source "$PADDLEOCR_VENV/bin/activate"
GATEWAY="$(grep -m1 nameserver /etc/resolv.conf | awk '{print $2}')"
export http_proxy="http://${GATEWAY}:7897" https_proxy="http://${GATEWAY}:7897"

bash "$SKILL/scripts/diag/verify_deploy.sh" --output-dir "$OUT" 2>&1 | tee "$LOG"
VERIFY="${PIPESTATUS[0]}"

echo ""
if [ "$VERIFY" -eq 0 ]; then
    echo "============================================"
    echo "[PASS] PaddleOCR-VL deployment verified."
    echo "Output: $OUT"
    ls -la "$OUT"
    echo "============================================"
else
    echo "============================================"
    echo "[FAIL] verification failed (exit=$VERIFY)"
    echo "Log: $LOG"
    echo "============================================"
fi
exit "$VERIFY"
