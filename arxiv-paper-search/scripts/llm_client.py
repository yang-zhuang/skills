"""Minimal OpenAI-compatible chat client for the local Agnes key-pool proxy.

No third-party dependencies. Supports text + images (data URLs) with the
agnes-3.0-flash model, which was verified to accept image_url content parts.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = os.environ.get("AGNES_PROXY_BASE", "http://127.0.0.1:8765/v1")
DEFAULT_MODEL = os.environ.get("AGNES_MODEL", "agnes-3.0-flash")


def _mime(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        return "image/jpeg"
    if suffix == ".png":
        return "image/png"
    if suffix == ".webp":
        return "image/webp"
    return "image/jpeg"


def _image_part(path: Path) -> dict:
    raw = Path(path).read_bytes()
    data_url = "data:{};base64,{}".format(
        _mime(Path(path)), base64.b64encode(raw).decode("ascii")
    )
    return {"type": "image_url", "image_url": {"url": data_url}}


def health(base: str = DEFAULT_BASE) -> dict:
    root = base.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    with urllib.request.urlopen(root + "/_pool/health", timeout=10) as resp:
        return json.load(resp)


def chat(
    system_prompt: str,
    user_text: str,
    images=None,
    temperature: float = 0.0,
    base: str = DEFAULT_BASE,
    model: str = DEFAULT_MODEL,
    timeout: int = 300,
) -> str:
    image_paths = [Path(p) for p in (images or [])]
    if image_paths:
        content = [{"type": "text", "text": user_text}]
        content.extend(_image_part(path) for path in image_paths)
    else:
        content = user_text

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ],
        "temperature": temperature,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    url = base.rstrip("/") + "/chat/completions"
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer any"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            obj = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError("LLM HTTP {}: {}".format(exc.code, detail)) from exc
    try:
        return obj["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError) as exc:
        raise RuntimeError("unexpected LLM response: {}".format(str(obj)[:300])) from exc


def extract_json(text: str) -> dict:
    """Strip code fences and return the first JSON object in the text."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object found in LLM output: {}".format(text[:300]))
    return json.loads(cleaned[start : end + 1])
