#!/bin/bash
# 拼接 IQ3_S 两片：先拼分片1 → 字节校验 → 覆盖 → 删 p1 段 → 再拼分片2
#
# 门禁用 find -size <N>c 判定，不用变量比较（铁律：不出现美元符号）。
# 任何一步尺寸不符就 exit 1，绝不覆盖原文件。
#
# 期望：
#   分片1 = 54817524224
#   分片2 = 28800138432

export PATH=/root/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

echo "================ ASSEMBLE START ================"
date
df -h /root/autodl-tmp
echo

echo "=== 拼接前各段字节数 ==="
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p1_a.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p1_a2.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p1_b.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p1_c.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_a.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_a2.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_b.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_c.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_c2.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_d.part
stat -c '%n|%s' /root/autodl-tmp/strata-dl/parts/p2_d2.part
echo

echo "=== 分片1：原文件 32,978,923,520 + 4 段 = 54,817,524,224 ==="
date
cat /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf \
    /root/autodl-tmp/strata-dl/parts/p1_a.part \
    /root/autodl-tmp/strata-dl/parts/p1_a2.part \
    /root/autodl-tmp/strata-dl/parts/p1_b.part \
    /root/autodl-tmp/strata-dl/parts/p1_c.part \
  > /root/autodl-tmp/strata-dl/IQ3_S/p1.new.gguf
date
stat -c 'p1.new = %s' /root/autodl-tmp/strata-dl/IQ3_S/p1.new.gguf
find /root/autodl-tmp/strata-dl/IQ3_S/p1.new.gguf -size 54817524224c -print -quit | grep -q . || { echo "P1_SIZE_MISMATCH_ABORT"; exit 1; }
echo "P1_SIZE_OK 54817524224"

echo "=== 分片1 头部魔数（应为 GGUF）==="
head -c 4 /root/autodl-tmp/strata-dl/IQ3_S/p1.new.gguf
echo

rm -f /root/autodl-tmp/strata-dl/parts/p1_a.part
rm -f /root/autodl-tmp/strata-dl/parts/p1_a2.part
rm -f /root/autodl-tmp/strata-dl/parts/p1_b.part
rm -f /root/autodl-tmp/strata-dl/parts/p1_c.part
echo "p1 段已删除，释放约 20.3 GiB"
df -h /root/autodl-tmp
echo

echo "=== 分片2：7 段 = 28,800,138,432 ==="
date
cat /root/autodl-tmp/strata-dl/parts/p2_a.part \
    /root/autodl-tmp/strata-dl/parts/p2_a2.part \
    /root/autodl-tmp/strata-dl/parts/p2_b.part \
    /root/autodl-tmp/strata-dl/parts/p2_c.part \
    /root/autodl-tmp/strata-dl/parts/p2_c2.part \
    /root/autodl-tmp/strata-dl/parts/p2_d.part \
    /root/autodl-tmp/strata-dl/parts/p2_d2.part \
  > /root/autodl-tmp/strata-dl/IQ3_S/p2.new.gguf
date
stat -c 'p2.new = %s' /root/autodl-tmp/strata-dl/IQ3_S/p2.new.gguf
find /root/autodl-tmp/strata-dl/IQ3_S/p2.new.gguf -size 28800138432c -print -quit | grep -q . || { echo "P2_SIZE_MISMATCH_ABORT"; exit 1; }
echo "P2_SIZE_OK 28800138432"

echo "=== 分片2 头部魔数（应为 GGUF）==="
head -c 4 /root/autodl-tmp/strata-dl/IQ3_S/p2.new.gguf
echo

rm -f /root/autodl-tmp/strata-dl/parts/p2_a.part
rm -f /root/autodl-tmp/strata-dl/parts/p2_a2.part
rm -f /root/autodl-tmp/strata-dl/parts/p2_b.part
rm -f /root/autodl-tmp/strata-dl/parts/p2_c.part
rm -f /root/autodl-tmp/strata-dl/parts/p2_c2.part
rm -f /root/autodl-tmp/strata-dl/parts/p2_d.part
rm -f /root/autodl-tmp/strata-dl/parts/p2_d2.part
echo "p2 段已删除，释放约 26.8 GiB"
echo

echo "=== 覆盖为正式文件名 ==="
mv -f /root/autodl-tmp/strata-dl/IQ3_S/p1.new.gguf /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00001-of-00002.gguf
mv -f /root/autodl-tmp/strata-dl/IQ3_S/p2.new.gguf /root/autodl-tmp/strata-dl/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-00002-of-00002.gguf
ls -l /root/autodl-tmp/strata-dl/IQ3_S/
echo
df -h /root/autodl-tmp
echo "================ ASSEMBLE END ================"
date
