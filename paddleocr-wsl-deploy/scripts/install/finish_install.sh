#!/usr/bin/env bash
# 收尾补装：只补最后一步（paddleocr 包 + 验证），适合下载超时后重跑。
#
# 为什么需要（不是和 deploy_resume.sh 重复）：
#   deploy_resume.sh 从头走一遍（配代理 → 建 venv → 装 paddle → 装 paddleocr → 验证），
#   而本脚本**假设 paddlepaddle-gpu 已经装好**，只补 paddleocr 并验证。
#   网络超时导致 pip 中断时，用它比从头重跑快得多。
#
# 可安全重复执行（pip 只下缺的部分）。
#
# 用法（WSL 内）：
#   bash scripts/install/finish_install.sh
#
# 退出码文件：$HOME/paddleocr_deploy.exit

set -u

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../_versions.sh"

OUT="$HOME/paddleocr_output"
LOG="$HOME/finish_install.log"
EXITFILE="$HOME/paddleocr_deploy.exit"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$OUT"

echo "=== 收尾补装 $(date '+%F %T') ===" | tee -a "$LOG"

# ---- 1. 确认 venv 存在 ----
if [ ! -f "$PADDLEOCR_VENV/bin/activate" ]; then
    echo "[FAIL] 找不到 venv: $PADDLEOCR_VENV"
    echo "       先跑 deploy_resume.sh，或在 config/versions.env 改 PADDLEOCR_VENV"
    echo "2" > "$EXITFILE"
    exit 2
fi
# shellcheck disable=SC1091
source "$PADDLEOCR_VENV/bin/activate"

# ---- 2. 确认 paddle 已可用（本脚本前提）----
if ! python -c "import paddle" 2>/dev/null; then
    echo "[FAIL] paddlepaddle 未装好，本脚本只管收尾。请先跑 deploy_resume.sh"
    echo "3" > "$EXITFILE"
    exit 3
fi
echo "[ok] paddle $(python -c 'import paddle;print(paddle.__version__)')" | tee -a "$LOG"

# ---- 3. 补装 paddleocr（重试 3 次，应对网络抖动）----
OK=no
for i in 1 2 3; do
    echo "[try $i/3] 安装 paddleocr${PADDLEOCR_PKG_RANGE}" | tee -a "$LOG"
    if python -m pip install -U "paddleocr[doc-parser]${PADDLEOCR_PKG_RANGE}" \
        -i "${UV_INDEX_URL}" 2>&1 | tee -a "$LOG" | tail -1; then
        if python -c "import paddleocr" 2>/dev/null; then
            OK=yes
            break
        fi
    fi
    echo "[warn] 第 $i 次失败，10 秒后重试" | tee -a "$LOG"
    sleep 10
done

if [ "$OK" != "yes" ]; then
    echo "[FAIL] paddleocr 安装失败，看 $LOG"
    echo "4" > "$EXITFILE"
    exit 4
fi
echo "[ok] paddleocr $(python -c 'import paddleocr;print(paddleocr.__version__)')" | tee -a "$LOG"

# ---- 4. 采集配置 + 端到端验证 ----
echo "=== 采集机器配置 ===" | tee -a "$LOG"
python3 "$SCRIPT_DIR/../diag/collect_machine_info.py" --output-dir "$OUT" --side wsl 2>&1 | tee -a "$LOG"

echo "=== 端到端验证 ===" | tee -a "$LOG"
bash "$SCRIPT_DIR/../diag/verify_deploy.sh" --output-dir "$OUT" 2>&1 | tee -a "$LOG"
VERIFY=$?

echo "$VERIFY" > "$EXITFILE"
if [ "$VERIFY" = "0" ]; then
    echo "=== 收尾完成，验证通过 ===" | tee -a "$LOG"
else
    echo "=== 收尾完成，但验证失败（退出码 $VERIFY）===" | tee -a "$LOG"
fi
exit "$VERIFY"
