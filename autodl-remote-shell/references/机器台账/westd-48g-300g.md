# westd-48g-300g

**平台 / 位置**：AutoDL，西安（`connect.westd.seetacloud.com:29008`）
**规格**：RTX 3090 **48 GB**（49152 MiB，vGPU）+ **12 核**配额 + **90 GB** 内存配额 + **300 GB** 数据盘
**驱动 / CUDA**：595.71.05 / 13.2
**首次记录**：2026-11-26

---

## 身份指纹

换机器后先跑这五条，和下面比对；对不上就是另一台（2026-11-26 15:42 实测回显）：

```bash
hostname
# autodl-container-m4d968uflb-527bd01f

nvidia-smi --query-gpu=name,memory.total,uuid --format=csv,noheader
# NVIDIA GeForce RTX 3090, 49152 MiB, <uuid 未取，下次补>

cat /sys/fs/cgroup/memory.max
# 96636764160            = 90 GiB

cat /sys/fs/cgroup/cpu.max
# 1200000 100000         = 12 核

df -h /root/autodl-tmp
# /dev/md0  300G  32G  269G  11%   = 300G 盘
```

> **不要拿 hostname 当永久 ID**：AutoDL 每次重建实例它都会变（这台是
> `autodl-container-m4d968uflb-527bd01f`）。它只用来回答「现在连的是不是记过的那台」，
> 真正稳定的指纹是 GPU uuid。

---

## 履历（新的写最上面）

**这一栏只记「做了什么 + 为什么绕」**。具体数字（tok/s、GB、显存）一律不抄，
去各引擎页看——那条记录的唯一真源在那边。

| 日期 | 事件 | 结果 | 为什么 / 坑 | 细节在哪 |
|---|---|---|---|---|
| 2026-12-16 13:50 | 手动关机后重新开机，恢复服务 | ✅ 冷启动约 40 秒；三连跑 **109.1 / 112.0 / 110.2 tok/s**；公网 200 | ① 容器 PID 1 = **12-16 01:18:56**（不是"刚刚"），`/etc/hostname` 同秒；② 服务照旧不自启（显存 1 MiB、6006 不通）；③ `allowed_hosts` 还在，未重配；④ 上次日志停在 **12-11 19:31**（6612 条 done）；⑤ **闸门 4 的 `grep generated in` / `drafts accepted` 在 terminal 0.1.69 的 serve.log 里查不到**（旧备份也一样），只能用 pps 110+ 与 expert cache 99% 间接判断 MTP 在跑 | 本文件、`../strata/启动服务.md` §3 闸门 4 |
| 2026-12-07 09:00 | 手动关机后重新开机，恢复服务 | ✅ 冷启动 1 分 33 秒；跑满 10 个请求后稳定 **122–200 tok/s** | ① `allowed_hosts` 上次写入的**已持久化**（12-01 改的仍在），不用重配；② 开机前日志停在 12-04 21:59，3052 条请求 p5=9.6 / 中位=22.7 / p95=167.7；③ **冷启动头 3 分钟是爬升期**：同一请求三连跑 59.3/60.3/26.7，但按时间排开 19 条请求是「前 11 条中位 31 → 后 8 条中位 137」，**前慢后快不是随机抖动**，测速必须避开这段；④ 四档上下文阶梯 `127.1/2.8/31.2/21.8` **不单调** → 不是"越长越慢"，是样本太短（23 token）测不准；⑤ 宿主 load 17.38、GPU 1785/2100 MHz、340/350 W（11-27 是满血 1950–1965/190 W，抖动幅度相同 → 降频不是主因） | `../strata/qwen3.8-flash-next/推理速度实测.md` §9.0 §9.1.1 |
| 2026-12-01 09:05 | 实例关机数日后重新开机，恢复服务 | ✅ 冷启动 65 秒就绪；decode 95.3–105.8 tok/s；**公网 HTTPS 端到端 1.40 s** | ① **`/proc/uptime` 在容器里是宿主机的运行时长**（报「19 天」），实例其实是当天 07:14 才开机——判断重启只能看 `ps -o pid,lstart -p 1`；② **服务不自启**，开机后显存 1 MiB、6006 不通是正常态，不是故障；③ **config 缺 `allowed_hosts`** 导致 11-28 外网连吃 14 次 `refused a request for Host`（curl 127.0.0.1 却一直 200），补上后引擎日志自报 `also answers to the host names ...`；④ 上次日志停在 122.8 tok/s 且 `oom_kill 0`，是被关机整体带走的，不是 OOM | `../strata/启动服务.md` §2.5、`../autodl/端口映射.md` 外网 403 一节 |
| 2026-11-27 11:40 | 用真实输入重测思考档（4 类任务：贴代码/日志/6K 文档/重构 × 3 档 × 4000 与 12000 两轮预算） | ✅ 36 个样本；**推翻了短题结论** | ① 同一档位换真实任务，思考量 194.6 → **9,017**（46 倍）；② **`max_tokens` 是思考+答案共享预算，思考默认吃 75%**（4000→3017、12000→9017，斜率 0.75+17），4000 下 16 个思考请求 **11 个被截断**；③ `reasoning_budget_tokens` 能单独按住思考（800→817、2000→2017）；④ 质量差异只在**穷尽型**任务（46 个 flag：`off` 34 / `medium` 43 / `xhigh` 45），改 bug/重构三档全一致；⑤ 宿主仍在抖（pps 44–159），只采信 token 数 | `../strata/qwen3.8-flash-next/思考强度.md` §10 |
| 2026-11-27 10:40 | 补测思考统计 / 5–8 并发 / q4_0 / kv-resident / 混合压测 / 宿主判定 | ✅ 六项全做完；**发现宿主争用** | ① 4 题×4 档×4 次：**`xhigh` 总输出最少（310）、`off` 最多（444）**，4 题里 3 题是 `low` 想得最多——档位不是预算；② 6 道坑题：`xhigh` 12/12、`low`/`medium` 10/12、`off` 9/12（差距全在一道 Python 默认参数题）；③ **`--batch 8` 在 48G 上不可用**：专家 -1950/-3.82 GiB，8 并发 58–182 抖动，6 是峰值；④ **`--kv-resident` 调小是反效果**（多 252 专家、anon +3 GB），`q4_0` 多 469 专家但速度无法证实；⑤ **同一 config 白天 15–140 pps 抖动**，逐项排除 GPU 降频/显存/内存/PLE/KV/页缓存/CPU 配额/worker 后归因**宿主 CPU 争用** | `../strata/qwen3.8-flash-next/思考强度.md` §4、`../strata/qwen3.8-flash-next/推理速度实测.md` §8 §9、`../strata/启动参数怎么设.md` §2.2.1 |
| 2026-11-27 08:40 | 把思考强度、输入长度、并发、batch-mtp 全部实测一遍 | ✅ 五组数据全部拿到 | ① **`reasoning_effort` 只有 3 档**（xhigh/medium/low），`high` 就是 `xhigh`，本质是 system prompt 里一句英文（+42/+30/0 token）；② **`off` 不是不思考**，是把推导写进正文，答案反而涨 2–3 倍；③ **`temperature=0` 有漂移**，主因是 MTP 草稿（去掉后 CV 35%→6.8%）；④ **并发 ≥2 草稿器必停**（`draft_n=0`），`--batch-mtp` 让 4 并发从 177 掉到 160 | `../strata/qwen3.8-flash-next/思考强度.md`、`../strata/qwen3.8-flash-next/推理速度实测.md` §2 §7、`../strata/上下文长度.md` §7 |
| 2026-11-26 23:45 | Strata + IQ3_S 跑到 115 tok/s | ✅ 三轮 111.6 / 120.1 / 115.4；4 并发聚合 139–147（混合长度）/ 177（等长） | **唯一开关是 `--conversation-cache-mib 0`**：server.py 自动加的 11.5 GB park 缓存吃 RAM，和 arena 抢配额，把 115 拖到 19.7。**`--ple-io ram` 反而 exit 7**（多锁 26.8 GiB），direct 是默认 | `../strata/qwen3.8-flash-next/推理速度实测.md` §3、`../strata/启动服务.md` 闸门 3、`../strata/启动参数怎么设.md` §2.2 |
| 2026-11-26 | 把 Strata 默认数据目录软链到数据盘 | ✅ | 默认值在 `~/.local/share/strata`（系统盘，实测仅 24 GB 可用）。**`--data-dir` 挡不住全部路径**——有的模块直接拼默认路径不读配置，只有软链接全覆盖 | `../strata/模型放哪个盘.md` |
| 2026-11-26 | 装 Strata 终端（90 MB 归档） | ✅ 校验和 + 签名通过 | GitHub 直连**和 turbo 都超时**；`gh-proxy.com` 能用。**真卡点是带宽被模型下载吃满**：19 KB/s → 让路后 1.22 MB/s，差 64 倍 | `../strata/安装引擎.md` §1.1–1.2 |
| 2026-11-26 | 下 Strata `IQ3_S`（84.5 GB） | 进行中 | **单连接 1.4–5.1 MB/s 且会掉档；7 段并发 13–15 MiB/s（约 3 倍）**。每条连接配额随机（0.14–5.46，差 39 倍），慢的杀掉重连即可提速。旧结论「整 IP 限速」是拿单连接跑满时的数据下的，已推翻。**`curl` 必须带 `-L`**，否则 302 的 HTML（402 字节）被当文件 | `../strata/qwen3.8-flash-next/下载模型.md` §7.3、§7.5 |
| 2026-11-26 | vLLM 0.34.0 + Qwen3.8-27B，`--max-model-len 256000` 起服务 | ✅ 跑通 | 中途降级 0.11 **白费 54 分钟**：0.11 不认 `model_type: qwen3_5` | `../vllm/qwen3.8-27b.md` §1–2、§8 |
| 2026-11-26 | 建 venv | ✅ 纯净 venv | `--system-site-packages` 复用 base torch 走不通（架构不支持） | 同上 §1 |
| 2026-11-26 | pip 装依赖 | ✅ | turbo **必须**配国内镜像；turbo + pypi.org 是最慢组合 | `../autodl/网络加速.md` 第 2 节 |
| 2026-11-26 | 下 20.9 GB 权重 | ✅ | 与 pip 并行时被饿到近乎停摆 → `kill -STOP` / `-CONT` 给 pip 让路 | `../vllm/qwen3.8-27b.md` |

**这一轮的账**：总耗时与可避免部分 → `../vllm/qwen3.8-27b.md` §8（在那边复盘，不在此重复）。

---

## 东西放哪（索引，不记版本号）

> 本表只做**索引**，方便换机器时照着搬。路径的来龙去脉在各引擎页。

| 东西 | 路径 | 详见 |
|---|---|---|
| vLLM venv | `/root/autodl-tmp/envs/qwen3.8-27b/.venv` | `../vllm/qwen3.8-27b.md` |
| 27B 权重（AWQ-INT4） | `/root/autodl-tmp/cyankiwi/Qwen3.8-27B-AWQ-INT4` | 同上 |
| 启动脚本 | `/root/autodl-tmp/envs/qwen3.8-27b/start_vllm.sh`（**不在 `autodl-tmp/` 根**） | 同上 |
| 服务日志 | `/root/autodl-tmp/envs/qwen3.8-27b/serve.log` | 同上 |
| Strata 模型目录 | `/root/autodl-tmp/strata-dl/`（`IQ3_S/` 两片 + `mmproj-*.gguf`） | `../strata/qwen3.8-flash-next/下载模型.md` |
| Strata 默认数据目录 | `/root/autodl-tmp/strata-data` ← **软链进来的**（`~/.local/share/strata/Strata-data` → 这里） | `../strata/模型放哪个盘.md` |
| Strata 终端 | `/root/.local/share/strata`（软链 `/root/.local/bin/strata`，333 MB，自带 Python 3.12） | `../strata/安装引擎.md` |

---

## 已知问题 / 欠账

- 256K 上下文时内存贴上限，只能单服务独跑 → 数字见 `../strata/上下文长度.md` 第 3 节
- 跑 Strata 前必须先停 vLLM（显存被它占满，两个服务抢不到一块卡）
- **Strata 已跑通**（`0.2.22` / build `0.1.69`，2026-11-26 23:45）：IQ3_S + MTP + 256K，
  单请求 115、4 并发聚合 139–147。启动方式与五道闸门 → `../strata/启动服务.md`；
  参数 → `../strata/启动参数怎么设.md`；装法 → `../strata/安装引擎.md`
- **数据目录已软链到数据盘**（2026-11-26）：`~/.local/share/strata/Strata-data` → `/root/autodl-tmp/strata-data`。
  系统盘实测只有 **24 GB 可用**（overlay 30G），不链就写满 → `../strata/模型放哪个盘.md`
- **config 在 `/root/.local/state/strata/launch/iq3_s-256k.json`**，里面 `args` 含
  `--conversation-cache-mib 0`；但 `engine_ready_s` 字段是 `--ple-io ram` 崩那次留下的
  `1008`，**不是本次启动耗时**（实际 90 秒）
- 磁盘预算按 **84.5 GB**（83.6 + 视觉塔 0.9）算，**不是 90 GB**：MTP 草稿层是模型自带的、不下载（旧记录写 6 GB 是错的）
