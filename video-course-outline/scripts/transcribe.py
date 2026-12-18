# -*- coding: utf-8 -*-
"""faster-whisper 转写：16k 音频 -> transcript.json（段级+词级时间戳）+ .srt + .txt

用法：
  python transcribe.py --audio audio/audio_16k.wav --model models/faster-whisper-large-v3 \
      --out-dir . --title "视频标题" --prompt "以下是一段中文课程讲解…"

说明：
  - device/compute 默认 auto：有 CUDA 用 cuda+float16，否则 cpu+int8。
  - 讲中文就用 --language zh；--prompt 写一句贴合视频主题的提示，能显著减少术语错字。
  - 日志逐行 flush 到 <out-dir>/_asr.log，长视频被超时杀掉也能看进度。
"""
import argparse
import json
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def fmt_ts(t):
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return "%02d:%02d:%06.3f" % (h, m, s)


def pick_device(device, compute_type):
    if device == "auto":
        try:
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    if compute_type == "auto":
        compute_type = "float16" if device == "cuda" else "int8"
    return device, compute_type


def resolve_model_dir(p):
    """模型目录解析：存在就用；不存在就向上找（作业目录在 <根>/<分类>/<视频>/，模型共享在 <根>/models/）。"""
    if os.path.isdir(p):
        return os.path.abspath(p)
    d = os.getcwd()
    for _ in range(6):
        c = os.path.join(d, p)
        if os.path.isdir(c):
            return c
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return os.path.abspath(p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", default=os.path.join("audio", "audio_16k.wav"))
    ap.add_argument("--model", default=os.path.join("models", "faster-whisper-large-v3"))
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--title", default="视频")
    ap.add_argument("--language", default="zh")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--compute-type", default="auto")
    ap.add_argument("--beam-size", type=int, default=5)
    ap.add_argument("--log", default="")
    args = ap.parse_args()

    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    log_path = args.log or os.path.join(out_dir, "_asr.log")
    audio = os.path.abspath(args.audio)
    model_dir = resolve_model_dir(args.model)

    def log(msg):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
            f.flush()

    if not os.path.isfile(audio):
        sys.exit("音频不存在: " + audio)
    if not os.path.isdir(model_dir):
        sys.exit("模型目录不存在: " + model_dir)

    device, compute_type = pick_device(args.device, args.compute_type)
    log("=== START %s device=%s dtype=%s ===" % (time.strftime("%H:%M:%S"), device, compute_type))

    from faster_whisper import WhisperModel

    log("loading model %s ..." % model_dir)
    model = WhisperModel(model_dir, device=device, compute_type=compute_type, cpu_threads=8)
    log("model loaded %s" % time.strftime("%H:%M:%S"))

    segments_iter, info = model.transcribe(
        audio,
        language=args.language,
        beam_size=args.beam_size,
        vad_filter=True,
        vad_parameters=dict(threshold=0.5, min_silence_duration_ms=350, speech_pad_ms=200),
        word_timestamps=True,
        condition_on_previous_text=False,
        temperature=[0.0, 0.2, 0.4],
        initial_prompt=args.prompt or None,
    )
    log("duration=%.2f lang=%s" % (info.duration, info.language))

    segments = []
    t0 = time.time()
    n = 0
    for seg in segments_iter:
        n += 1
        segments.append({
            "id": seg.id,
            "start": round(seg.start, 2),
            "end": round(seg.end, 2),
            "text": seg.text.strip(),
            "avg_logprob": round(seg.avg_logprob, 3),
            "no_speech_prob": round(seg.no_speech_prob, 3),
            "words": [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)} for w in (seg.words or [])],
        })
        if n % 10 == 0:
            pct = (seg.end / info.duration * 100) if info.duration else 0
            log("[%d] %.1f%% elapsed=%.0fs" % (n, pct, time.time() - t0))
    log("segments=%d elapsed=%.0fs" % (n, time.time() - t0))

    words = sum(len(s["words"]) for s in segments)
    chars = sum(len(s["text"]) for s in segments)
    with open(os.path.join(out_dir, "transcript.json"), "w", encoding="utf-8") as f:
        json.dump({"duration": info.duration, "segments": segments}, f, ensure_ascii=False, indent=1)

    with open(os.path.join(out_dir, "transcript.srt"), "w", encoding="utf-8") as f:
        for i, s in enumerate(segments, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (
                i, fmt_ts(s["start"]).replace(".", ","), fmt_ts(s["end"]).replace(".", ","), s["text"]))

    with open(os.path.join(out_dir, "transcript.txt"), "w", encoding="utf-8") as f:
        f.write("视频：%s\n总时长：%.1f 秒\n\n" % (args.title, info.duration))
        for s in segments:
            f.write("[%s --> %s] %s\n" % (fmt_ts(s["start"]), fmt_ts(s["end"]), s["text"]))

    log("segments=%d words=%d chars=%d -> %s" % (n, words, chars, out_dir))
    log("=== DONE %s ===" % time.strftime("%H:%M:%S"))
    print("segments=%d words=%d chars=%d elapsed=%.0fs -> %s" % (n, words, chars, time.time() - t0, out_dir))


if __name__ == "__main__":
    main()
