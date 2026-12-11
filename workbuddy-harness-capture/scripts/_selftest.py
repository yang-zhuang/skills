#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test: act as a fake WorkBuddy client against the capture proxy.

Run proxy_capture.py first, then:
    python _selftest.py [http://127.0.0.1:PORT]
"""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18787"

fake_payload = {
    "model": "qwen3.8-flash-next-iq3_s",
    "messages": [
        {"role": "system", "content": "You are WorkBuddy. <available_skills>\n- demo-skill: does demo\n</available_skills>"},
        {"role": "user", "content": "你好"},
    ],
    "tools": [
        {"type": "function", "function": {"name": "Read", "description": "read file",
                                          "parameters": {"type": "object",
                                                         "properties": {"path": {"type": "string"}}}}},
        {"type": "function", "function": {"name": "Bash", "description": "run cmd",
                                          "parameters": {"type": "object"}}},
    ],
    "stream": False,
    "temperature": 0.7,
}

print("== GET /v1/models ==")
with urllib.request.urlopen(BASE + "/v1/models") as r:
    print(r.read().decode())

def post(payload):
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer empty"},
        method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode()

print("\n== POST chat/completions stream=False ==")
print(post(fake_payload)[:300])

print("\n== POST chat/completions stream=True ==")
p2 = dict(fake_payload, stream=True)
print(post(p2)[:300])

print("\nOK - all three calls returned without error")
