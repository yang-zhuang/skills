#!/bin/bash
# =============================================================================
# 目的：检查 AutoDL 实例的端口暴露情况（只读）
#       AutoDL 只对外映射 6006 / 6008 两个端口，任何监听在其它端口的服务外网一律访问不到。
#       本脚本回答两件事：
#         1) 6006 / 6008 上有没有服务在监听？服务本身是否健康（本机 curl 通过）？
#         2) 有没有服务正跑在【不会被映射】的端口上（8080 / 7860 / 8000 / 11434 等），需要改端口？
#
# 用法：本脚本【不在本机执行】。请把本文件正文作为 command，通过 shell MCP 的
#       execute_command 发到远端 AutoDL 实例执行。详见同目录 README.md。
#
# 约束：
#   1. 只读；自包含（不依赖在远端落盘、不 source 外部文件）；单条命令即可完成
#   2. 全文不出现美元符 —— 不用变量、不用命令替换、不用函数传参。
#      因此每个端口都是一段独立字面代码，改端口就照抄一段改数字，不做循环。
#   3. /proc/net/tcp 里的端口是十六进制，十进制与十六进制对照见第 3 节开头。
# =============================================================================

set -u

echo "=============================================="
echo " AutoDL port check"
date
echo "=============================================="

# ---------------------------------------------------------------------------
echo
echo "### 1. Listening TCP ports"
# ---------------------------------------------------------------------------
# 注意：很多 AutoDL 容器里 ss 和 netstat【都不存在】（实测 ss: command not found、
#       netstat: n/a）。只依赖它们会得出「没有服务在监听」的【假阴性】结论——
#       实测出现过 curl 明明通、工具却说没监听。所以下面两段都打，不做二选一。
echo "-- (a) 工具输出（有哪个用哪个）--"
if command -v ss >/dev/null 2>&1; then
  ss -tlnp 2>/dev/null
elif command -v netstat >/dev/null 2>&1; then
  netstat -tlnp 2>/dev/null
else
  echo "   ss / netstat 都不存在（这是常态，看下面 (b)）"
fi
echo "   ⚠ 上面为空不等于没监听：工具缺失或参数不支持时也是空输出。"

echo
echo "-- (b) 事实源 /proc/net/tcp 的 LISTEN 行（端口是十六进制，0A = LISTEN）--"
if [ -r /proc/net/tcp ]; then
  grep -E ' 0A ' /proc/net/tcp 2>/dev/null
  echo "   （此处为空才是真的没有 LISTEN；十六进制端口换算见第 3 节开头）"
else
  echo "   /proc/net/tcp 不可读"
fi
if [ -r /proc/net/tcp6 ]; then
  grep -E ' 0A ' /proc/net/tcp6 2>/dev/null
fi

# ---------------------------------------------------------------------------
echo
echo "### 2. 6006 / 6008 (the only two ports mapped to the public internet)"
# ---------------------------------------------------------------------------
# 判定方法：在 /proc/net/tcp 里找「本地端口 = 1776/1778 且状态 = 0A」的行。
#   6006 = 0x1776，6008 = 0x1778。
# 不能只 grep ':1776 '：实测同一份表里「本地临时端口连到远端 1776」的已建立连接
#   也会命中，会误报成「服务在监听」。所以必须同时锚定状态位 0A。
# self-check 里 HTTP=000 表示 TCP 连不上（端口占着但服务没响应 / 还在加载）；404 也算活着。
echo
echo "--- port 6006 (hex 1776) ---"
if grep -qE ':1776 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':1776 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  status: LISTENING"
  curl -sS -o /dev/null -m 5 -w '  local self-check: root    HTTP=%{http_code}\n' http://127.0.0.1:6006 2>/dev/null
  curl -sS -o /dev/null -m 5 -w '  local self-check: /health HTTP=%{http_code}\n' http://127.0.0.1:6006/health 2>/dev/null
else
  echo "  status: free / nothing listening (external access WILL fail)"
fi

echo
echo "--- port 6008 (hex 1778) ---"
if grep -qE ':1778 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':1778 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  status: LISTENING"
  curl -sS -o /dev/null -m 5 -w '  local self-check: root    HTTP=%{http_code}\n' http://127.0.0.1:6008 2>/dev/null
  curl -sS -o /dev/null -m 5 -w '  local self-check: /health HTTP=%{http_code}\n' http://127.0.0.1:6008/health 2>/dev/null
else
  echo "  status: free / nothing listening (external access WILL fail)"
fi

# ---------------------------------------------------------------------------
echo
echo "### 3. WARNING: services on ports that are NOT mapped"
echo "    (process runs fine and works locally, but is unreachable from outside)"
echo "    十进制 -> 十六进制：8080=1F90  7860=1EB4  8000=1F40  11434=2CAA  8888=22B8  5000=1388  3000=0BB8  8501=2135"
# ---------------------------------------------------------------------------
# 每个端口一段，命中就打警告。要加端口：照抄一段，把两处十六进制数字改掉即可。

echo "-- 8080 (hex 1F90) --"
if grep -qE ':1F90 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':1F90 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 7860 (hex 1EB4) --"
if grep -qE ':1EB4 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':1EB4 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 8000 (hex 1F40) --"
if grep -qE ':1F40 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':1F40 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 11434 (hex 2CAA, Ollama 默认) --"
if grep -qE ':2CAA [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':2CAA [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 8888 (hex 22B8, Jupyter) --"
if grep -qE ':22B8 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':22B8 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 5000 (hex 1388, Flask 默认) --"
if grep -qE ':1388 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':1388 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 3000 (hex 0BB8, Next.js / Grafana) --"
if grep -qE ':0BB8 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':0BB8 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 8501 (hex 2135, Streamlit 默认) --"
if grep -qE ':2135 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp 2>/dev/null \
   || grep -qE ':2135 [0-9A-F]{8}:[0-9A-F]{4} 0A ' /proc/net/tcp6 2>/dev/null; then
  echo "  !! listening - 外网访问不到，请改到 6006 或 6008"
fi

echo "-- 以上都没有输出 = 没有服务占着这些不会映射的端口 --"

# ---------------------------------------------------------------------------
echo
echo "=============================================="
echo " What to do next"
echo "=============================================="
cat <<'NOTE'
1) A service must listen on 127.0.0.1:6006 or 127.0.0.1:6008 to be mapped to
   https://<random-string>.seetacloud.com:8443
2) Only 2 ports available - decide which service takes 6006 and which takes 6008
3) How to change the port:
   Strata            : ./setup.sh --port 6006   (its default is 8080!)
   Gradio            : --server-port 6006
   FastAPI / Uvicorn : --port 6006
   vLLM              : --port 6006
   Ollama            : 6006
4) Protocol defaults to http mapping; switching to https requires POWERING OFF
   first, then changing it in the instance spec details
5) Troubleshooting order: is it LISTENING -> does local curl work -> then test
   the public URL

GOTCHAS learned the hard way:
- ss and netstat are often ABSENT in these containers. Never conclude "not
  listening" from their empty output alone; fall back to /proc/net/tcp.
- grep ':1776 ' alone gives FALSE POSITIVES: an established client connection
  to a remote port 1776 also matches. Always anchor the state field 0A.
- Restarting a big model server: after kill, the model unload takes a while and
  the port stays bound. Starting the new one too early fails with
  "port 6006 is already in use". Verify the port is free before restarting.
- Accessing via the public hostname often trips the service's DNS-rebinding
  protection (HTTP 403 "Host ... is not allowed"). Fix by adding the public
  hostname to allowed_hosts in the config, or set an api_key.
NOTE
echo "=============================================="
