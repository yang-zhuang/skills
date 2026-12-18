# PITFALLS — 六个真实坑（报错原文 / 根因 / 修法）

全部来自 2026-10 一次真实交付（B 站 BV1Rgpw6XEDX，30:54，Windows + PowerShell 工具）。

---

## A-1. PowerShell 工具不回显原生 stdout

**现象**：任何命令（连 `echo done`）输出的 stdout 都看不到。长命令（>1~2 分钟）被上层超时强杀。

**修法**：
- 命令一律 `| Out-File -Encoding utf8 <临时文件>` 再 Read；或让脚本自己写日志文件。
- 长任务用后台跑；脚本日志**每写一行 `flush()`**，被杀也能看进度。
- 中文：PowerShell 侧 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`，Python 侧 `sys.stdout.reconfigure(encoding="utf-8")`。

---

## A-2. `json.load` 报 UTF-8 BOM

**报错**：
```
json.decoder.JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)
```

**根因**：PowerShell `Out-File -Encoding utf8` 写出的文件带 BOM。

**修法**：`open(path, encoding="utf-8-sig")`。

---

## A-3. huggingface_hub 1.x 从 hf-mirror 下模型失败

**报错**（faster-whisper 自动下载 large-v3 时）：
```
huggingface_hub.errors.FileMetadataError: Distant resource does not seem to be on huggingface.co.
It is possible that a configuration issue prevents you from downloading resources from https://huggingface.co.
```
（已设 `HF_ENDPOINT=https://hf-mirror.com`；本机 huggingface_hub 1.22.0。）

**根因**：huggingface_hub 1.x 对镜像站的元数据校验更严，视为非官方源。

**修法**：不用它的下载器，用 `curl` 直连镜像的 `resolve/main`，5 个文件放进 `models/faster-whisper-large-v3/`，再让 `WhisperModel(本地目录)` 读：

```bash
base=https://hf-mirror.com/Systran/faster-whisper-large-v3/resolve/main
mkdir -p models/faster-whisper-large-v3
for f in config.json preprocessor_config.json tokenizer.json vocabulary.json model.bin; do
  curl -L --retry 5 --retry-delay 3 -C - -sS -o "models/faster-whisper-large-v3/$f" "$base/$f"
done
```

实测：model.bin 2944.3 MB，5 个文件共 3090.84 MB，耗时 5 分 41 秒；`-C -` 断点续传，中断重跑同一条即可。失败时留在 `~/.cache/huggingface/hub/models--Systran--faster-whisper-large-v3/` 的 `*.incomplete` 可直接删。

---

## A-4. ffmpeg 的 filter 里传中文绝对路径会炸

**报错**：
```
[AVFilterGraph] No option name near 'Code根据视频链接设计课程内容framesscenes.txt'
Error parsing filterchain 'select='gt(scene,0.30)',metadata=print:file=D:\Code\根据视频链接设计课程内容\frames\scenes.txt,scale=1024:-1'
```
（`\C` `\f` `\s` 一类反斜杠把路径吃掉了）

**修法**：先 `cd`/`cwd` 到目标目录，再在 filter 里只写相对文件名 `file=scenes.txt`；`frames.py` 已这样做。

**附带坑**：ffmpeg **不会自动创建输出目录**（`Output ... No such file or directory`），必须先 `mkdir`（脚本里 `os.makedirs`）。

---

## A-5. 点 ▶ 时间戳视频总从头播

**现象**：页面在"预览面板/某个静态服务器"里打开，点任何时间戳，视频都回 0:00 重新播。

**排查（两步定根因）**：
1. 查 mp4 的 `moov` 位置是否在文件头（faststart）——本例偏移 32，正常，`scripts/diag_video.py` 可仿写几行看 box；**不是视频的错**。
2. 测服务器是否支持 Range：

```bash
curl -s -D - -o /dev/null -H "Range: bytes=0-1023" http://127.0.0.1:62295/xxx/课程大纲.html
# 支持: HTTP/1.1 206 Partial Content + Accept-Ranges: bytes
# 不支持: HTTP/1.1 200 OK，没有 Accept-Ranges / Content-Range
```

本例预览服务器返回 200 且无 `Accept-Ranges` → 浏览器对 449 MB 视频只能顺序读，无法随机定位。

**修法（三条一起上）**：
1. 用 `scripts/serve_range.py` 起本地服务器（Range → 206 + `Content-Range` + `Accept-Ranges: bytes`）；
2. 或用 `file://` 直接双击 HTML（本地文件天然随机访问）；
3. 页面本身：`seek()` 后 600 ms 自检 `currentTime` 是否到位，不到位就在视频下方弹黄条警告；每条加 `↗` 直达 B 站 `?t=秒` 兜底。

---

## A-6. B 站 1080P 高码率需要登录

**日志**：
```
[BiliBili] Format(s) 1080P 高码率 are missing; you have to become a premium member to download them.
Use --cookies-from-browser or --cookies for the authentication.
```
**修法**：`--cookies-from-browser chrome`（或 edge）；不加也能拿到普通 1080P（实测 `30080+30280`，30:54 → 449,313,900 字节，足够）。

---

## A-7. faster-whisper 与新 av 不兼容：`av.open() got an unexpected keyword argument 'metadata_errors'`

**报错**（转写刚开始就抛，2026-12 在 py12 + 全新安装的 faster-whisper 1.2.1 上实测）：
```
File ".../faster_whisper/audio.py", line 46, in decode_audio
    with av.open(input_file, mode="r", metadata_errors="ignore") as container:
TypeError: open() got an unexpected keyword argument 'metadata_errors'
```

**根因**：`pip install -U faster-whisper` 会拉最新的 `av`（实测 19.1.0），而该版本移除了 `metadata_errors` 参数，faster-whisper 1.2.1 仍在使用它。

**修法**：把 av 降到实测兼容的 **16.0.1**：
```
python -m pip install "av==16.0.1"
```
装回后转写正常（GPU 上 2 分钟音频 13 秒完成）。装 faster-whisper 时可一步到位：
```
python -m pip install faster-whisper "av==16.0.1"
```
> 复用旧环境时先看 `probe_env.py` 报的 av 版本；若已是 16.x 无需动。

---

## A-8. pip 下载很慢 / 缓存清理被 safe-delete 拦截

**现象**：`pip install` 卡在下载几分钟无进度；日志里出现
```
[safe-delete][SAFE_DELETE_FAIL_CLOSED] {"target": "...pip\\cache\\http-v2\\...body", "reason": "trash-failed"}
```
另：在 PowerShell 里 `Remove-Item` 一个**不存在**的文件也会触发 fail-closed 异常，导致整条命令中断。

**修法**：
- 显式指定镜像：`python -m pip install -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com <pkg>`。
- 慢的根源常是**带宽本身**（实测 ~100 kB/s，30 MB 的 wheel 要 5 分钟），镜像只保证能稳定下完；大包（ctranslate2 / av / numpy）耐心等或复用 pip 缓存。
- 别用 `conda run -n py12 python -m pip ...`——`conda run` 会缓冲输出，日志迟迟不落盘、看不到进度；**直接调环境里的 python.exe**（如 `D:\Ananconda3\envs\py12\python.exe -m pip ...`）即可实时看日志。
- 清理临时文件前先 `Test-Path`，避免对不存在的路径执行 `Remove-Item`。

---

## 附：场景检测只有 0~2 帧不是失败

`frames.py` 的 scene 部分对"单机位真人讲解"只出 0~2 帧（本例 2 帧：0.1s 与 1851.3s）。这是信息——说明画面几乎不变、内容都在语音里。不要重跑求更多帧，也不要以为脚本坏了。
