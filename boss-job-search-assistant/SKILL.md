---
name: boss-job-search-assistant
description: 帮求职者从零建档、填写 Boss 直聘资料、在人工浏览岗位时后台无感记录、事后按岗位方向分组分析并反推简历调整。覆盖建档→填表→记录→分析→迭代五阶段。This skill should be used when 用户提到求职、找工作、写简历、简历怎么填、求职意向怎么选、Boss直聘刷岗位、岗位分析、JD 要求、简历缺什么、投递方向。关键词：求职、简历、找工作、Boss直聘、岗位分析、刷岗位、JD、投递方向。
agent_created: true
---

# 何时用本 skill

用户处于求职场景，且出现以下任一意图：

- 不知道简历怎么写、字段怎么填、求职意向选什么；
- 想在 Boss 直聘上刷岗位，并希望有人帮忙记录、整理、分析；
- 攒了一批岗位，想知道"这类岗位到底要什么""我的简历缺什么"。

一个 skill 覆盖建档到迭代的完整循环。按用户实际所处阶段执行，不必每次跑完全程。

# 核心原则（不可违背）

1. **所有页面交互由人完成**：登录、搜索、滚动、翻页、点击岗位、投递——全部由用户在自己的浏览器里手动做。本 skill 只做记录与分析，绝不代替用户操作页面。
2. **只用真实浏览器**：禁止用 WorkBuddy 内置浏览器登录 Boss（实测其 UA 含 `WorkBuddy` 与 `Electron` 痕迹，会被平台识别为非正常浏览器）。用户自己的 Edge/Chrome 是安全环境。
3. **不采集敏感数据**：不读 Cookie、令牌、密码、自动填充内容；只读页面显示出来的岗位文字与截图。
4. **截图只存本地**：存档目录默认在 `outputs/` 下，不上传、不外发。
5. **依赖分层，禁止绑死扩展**：见下一节。

# 依赖分层与环境探测（每次开始先做）

本 skill 分三层，能力强弱取决于环境。开始任何任务前，先探测环境并选择路径，**绝不因缺少某一层而罢工**。

| 层级 | 能力 | 依赖 | 缺失时降级 |
|---|---|---|---|
| L0 核心 | 建档、简历初稿、字段填写建议、岗位分析、简历调整建议 | 仅模型本身 | 永不缺失 |
| L1 记录 | 后台停留触发截屏、心跳日志 | Python + Pillow | 让用户手动截图后提供 |
| L2 精读 | 读浏览器页面内存/DOM（岗位名/公司/JD 原文），常驻自动采集 | Python + `websocket-client` + 用户自己的 Edge（CDP 模式） | 降级为读截图或手动提供文字 |

**依赖安装**（别人拿到 skill 照此装一次即可）：

```bash
python -m pip install websocket-client Pillow -i https://mirrors.aliyun.com/pypi/simple/
```

- `websocket-client`：CDP 采集必需（连本地 9222 端口读页面）。只用 L0/L1 时不需要。
- `Pillow`：仅 L1 截屏需要。
- 其余脚本全是 Python 标准库，无需额外安装。
- Python 用真实安装（如 conda `py12`），别用 `C:\Users\<用户名>\AppData\Local\Microsoft\WindowsApps\python.exe` 那个占位空壳——它静默无输出。

探测顺序：

1. 判断用户要的是 L0（对话类）还是 L1/L2（记录与抓取类）。
2. 若需 L2：确认用户已用 `scripts/start_edge_cdp.bat` 打开专用 Edge 并登录；确认 `websocket-client` 可用（`python -c "import websocket"` 无报错）。成功则用 CDP 读页面；失败则转读截图。
3. 若需 L1：确认 Pillow 可用（脚本已自带检测）；不可用则提示用户，改走手动截图。
4. 无论哪层，L0 全程可用，先把该给的判断与建议给到用户。

# 五阶段流程

## A. 建档（每天或每周做一次，纯对话 + 可选只读浏览）

收集用户的专业、学历、做过的事（项目/实习/课程）、想去的城市与约束。产出：

- **职位类型选型**（核心）：对照 `references/job-taxonomy.md` 的字典，按"专业→经历→JD 反推"三轮匹配，给出 2–3 个候选职位类型，每个含推荐理由、典型岗位、常见要求、用户差距；
- 简历初稿（结构见 `references/resume-playbook.md`）；
- Boss 各字段怎么填的建议（见 `references/boss-fields.md`）。

**为什么选型最重要**：Boss 上卡人的不是"怎么填"，是"选什么职位类型"——多数用户不知道有哪些选项、更不知道自己适合哪个。选型不做，后面刷岗位就是漫无目的。字典是平台固定枚举，一次整理长期可用，不需要每天重爬；需要每天/每周更新的是岗位行情，那是 C 阶段的事。

**字典刷新**：职位类型字典来自 Boss 首页内嵌的静态 HTML，用 `scripts/fetch_taxonomy.py` 可未登录抓取全量三级树（含平台官方编码）。建议每月重跑一次；发现选型时某个类型对不上，先重跑脚本而不是靠截图猜。抓取只读公开首页，不登录、不碰账号。

**必须先做 A 再做 B。** 没有背景信息就谈"怎么设置"，给出的建议是空的。

## B. 填表（用户填，卡住就问）

用户在 Boss 里填资料。遇到字段卡住时，直接用对话解决——填表是"慢动作、要思考"，靠对话比截图高效。此时可同时启动 L1 记录，因为填表时反复改的地方也有价值。

## C. 浏览（用户刷，后台记录 + 采集岗位）

用户正常浏览岗位。L1 脚本在后台无人值守地按"停留触发"截屏。启动后必须先验 2 分钟：确认存档目录有图、心跳日志在写，再让用户放心刷。

**岗位信息采集**：L2 可用时，把读到的岗位整理成 JSON，**一次**用 `scripts/batch_save_jobs.py` 存入（别逐条跑命令），或用 `auto_collect.py` 常驻自动存。**默认不封顶，用户逛过的全部存下来**；标题匹配不上职位字典的进 `_未分类` 兜底目录，不丢弃。城市是岗位所属的城市——**采到一条才建那个城市目录，绝不预建全部城市**。目录结构：

```
data/jobs/<一级大类>/<二级方向>/<三级编码_名称>/<城市编码_名称>/jobs.json
```

## D. 分析（用户喊停后）

读取本轮截图与 `data/jobs/` 下攒的岗位信息（L2 可用时补读页面文字），产出：

- 按**岗位方向**分组的台账（分组主键是方向，不是公司——见 `references/grouping-rules.md`）；
- 每个方向的高频要求（学历/年限/技能栈），基于攒下来的真实岗位（越多越准）；`_未分类` 里的岗位可作补充参考；
- 用户简历对不上的缺口；
- 简历具体改哪几句。

## E. 迭代

用户改完简历，回到 C 再刷一轮验证。每轮独立存档，不混在一起。

# 代码结构（先读这里，避免探索）

```
scripts/
  recorder.py         后台停留触发截屏。CLI: <output_dir> [--idle 2] [--gap 3] [--window|--fullscreen] [--self-test]
  start_silent.vbs    双击静默启动（无黑框）。改其中的 OUTPUT_DIR / ARGS 后使用
  probe_windows.py    探测可见窗口句柄与矩形，用于确认能否定位浏览器窗口
  fetch_taxonomy.py   未登录抓取 Boss 首页并解析完整三级职位类型树，覆盖写 job-taxonomy.json
  fetch_cities.py     未登录抓取城市字典（34省/373市/15热门），覆盖写 city-taxonomy.json
  save_job.py         把一条岗位信息按层级存进 data/jobs/，按需建目录，默认不封顶（--max N 可限量）
  batch_save_jobs.py  一次写入一整页岗位（JSON 数组或 stdin），自动去重、支持 --dry-run，默认不封顶
  start_edge_cdp.bat  双击启动专用 Edge（独立 profile + 本地 CDP 端口 9222），供人工登录用
  cdp_collect.py      只读 CDP 采集当前页岗位文字，不点击不滚动，输出 batch JSON 可直接入库（喊一次采一次）
  auto_collect.py     常驻自动采集：双击启动后每0.3秒读内存快照，感知滚动/点击/切城市，自动去重入库、补JD，全程零交互
  start_auto_collect.vbs 双击静默启动 auto_collect.py（无黑框），自带防重复检测
  README.md           脚本用法备忘（CLI 示例、参数含义、排错）
assets/
  url_builder.html    本地表单页：选筛选条件生成 Boss 搜索链接，单文件独立打开
  codes.json          表单页内嵌用的城市/行业编码数据（供维护表单时参考）
references/
  job-taxonomy.json   职位类型三级字典（28 大类/158 方向/1081 岗位，每项带平台编码 code）
  city-taxonomy.json  城市字典（热门城市 + 省→市→区三级树，带 code）
  job-taxonomy.md     选型流程与字典刷新方法（数据源是上面的 json，不要另存一份）
  resume-playbook.md  简历写法：结构、动词、量化、正反例
  boss-fields.md      Boss 各字段填写口径
  grouping-rules.md   岗位方向归并规则
  risk-notes.md       风控红线与实测结论（含内置浏览器 UA 陷阱）
data/jobs/            采集到的岗位信息，按 一级/二级/三级/城市 分层，按需建目录，不入库
outputs/              截图存档，按会话分目录，不入库
DESIGN.md             设计稿，改流程前先看这里
README.md             面向人的使用说明
```

# 脚本用法

## 字典抓取（A 阶段用）

```bash
python scripts/fetch_taxonomy.py
```

未登录 GET Boss 首页，解析内嵌静态分类树，覆盖写 `references/job-taxonomy.json`。仅标准库，约 1 秒完成。抓完核对一级大类数（应为 28）与三级岗位数（约 1081）；若骤减说明平台改版，需修解析正则，不要拿残缺数据选型。

城市字典：`python scripts/fetch_cities.py`，未登录 GET `wapi/zpCommon/data/city.json`，覆盖写 `references/city-taxonomy.json`。

## 岗位采集（C 阶段用）

先用 `--find` 查三级岗位编码，再逐条写入：

```bash
python scripts/save_job.py --find Java
python scripts/save_job.py 100101 101010100 --title "Java开发工程师" --company "赛沃斯" \
    --salary "15-25K" --experience "3-5年" --education "本科" --tags "Spring Boot,MySQL" \
    --jd "负责后端服务开发" --url "https://www.zhipin.com/job_detail/xxx.html"
python scripts/save_job.py 100101 --status   # 看已攒几条
```

目录只在写入时按需创建（不会预建 1081×373 个空目录）。**默认不封顶，全部存储**；需要限量时传 `--max N`。字段值来自 L2 读到的页面文字，脚本本身不抓取、不登录。

**一屏多个岗位用批量脚本，一次写完**：

```bash
cat > /tmp/batch.json <<'EOF'
{"city":"101010100","third":"100101","jobs":[
  {"title":"Java开发","company":"赛沃斯","salary":"15-25K","url":"https://.../job_detail/xxx.html"},
  {"title":"后端工程师","company":"云溪","salary":"20-30K","url":"https://.../job_detail/yyy.html"}
]}
EOF
python scripts/batch_save_jobs.py /tmp/batch.json --dry-run   # 先预览
python scripts/batch_save_jobs.py /tmp/batch.json             # 确认后写入
```

`third`（三级岗位编码）、`city`（城市编码）可放在批次顶层做默认值，也可每条单独给；按 url 或 title+company 自动去重，默认不封顶全存（`--max N` 可限量）。支持 stdin（`echo '<json>' | python scripts/batch_save_jobs.py`）。

## L1 记录

启动前先确认用户自己的浏览器已打开目标页面，然后：

```bash
python scripts/recorder.py <output_dir> --idle 2 --gap 3 --window
```

- `--idle`：画面静止多少秒才判定"人在读"，默认 2；
- `--gap`：两次存档的最小间隔秒数，防连拍，默认 3；
- `--window`：只截前台浏览器窗口（推荐）；`--fullscreen`：截全屏（窗口定位失败时用，文件名会标 `fullscreen`）；
- `--self-test`：启动时存一张测试图并校验写入，失败即报错退出，不假装在跑。

停止：按 `Ctrl+C`，或关闭进程。脚本每 30 秒向 `<output_dir>/heartbeat.log` 写一行，含已存张数。

## L2 精读

读取用户自己的 Edge 页面 DOM 前，先取得标签页控制权；只读页面显示内容，不点击、不输入、不提交。用户明确要求截图时才截图。

**三条只读路径，按场景选**：
1. **常驻自动采集（默认推荐，零交互）**：双击 `scripts/start_edge_cdp.bat` 开专用 Edge → 用户手动登录 BOSS → 双击 `scripts/start_auto_collect.vbs`。之后脚本每 0.3 秒读一次页面内存快照，用户切城市/筛选/滚动/点岗位全程自动记录，不用再跟 AI 说任何话。见下方"常驻自动采集"段。
2. 扩展路径：用 WorkBuddy 浏览器扩展读当前可见 DOM（依赖扩展，随对话环境变化）；
3. CDP 单次路径（需要即时看结果时）：`start_edge_cdp.bat` 登录 → `python scripts/cdp_collect.py --probe` 确认选择器 → `python scripts/cdp_collect.py --json batch.json --save` 一次提取入库。URL 里带 `position=<三级编码>` 时自动认三级文件夹（用 `assets/url_builder.html` 生成链接即可）。

三条路径都只读、不点击、不滚动、不碰账号。

### 常驻自动采集（auto_collect.py）

用户抱怨"每次刷都要跟你说一声太鸡肋、浏览又快怕跟不上"时的标准答案。双击 `start_auto_collect.vbs` 一次即可，后台静默常驻，自带防重复启动。

- **每 0.3 秒**读一次 `PageJobs` 内存快照（一次 30 条，不是逐条事件），所以用户滚多快都不漏基础信息。
- 感知三类变化：`jobList` 变了→新岗位按 jobId 去重入库；`jobDetail.encryptId` 变了→JD 补进那条记录；`formData.city` 变了→更新城市上下文。
- 去重表（`seen_ids`/`jd_ids`）保证不重复写；**匹配不上字典、编码歧义、城市缺失、超出 `--max` 的岗位，一律进 `_未分类/<城市>/jobs.json` 兜底，不丢弃也不瞎归**（每条带 `unclassified_reason` 标明原因）；默认 `--max 0` = 不封顶全存。
- 状态 `data/auto_collect/state.json`，心跳 `data/auto_collect/heartbeat.log`（30 秒一条）；`python auto_collect.py --status` 查看累计。
- **极限**：JD 只在选中那条时存在，若每条停留 < 0.3 秒，中间几条 JD 可能漏——只读快照的固有极限，如实告知。
- 前置依赖：专用 Edge 已用 `start_edge_cdp.bat` 打开并登录；旧格式 state.json 会自动补齐新字段。

**分类识别的三种情况**（2026-12-03 实测）：
- **筛选页**（URL 带 `position`/`city`）：整批岗位归入同一个三级岗位，最准确；
- **推荐流**（首页/搜索页，URL 被 `_security_check` 冲掉参数）：城市从右侧详情面板的 `/c<编码>/` 兜底读取；三级岗位逐条用标题对字典保守匹配，**匹配不到的进 `_未分类`，不瞎归也不丢弃**；
- 右侧详情面板的 JD 只属于当前选中那条（标题一致才写入），其余条目的 JD 留空，不张冠李戴。

实测数据（2026-12-03）：推荐流当前页 30 条 → 9 条按三级目录入库、21 条进 `_未分类`（no_third 19 条 + ambiguous 2 条），**30 条全部落盘、跳过 0、重复 0**。

**不用逐条点击**（2026-12-03 实测）：岗位基础信息从 Vue 组件 `PageJobs.jobList` 读，**内存里有 30 条、DOM 只画 15 条**，且薪资是明文、每条自带城市编码和公司规模/行业；脚本优先读内存，读不到退回 DOM。这部分一次全读、零点击零滚动。JD 正文只在 `PageJobs.jobDetail.jobInfo.postDescription`（当前选中那条）——`jobList` 里 30 条全都没有 JD 字段，这是 BOSS 的设计：不选中就拿不到 JD。用户正常浏览时点开感兴趣的岗位看详情即可，脚本后台跟着记，不构成额外交互。基础信息默认全存不封顶，不需要为"攒够就停"操心。

### 从 DOM 锚点直接取岗位名与公司（零 OCR 误差）

Boss 搜索结果页的快照里，岗位名和公司名藏在锚点文本中，不用截图、不用 OCR：

| 来源 | 取到什么 | 用途 |
|---|---|---|
| `a.job-name` 的 `href` | `/job_detail/<encryptJobId>.html` 里的 ID | 岗位唯一标识、去重 |
| `a.job-name` 的锚点文本 | 岗位全名 | title |
| `a.boss-info` 的锚点文本 | 公司全名 | company（右侧面板只有"某公司 · HR"简称，公司全名只在这里） |

拿到后即可用 `save_job.py` / `batch_save_jobs.py` 入库。**JD、薪资、经验、学历、地址是纯文本节点，DOM 快照读不到**——那部分仍需截图读图，或用户喊停后由我读截图。

**首屏只有 13–15 条**，列表要滚动才追加。用户自己滚动即可；每停一屏我读一次快照，按 ID 去重累积。不要以为一屏就是全部。

### 生成搜索链接（A 阶段选型后用）

`assets/url_builder.html` 是一个**单文件、无外部依赖**的本地表单页：双击用浏览器打开，选城市/职位类型/薪资/经验等条件，自动生成 Boss 搜索链接。用户照这个链接去搜，不用自己摸索筛选器怎么填。数据已内嵌在 HTML 里，**不需要联网、不需要 codes.json 之外的文件**。

注意：这只是"生成链接"，不打开、不访问、不代替用户操作。生成的链接交给用户，由用户自己粘贴到浏览器。

# 风控红线（速查）

- 只用用户自己的真实浏览器，绝不用内置浏览器或自动化启动的浏览器登录 Boss；
- 不代替用户点击、滚动、投递、打招呼；
- 不批量、不高频、不深夜集中操作；
- 不采集 Cookie/令牌/密码/行为轨迹；
- 截图只存本地。

详细依据见 `references/risk-notes.md`。
