# PARAMETERS — 参数为什么这么设、怎么调

## 一、转写 transcribe.py

| 参数 | 默认 | 为什么这么设 | 什么时候改 |
|---|---|---|---|
| `--model` | `models/faster-whisper-large-v3` | large-v3 CT2 版，中文口播准；约 3 GB 磁盘、约 3 GB 显存（fp16） | 显存 <4 GB → 换 `medium` 的 CT2 模型，或 `--compute-type int8` |
| `--device` | `auto` | 有 CUDA 就用 `cuda`（快 10 倍以上），否则 `cpu` | 多卡要指定时自己传 `cuda`；无 GPU 就让它落 `cpu` |
| `--compute-type` | `auto` | cuda→`float16`（准）、cpu→`int8`（省内存） | 显存紧 → `int8_float16` / `int8` |
| `--language` | `zh` | 中文课程强制中文，避免自动判别把英文术语段判成英文 | 英文视频 `en`；多语种混合删掉此参数让模型自判 |
| `--beam-size` | `5` | 精度/速度平衡点 | 要更快 `1`；更准 `8`（收益小） |
| `vad_filter=True` | 固定 | 先切掉静音/呼吸段，减少"静音处编话"的幻觉 | — |
| `vad threshold=0.5` | 固定 | 语音概率阈值 | 背景音乐吵 → 0.4~0.6 试 |
| `min_silence_duration_ms=350` | 固定 | 匹配讲解停顿节奏（切得过碎会断句） | 语速慢/停顿长 → 500 |
| `speech_pad_ms=200` | 固定 | 给语音边缘补 200ms，防吞字 | — |
| `word_timestamps=True` | 固定 | 产出**词级**时间戳（`words[{w,s,e}]`），用于精确到句内提问定位 | 不需要词级可关，省一点显存与时间 |
| `condition_on_previous_text=False` | 固定 | 关闭上文条件：识别一旦出错不会"自我复制"滚雪球 | 一般别开 |
| `temperature=[0,0.2,0.4]` | 固定 | 贪心解码失败时升温重试 | — |
| `initial_prompt` | 空（用 `--prompt` 传） | 一句贴合主题的中文提示（"以下是一段中文课程讲解，主题是…"），把术语拉回正轨，减少同音错字（例：心理地位/位词/脚本） | 必填：按主题写一句 |

**耗时参考**：RTX 5060 8 GB、large-v3、fp16：30:54 音频 → 模型加载 8 秒 + 转写 179 秒（约 **10 倍实时**）；923 段、6447 词。

**段结构**（`transcript.json`）：`segments[]` 每段 `id/start/end/text/avg_logprob/no_speech_prob/words[]`；`words[]` 每词 `{w,s,e}`。`avg_logprob` 特别低（<-1）的段可以抽查是不是识别错了。

## 二、抽帧 frames.py

| 参数 | 默认 | 为什么这么设 | 什么时候改 |
|---|---|---|---|
| `--interval` | `20`（秒） | 30 分钟视频 → 93 帧（1024 宽，共 ~8 MB）：够铺"胶卷条"又不至于拖慢页面 | 短视频（<10 分钟）→ `10`；1 小时以上 → `30~60` |
| `--scene-threshold` | `0.28` | 场景变化分数超过它才算切换；0.3 附近是常用值 | 变化少（PPT 慢翻页）→ `0.15`；太碎（镜头晃动）→ `0.4` |
| `--width` | `1024` | 16:9 → 1024×576，肉眼能看清 PPT 标题与书页 | 要读小字 → `1600` |
| `--quality` | `3`（`-q:v`） | JPEG 质量/体积平衡 | `2` 更清、更占空间 |
| `--only` | `both` | 同时做均匀帧与场景检测 | 只想快速看画面 → `uniform`（几秒）；只判断画面变化 → `scene` |

**时间映射（必须记）**：`u_NNNN.jpg` 对应 `t = (NNNN − 1) × interval` 秒。`u_0001`=0s，`u_0093`=1840s（interval=20）。
场景帧的精确时间以 `frames/scenes.txt` 的 `pts_time` 为准（`s_0001` 对应第一条 `pts_time`）。

**场景数怎么读**：
- 0~2 次 → 单机位真人讲解：内容全在语音，画面仅用于"证明看过/核对"。
- 5~30 次 → PPT/文档讲解：画面是内容的另一份载体，大纲要参考画面上的字。
- 高频（>1 次/10 秒）→ 录屏/剪辑密集：考虑按场景帧而不是均匀帧挂到章节上。

## 三、build_outline.py

| 参数 | 默认 | 说明 |
|---|---|---|
| `--root` | `.` | 作业根（找 `transcript.json`、`frames/`、`video/`） |
| `--outline` | `<root>/outline.json` | 大纲 JSON |
| `--out-dir` | 同 `--root` | 输出到哪里；HTML 里的 `frames/`、`video/` 会自动算相对路径 |
| `--interval` | `0`（读 outline.json 的 `interval`，缺省 20） | 必须与抽帧时一致，否则帧时间标签全错 |
| `--video` | 自动取 `<root>/video/*.mp4` | 多个视频时指定 |
| `--html-name` / `--md-name` | `课程大纲.html` / `课程大纲.md` | 改名用 |

**大纲要求**（脚本会检查）：模块 `start/end` 首尾衔接；`points` 为 `[[秒, "文本"], …]`；脚本打印"覆盖检查"时**不应有**未归入的段。

## 四、serve_range.py

| 参数 | 默认 | 说明 |
|---|---|---|
| `--root` | `.` | 静态根目录 |
| `--port` | `8899` | 被占用会直接报错退出 → 换端口 |
| `--host` | `127.0.0.1` | 只本机；要局域网看才改 `0.0.0.0` |
| `--open` | 空 | 启动后用默认浏览器打开的文件名（如 `课程大纲.html`），省一步 |

关键响应头（验证用）：`206` + `Accept-Ranges: bytes` + `Content-Range: bytes <start>-<end>/<size>` + `Content-Length: <段长>`。
