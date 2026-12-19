#!/bin/sh
# Strata 当前事实探针（在 AutoDL 实例上执行，不在本机跑）
#
# 目的：让 references/strata/README.md 不必写死
#       「有哪些模型 / 各档多大 / 当前引擎版本 / flag 还叫不叫这个名字」。
#       这些是每天都会变的事实，文档里只留「怎么查」，不留「值」。
#
# 跑法（两条都原样可复制）：
#   mkdir -p /root/autodl-tmp/strata-facts
#   sh strata-facts.sh 2>&1 | tee /root/autodl-tmp/strata-facts/REPORT.txt
#
# 通路约定：jsDelivr 优先，gh-proxy 兜底。
#           实测 raw.githubusercontent.com 在国内直连 000（被墙），不要写在第一顺位。
#
# 本脚本不使用任何 shell 变量（便于逐行复制核对）。

mkdir -p /root/autodl-tmp/strata-facts

echo "################ 0. 本机环境（算三笔账的输入）################"
echo "-- cgroup v2 CPU 限额（cpu.max 第一列 / 第二列）--"
cat /sys/fs/cgroup/cpu.max
echo "-- 核数 --"
nproc
echo "-- 内存（GB）--"
free -g
echo "-- 数据盘 --"
df -h /root/autodl-tmp
echo "-- GPU --"
nvidia-smi --query-gpu=name,memory.total --format=csv

echo
echo "################ 1. 官方版本（机器可读）################"
curl -sL --retry 2 --retry-delay 1 -m 25 -o /root/autodl-tmp/strata-facts/release.json \
  https://cdn.jsdelivr.net/gh/Niko1221/Strata@main/docs/data/release.json
wc -c /root/autodl-tmp/strata-facts/release.json
grep -E '"(tag|published|terminal_version|control_version|engine_version)"' \
  /root/autodl-tmp/strata-facts/release.json
grep -q '"tag"' /root/autodl-tmp/strata-facts/release.json || \
  echo "!! 拉取失败：改跑下面 gh-proxy 那一条，再重跑本节"

echo
echo "################ 2. 模型清单（官方 MODELS.md 的目录树）################"
curl -sL --retry 2 --retry-delay 1 -m 25 -o /root/autodl-tmp/strata-facts/models.md \
  https://cdn.jsdelivr.net/gh/Niko1221/Strata@main/docs/MODELS.md
wc -c /root/autodl-tmp/strata-facts/models.md
grep -nE '^## |^### ' /root/autodl-tmp/strata-facts/models.md
grep -q 'Will it fit' /root/autodl-tmp/strata-facts/models.md || \
  echo "!! MODELS.md 拉取失败或结构变了：改跑下面 gh-proxy 那一条"

echo
echo "################ 3. 选型总表（Pick by memory + Will it fit）################"
sed -n '/^## Pick by memory/,/^## /p' /root/autodl-tmp/strata-facts/models.md
sed -n '/^### Will it fit?/,/^### /p' /root/autodl-tmp/strata-facts/models.md

echo
echo "################ 4. 关键 flag 是否还在（官方 DETAILS.md）################"
echo "数字是出现次数，0 = 这个名字已不存在，需要按官方 --help 重新找"
curl -sL --retry 2 --retry-delay 1 -m 40 -o /root/autodl-tmp/strata-facts/details.md \
  https://cdn.jsdelivr.net/gh/Niko1221/Strata@main/docs/DETAILS.md
wc -c /root/autodl-tmp/strata-facts/details.md
echo -n "--pool-workers  "; grep -c -- "--pool-workers"  /root/autodl-tmp/strata-facts/details.md
echo -n "--pool-tasks    "; grep -c -- "--pool-tasks"    /root/autodl-tmp/strata-facts/details.md
echo -n "--max-context   "; grep -c -- "--max-context"   /root/autodl-tmp/strata-facts/details.md
echo -n "--kv-resident   "; grep -c -- "--kv-resident"   /root/autodl-tmp/strata-facts/details.md
echo -n "--kv-grow       "; grep -c -- "--kv-grow"       /root/autodl-tmp/strata-facts/details.md
echo -n "--vision        "; grep -c -- "--vision"        /root/autodl-tmp/strata-facts/details.md
echo -n "--yarn          "; grep -c -- "--yarn"          /root/autodl-tmp/strata-facts/details.md
echo -n "--expert-cache  "; grep -c -- "--expert-cache"  /root/autodl-tmp/strata-facts/details.md
echo -n "--low-ram       "; grep -c -- "--low-ram"       /root/autodl-tmp/strata-facts/details.md

echo
echo "################ 5. 引擎实际用了几个 worker（读日志，不猜）################"
echo "拿这个数与第 0 节的 cpu.max 对比；超了才需要手动 --pool-workers"
grep -h "CPU pool" /root/code/Strata-main/serve.log 2>/dev/null | tail -3
grep -q "CPU pool" /root/code/Strata-main/serve.log 2>/dev/null || \
  echo "(serve.log 里没有 'CPU pool' 行：服务没起，或日志路径不是 /root/code/Strata-main/serve.log)"
grep -h "cpu pool: warning" /root/code/Strata-main/serve.log 2>/dev/null | tail -3

echo
echo "################ 6. 当前装的是哪套布局（app+CLI 还是源码 checkout）################"
ls -d /root/code/Strata-main/terminal /root/code/Strata-main/serve /root/code/Strata-main/engine 2>/dev/null
ls -l /root/code/Strata-main/terminal/setup.py /root/code/Strata-main/setup.py 2>/dev/null
command -v strata || echo "(PATH 里没有 strata 命令 = 只有源码 checkout，没有装 CLI)"

echo
echo "################ 备用通路（上面任一节拉取失败时手工跑）################"
echo "# curl -sL --retry 2 --retry-delay 1 -m 25 -o /root/autodl-tmp/strata-facts/models.md https://gh-proxy.com/https://raw.githubusercontent.com/Niko1221/Strata/main/docs/MODELS.md"
echo "# curl -sL --retry 2 --retry-delay 1 -m 25 -o /root/autodl-tmp/strata-facts/release.json https://gh-proxy.com/https://raw.githubusercontent.com/Niko1221/Strata/main/docs/data/release.json"
echo "# curl -sL -m 25 -o /root/autodl-tmp/strata-facts/details.md https://gh-proxy.com/https://raw.githubusercontent.com/Niko1221/Strata/main/docs/DETAILS.md"

echo
echo "################ 完 ################"
