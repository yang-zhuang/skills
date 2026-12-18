---
name: bilibili-search-download
description: B 站搜索筛选、元数据查询与视频下载，包装本地 CLI 工具 D:\Code\Bilibili-Toolbox。用户想搜 B 站视频、查看视频/UP主元数据（播放量、收藏率、粉丝数、合集）、按合集或 UP 主批量下载视频时使用。触发词：B站搜索、B站视频、下载B站视频、UP主视频、合集下载、bilibili、收藏率、筛选视频。含实测风控红线：搜索接口阈值最低，已内建缓存与跨进程节流，被拦后等 30-60 分钟。
agent_created: true
---

# bilibili-search-download · B 站搜索筛选与下载入口

## 这是什么

包装已建成的 CLI 工具 `D:\Code\Bilibili-Toolbox`（B 站搜索筛选器 + 下载器）。
工具代码不在本 skill 内——本 skill 只做三件事：**路由到正确的命令、避开实测踩过的坑、
守住风控红线**。工具的全部接口细节见 `references/`。

工具源码与完整 README：`D:\Code\Bilibili-Toolbox\README.md`

## 环境（2026-12-18 实测）

| 项 | 状态 |
|---|---|
| Python | `python`（WorkBuddy 自带 3.13），requests 已装 |
| ffmpeg | `D:\Code\Bilibili-Toolbox\tools\ffmpeg.exe`（9.0.2 静态版，已就位） |
| 登录态 | 默认未登录（`data/cookie.json` 不存在时自动未登录） |
| conda py12 | **已不存在**（`~/.conda/envs/` 目录被清空），不要再用 py12 路径 |

## 命令表（原样可复制，bash 环境执行）

所有命令在 `D:\Code\Bilibili-Toolbox` 下执行。加 `--json` 输出结构化数据。

```bash
# 搜索（免登录）。默认 24h 缓存，同词重搜零请求；--fresh 跳过缓存
cd /d/Code/Bilibili-Toolbox && python -m bili search "harness 智能体" -n 10

# 单视频详情（免登录）：播放/弹幕/点赞/投币/收藏/收藏率/分P/简介/充电标记
cd /d/Code/Bilibili-Toolbox && python -m bili video BV1GJ411x7h7

# UP主名片 + 合集（免登录）：粉丝数、投稿总数、总获赞、认证、等级
cd /d/Code/Bilibili-Toolbox && python -m bili up 486906719 --groups

# UP主逐条投稿列表（需登录）
cd /d/Code/Bilibili-Toolbox && python -m bili up 486906719 --videos

# 下载单个视频（免登录可下 480P）
cd /d/Code/Bilibili-Toolbox && python -m bili dl BV1GJ411x7h7 -q 480p

# 批量下载整个合集（免登录！）；--dry-run 先看清单
cd /d/Code/Bilibili-Toolbox && python -m bili dl-up 486906719 --season 8151284 --all --dry-run

# 批量下载投稿列表前 N 个（需登录）
cd /d/Code/Bilibili-Toolbox && python -m bili dl-up 486906719 -n 20 -q 720p

# 扫码登录（建议小号）
cd /d/Code/Bilibili-Toolbox && python -m bili login
```

## 风控红线（必读，实测教训）

1. **搜索接口是全站阈值最低的**。实测同一晚 `view` 打 25 次没事，`search` 约 10 次就被拦。
   工具已内建防护：跨进程节流（含 `/search` 的接口 5 秒间隔）+ 搜索结果 24h 缓存
   （失败结果不缓存）。**不要并行发多个搜索**，不要为验证反复搜同一个词。
2. **搜索被拦的隐蔽表现**：HTTP 层 `code=0` 但返回空结果 + `v_voucher` 字段，
   工具会明确报"[-412] 搜索被风控拦截"。这不是关键词问题，**等 30~60 分钟自动解封**，
   解封后 IP 处于观察期（阈值降到约 1 次），解封后先干别的、少搜。
3. **禁止主动压测**：不要为了测"多少次会封"故意连发搜索。触发阈值不是常数
   （正常状态约 10 次、观察期约 1 次），测出来的数字立即过期，代价是 IP 信誉下探。
4. 复盘工具：`data/requests.log` 记录每次请求的时间/接口/返回码/耗时，风控请求有标注。

## 权限速查（决定要不要登录）

| 能力 | 免登录 | 登录 | 大会员 |
|---|---|---|---|
| 搜索 / 视频详情 / UP主名片 / 合集列表 | ✅ | | |
| UP主逐条投稿列表 | ❌ -403 | ✅ | |
| 下载 360P / 480P | ✅ | | |
| 下载 720P / 1080P | ❌ | ✅ | |
| 1080P+ / 60帧 / 4K | ❌ | ❌ | ✅ |

关键：**下载合集不需要登录**（合集接口免登录），只有投稿列表和高清需要。

## 学习筛选场景的标准流程

用户说"帮我找讲 X 的视频"时，按此流程出一张候选表再让用户挑：

1. `search "X 相关中文词"` —— B 站对纯英文词召回差，配中文词一起搜；
   看**收藏率**列（收藏/播放，学习类内容的核心信号）和时长、发布时间
2. 圈定 2~3 个候选后，对每个候选的 UP 主跑 `up <mid> --groups`
   —— 看粉丝量级、认证、投稿数/粉丝比（投稿极多+粉丝极少+主题集中=疑似搬运号）
3. 对最感兴趣的 1 个跑 `video <bvid>` 看完整简介、分P、充电标记
4. 确定要下载再 `dl`，默认 480P 起步；用户要高清时提醒需登录

## 下载行为要点

- 试看片段双层防御已内建：充电专属视频在**下载前**被 `is_upower_exclusive` 字段拦截；
  漏网的（其他付费类型）落盘后用 ffmpeg 校验时长，不符即删文件报错
- 批量下载有台账 `data/downloaded.json` 去重，中断后直接重跑即可
- `--dry-run` 出清单并标"已下"；加 `--check` 逐个标注充电权限（每视频多一次请求）

## 什么时候读 references

| 场景 | 读 |
|---|---|
| 搜索被拦 / 请求异常 / 要复盘请求记录 | `references/risk-control.md` |
| 接口返回和预期不符（字段对不上、拿不到流） | `references/api-pitfalls.md` |
