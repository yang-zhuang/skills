---
name: wechat-article-crawler
description: 把一篇微信公众号文章完整保存为本地离线文件夹（正文 HTML + 全部图片 + 全部语音 + 全部内嵌视频），双击 HTML 即可离线阅读，不依赖网络。自包含脚本位于 scripts/（Python 抓正文/图片/语音，Node + 无头 Chrome 抓内嵌视频）。当用户要抓取、保存、下载、离线备份微信公众号文章或公众号内容时使用；触发词：抓公众号文章、保存微信文章、下载微信公众号文章、公众号文章离线、微信文章爬虫、mp.weixin.qq.com。
agent_created: true
---

# 抓取微信公众号文章（正文 + 图片 + 语音 + 视频）

## 何时用本 skill

用户给了一条 `https://mp.weixin.qq.com/s/...` 文章链接，要求保存、抓取、下载、离线备份、转为本地 HTML，或要连图片/语音/内嵌视频一起拿下。

## 环境（一次性，已装好可跳过）

- Python 3.10+，装 3 个包（本机 `py12` conda 环境已自带）：
  `python -m pip install -r "D:\Code\skills\wechat-article-crawler\scripts\requirements.txt"`
- Node.js 18+：`playwright-core` 已随包放在 `scripts\node_modules\`，无需 `npm install`；换机若丢失，执行 `Set-Location "D:\Code\skills\wechat-article-crawler\scripts"; npm install`。
- 本机装有 Chrome（脚本用 `channel: 'chrome'` 驱动，不另下载 Chromium）。

## 两步命令（原样可复制，PowerShell 执行）

`<文章URL>` 换成实际链接；`<输出根目录>` 建议固定写全，省略时默认落在当前工作目录的 `output\`。

### 第一步：抓正文 + 图片 + 语音

```
python "D:\Code\skills\wechat-article-crawler\scripts\wechat_fetch.py" "<文章URL>" "<输出根目录>"
```

示例：

```
python "D:\Code\skills\wechat-article-crawler\scripts\wechat_fetch.py" "https://mp.weixin.qq.com/s/XHcWQeEi3vtb_iYXivZgqw" "D:\Code\wechat-output"
```

产出 `<输出根目录>\<文章标题>\`：

```
├─ <文章标题>.html   离线正文（图片、语音已本地化；视频位暂留 iframe）
├─ images\           正文全部图片
├─ audio\            正文全部语音 mp3（如有）
├─ source_url.txt    原文 URL（第二步要用）
└─ run.log           抓取日志
```

脚本结束时会打印第二步命令，其中 `video_grab.js` 已自动补全为本包绝对路径，直接复制执行即可。

### 第二步：抓内嵌视频并替换 HTML（无视频的文章会自然跳过）

```
node "D:\Code\skills\wechat-article-crawler\scripts\video_grab.js" "<输出根目录>\<文章标题>"
```

示例：

```
node "D:\Code\skills\wechat-article-crawler\scripts\video_grab.js" "D:\Code\wechat-output\把语音能力接入工作流，蚂蚁Ming-3.0 语音系列模型发布"
```

- 无视频：捕获不到直链，HTML 原样不动，正常结束。
- 有视频：下载到 `videos\<vid>.mp4`，HTML 里的视频 iframe 被替换为 `<video controls src="videos\...">`。
- 可重复执行：已存在且大于 1MB 的视频自动跳过，只补缺的。

完成后把整个 `<文章标题>\` 文件夹拷到任何机器都能离线打开。

## 出问题时先读

`references\微信公众号抓取踩坑记录.md` —— 记录了 2026-10-20 实测出的 7 条硬结论（为什么必须真浏览器、签名直链时效、按 `vid` 命名、浏览器上下文下载、懒加载时序、`data-src`、语音直链拼接），改代码或排查失败前先看。

| 症状 | 处理 |
|---|---|
| 报「未找到 #js_content」 | 反爬拦截或链接无效，重跑第一步；仍失败则检查文章是否需要登录可见 |
| 图片缺失 | 重跑第一步（图片在 `data-src` 里，重跑会重新下载） |
| 一个视频都没抓到 | 重跑第二步，脚本会跳过已下载、只补缺；仍无则看踩坑记录第 1、5 条 |
| 视频下载 403 | 确认没有改用 Python requests 下载签名直链，必须走浏览器 `context.request` |

## 文件清单

| 文件 | 作用 |
|---|---|
| `scripts\wechat_fetch.py` | 第一步：抓正文 + 图片本地化 + 语音下载，产出自包含 HTML |
| `scripts\video_grab.js` | 第二步：无头 Chrome 截获视频直链并下载，替换 HTML 里的 iframe |
| `scripts\requirements.txt` | Python 依赖清单 |
| `scripts\package.json` / `package-lock.json` | Node 依赖声明与锁文件 |
| `scripts\node_modules\` | 随包携带的 `playwright-core` |
| `references\微信公众号抓取踩坑记录.md` | 实测技术结论与故障排查依据 |
