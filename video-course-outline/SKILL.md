---
name: video-course-outline
description: 把一条 B 站（或 yt-dlp 支持的其他站点）视频链接做成可核对的学习材料包：下载视频 → 抽 16k 音频 → faster-whisper 中文转写（段级+词级时间戳）→ 均匀+场景抽帧 → 按 outline.json 生成带时间锚点的交互页（大纲 + 完整文稿 + 画面，点 ▶ 跳视频、↗ 跳 B 站）→ 起支持 HTTP Range 的本地服务器保证点时间戳真的能跳。当用户说"这个视频讲了什么""帮我做个课程大纲""把这个视频转成文稿""我想学这个视频的内容""核对一下大纲有没有漏"时使用。关键词：B站视频、视频链接、课程大纲、语音转文字、字幕、时间戳、抽帧、关键帧、可核对、seek、Range 服务器、faster-whisper、yt-dlp。
agent_created: true
---

# 视频链接 → 课程大纲（可核对学习包）

输入一条视频链接，输出一套**能自证没瞎编**的学习材料：带时间戳的完整语音文稿 + 关键帧画面 + 课程大纲，每条大纲要点都能点一下跳回视频原话那一刻。

三件套为什么缺一不可（用户要的"可核对"）：
- **文稿**（`transcript.txt` / `.srt` / `.json`）：证明大纲每条都来自视频原话，不是编的；
- **画面**（`frames/uniform/`）：证明你真的"看了"视频（真人讲解 / PPT / 录屏一测便知）；
- **锚点**（每条要点带 `mm:ss`）：用户提问、质疑时能直接定位到原视频那一段，不偏离原始内容。

**核心纪律：凡是确定性的动作，一律用 `python scripts/xxx.py`。** agent 只做两件需要判断的事：**通读文稿写大纲**（`outline.json`）和**核对锚点**。

> 路径约定：命令里的 `scripts/xxx.py` = **本 skill 目录**下的脚本；`video/…`、`frames/…`、`--out-dir .` 等数据路径 = **作业目录**（`<输出根>/<分类>/<视频>/`）。跑的时候 cwd 在作业目录，脚本写本 skill 目录的路径。

## 一、硬前置：先探测，别急装、别建 venv

```bash
python scripts/probe_env.py
```

它会报告：当前 Python / 已装包（yt_dlp、faster_whisper、ctranslate2、torch…）/ ctranslate2 可见 GPU 数 / ffmpeg 候选（PATH 或某个 conda 环境的 imageio-ffmpeg 二进制）/ 模型目录是否完整，最后给"还缺什么"的建议。

| 依赖 | 用途 | 缺了怎么办 |
|---|---|---|
| `yt-dlp` | 下载 B 站视频+音频 | `python -m pip install -U yt-dlp` |
| `faster-whisper`（自带 ctranslate2） | 语音转写 | `python -m pip install faster-whisper "av==16.0.1"`（**必须锁 av 16.x**，最新 av 19 会报 `metadata_errors` 报错，见 PITFALLS A-7）；下载慢加 `-i https://mirrors.aliyun.com/pypi/simple/` |
| `ffmpeg` | 抽音频、抽帧 | 先用 `probe_env.py` 找现成的（别的 conda 环境 `imageio_ffmpeg/binaries/ffmpeg*.exe` 可直接复制到 `bin/ffmpeg.exe`）；再不行 `pip install imageio-ffmpeg` 后从 site-packages 里取 |
| 模型 `faster-whisper-large-v3` | large-v3 CT2 版（5 个文件，约 3.09 GB） | 见 `references/PITFALLS.md`「模型下载」：hf-mirror + huggingface_hub 1.x 可能报 `FileMetadataError`，用 curl 直连 `resolve/main` 下载 5 个文件到 `models/faster-whisper-large-v3/` |

> 复用机器上已有的 conda 环境，别新建 venv。

## 二、输出目录：分类 → UP 主 → 视频作业目录

**三级归档**：`<输出根>/<分类>/<UP主>/<BV号>_<短标题>/`。共享资源留根，产物进各自的视频目录。

```
<输出根>/                                （默认当前目录）
├─ models/faster-whisper-large-v3/       共享模型（5 文件 3.09 GB）—— 别复制进每个视频
├─ bin/ffmpeg.exe                        共享 ffmpeg（可选）
├─ 心理学/                                一级 = 分类（中文直白词）
│   └─ 寻建自我/                          二级 = UP 主（同一 UP 的系列视频归一堆）
│       └─ BV1Rgpw6XEDX_<完整标题>/        三级 = 该视频的"作业目录"（下文都指它；标题不截短）
│           ├─ video/<id>.mp4             yt-dlp 下载产物（1080P 约 13 MB/分钟）
│           ├─ audio/audio_16k.wav       16 kHz 单声道 PCM（约 2 MB/分钟）
│           ├─ frames/
│           │   ├─ uniform/u_0001.jpg …    每 interval 秒 1 帧；t = (序号-1) × interval
│           │   ├─ scene/s_0001.jpg …      场景切换帧；scenes.txt 是切换 pts_time
│           │   └─ frames.json             {interval, uniform_count, scene_count, scene_times}
│           ├─ transcript.json            段级+词级时间戳（主数据）；另有 .srt / .txt
│           ├─ outline.json               ★ 大纲（你要写的，见第七节）
│           ├─ 课程大纲.html               可跳转核对页（播放器 + 大纲 + 全文 + 胶卷条）
│           ├─ 课程大纲.md                 纯要点清单（速查）
│           ├─ 课程大纲图文.md              图文阅读版（目录 + 每节插图 + 可点要点 + 全文折叠）
│           └─ job.json                   {category, uploader, vid, title, name, created}
├─ 求职简历/ …
├─ 求职面试/ …
└─ 考研-心理学/ …
```

**归类规则 + 建目录（`scripts/make_job_dir.py`）**：

```bash
python scripts/make_job_dir.py --root . --list        # 先看已有分类（视频数 / UP 主数）
python scripts/make_job_dir.py --root . --category 心理学 --uploader 寻建自我 ^
    --vid BV1Rgpw6XEDX --title "视频标题"
# → 建好 <输出根>/心理学/寻建自我/BV1Rgpw6XEDX_<完整标题>/ 并打印路径；--name 手动指定目录名
```

- **先查已有分类，能归就复用**；没有合适的才新建。分类名用**中文直白词**：`心理学`、`求职简历`、`求职面试`、`考研-心理学`、`待分类`…… 不要再造 `心理`/`心理学类` 这类近义新目录；分类只能一层。
- **UP 主**取自 yt-dlp 元信息的 `uploader`（`--uploader`）——同一 UP 的上下集/系列自然落在同一目录。没拿到就传空 → 落 `UP未知/`（之后可手动 `mv` 改名），别自己编名字。
- 判断依据：标题 → 简介 → 拿不准时扫一眼 `transcript.txt` 开头；实在定不了归 `待分类`，别卡住。
- 目录名 = `<BV号>_<完整标题>`：**标题不截断**（只清洗 Windows 非法字符 `\/:*?"<>|` → `-`，全角标点原样保留）；BV 号 11 位做唯一前缀（`--no-vid` 可去掉；`--max-len N` 才会截断）。幂等（已存在不覆盖、不删除），job.json 记录归类信息。
- **第三节起命令的 cwd 一律是作业目录**（`video/…`、`frames/…` 这些相对路径才成立）。共享的模型/ffmpeg 写相对 `../../../models/…`、`../../../bin` 或绝对路径；`transcribe.py`、`probe_env.py` 找不到 `--model` 时会自动向上级找 `models/faster-whisper-large-v3`。

## 三、下载视频

```bash
# 可选：先看元信息（标题/时长/UP主），解析时注意 encoding="utf-8-sig"
python -m yt_dlp --dump-single-json --no-warnings "<url>" > _meta.json

python -m yt_dlp -f "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best" ^
  --merge-output-format mp4 --ffmpeg-location ../../../bin ^
  -o "video/%(title).60s.%(id)s.%(ext)s" --no-warnings --newline "<url>"
```

- 需要 1080P 高码率而日志说 `premium member` 时，加 `--cookies-from-browser chrome`（或 edge）。
- `--ffmpeg-location` 指向放着 `ffmpeg.exe` 的目录（yt-dlp 合并音视频要用）：共享的 bin 在输出根，从作业目录看就是 `../../../bin`（也可写绝对路径）。
- 下载完成后**用文件字节数确认**（例：30:54 的 1080P 是 449,313,900 字节）。

## 四、抽音频

```bash
ffmpeg -hide_banner -y -i "video/<file>.mp4" -vn -ac 1 -ar 16000 -c:a pcm_s16le audio/audio_16k.wav
```

`-vn` 去视频流；`-ac 1` 单声道；`-ar 16000` Whisper 原生采样率；`pcm_s16le` 无损 wav。

## 五、语音转写（转完必须读一遍全文）

```bash
python scripts/transcribe.py --audio audio/audio_16k.wav --model ../../../models/faster-whisper-large-v3 ^
  --out-dir . --title "<视频标题>" --language zh ^
  --prompt "以下是一段中文课程讲解，主题是……。请使用简体中文输出。"
```

产出：`transcript.json`（`segments[]` 每段 `start/end/text/words[{w,s,e}]/avg_logprob/no_speech_prob`）、`transcript.srt`、`transcript.txt`，日志逐行 flush 到 `_asr.log`。

- `--device auto`：有 CUDA 用 `cuda+float16`，否则 `cpu+int8`（例：RTX 5060 上 30:54 音频 ≈ 179 秒，约 10 倍实时）。
- 模型路径：`--model` 写 `../../../models/faster-whisper-large-v3`（写 `models/...` 也行——找不到时脚本会逐级向上找）；共享模型别复制进视频目录。
- 参数为什么这么设、怎么调 → `references/PARAMETERS.md`。
- 识别稿会有同音错字（如"位词"听成"畏词"），**保留原样 + 在提纲里按上下文理解**；点不在改写 transcript，除非用户要求。

## 六、抽帧

```bash
python scripts/frames.py --video "video/<file>.mp4" --out frames --ffmpeg ../../../bin/ffmpeg.exe --interval 20 --scene-threshold 0.28
```

- 均匀帧：`u_0001.jpg` = 0s，`u_0002.jpg` = 20s…… **时间映射 `t = (N-1) × interval`**。30:54 / 20s → 93 帧。
- 场景检测：`gt(scene,0.28)`，读 `frames/scenes.txt` 的 `pts_time`。
- **判读场景数**：0~2 次切换 → 单机位真人讲解（内容全在语音，画面只用于核对）；几十次切换 → PPT/录屏（画面也是内容）。
- 时间型 `t` 永远以 `frames.json` 与文件名公式为准，别凭感觉。

## 七、写大纲 outline.json（最关键，纪律在这）

**顺序不能反：先读 `transcript.txt` 全文（从头到尾），再动笔。** 只看开头/结尾写出来的大纲必然漏。

1. **划模块**：按主题把视频切成 6~12 个连续模块，每模块 `start`/`end`（秒，首尾相接、覆盖 0 到 duration）。
2. **每条要点** `[锚点秒, 文本]`：
   - 文本 = 视频原话的忠实压缩（可带页码、术语、原例），**不能加视频里没有的观点**；
   - 锚点 = 该要点对应语句在 `transcript.txt` 里的**起始秒**（把 `[hh:mm:ss --> ...]` 换算成秒）；
   - 写完逐条回查：与原文起始时间偏差 > 5 秒就改。
3. **`meta` / `bv_url` / `title`**：给页面抬头与 ↗ 跳转链接用。
4. **可选 `summary`**：原书逻辑链一类收尾段（只写视频里讲到的）。
5. 完整格式见 `assets/outline.example.json`（一次真实视频的成品，10 模块 56 条要点）。

```json
{
  "title": "课程大纲 · <书名/主题>",
  "meta": "视频 BVxxxx · 时长 30:54 · UP：xxx",
  "bv_url": "https://www.bilibili.com/video/BVxxxx",
  "search_placeholder": "搜索文稿关键词（如：抑郁 / 西游记 / 形容词）…",
  "interval": 20,
  "summary": {"title": "附：本章全局总结", "text": "……"},
  "modules": [
    {"title": "模块一　…", "start": 0, "end": 246,
     "points": [[20, "要点一…"], [44, "要点二…"]]}
  ]
}
```

> 写完必须看 `build_outline.py` 的**覆盖检查**输出：如果它报"X 段文稿没落进任何模块"，说明模块区间有洞或漏了内容，回去补。

## 八、生成大纲页并打开

```bash
python scripts/build_outline.py --root . --outline outline.json
```

输出三份：
- `课程大纲.html`：左侧本地播放器 + 章节导航 + 画面胶卷条；右侧每条要点带 `▶ 时间戳` 与 `↗`（B 站对应时刻）；每模块配 1 张中点画面；每模块折叠文稿；顶部搜索框按关键词过滤文稿。
- `课程大纲.md`：纯要点清单（每条带 `mm:ss`），速查/复制用。
- `课程大纲图文.md`：**图文阅读版**（在任何 Markdown 阅读器里直接读）——文首目录（`<a id="mod-N">` 锚点）→ 每节 1 张章节中点画面 → 要点（时间码即B站对应时刻链接）→ `<details>` 折叠的全文文稿。图片用相对本文件的 `frames/uniform/...` 路径（移动时连同作业目录一起移动）。

**打开方式（决定 ▶ 能不能跳）**：

1. 双击 `课程大纲.html` 用浏览器打开（`file://`，本地随机访问，能跳）；
2. 或起自带服务器（支持 HTTP Range，206）：

```bash
python scripts/serve_range.py --root . --port 8899 --open 课程大纲.html
# 浏览器打开 http://127.0.0.1:8899/课程大纲.html
```

> ⚠️ 不要用"不支持 Range 的静态服务器/预览面板"打开这个页面然后点 ▶：它返回 200 且无 `Accept-Ranges`，449 MB 视频无法随机定位，会永远从头播（页面 600ms 后会在视频下方弹黄条警告）。

## 九、校验

```bash
python scripts/verify.py --root . --url http://127.0.0.1:8899/课程大纲.html
```

逐项 `[OK]/[MISS]`：transcript 段数/词数/字数、srt/txt、uniform 帧数与首末时间（覆盖到哪秒）、场景帧数、html 含 `seek(`、课程大纲.md、**课程大纲图文.md（图片数、引用是否缺文件、含 `<details>`）**、视频体积、以及 **Range 测试 status=206**。全 OK 才算交付完成。

## 十、失败模式速查

| 现象 | 真正的原因 / 解法 |
|---|---|
| 点 ▶ 视频总从头播 | 服务器不支持 Range。`verify.py --url` 会报 status≠206；用 `serve_range.py` 或 file:// 打开（`references/PITFALLS.md` A-5） |
| 下载模型报 `FileMetadataError: Distant resource does not seem to be on huggingface.co` | huggingface_hub 1.x 与 hf-mirror 元数据校验不兼容 → curl 直连 5 个文件（PITFALLS 第 3 条） |
| ffmpeg 报 `No option name near '…scenes.txt'` / `Error parsing filterchain` | filter 串里的中文绝对路径与冒号破坏解析 → 脚本已 `cwd` 到帧目录用相对 `file=scenes.txt`；手敲命令也必须这样 |
| ffmpeg 报 `Output … No such file or directory` | ffmpeg 不会建输出目录，先 `mkdir`（脚本已 `os.makedirs`） |
| 转写极慢 / 显存不足 | 换 `--compute-type int8` 或 `--device cpu`（慢 10 倍以上）；8 GB 显存 fp16 跑 large-v3 约 3 GB 够用 |
| 长命令跑了 1~2 分钟就断、还看不到输出 | 本机 PowerShell 工具**不回显原生 stdout**、长命令会被超时强杀：命令一律 `| Out-File -Encoding utf8 xxx` 再读；长任务用后台跑；脚本日志逐行 flush |
| `json.load` 报 `Unexpected UTF-8 BOM` | PowerShell 重定向带 BOM → `open(..., encoding="utf-8-sig")` |
| B 站日志说 `1080P 高码率 are missing` | 未登录拿不到高码率；加 `--cookies-from-browser` 或接受普通 1080P |
| 覆盖检查报"X 段文稿没落进任何模块" | 大纲的模块 `start/end` 有洞，或某模块区间写错（应无缝覆盖 0~duration） |
| 分类目录越建越多（心理/心理学/心理学类…） | 先 `make_job_dir.py --list` 看已有分类再落位；新分类只用一个中文直白词；拿不准归 `待分类` |

## 十一、scripts 里有什么

| 文件 | 什么时候用 | 关键参数 |
|---|---|---|
| `make_job_dir.py` | 归类 + 建作业目录（分类/UP主/视频） | `--root --category --uploader --vid --title --name`；`--no-vid` 不带BV号；`--max-len N` 截标题；`--list` 看已有分类 |
| `probe_env.py` | 开工第一步 | `--model-dir`（默认 `models/faster-whisper-large-v3`，找不到自动逐级向上找） |
| `transcribe.py` | 转写 | `--audio --model --out-dir --title --language --prompt --device --compute-type --beam-size` |
| `frames.py` | 抽帧 | `--video --out --ffmpeg --interval --scene-threshold --only uniform\|scene\|both` |
| `build_outline.py` | 生成大纲页 | `--root --outline --out-dir --interval --video --graphic-md-name` |
| `serve_range.py` | 起支持 206 的本地服务器 | `--root --port --host --open`；`--find` 自动找最新的 `课程大纲.html` |
| `verify.py` | 收尾校验 | `--root --url` |

全部只用标准库 + ffmpeg（不依赖第三方 Python 包）。

## 十二、参考文档（按需读）

| 文件 | 什么时候读 |
|---|---|
| `references/PITFALLS.md` | 报错/怪异现象：6 个真实坑的报错原文、根因、修法 |
| `references/PARAMETERS.md` | 调 ASR/抽帧参数：每个参数为什么这么设、怎么改 |
| `references/CASE.md` | 一次完整实战的数值基线（体积、段数、耗时、10 模块大纲怎么切） |
| `assets/outline.example.json` | 写 `outline.json` 时的成品样例 |
