#!/bin/bash
# =============================================================================
# 目的：一次性摸清一台 AutoDL 实例的真实家底与外网连通性（只读，不修改任何东西）
#       - 系统盘 vs 数据盘剩余空间（决定模型能放哪、放多大）
#       - 容器真实配额（纠 free / nproc / lscpu 的宿主机虚值）
#       - GPU 显存
#       - Python 是否在 PATH（非交互 SSH 的常见坑）
#       - network_turbo 是否可用、source 之后到底有哪些代理变量
#       - ModelScope 直连 / GitHub 走 turbo / 清华源走 turbo 的实际速率
#
# 用法：本脚本【不在本机执行】。请把本文件正文作为 command，通过 shell MCP 的
#       execute_command 发到远端 AutoDL 实例执行。详见同目录 README.md。
#
# 约束：
#   1. 只读；自包含（不依赖在远端落盘、不 source 外部文件）；单条命令即可完成
#   2. 全文不出现美元符 —— 不用变量、不用命令替换、不用函数传参。
#      需要动态值的地方，一律选「直接打印原始值 + 旁边给换算规则」的写法，
#      而不是先把值存起来再加工。
# =============================================================================

set -u

echo "=============================================="
echo " AutoDL 实例体检"
echo -n " 时间: "
date
echo -n " 主机: "
hostname
echo "=============================================="

# ---------------------------------------------------------------------------
echo
echo "### 1. 磁盘（系统盘不可扩容 / 数据盘可扩容）"
# ---------------------------------------------------------------------------
df -h / /root/autodl-tmp 2>/dev/null

# ---------------------------------------------------------------------------
echo
echo "### 2. 容器真实配额（free / nproc / lscpu 显示的是宿主机虚值，不要用）"
# ---------------------------------------------------------------------------
echo "-- 内存配额：/sys/fs/cgroup/memory.max（单位 byte）--"
if [ -r /sys/fs/cgroup/memory.max ]; then
  cat /sys/fs/cgroup/memory.max
  echo -n "   = "
  numfmt --to=iec-i --suffix=B < /sys/fs/cgroup/memory.max 2>/dev/null \
    || echo "（numfmt 不可用，用下面的对照表换算）"
  echo "   常见配额对照：48GiB=51539607552  64GiB=68719476736  90GiB=96636764160  120GiB=128849018880"
  if grep -qx 'max' /sys/fs/cgroup/memory.max 2>/dev/null; then
    echo "   !! 该 cgroup 未限制内存（max），此时以宿主机物理内存为准"
  fi
else
  echo "未找到 /sys/fs/cgroup/memory.max（cgroup v1?）"
  cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2>/dev/null
fi

echo
echo "-- CPU 配额：/sys/fs/cgroup/cpu.max（第 1 个数 ÷ 第 2 个数 = 可用核数）--"
if [ -r /sys/fs/cgroup/cpu.max ]; then
  cat /sys/fs/cgroup/cpu.max
  echo "   例：1200000 100000 = 12 核；200000 100000 = 2 核；max 100000 = 不限"
else
  echo "未找到 /sys/fs/cgroup/cpu.max"
fi

echo
echo "-- 对比：以下 free / nproc 通常是宿主机值，仅供参考 --"
free -g | head -2
echo -n "nproc = "
nproc

# ---------------------------------------------------------------------------
echo
echo "### 3. GPU"
# ---------------------------------------------------------------------------
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=index,name,memory.total,memory.used,memory.free,driver_version --format=csv
else
  echo "未安装 nvidia-smi（CPU 实例？）"
fi

# ---------------------------------------------------------------------------
echo
echo "### 4. Python 环境（非交互 SSH 下常不在 PATH）"
# ---------------------------------------------------------------------------
echo "-- PATH 中的 python3 --"
command -v python3 || echo "未找到 python3（非交互 SSH 的典型现象，需注入 PATH）"
python3 --version 2>/dev/null || echo "python3 不可执行"

echo
echo "-- 常见 conda 解释器（上面没找到就用这里的绝对路径）--"
ls -d /root/miniconda3/bin/python3.* /opt/conda/bin/python3.* 2>/dev/null || echo "未发现常见 conda 路径"

echo
echo "-- venv + ensurepip 是否齐备（很多安装脚本据此判断 Python 是否合格）--"
python3 -c 'import sys, venv, ensurepip; print("OK", sys.version_info[:3])' 2>/dev/null \
  || echo "不满足 venv+ensurepip。注入 PATH 的完整写法（不要只写 PATH 变量名，要写全）：
     export PATH=/root/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

# ---------------------------------------------------------------------------
echo
echo "### 5. network_turbo 是否可用"
# ---------------------------------------------------------------------------
if [ -r /etc/network_turbo ]; then
  echo "/etc/network_turbo 存在，内容如下："
  cat /etc/network_turbo
  echo "source 之后实际生效的代理变量："
  (
    . /etc/network_turbo >/dev/null 2>&1
    env | grep -i proxy || echo "  （一个 proxy 变量都没设上）"
  )
  echo "注意：no_proxy 里写的是 modelscope.com，而真实域名是 www.modelscope.cn，"
  echo "      两者不匹配 —— 走 turbo 访问 ModelScope 会被绕进代理，反而慢。"
  echo "      依赖 no_proxy 的脚本要自己补 www.modelscope.cn。"
else
  echo "未发现 /etc/network_turbo（非 AutoDL 镜像？）"
fi

# ---------------------------------------------------------------------------
echo
echo "### 6. 外网连通与速率"
echo "   直连口径参考（2026-11-26 实测，唯一真源见 references/autodl/网络加速.md）："
echo "     直连 PyPI files.pythonhosted.org ~19 KB/s ｜ 直连清华源 1.4-1.6 MB/s ｜ 直连 ModelScope 4-5 MB/s"
echo "     source /etc/network_turbo + 国内镜像（清华/阿里）80-96 MB/s"
echo "   所以：本节任何一项慢，先看是「直连」还是「走了 turbo + 国内镜像」，两者差 40-60 倍。"
# ---------------------------------------------------------------------------
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY 2>/dev/null

echo
echo "-- (a) ModelScope 直连（国内源，不应走代理）--"
timeout 20 curl -sSL -o /dev/null \
  -w '   code=%{http_code}  time=%{time_total}s\n' \
  https://www.modelscope.cn 2>&1

echo
echo "-- (b) 清华测速文件：直连（对照组，32MB 采样）--"
echo "   为什么用 speedtest/100mb.bin：它是固定的 100MB 文件，支持 Range，"
echo "   才能做「同一文件、只差 turbo 开关」的干净对比。索引页只有 298KB，比不出带宽。"
timeout 40 curl -sS -r 0-33554431 -o /dev/null -m 35 \
  -w '   code=%{http_code}  speed=%{speed_download} bytes/s  size=%{size_download}  time=%{time_total}s\n' \
  https://mirrors.tuna.tsinghua.edu.cn/speedtest/100mb.bin 2>&1

echo
echo "-- (c) 同一个测速文件 + turbo（把 (c) 的 speed 除以 (b) 的 speed = 提速倍数）--"
(
  if [ -r /etc/network_turbo ]; then
    . /etc/network_turbo >/dev/null 2>&1
    echo "   [turbo 已加载 /etc/network_turbo]"
  else
    echo "   [未发现 /etc/network_turbo，本项等同直连，别据此判断 turbo 无效]"
  fi
  timeout 40 curl -sS -r 0-33554431 -o /dev/null -m 35 \
    -w '   code=%{http_code}  speed=%{speed_download} bytes/s  size=%{size_download}  time=%{time_total}s\n' \
    https://mirrors.tuna.tsinghua.edu.cn/speedtest/100mb.bin 2>&1
)

echo
echo "-- (d) GitHub codeload + turbo（限时 20s 截断，speed = 实收字节 / 耗时）--"
(
  if [ -r /etc/network_turbo ]; then
    . /etc/network_turbo >/dev/null 2>&1
    echo "   [turbo 已加载 /etc/network_turbo]"
  else
    echo "   [未发现 /etc/network_turbo，本项等同直连]"
  fi
  timeout 30 curl -sS -o /dev/null -m 20 \
    -w '   code=%{http_code}  speed=%{speed_download} bytes/s  size=%{size_download}  time=%{time_total}s\n' \
    https://codeload.github.com/vllm-project/vllm/tar.gz/refs/heads/main 2>&1
)
echo "   读法：codeload 不支持 Range（实测返回 200 全量），所以靠 -m 20 截断；"
echo "         vllm 整包约 53MB，size 远小于此说明链路慢，不是文件不存在。"
echo "         git clone 在此链路上常掉到 ~10 KB/s 且易断，仓库一律走 codeload tarball。"

# ---------------------------------------------------------------------------
echo
echo "=============================================="
echo " 体检结论要点（请据以下几点判断）"
echo "=============================================="
echo "1) 数据盘可用空间（模型必须放 /root/autodl-tmp/<项目>）："
df -h /root/autodl-tmp 2>/dev/null || echo "   读不到 /root/autodl-tmp（数据盘未挂载？）"
echo "2) 内存以 cgroup memory.max 为准，不是 free 显示的值"
echo "3) 若 python3 未找到或不满足 venv+ensurepip，用完整 PATH 注入："
echo "     export PATH=/root/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
echo "4) 装环境第一步：source /etc/network_turbo 且 --index-url 指清华/阿里（两者要同时满足），"
echo "   对比上面 (b)(c) 两项的 speed，就能确认 turbo 到底有没有起作用"
echo "5) 模型下载用 ModelScope 国内源；若要它不走代理，no_proxy 里必须写 www.modelscope.cn"
echo "6) 服务要外网访问必须监听 127.0.0.1:6006 或 6008（用 autodl-port-check.sh 核对）"
echo "7) 下权重前用上面的 GPU 显存 + 数据盘可用量算容量账，再定模型尺寸与数量；"
echo "   不要默认选最小。并查官方能力表确认不同尺寸是否存在能力差异（硬规则 9）"
echo "=============================================="
