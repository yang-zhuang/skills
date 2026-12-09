#!/usr/bin/env bash
# 后台跑部署，断开终端也不会中断。
#
# 为什么需要：完整部署要 40~50 分钟（uv 装 Python 14 分钟 + 下载模型 3~8 分钟），
# 期间如果 SSH/终端断开，前台进程会被杀，前面的进度全废。
#
# 用法（WSL 内）：
#   bash scripts/install/background_install.sh start    # 启动
#   bash scripts/install/background_install.sh status   # 查进度
#   bash scripts/install/background_install.sh log      # 实时看日志
#   bash scripts/install/background_install.sh stop     # 停止
#
# 退出码文件：$HOME/paddleocr_deploy.exit
#   0 = 部署成功
#   非 0 = 失败，配合 log 看原因

set -u

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../_versions.sh"

LOG="$HOME/paddleocr_deploy.log"
PIDFILE="$HOME/paddleocr_deploy.pid"
EXITFILE="$HOME/paddleocr_deploy.exit"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cmd_start() {
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
        echo "[warn] 已有部署在跑，PID=$(cat "$PIDFILE")"
        echo "       查进度: bash $0 status"
        return 1
    fi
    rm -f "$EXITFILE"
    echo "[info] 后台启动部署，日志: $LOG"
    nohup bash -c "bash '$SCRIPT_DIR/deploy_resume.sh'; echo \$? > '$EXITFILE'" \
        > "$LOG" 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    sleep 2
    echo "[info] PID=$(cat "$PIDFILE")"
    echo "       查进度: bash $0 status"
    echo "       看日志: bash $0 log"
}

cmd_status() {
    if [ -f "$EXITFILE" ]; then
        code=$(cat "$EXITFILE")
        if [ "$code" = "0" ]; then
            echo "[done] 部署成功（退出码 0）"
        else
            echo "[fail] 部署失败（退出码 $code），看日志: bash $0 log"
        fi
        return 0
    fi
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
        pid=$(cat "$PIDFILE")
        echo "[running] PID=$pid 已运行 $(ps -o etime= -p "$pid" 2>/dev/null | tr -d ' ')"
        echo "          日志最后 5 行:"
        tail -5 "$LOG" 2>/dev/null | sed 's/^/            /'
        return 0
    fi
    echo "[idle] 没有在跑的部署，也没有退出记录"
    echo "       启动: bash $0 start"
}

cmd_log() {
    if [ -f "$LOG" ]; then
        echo "=== $LOG （Ctrl+C 退出，不影响后台）==="
        tail -f "$LOG"
    else
        echo "[warn] 日志不存在: $LOG"
    fi
}

cmd_stop() {
    if [ -f "$PIDFILE" ]; then
        pid=$(cat "$PIDFILE")
        kill -9 "$pid" 2>/dev/null && echo "[ok] 已停止 PID=$pid" || echo "[warn] 进程已不在"
        rm -f "$PIDFILE"
    else
        echo "[warn] 没有 PID 文件"
    fi
    # 顺带清理残留的 pip/uv 子进程
    ps -eo pid,args | grep -E 'deploy_resume|uv pip|pip install' | grep -v grep \
        | awk '{print $1}' | while read -r p; do kill -9 "$p" 2>/dev/null; done
    echo "[ok] 清理完成"
}

case "${1:-}" in
    start)  cmd_start ;;
    status) cmd_status ;;
    log)    cmd_log ;;
    stop)   cmd_stop ;;
    *)
        echo "用法: bash $0 {start|status|log|stop}"
        exit 1
        ;;
esac
