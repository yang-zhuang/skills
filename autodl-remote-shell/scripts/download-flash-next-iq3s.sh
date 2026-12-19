#!/bin/bash
# 在 AutoDL 实例上后台下载 Qwen3.8-Flash-Next 的 IQ3_S 档（两片 + 视觉塔）
#
# 铁律：全文不出现美元符号变量，全部字面命令。
#
# 为什么用 curl 而不是 modelscope CLI：
#   实测 2026-11-26 这台机器 ModelScope 整 IP 限速 5.1–5.9 MB/s，
#   1 流 5.13、2 流 5.30、4 流 5.91——加连接无效，所以不需要 CLI 的多线程。
#   curl 零依赖，不用先装 modelscope（这台机器确实没装）。
#
# 启动方式（在实例上执行这一条）：
#   setsid bash /root/autodl-tmp/download-flash-next-iq3s.sh > /root/autodl-tmp/download-flash-next-iq3s.log 2>&1 < /dev/null &
#
# 轮询（短命令，别 tail -f）：
#   tail -20 /root/autodl-tmp/download-flash-next-iq3s.log
#   du -sb /root/autodl-tmp/strata-dl 2>/dev/null
#
# 幂等：curl -C - 断点续传，重跑同一条命令不会从头来。

export PATH=/root/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

mkdir -p /root/autodl-tmp/strata-dl/IQ3_S

echo "================ START ================"
date
echo

echo "=== 0. 身份与盘 ==="
hostname
df -h /root/autodl-tmp
ls -l /root/autodl-tmp/strata-dl/IQ3_S/ 2>/dev/null
echo

echo "=== 1. 分片 1 / 2（54,817,524,224 字节）==="
date
curl -L -C - --retry 20 --retry-delay 10 --retry-all-errors --connect-timeout 20 \
  --no-progress-meter \
  -o /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf' \
  && echo "PART1_CURL_OK" || echo "PART1_CURL_NONZERO（看末尾字节数判定，可能只是已下完返回 416）"
date
du -b /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf
echo

echo "=== 2. 分片 2 / 2（28,800,138,432 字节）==="
date
curl -L -C - --retry 20 --retry-delay 10 --retry-all-errors --connect-timeout 20 \
  --no-progress-meter \
  -o /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf' \
  && echo "PART2_CURL_OK" || echo "PART2_CURL_NONZERO（看末尾字节数判定）"
date
du -b /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf
echo

echo "=== 3. 视觉塔（907,543,008 字节）==="
date
curl -L -C - --retry 20 --retry-delay 10 --retry-all-errors --connect-timeout 20 \
  --no-progress-meter \
  -o /root/autodl-tmp/strata-dl/mmproj-Qwen3.8-Flash-Next-BF16.gguf \
  'https://www.modelscope.cn/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF/resolve/master/mmproj-Qwen3.8-Flash-Next-BF16.gguf' \
  && echo "MMPROJ_OK" || echo "MMPROJ_NONZERO（看末尾字节数判定）"
date
du -b /root/autodl-tmp/strata-dl/mmproj-Qwen3.8-Flash-Next-BF16.gguf
echo

echo "=== 4. 落盘核对 ==="
echo "应为 54817524224 / 28800138432 / 907543008"
ls -l /root/autodl-tmp/strata-dl/IQ3_S/
ls -l /root/autodl-tmp/strata-dl/
echo

echo "=== 5. 剩余空间 ==="
df -h /root/autodl-tmp
echo

echo "================ END ================"
date
