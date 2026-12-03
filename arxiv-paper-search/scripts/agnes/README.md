# 本地多模态大模型代理

这里从 `G:/05_代码项目/agnes-key-pool` 复制了 `proxy.py` 和 `keys.example.json`（原仓库的 README 见那里，本文件只写本 skill 怎么接）。

## 1. 准备密钥（只做一次）

```bash
cp scripts/agnes/keys.example.json scripts/agnes/keys.json
# 用编辑器把 keys.json 里的 key 换成真实密钥
```

`keys.json` 含明文密钥，已被本包 `.gitignore` 忽略，**不要提交、不要贴到聊天窗口**。

## 2. 启动代理

```bash
python -u scripts/agnes/proxy.py --config scripts/agnes/keys.json --port 8765
curl -sS http://127.0.0.1:8765/_pool/health
```

返回 `{"ok": true, "keys": N}` 即可。代理只监听 `127.0.0.1`，会把请求分散到池里的多个 key，遇 429/5xx/超时自动换 key 重试，业务侧不用管。

## 3. 本 skill 怎么调用

`llm_client.py` 用标准库 POST `http://127.0.0.1:8765/v1/chat/completions`，模型默认 `agnes-3.0-flash`（实测免费、可读图片）。可用环境变量覆盖：

```bash
export AGNES_PROXY_BASE=http://127.0.0.1:8765/v1
export AGNES_MODEL=agnes-3.0-flash
```

图片用 OpenAI 兼容的 `image_url` + base64 data URL 传入，已实测可用。

## 4. 注意

- 不要用 `/v1/responses`（上游稳定 500）；只用 chat completions。
- 探活用 `/_pool/health`，不要探 `/health`（会被 Cloudflare 误判、误杀 key）。
- 上游响应 1–150 秒波动很大，脚本超时默认 300 秒。
- 免费额度不是 SLA，代理只能兜限流，不能保证永久免费。
