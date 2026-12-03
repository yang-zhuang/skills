#!/usr/bin/env python3
"""
Agnes AI key-pool proxy -- a local OpenAI-compatible HTTP proxy.

Spreads requests across several Agnes AI free-tier API keys. On 429 / 5xx /
timeout it retries the SAME request body on a different key, retires keys whose
401/403 body is an explicit Invalid token (not gateway HTML blocks), and QUEUES
instead of failing when every key is cooling down, so a long-running job never
breaks in the middle.

Zero third-party dependencies: Python 3.9+ standard library only.

    python proxy.py --config keys.json --port 8765
    curl http://127.0.0.1:8765/v1/chat/completions -H "Content-Type: application/json" \
         -d '{"model":"agnes-3.0-flash","messages":[{"role":"user","content":"hi"}]}'
"""

import argparse
import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys.json")
DEFAULT_UPSTREAM = "https://apihub.agnes-ai.com"

# Measured on 2026-11-05 against apihub.agnes-ai.com free tier:
# a 429 needs ~20s of silence to recover, and the free tier exposes NO
# Retry-After / x-ratelimit-* headers, so the client must back off itself.
COOLDOWN_429 = 22.0
COOLDOWN_5XX = 5.0
COOLDOWN_TIMEOUT = 3.0
MAX_ATTEMPTS = 10
MAX_5XX_BEFORE_GIVING_UP = 3
REQUEST_TIMEOUT = 150.0
MAX_QUEUE_WAIT = 180.0


def stamp():
    return time.strftime("%H:%M:%S")


def auth_error_kind(payload):
    """Classify a 401/403 upstream response by its BODY, not by status code.

    Real key failures are JSON with an explicit "Invalid token"/similar message
    (AgnesAI_error).  A Cloudflare gateway block returns an HTML page -- that is
    a route/edge problem and must never retire an API key.  Returns one of:
    "quota" (model balance), "invalid_key" (bad token), "gateway" (HTML/other),
    "unknown" (unrecognised JSON).  Only "invalid_key" may mark a key dead.
    """
    try:
        obj = json.loads(payload.decode("utf-8", "replace"))
    except Exception:
        return "gateway"          # HTML / non-JSON: edge block, not a key issue
    if not isinstance(obj, dict):
        return "unknown"
    err = obj.get("error")
    if not isinstance(err, dict):
        return "unknown"
    code = str(err.get("code") or "")
    msg = str(err.get("message") or "")
    blob = (code + " " + msg).lower()
    if "insufficient_user_quota" in code.lower() or "insufficient user quota" in msg.lower():
        return "quota"
    for marker in ("invalid token", "invalid_token", "invalid api key", "invalid_api_key",
                   "authentication", "unauthorized", "permission denied"):
        if marker in blob:
            return "invalid_key"
    return "unknown"


class Pool:
    def __init__(self, path, window, window_limit):
        self.path = path
        self.window = window
        self.window_limit = window_limit
        self.lock = threading.Condition()
        self.mtime = 0.0
        self.slots = []
        self.upstream = DEFAULT_UPSTREAM
        self.stats = {"ok": 0, "retry": 0, "429": 0, "401": 0, "5xx": 0, "timeout": 0,
                      "queue_wait_total": 0.0, "queue_wait_max": 0.0}
        self.reload()

    def reload(self):
        with open(self.path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        old = {s["name"]: s for s in self.slots}
        fresh = []
        for item in cfg["keys"]:
            if not item.get("enabled", True):
                continue
            name, key = item["name"], item["key"]
            # Same key string -> keep runtime state (including "dead" from a 401).
            # Changed key string -> the owner regenerated it, so start fresh.
            if name in old and old[name]["key"] == key:
                fresh.append(old[name])
            else:
                fresh.append({
                    "name": name, "key": key,
                    "dead": False, "cooldown_until": 0.0,
                    "window_start": 0.0, "window_count": 0,
                    "ok": 0, "fail": 0,
                })
        self.slots = fresh
        self.upstream = cfg.get("upstream", DEFAULT_UPSTREAM).rstrip("/")
        self.mtime = os.path.getmtime(self.path)
        print("[%s] [pool] loaded %d enabled keys from %s"
              % (stamp(), len(self.slots), self.path), flush=True)

    def _maybe_reload(self):
        try:
            m = os.path.getmtime(self.path)
        except OSError:
            return
        if m != self.mtime:
            try:
                self.reload()
            except Exception as e:
                self.mtime = m
                print("[%s] [pool] reload failed, keeping old config: %s" % (stamp(), e), flush=True)

    def pick(self):
        """Return a usable key slot. Blocks (queues) when all keys are cooling."""
        started = time.monotonic()
        deadline = started + MAX_QUEUE_WAIT
        with self.lock:
            while True:
                self._maybe_reload()
                now = time.monotonic()
                for s in self.slots:
                    if now - s["window_start"] >= self.window:
                        s["window_start"] = now
                        s["window_count"] = 0
                ready = [s for s in self.slots if not s["dead"] and s["cooldown_until"] <= now]
                if ready:
                    s = min(ready, key=lambda x: (x["window_count"], x["cooldown_until"]))
                    s["window_count"] += 1
                    if s["window_count"] >= self.window_limit:
                        s["cooldown_until"] = max(s["cooldown_until"], s["window_start"] + self.window)
                    waited = time.monotonic() - started
                    self.stats["queue_wait_total"] += waited
                    if waited > self.stats["queue_wait_max"]:
                        self.stats["queue_wait_max"] = waited
                    return s
                alive = [s for s in self.slots if not s["dead"]]
                if not alive:
                    return None
                wait = min(s["cooldown_until"] for s in alive) - now
                if time.monotonic() + max(wait, 0.0) > deadline:
                    return None
                self.lock.wait(timeout=max(wait, 0.05))

    def ok(self, s):
        with self.lock:
            s["ok"] += 1
            self.stats["ok"] += 1
            self.lock.notify_all()

    def fail(self, s, kind):
        with self.lock:
            now = time.monotonic()
            if kind == "401":
                s["dead"] = True
                print("[%s] [pool] 401/403 on %s -> DEAD, removed from pool" % (stamp(), s["name"]), flush=True)
            elif kind == "429":
                s["cooldown_until"] = now + COOLDOWN_429
                print("[%s] [pool] 429 on %s -> cooldown %.0fs" % (stamp(), s["name"], COOLDOWN_429), flush=True)
            elif kind == "5xx":
                s["cooldown_until"] = now + COOLDOWN_5XX
            else:
                s["cooldown_until"] = now + COOLDOWN_TIMEOUT
            s["fail"] += 1
            self.stats[kind] += 1
            self.stats["retry"] += 1
            self.lock.notify_all()

    def status(self):
        with self.lock:
            now = time.monotonic()
            return {
                "upstream": self.upstream,
                "window_seconds": self.window,
                "window_limit_per_key": self.window_limit,
                "cooldown_429_seconds": COOLDOWN_429,
                "stats": {k: (round(v, 3) if isinstance(v, float) else v)
                          for k, v in self.stats.items()},
                "keys": [{
                    "name": s["name"],
                    "tail": s["key"][-6:],
                    "state": "dead" if s["dead"] else ("cooling" if s["cooldown_until"] > now else "ready"),
                    "cooldown_remaining": round(max(0.0, s["cooldown_until"] - now), 1),
                    "window_count": s["window_count"],
                    "ok": s["ok"],
                    "fail": s["fail"],
                } for s in self.slots],
            }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    pool = None

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path == "/_pool/status":
            return self._json(200, self.pool.status())
        if self.path == "/_pool/health":
            return self._json(200, {"ok": True, "keys": len(self.pool.slots)})
        # Only forward the known OpenAI-compatible GET endpoint.  Anything else
        # (e.g. /health, /favicon.ico) does not exist upstream; forwarding it
        # would draw a Cloudflare 403 and -- with the old blanket 401/403 rule --
        # retire every key in the pool.  Local management health is /_pool/health.
        if self.path.split("?", 1)[0] != "/v1/models":
            return self._json(404, {"error": {
                "message": "unknown path; local health endpoint is /_pool/health",
                "type": "unknown_path"}})
        return self._forward("GET")

    def do_POST(self):
        return self._forward("POST")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _raw(self, code, payload, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, code, obj):
        return self._raw(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                         "application/json; charset=utf-8")

    def _pipe(self, r):
        self.send_response(200)
        self.send_header("Content-Type", r.headers.get("Content-Type", "text/event-stream"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                line = r.readline()
                if not line:
                    break
                self.wfile.write(line)
                self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            r.close()

    def _forward(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        stream = False
        if body:
            try:
                stream = bool(json.loads(body).get("stream", False))
            except Exception:
                stream = False

        server_errors = 0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            slot = self.pool.pick()
            if slot is None:
                return self._json(503, {"error": {
                    "message": "no usable key: all dead, or queue wait exceeded",
                    "type": "pool_exhausted"}})

            headers = {
                "Content-Type": "application/json",
                "Accept": self.headers.get("Accept", "application/json"),
                "Authorization": "Bearer " + slot["key"],
                "x-api-key": slot["key"],
            }
            if self.headers.get("anthropic-version"):
                headers["anthropic-version"] = self.headers["anthropic-version"]

            req = urllib.request.Request(self.pool.upstream + self.path,
                                         data=body, headers=headers, method=method)
            t0 = time.monotonic()
            try:
                r = urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT)
            except urllib.error.HTTPError as e:
                payload = e.read()
                dt = time.monotonic() - t0
                print("[%s] %s %s key=%s attempt=%d status=%d %.2fs"
                      % (stamp(), method, self.path, slot["name"], attempt, e.code, dt), flush=True)
                # 401/403 不能只看状态码：Agnes 的失效 key 返回 JSON
                # {"error":{"message":"Invalid token..."}}，而 Cloudflare 拦截返回
                # HTML 页面。后者与 key 无关，若一律 fail(key) 会一次探活打光整个池。
                if e.code in (401, 403):
                    kind = auth_error_kind(payload)
                    if kind == "quota":
                        print("[%s] [pool] model quota exhausted (not a key problem), "
                              "returning upstream error as-is" % stamp(), flush=True)
                        return self._raw(e.code, payload, "application/json")
                    if kind == "invalid_key":
                        self.pool.fail(slot, "401")
                        continue
                    # gateway(HTML 拦截) / unknown(无法识别的 JSON)：原样透传，
                    # 不淘汰 key，也不换 key 重试（重试只会把别的 key 也误杀）。
                    label = "gateway block (HTML)" if kind == "gateway" else "unrecognised error body"
                    print("[%s] %s %s key=%s attempt=%d status=%d %s, "
                          "returning upstream error as-is (key kept)"
                          % (stamp(), method, self.path, slot["name"], attempt, e.code, label),
                          flush=True)
                    return self._raw(e.code, payload,
                                     e.headers.get("Content-Type", "application/json"))
                if e.code == 429:
                    self.pool.fail(slot, "429")
                elif e.code >= 500:
                    server_errors += 1
                    self.pool.fail(slot, "5xx")
                    if server_errors >= MAX_5XX_BEFORE_GIVING_UP:
                        print("[%s] [pool] repeated 5xx for same request, returning upstream error as-is"
                              % stamp(), flush=True)
                        return self._raw(e.code, payload, "application/json")
                else:
                    return self._raw(e.code, payload, "application/json")
                continue
            except Exception as e:
                dt = time.monotonic() - t0
                print("[%s] %s %s key=%s attempt=%d ERROR %s %.2fs"
                      % (stamp(), method, self.path, slot["name"], attempt, type(e).__name__, dt), flush=True)
                self.pool.fail(slot, "timeout")
                continue

            if stream:
                dt = time.monotonic() - t0
                print("[%s] %s %s key=%s attempt=%d status=200 stream %.2fs"
                      % (stamp(), method, self.path, slot["name"], attempt, dt), flush=True)
                self.pool.ok(slot)
                return self._pipe(r)

            try:
                payload = r.read()
            except Exception as e:
                r.close()
                print("[%s] %s %s key=%s attempt=%d READ-ERROR %s"
                      % (stamp(), method, self.path, slot["name"], attempt, type(e).__name__), flush=True)
                self.pool.fail(slot, "timeout")
                continue
            dt = time.monotonic() - t0
            print("[%s] %s %s key=%s attempt=%d status=200 %.2fs"
                  % (stamp(), method, self.path, slot["name"], attempt, dt), flush=True)
            self.pool.ok(slot)
            return self._raw(200, payload, r.headers.get("Content-Type", "application/json"))

        return self._json(502, {"error": {
            "message": "all retries exhausted",
            "type": "pool_retry_exhausted", "attempts": MAX_ATTEMPTS}})


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser(description="Agnes AI key-pool proxy (OpenAI compatible)")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help="path to keys.json")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--window", type=float, default=20.0,
                    help="per-key throttle window in seconds (default 20)")
    ap.add_argument("--window-limit", type=int, default=6,
                    help="max requests per key per window (default 6)")
    args = ap.parse_args()

    Handler.pool = Pool(args.config, args.window, args.window_limit)
    server = Server((args.host, args.port), Handler)
    print("[%s] proxy http://%s:%d -> %s  window=%.0fs/%d per key  cooldown429=%.0fs"
          % (stamp(), args.host, args.port, Handler.pool.upstream,
             args.window, args.window_limit, COOLDOWN_429), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
        print("[%s] stopped" % stamp(), flush=True)


if __name__ == "__main__":
    main()
