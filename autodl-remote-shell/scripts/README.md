# scripts 说明

## 首要认知：这些脚本不在本机执行

本目录下的 `.sh` 是**给远端 AutoDL 实例跑的诊断脚本**。在本机双击/直接执行它们**没有意义**——
它们探测的是容器内的磁盘、cgroup 配额、GPU 与端口，本机上要么命令不存在，要么得到的不是目标机器的信息。

之所以**做成 shell 而不是纯说明文档**，是因为这些组合命令（尤其是"读 cgroup 而不是 free"、"codeload 而非 git clone"）
每次现场重拼必然会退化。固化为脚本 = 命令正文只有一处真身，可复用、可校验。

**详细原理与踩坑根因不写在这里**，见上层 `references/`（脚本负责"执行什么"，references 负责"为什么"）。

---

## 执行范式

### 范式 A：短命令 —— 把脚本正文直接作为 command 发送

本目录下的诊断脚本都是**秒级到一分钟级**的轻量命令，因此最干净的做法是：
读取脚本文件内容，把**正文整段**作为 `execute_command` 的 `command` 参数发过去，连同实例连接信息一起：

```json
{
  "command": "<此处粘贴脚本正文>",
  "host": "<实例SSH主机>",
  "port": <实例SSH端口，整数>,
  "username": "root",
  "password": "<实例密码>"
}
```

优点：一次调用完成全部检查；**远端不残留任何脚本文件**。

> 正文中若有分层 heredoc/`echo`，注意保持原样换行即可，远端 bash 会正常解析。

### 范式 B：长任务 —— 不建议直接用本目录脚本

本目录脚本均为只读诊断，属短命令，走范式 A 即可。

若是**下载/编译/安装**这类分钟到小时级的任务，不要用"正文直发"（超过工具响应窗口会返回**空输出**，
看起来像失败实则仍在跑）。应改为：先在远端写脚本文件 → `setsid` 后台 → 轮询日志。
详见 `references/shell-mcp/执行远端命令.md`。

---

## 脚本清单

### `autodl-instance-probe.sh`

**用途**：新拿到一台实例时一次性摸清家底。

检查项：

- 系统盘 `/` 与数据盘 `/root/autodl-tmp` 的剩余空间（决定模型放哪、能放多大）
- **容器真实配额**：读 `/sys/fs/cgroup/memory.max`、`cpu.max`（纠 `free`/`nproc`/`lscpu` 的宿主机虚值）
- GPU 显存与驱动
- Python 是否在 PATH、`venv+ensurepip` 是否可用
- `/etc/network_turbo` 是否存在、文件内容、**source 之后到底设上了哪些 proxy 变量**（`env | grep -i proxy`）
- 四组实测速率：ModelScope 直连 / 清华测速文件直连 / 同一文件走 turbo / GitHub codeload 走 turbo

**预期输出**：分段标题 + 结尾一段"体检结论要点"清单。

**测速用固定文件做 A/B，这是刻意的**：`mirrors.tuna.tsinghua.edu.cn/speedtest/100mb.bin`
是固定 100MB、支持 Range 的文件，脚本取前 32MB。这样 (b) 直连 与 (c) 走 turbo
测的是**同一个字节流、只差 turbo 开关**，两个 speed 相除就是提速倍数。
（早期版本拿 298KB 的 PyPI 索引页当基准，比出来的数字是噪声——正是当初误判"turbo 更慢"的成因。）

**注意**：全程只读，但会实际传输数据——32MB × 2 + GitHub 最多约 53MB，约 30–80 秒。

---

### `autodl-port-check.sh`

**用途**：排查"实例内服务为什么外网访问不到"。

检查项：

- 列出全部监听端口：**工具输出（ss/netstat）与 `/proc/net/tcp` 两段都打**，不做二选一
- 逐个确认 **6006 / 6008** 是否在监听，并做本机 `curl` 自检（根路径 + `/health`）
- **预警**：是否有服务正跑在不会被映射的端口上（8080 / 7860 / 8000 / 11434 / 8888 / 5000 / 3000 / 8501）

**预期输出**：端口明细 + 结尾"结论与动作建议"（含各服务改端口的具体参数）。

**两个刻意的设计**（改动前先读）：

1. **不用 `for` 循环，一个端口一段字面代码。** 端口号在 `/proc/net/tcp` 里是十六进制，
   循环就要引入变量 + `printf` 换算，违反本目录的零美元符约束。加端口就照抄一段改数字：

   | 十进制 | 十六进制 | 十进制 | 十六进制 |
   |---:|---|---:|---|
   | 6006 | `1776` | 11434 | `2CAA` |
   | 6008 | `1778` | 8888 | `22B8` |
   | 8080 | `1F90` | 5000 | `1388` |
   | 7860 | `1EB4` | 3000 | `0BB8` |
   | 8000 | `1F40` | 8501 | `2135` |

2. **判定必须锚定状态位 `0A`。** 只 `grep ':1776 '` 会命中"本地临时端口连到远端 1776"的
   已建立连接，实测同一份表里会**多命中 1 行**，把"没服务"报成"在监听"。
   正确判据是 `:1776 [0-9A-F]{8}:[0-9A-F]{4} 0A `（本地地址 8 位 + 端口 4 位 + 状态）。

**注意**：只做观测，不启动也不停止任何服务。

---

### `strata-facts.sh`

**用途**：在「装 / 调 Strata」之前，把**当前**事实拉下来，避免照着过期文档操作。

上游每天在改（2026-11 一个月内：模型 1 → 4 个家族、`serve/` 搬进 `terminal/`、
`--pool-workers` 默认改成按容器限额收敛、vision 从"必须自编译"改成"默认开启"）。
所以 `references/strata/README.md` 里**不写模型体积、不写下载直链、不写 worker 数**，
这些一律从这里取。

输出六段：

1. 本机环境（`cpu.max` / 核数 / 内存 / 数据盘 / GPU）——算三笔账的输入
2. 官方版本（`release.json` 的 tag / published / engine_version）
3. 模型家族树（`MODELS.md` 的 `##` / `###`）
4. 选型总表（`Pick by memory` + `Will it fit?`）
5. 关键 flag 是否还在（出现次数，`0` = 已改名）
6. 引擎实际 worker 数（从 `serve.log` 的 `CPU pool:` 行读）+ 当前是 app/CLI 还是源码布局

**注意**：

- 会往 `/root/autodl-tmp/strata-facts/` 写 3 个临时文件（`release.json` / `models.md` / `details.md`），
  不碰任何已有文件、不删不改配置。
- `raw.githubusercontent.com` 在国内**直连返回 000**（实测），脚本第一顺位用 jsDelivr，
  末尾附 gh-proxy 兜底命令。任一节拉取失败会显式打印 `!!`，不会静默用旧数据。
- `DETAILS.md` 约 20 万字节，是脚本里最慢的一步（数秒），只为统计 flag 出现次数。

---

### `download-flash-next-iq3s.sh`

**用途**：在实例上后台下载 Qwen3.8-Flash-Next 的 `IQ3_S` 档（两片 83.6 GB + 视觉塔 0.9 GB）。

> ⚠️ **这是 v1 串行版，已被下面两个脚本取代**（2026-11-26 实测：单连接只有 1.4–5 MiB/s，
> 7 段并发 13–15 MiB/s）。留着是因为它有完整的分片/字节断言，可以当兜底和交叉核对。

**这是本目录的范式 B 脚本**（小时级长任务），**不能正文直发**——超过工具响应窗口会返回空输出。
用法是先把正文落到实例上，再 `setsid` 起后台：

```bash
setsid bash /root/autodl-tmp/download-flash-next-iq3s.sh > /root/autodl-tmp/download-flash-next-iq3s.log 2>&1 < /dev/null &
tail -30 /root/autodl-tmp/download-flash-next-iq3s.log
```

它按顺序做五件事：打身份指纹（对机台台账）→ 列出已有 `.gguf`（**有就不下第二遍**）→
`curl -C -` 下分片1 → 分片2 → 视觉塔，最后按权威字节数核对。

**全程不删任何东西**，重复执行会断点续传。权威字节数 `54817524224` / `28800138432` / `907543008`
是 2026-11-26 从 ModelScope 与 HF 两侧核对过的。

> ⚠️ **它的执行是串行的**：`curl` 一退出脚本就往下走下一片。
> 所以**不能靠 kill 单个 curl 来"重启连接"**——脚本会认为那片下完了，直接跳下一片，
> 留下残缺文件。要重启就整条脚本一起停，或者用下面的分段脚本。

---

### `fetch-flash-next-parallel.sh`

**用途**：把「分片1 剩余 + 分片2 全部」切成 7 段并发下载。**这是现在推荐的下载方式。**

**为什么要有它**：ModelScope 给每条连接各配额（同一时刻 0.14–5.46 MiB/s，差 39 倍），
不是整 IP 总量限速。单连接 1.4 MiB/s 时，7 条并发能跑 13–15 MiB/s。
判断依据与完整数据见 `references/strata/qwen3.8-flash-next/下载模型.md` §7.3。

**两个必须先记住的点**：

1. **脚本里的分段起点是写死的字节数**（2026-11-26 17:27 的断点）。
   在别的机器或别的进度上重跑，**必须先用 `stat -c %s` 拿到实际字节数，改脚本里的起点**，
   否则会重下或错位。
2. **`-L` 不能省**。`resolve/master` 会 302 跳转到 `cdn-lfs-cn-1.modelscope.cn`。
   不带 `-L` 时 curl 把 302 的 HTML 页（**402 字节**）当文件写下来，一秒"下完"，
   7 个 part 全是 402 字节。判据：part 大小是不是立刻停在几百字节。

**落盘规则**：所有段写 `parts/` 下的独立 `.part`，**不碰原文件**；原文件要等
`assemble-flash-next.sh` 拼完并核对通过才被替换。

**发现某条连接低于 1 MiB/s，杀掉重连**——这是实测有效的动作：

| 段 | 重启前 MiB/s | 重启后 MiB/s |
|---|---|---|
| p2_c | 0.15 | 0.79 |
| p2_d | 0.14 | 0.53 |
| p2_a | 0.27 | 0.96 |
| p1_a | 1.12 | 1.35 |

重连时**新起点 = 原起点 + 该 part 当前字节数**，写**新的** part 文件
（`-C -` 和 `--range` 互斥，不能靠 curl 自己续）。

---

### `assemble-flash-next.sh`

**用途**：把 7 个（含 4 次续传共 11 个）`.part` 拼成两个完整的 `.gguf`。

**它只做「拼 + 打印大小」，不自动 `mv`**——因为分段下载没有断点续传的「自动纠正」能力，
顺序错一个位置，文件就是坏的，而且**大小可能碰巧对**。所以核对必须由外面做。

脚本注释里把每段的起止字节和期望长度都写死了，改段就要一起改注释。

**拼接顺序（严格按偏移递增）**：

```
分片1：原文件 → p1_a → p1_a2 → p1_b → p1_c      应得 54,817,524,224
分片2：p2_a → p2_a2 → p2_b → p2_c → p2_c2 → p2_d → p2_d2   应得 28,800,138,432
```

**核对通过后**才执行这四步（脚本末尾也写着）：

1. 分片1 `.new` = 54,817,524,224 → `mv` 覆盖原文件
2. 分片2 `.new` = 28,800,138,432 → `mv` 成正式名
3. 删 `parts/` 释放约 46 GB
4. 视觉塔单独下 907,543,008 字节 → `strata models import --plan` 核对

---

## 推到远端跑的 Python（不是本机编排，也不是 `.sh`）

### `parallel-download.py`

**用途**：单个大文件（数 GB 的 `model.safetensors`）按 HTTP Range 分片并发下载。

**为什么需要它**：`modelscope download --max-workers 8` 是**仓库级文件并发**，不是单文件分片。
仓库里只有一个大 blob 时，加 worker 数不会变快（源码 `snapshot_download.py` 并发的是文件，
`file_download.py` 对单文件只用一条连接 `iter_content`）。

**实测**（2026-11-13，某 AutoDL 实例，3.83 GB 主权重）：

| 方式 | 速率 |
|---|---:|
| `modelscope download` 默认 | 2.8–3.4 MB/s（全程 12 分 48 秒） |
| `curl` 单连接取 20 MB | 1.99 MB/s |
| `curl` 8 并发各取 20 MB | 5.29 MB/s |
| **本脚本 8 workers** | **7.82 MB/s**（682 MB / 87.3 s，sha256 与官方一致） |

**用法**（先 `unset` 所有代理，URL 用 ModelScope 的 `resolve` 直链）：

```bash
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
python3 parallel-download.py <url> <输出文件> [并发数，默认 8]
```

纯标准库（`urllib` + `hashlib`），远端不需要装任何依赖。**拼完必须校验 sha256**——
分片拼接错位时文件大小可能碰巧对，但内容是坏的。

---

## 本地 Python 编排脚本（不是远端 `.sh`）

下面两个是**本机跑的**：用 paramiko 连上实例、把 Python 代码推过去执行、把结果 JSONL 拉回来。
它们不适用上面的「范式 A」，也不需要远端装任何东西（用自带的 `terminal/.../python3.12`）。

### `test-reasoning-effort-realistic.py`

**用途**：用**真实长度的输入**测思考档位——贴 70 行代码、贴 40 行日志、贴 6K token 文档、贴 120 行脚本，
而不是「17 乘 23 等于多少」。

**为什么要它**：原来 `references/strata/qwen3.8-flash-next/思考强度.md` 第 4 节用 19–75 token 的一句话短题，
得出的「`xhigh` 总输出最少」在真实任务上**完全反过来**（`xhigh` 是 `off` 的 7–8 倍）。方法论错误，不是数据错。

```bash
WB_PW='...' py12/python.exe scripts/test-reasoning-effort-realistic.py --reps 2 --max-tokens 4000
WB_PW='...' py12/python.exe scripts/test-reasoning-effort-realistic.py --reps 1 --max-tokens 12000 \
    --cases doc_table --efforts xhigh
```

- 默认 4 类任务 × `off/medium/xhigh` × 每次 2 遍 = 24 个请求，串行（并发会让草稿器停，见 §9）
- 结果落 `results/reasoning-realistic-<时间戳>.jsonl`（已在 `.gitignore`）
- 打印汇总表 + **关键点命中粗判**。⚠️ 粗判只做参考：**判据太粗会把差异洗掉**——
  13 个关键词时三档全是 12/13，换成"文档里全部 46 个 flag"才看出 34 / 43 / 45

**必须先知道的**：`max_tokens` 是思考 + 答案的共享预算，思考默认吃 75%。
用 4000 跑，思考请求会大面积 `finish_reason=length`——这不是脚本坏了，是要观测的现象之一。

### `pull-realistic-result.py`

**用途**：远端独立跑完（本地会话断了）时，把 `/root/wb-scripts/re_result-*.jsonl` 拉回来并打表。

```bash
WB_PW='...' py12/python.exe scripts/pull-realistic-result.py /root/wb-scripts/re_result-1127-1118.jsonl
```

---

## 修改脚本时的三条硬约束

1. **保持只读**：正文不要出现删除类命令（尤其带前置 `;` 的 `rm -rf`）、`pkill` 等。
   一旦命中 shell MCP 的安全过滤，**整条命令一行都不会执行**，
   且会返回「命令被拒绝执行」——排查时极易误判为"没跑起来"。
2. **保持自包含**：不依赖在远端先落盘、不 `source` 外部文件、用绝对路径。
   因为范式 A 是"正文直发"，远端上并不存在这个脚本文件本身。
   需要中间文件时，只写自己新建的 scratch 目录（如 `strata-facts.sh` 用 `/root/autodl-tmp/strata-facts/`），
   并且**不覆盖别人的文件**。
3. **全文零美元符**（用户铁律，2026-11-16）：不用变量、不用命令替换、不用函数传参、不用 `for` 循环。
   校验方式就一条：

   ```bash
   grep -c '\$' scripts/*.sh     # 必须全是 0
   ```

   没有变量怎么写？三条已验证的替代写法：

   | 原本想写 | 零美元符写法 |
   |---|---|
   | `MEM=$(cat /sys/fs/cgroup/memory.max)` | 直接 `cat` 原始字节，再 `numfmt --to=iec-i --suffix=B < 文件` 给人读值，附常见配额对照表 |
   | `CORES=$(awk ... cpu.max)` | 直接 `cat cpu.max`，旁边写"第 1 个数 ÷ 第 2 个数 = 核数"和一个例子 |
   | `for P in 8080 7860 ...; do ...; done` | 一个端口一段 `if grep -qE ':1F90 ... 0A '` |

   **踩过的坑**：POSIX 模式下（`sh script.sh`），`.` 加载不存在的文件会**终止整个子 shell**。
   所以 `( . /etc/network_turbo; curl ... )` 在没有该文件时会**静默什么都不输出**。
   必须写成 `( if [ -r /etc/network_turbo ]; then . /etc/network_turbo; else echo "[未发现]"; fi; curl ... )`——
   守卫之外还要给 else 分支留一句话，否则"没输出"和"没测"分不清。
