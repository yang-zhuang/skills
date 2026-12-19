#!/bin/bash
# 多连接分段下载 Qwen3.8-Flash-Next IQ3_S 的剩余部分（分片1 剩余 3 段 + 分片2 全部 4 段）
#
# 为什么分段并发：2026-11-26 17:25 实测 ModelScope 对**每条连接**给配额，不是整 IP 限速——
#   单连接 1.4 MiB/s，4 条合计 12.8 MiB/s（12 倍）。旧结论「加连接无效」是 16:2x 短窗口测的，
#   那会儿单连接恰好能跑满 5 MB/s，掩盖了分段的价值。
#
# 断点（2026-11-26 17:27 实测，重跑前先用 stat 核对自己的实际字节数）：
#   分片1 已有 32,978,923,520 / 54,817,524,224 → 剩 21,838,600,704，三等分每段 7,279,533,568
#   分片2 从 0 开始 → 28,800,138,432，四等分每段 7,200,034,608
#
# 落盘：所有段先下到 parts/ 下的独立 .part，**不碰原文件**；
#       全部到齐后由 assemble-flash-next.sh 拼接并校验，原文件才被替换。
#
# ⚠️ `-L` 不能省：ModelScope 的 `resolve/master` 会 **302 跳到 cdn-lfs-cn-1.modelscope.cn**
#   （带签名 URL）。不带 `-L` 时 curl 把 302 的 HTML 页（402 字节）当文件写下来，
#   一秒"下完"，7 个 part 全是 402 字节——2026-11-26 实际踩过。
#
# 铁律：全文不出现美元符号变量，每条命令写全字面。

export PATH=/root/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export http_proxy=
export https_proxy=

mkdir -p /root/autodl-tmp/strata-dl/parts

echo "================ START ================"
date
df -h /root/autodl-tmp
echo

echo "=== 分片1 剩余 21,838,600,704 字节 → 3 段 ==="
date

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 32978923520-40258457087 \
  -o /root/autodl-tmp/strata-dl/parts/p1_a.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf' &

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 40258457088-47537990655 \
  -o /root/autodl-tmp/strata-dl/parts/p1_b.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf' &

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 47537990656-54817524223 \
  -o /root/autodl-tmp/strata-dl/parts/p1_c.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf' &

echo "=== 分片2 全部 28,800,138,432 字节 → 4 段 ==="
date

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 0-7200034607 \
  -o /root/autodl-tmp/strata-dl/parts/p2_a.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf' &

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 7200034608-14400069215 \
  -o /root/autodl-tmp/strata-dl/parts/p2_b.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf' &

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 14400069216-21600103823 \
  -o /root/autodl-tmp/strata-dl/parts/p2_c.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf' &

curl -sSL --retry 20 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  --speed-limit 1024 --speed-time 120 \
  --range 21600103824-28800138431 \
  -o /root/autodl-tmp/strata-dl/parts/p2_d.part \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf' &

echo "7 条连接已发出，等它们全部结束..."
wait
echo "ALL_CURL_DONE"
date
echo

echo "=== 每段字节数（应为 7279533568 / 7279533568 / 7279533568 / 7200034608 × 4）==="
du -b /root/autodl-tmp/strata-dl/parts/p1_a.part
du -b /root/autodl-tmp/strata-dl/parts/p1_b.part
du -b /root/autodl-tmp/strata-dl/parts/p1_c.part
du -b /root/autodl-tmp/strata-dl/parts/p2_a.part
du -b /root/autodl-tmp/strata-dl/parts/p2_b.part
du -b /root/autodl-tmp/strata-dl/parts/p2_c.part
du -b /root/autodl-tmp/strata-dl/parts/p2_d.part
echo

df -h /root/autodl-tmp
echo "================ END ================"
date
