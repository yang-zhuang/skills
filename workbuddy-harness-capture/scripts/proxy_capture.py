#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local OpenAI-compatible capture proxy for WorkBuddy custom model.

Purpose
-------
WorkBuddy's "custom model" (自定义模型) setting only requires an
OpenAI-compatible API. Point it at this proxy, and every chat-completion
request WorkBuddy sends (system prompt, tool definitions, skills listing,
full message history) is saved to disk before being forwarded to the real
model endpoint.

Zero third-party dependencies: Python 3.9+ stdlib only.

Typical usage
-------------
    python proxy_capture.py --upstream https://REAL-HOST/v1 --model REAL_MODEL
    python proxy_capture.py --no-forward            # capture-only, no real model

Then in WorkBuddy: Settings -> Models -> Custom model -> Edit, set
    endpoint    http://127.0.0.1:8787/v1
    API Key     anything (proxy rewrites or passes through)
    model name  the name you configured with --model (or whatever WorkBuddy sends)
"""

import argparse
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError

# ---------------------------------------------------------------- helpers


def mask(value):
    """Mask a secret for logging: keep a short prefix for recognition."""
    if not value:
        return None
    return value[:6] + "...(masked)" if len(value) > 6 else "***"


SENSITIVE_HEADERS = {"authorization", "proxy-authorization", "cookie"}


def headers_for_log(raw_headers):
    out = {}
    for k, v in raw_headers.items():
        out[k] = mask(v) if k.lower() in SENSITIVE_HEADERS else v
    return out


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S%z")


def summarize_sse(buf):
    """Reconstruct assistant text + usage from an SSE byte buffer."""
    parts, usage = [], None
    for line in buf.split(b"\n"):
        line = line.strip()
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if not data or data == b"[DONE]":
            continue
        try:
            obj = json.loads(data.decode("utf-8"))
        except Exception:
            continue
        for ch in obj.get("choices", []):
            delta = ch.get("delta", {}).get("content")
            if delta:
                parts.append(delta)
        if obj.get("usage"):
            usage = obj["usage"]
    return "".join(parts), usage


# ---------------------------------------------------------------- capture store


class CaptureStore:
    """Saves each intercepted request as captures/req-NNNN.json (+ .reply.txt)."""

    def __init__(self, outdir):
        self.outdir = outdir
        os.makedirs(outdir, exist_ok=True)
        pat = re.compile(r"^req-(\d{4})\.json$")
        existing = [int(mm.group(1)) for f in os.listdir(outdir)
                    if (mm := pat.match(f))]
        self.index = max(existing, default=0)
        self.lock = threading.Lock()

    def save_request(self, path, payload, raw_headers, note=None):
        with self.lock:
            self.index += 1
            idx = self.index
        fname = "req-%04d.json" % idx
        record = {
            "captured_at": now_str(),
            "request_path": path,
            "headers": headers_for_log(raw_headers),
            "note": note,
            "request": payload,
        }
        full = os.path.join(self.outdir, fname)
        with open(full, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        return idx, full

    def save_response(self, idx, text, usage=None):
        full = os.path.join(self.outdir, "req-%04d.reply.txt" % idx)
        with open(full, "w", encoding="utf-8") as f:
            if usage:
                f.write("# usage: %s\n\n" % json.dumps(usage, ensure_ascii=False))
            f.write(text)
        return full


# ---------------------------------------------------------------- http handler


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # filled in from CLI at startup
    store = None
    upstream = None          # e.g. https://real.example.com/v1
    api_key = None           # if set, override Authorization when forwarding
    rewrite_model = None     # if set, payload["model"] is replaced with this
    no_forward = False
    FAKE_REPLY = "[capture proxy] upstream disabled; request saved, no model called."

    def log_message(self, fmt, *args):  # silence default access log
        pass

    # ---- small utilities

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _chunked(self, data: bytes):
        self.wfile.write(b"%X\r\n%s\r\n" % (len(data), data))
        self.wfile.flush()

    def _upstream_url(self):
        p = self.path
        tail = p[len("/v1"):] if p.startswith("/v1") else p
        return self.upstream.rstrip("/") + tail

    # ---- GET /v1/models : WorkBuddy "测试连接" uses this

    def do_GET(self):
        if self.path.split("?")[0].rstrip("/").endswith("/models"):
            model_name = self.rewrite_model or "capture-proxy-model"
            self._send_json(200, {
                "object": "list",
                "data": [{"id": model_name, "object": "model",
                         "owned_by": "capture-proxy"}],
            })
        else:
            self._send_json(404, {"error": "not found"})

    # ---- POST : the capture happens here

    def do_POST(self):
        body = self._read_body()
        try:
            payload = json.loads(body.decode("utf-8"))
            note = None
        except Exception:
            payload = {"_raw": body.decode("utf-8", "replace")}
            note = "body is not valid JSON"
        if isinstance(payload, dict) and "messages" not in payload:
            note = (note + "; " if note else "") + "no messages field (non-chat request)"

        idx, path = self.store.save_request(self.path, payload, dict(self.headers), note)

        model = payload.get("model") if isinstance(payload, dict) else None
        n_msgs = len(payload.get("messages", [])) if isinstance(payload, dict) else 0
        n_tools = len(payload.get("tools", [])) if isinstance(payload, dict) else 0
        stream = bool(payload.get("stream")) if isinstance(payload, dict) else False
        print("[%s] req-%04d  model=%s  messages=%d  tools=%d  stream=%s -> %s"
              % (now_str(), idx, model, n_msgs, n_tools, stream, path), flush=True)

        if self.no_forward:
            self._fake_response(stream, idx)
            return
        if not self.upstream:
            self._send_json(502, {"error": "no --upstream configured; "
                                           "run with --no-forward for capture-only"})
            return
        self._forward(payload, body, idx, stream)

    # ---- responses

    def _fake_response(self, stream, idx):
        if not stream:
            self.store.save_response(idx, self.FAKE_REPLY)
            self._send_json(200, {
                "id": "proxy-fake", "object": "chat.completion",
                "created": int(time.time()), "model": "capture-proxy",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant",
                                         "content": self.FAKE_REPLY}}],
            })
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        chunk = {"id": "proxy-fake", "object": "chat.completion.chunk",
                 "model": "capture-proxy",
                 "choices": [{"index": 0,
                              "delta": {"content": self.FAKE_REPLY},
                              "finish_reason": "stop"}]}
        sse = ("data: %s\n\ndata: [DONE]\n\n"
               % json.dumps(chunk, ensure_ascii=False)).encode("utf-8")
        self._chunked(sse)
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()
        self.store.save_response(idx, self.FAKE_REPLY)

    def _forward(self, payload, raw_body, idx, stream):
        fwd_body = raw_body
        # optional model rewrite so WorkBuddy's model name matches upstream
        if (self.rewrite_model and isinstance(payload, dict)
                and payload.get("model") != self.rewrite_model):
            payload = dict(payload)
            payload["model"] = self.rewrite_model
            fwd_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        hdrs = {"Content-Type": "application/json",
                "Accept": "text/event-stream" if stream else "application/json"}
        if self.api_key:
            hdrs["Authorization"] = "Bearer " + self.api_key
        elif self.headers.get("Authorization"):
            hdrs["Authorization"] = self.headers["Authorization"]

        req = urlrequest.Request(self._upstream_url(), data=fwd_body,
                                 headers=hdrs, method="POST")
        try:
            resp = urlrequest.urlopen(req, timeout=300)
        except HTTPError as e:
            err_body = e.read()
            print("    upstream HTTP %s: %s" % (e.code, err_body[:200]), flush=True)
            self._send_json(e.code, {"error": "upstream error",
                                     "detail": err_body.decode("utf-8", "replace")})
            return
        except URLError as e:
            print("    upstream unreachable: %s" % e, flush=True)
            self._send_json(502, {"error": "upstream unreachable", "detail": str(e)})
            return

        ctype = resp.headers.get("Content-Type", "application/json")
        self.send_response(resp.status)
        self.send_header("Content-Type", ctype)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        buf = bytearray()
        try:
            for line in resp:            # readline-based, streams SSE promptly
                self._chunked(line)
                buf.extend(line)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()

        if "event-stream" in ctype:
            text, usage = summarize_sse(bytes(buf))
            self.store.save_response(idx, text, usage)
        else:
            self.store.save_response(idx, buf.decode("utf-8", "replace"))


# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(
        description="OpenAI-compatible capture proxy for WorkBuddy custom model")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--upstream", help="real endpoint base ending in /v1, "
                        "e.g. https://xxx.seetacloud.com/v1")
    ap.add_argument("--api-key", default=os.environ.get("UPSTREAM_API_KEY"),
                    help="key for upstream; also reads env UPSTREAM_API_KEY")
    ap.add_argument("--model", help="rewrite payload model name to this "
                        "(what the upstream actually serves)")
    ap.add_argument("--out", default="captures", help="capture output dir")
    ap.add_argument("--no-forward", action="store_true",
                    help="capture only, reply with a canned message "
                         "(useful when the real endpoint is offline)")
    args = ap.parse_args()

    Handler.store = CaptureStore(args.out)
    Handler.upstream = args.upstream.rstrip("/") if args.upstream else None
    Handler.api_key = args.api_key
    Handler.rewrite_model = args.model
    Handler.no_forward = args.no_forward

    endpoint = "http://%s:%d/v1" % (args.host, args.port)
    print("=" * 64)
    print("capture proxy on  %s" % endpoint)
    print("WorkBuddy custom model settings:")
    print("  endpoint   : %s" % endpoint)
    print("  API Key    : anything (will be %s)"
          % ("replaced with --api-key" if args.api_key else "passed through"))
    print("  model name : %s" % (args.model or "<any, forwarded as-is>"))
    if args.no_forward:
        print("mode         : CAPTURE-ONLY (no upstream, canned replies)")
    else:
        print("upstream     : %s" % (Handler.upstream or "<unset>"))
    print("captures     : %s/req-NNNN.json  (+ .reply.txt)"
          % os.path.abspath(args.out))
    print("=" * 64)

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    sys.exit(main())
