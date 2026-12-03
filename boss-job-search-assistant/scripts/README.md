# 脚本用法备忘

## 运行环境

- Windows；Python 3.x；Pillow（已验证 3.12 / Pillow 12.3.0 可用）。
- 用真实安装的 Python（如 conda 环境 `py12`）。启动器会自动探测，正常不用手填路径。
  别用 `C:\Users\<用户名>\AppData\Local\Microsoft\WindowsApps\python.exe`——那是 Windows Store 占位空壳，运行静默无输出。

## recorder.py：后台停留触发截屏

### 命令

```bash
# 只截前台浏览器窗口（推荐）
python recorder.py "<输出目录>" --idle 2 --gap 3 --window --self-test

# 窗口定位失败时退回全屏
python recorder.py "<输出目录>" --idle 2 --gap 3 --fullscreen --self-test

# 每次会话换一个输出目录，例如
python recorder.py "outputs/20261201_2000" --idle 2 --gap 3 --window --self-test
```

### 参数

| 参数 | 默认 | 含义 |
|---|---|---|
| `output_dir` | 必填 | 存档目录，每次会话用独立目录 |
| `--idle` | 2 | 画面静止多少秒才判定"人在读"并存档 |
| `--gap` | 3 | 两次存档的最小间隔秒数，防连拍 |
| `--window` | 默认 | 只截前台浏览器窗口 |
| `--fullscreen` | — | 截全屏（与 `--window` 互斥） |
| `--title-any` | Edge BOSS Chrome | 辅助识别浏览器窗口的标题关键词 |
| `--self-test` | — | 启动时存一张测试图，写入失败即报错退出 |
| `--poll` | 0.5 | 轮询间隔秒数 |

### 逻辑

1. 浏览器不在前台 → 不存（人没在看）；
2. 画面在动（滚动/翻页）→ 重置静止计时，不存；
3. 画面静止满 `--idle` 秒 → 存一张，同一静止画面只存一次；
4. 每 30 秒写一行 `heartbeat.log`，含已存张数和状态；
5. `Ctrl+C` 停止，写 `status=stopped`。

### 输出

```
<输出目录>/
  20261201_2000_self_test.png    自检图
  shot_001.png                   第 1 张存档
  shot_002.png
  heartbeat.log                  心跳日志
```

说明：`--window` 模式下文件名不带后缀；`--fullscreen` 模式下文件名带 `_fullscreen`，便于事后区分。

### 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 自检失败"没找到前台浏览器窗口" | 浏览器没开或不在前台 / 窗口类名变了 | 把浏览器切到前台；或改用 `--fullscreen` |
| 存出来的图位置偏一圈 | 高分屏缩放坐标没对齐 | 脚本已调 `SetProcessDpiAwareness(2)`，仍偏则用 `--fullscreen` |
| 全是重复图 | `--idle` 太小或页面有动画 | 调大 `--idle` 到 3–5；页面若有轮播，改用 `--window` |
| 一张都没存 | 浏览器一直不是前台 / 画面一直在动 | 确认浏览器前台；调小阈值；看 `heartbeat.log` 的 status |
| 提示缺 Pillow | 环境没装 | `pip install Pillow` |

## fetch_taxonomy.py：抓取职位类型字典

未登录 GET Boss 首页，解析内嵌的静态分类树，覆盖写 `../references/job-taxonomy.json`：

```bash
python fetch_taxonomy.py
```

- 仅标准库，无需 Pillow、无需浏览器、无需登录。
- 正常输出：`一级大类: 28 / 二级方向: 158 / 三级岗位: 1081`。
- 每个三级岗位带平台编码 `code` 和链接 `href`，例如 Java → `100101` → `/c100010000-p100101/`。
- 建议每月跑一次。若数字骤减，说明平台改版，要修脚本里的正则——不要拿残缺数据去选型。

## fetch_cities.py：抓取城市字典

未登录 GET `wapi/zpCommon/data/city.json`，覆盖写 `../references/city-taxonomy.json`：

```bash
python fetch_cities.py
```

- 仅标准库。正常输出：热门城市 15 / 省份 34 / 城市 373。
- `hot` 是热门城市（含全国），`provinces` 是省→市→区三级树，都带 `code`。
- 建议每月跑一次。

## save_job.py：保存岗位信息（按需建目录）

把 L2 读到的一条岗位存进多层目录，**只在写入时建目录，绝不预建空骨架**：

```bash
python save_job.py --find Java                    # 先查三级岗位编码
python save_job.py 100101 101010100 \
    --title "Java开发工程师" --company "赛沃斯" --salary "15-25K" \
    --experience "3-5年" --education "本科" --tags "Spring Boot,MySQL" \
    --jd "负责后端服务开发" --url "https://www.zhipin.com/job_detail/xxx.html"
python save_job.py 100101 --status               # 看已攒几条
```

- 目录：`../data/jobs/<一级>/<二级>/<三级编码_名称>/<城市编码_名称>/jobs.json`。
- 城市用编码或名称都行；**默认不封顶全存**，需要限量时传 `--max N`。
- 字段说明：岗位信息来自浏览器页面，脚本不抓取、不登录、不联网。
- 为什么不封顶：脚本只读页面已加载的内存、不额外发请求，全存不会增加风控风险；本地 JSON 才几百字节一条，攒多少都不占地方。资源有限时可传 `--max N`。

## batch_save_jobs.py：批量写入一屏岗位

读了一屏多个岗位时用这个，一次写完（别逐条跑 `save_job.py`）：

```bash
cat > batch.json <<'EOF'
{"city":"101010100","third":"100101","jobs":[
  {"title":"Java开发","company":"赛沃斯","salary":"15-25K","url":"https://.../xxx.html"},
  {"title":"后端","company":"云溪","salary":"20-30K","url":"https://.../yyy.html"}
]}
EOF
python batch_save_jobs.py batch.json --dry-run   # 预览，不写入
python batch_save_jobs.py batch.json             # 写入
```

- 输入：JSON 文件，或从 stdin 读（`echo '<json>' | python batch_save_jobs.py`）。
- `third`（三级岗位编码）和 `city`（城市编码）放顶层做默认，每条也可用 `third`/`city` 覆盖。
- 自动按 url（没有则 title+company）去重；默认不封顶全存，`--max N` 可限量。
- `--dry-run` 只预览将要写入的条目，确认无误再真正写。
- 复用 `save_job.py` 的编码查询与目录逻辑，仅标准库。

## probe_windows.py：窗口探测

确认脚本能不能找到你的浏览器窗口：

```bash
python probe_windows.py
```

打印所有可见窗口的类名、标题、矩形，并标出疑似浏览器窗口。
Edge/Chrome 的真实类名是 `Chrome_WidgetWin_1`（不是 `MozillaWindowClass`）。

## start_silent.vbs：静默启动

双击即用无黑框启动 recorder.py。**自包含**：脚本路径从 vbs 自身位置推导，Python 自动探测（`py -3` → conda `py12` → `python`，跳过 WindowsApps 占位 stub），输出目录按时间戳自动生成（`outputs/YYYYMMDD_HHMM`），不用改任何一行。
找不到可用 Python 会弹窗提示。

## start_edge_cdp.bat：专用 Edge（人工登录用）

双击运行，开一个**独立于日常 Edge** 的窗口，带固定 profile 和本地调试端口 9222：

```bat
scripts\start_edge_cdp.bat
```

- Profile 在 `data/edge-profile/`，路径从 bat 自身位置推导（`%~dp0`），不碰平时用的 Edge；`data/` 已在 `.gitignore` 里。
- Edge 程序自动探测两个标准安装位置（32/64 位），找不到会提示手动改 `EDGE` 行。
- 调试端口只监听 `127.0.0.1:9222`，不对外。
- **登录完全由用户在窗口里手动完成**，脚本不碰账号、不读 Cookie、不自动填验证码。
- 关掉窗口后登录态仍留在 profile 里，下次双击通常不用重新登录（除非 BOSS 强制过期）。

## cdp_collect.py：只读 DOM 采集岗位

连上面那个 Edge 的调试端口，**只读当前标签的文字**，不点击、不滚动、不输入、不提交：

```bash
# 第一步：先看真实 DOM 结构，确认选择器对不对
python cdp_collect.py --probe

# 第二步：提取岗位到 JSON 文件
python cdp_collect.py --json batch.json

# 第三步：确认 JSON 内容后入库
python batch_save_jobs.py batch.json

# 或一步到位（提取完直接入库）
python cdp_collect.py --json batch.json --save
```

- 依赖：`websocket-client`（py12 环境已装 1.9.2），其余均为标准库。
- 从 URL 自动认三级岗位编码（`position=100101` 或分类页 `-p100101`）和城市编码（`city=101010100` 或 `/c101010100/`）。
- 薪资私有区字体按码表还原（解不出的原样保留，不臆造数字）。
- 首屏通常 15 条；用户自己滚动后重跑即可，按 url 去重，不会重复入库。
- `--probe` 打印当前 URL、各选择器命中数、第一个卡片 HTML 片段；页面改版时先看这个再改选择器。

**数据从哪来（实测 2026-12-03）**：

| 信息 | 来源 | 要不要用户点击 |
|---|---|---|
| 岗位名/公司/薪资/经验/学历/标签/城市/公司规模/行业 | Vue 组件 `PageJobs.jobList`（**30 条**，比 DOM 渲染的 15 条多一倍；薪资是明文，每条带 `city` 编码） | ❌ 不用，一次全读 |
| JD 正文 | `PageJobs.jobDetail.jobInfo.postDescription`（只有当前选中那条） | ✅ 必须选中；用户正常浏览点开即可，脚本后台跟着读 |

脚本优先读 Vue 内存 `jobList`，读不到才退回 DOM 卡片。`jobList` 里**所有条目都没有 JD 字段**，JD 只在 `jobDetail` 里——这是 BOSS 的设计，不是脚本漏读。不点击就拿不到 JD，但基础信息不用点也够做第一版分析。

**为什么不用逐条点**：基础信息一次全存不封顶；点开感兴趣岗位看详情是求职的正常动作，脚本跟着记 JD，零额外交互。

## auto_collect.py + start_auto_collect.vbs：常驻自动采集（推荐）

`cdp_collect.py` 是"喊一次采一次"，`auto_collect.py` 是**双击启动一次，之后全程自动**——用户切城市、筛选、滚动、点开岗位都不用再跟 AI 说任何话。

### 用法（两步，之后零交互）

1. 双击 `start_edge_cdp.bat` 开专用 Edge，手动登录 BOSS。
2. 双击 `start_auto_collect.vbs` —— 后台静默常驻，弹窗提示已启动；已在跑时会提示"已在运行"不重复开第二个。启动器**自包含**：脚本路径从自身位置推导、Python 自动探测，无本机绝对路径，换台机器照样能用。

想看状态：
```bash
python auto_collect.py --status
```
停止：任务管理器结束 `python.exe`，或重启电脑。

### 它盯什么（每 0.3 秒读一次内存快照）

| 用户动作 | 脚本感知 | 自动处理 |
|---|---|---|
| 滚动加载新岗位 / 切筛选 | `jobList` 变化 | 新岗位按 jobId 去重入库 |
| 点开某岗位 | `jobDetail.encryptId` 变化 | 把 JD 补写进那条已有记录 |
| 切城市 / 改筛选 | `formData.city` 变化 | 更新城市上下文 |

- **按 jobId 去重**：`seen_ids`（已入库）、`jd_ids`（已补 JD）、`skipped_ids`（匹配不上字典的）三张表，浏览再快也不重复写。
- **全存不丢**：标题匹配不上 1081 个三级岗位名、编码有歧义、城市缺失、或超出 `--max` 的岗位，一律进 `data/jobs/_未分类/<城市>/jobs.json`，每条带 `unclassified_reason` 标明原因——既不丢弃也不瞎归。
- **默认不封顶**：`--max` 默认 0 = 全存；想限量传 `--max N`，超出的进未分类而非丢弃。
- **状态文件** `data/auto_collect/state.json`，**心跳日志** `data/auto_collect/heartbeat.log`（每 30 秒一条）。
- 间隔用 `--interval` 调，默认 0.3 秒；旧格式 state.json 会自动补齐新字段（向后兼容）。

### 覆盖极限（诚实说明）

基础信息读内存快照，滚多快都不漏；JD 只在"选中那条"时存在，若每条停留 < 0.3 秒，中间几条的 JD 可能漏——这是 CDP 只读快照的固有极限。正常浏览节奏不会漏。

### 实测（2026-12-03）

- 全存版实测：当前页 30 条 → 9 条已入库识别为重复、21 条字典无对应名/歧义的全部进 `_未分类`；**累计 30 条全落盘、跳过 0、重复 0**。JD 自动补写成功。
- 修复过的 bug：旧 state 缺 `skipped_ids` 键导致崩溃（已加向后兼容）、跳过数虚报、bat 括号/LF 换行坑；全存改造后不再有"跳过丢弃"分支。

## url_builder.html：生成带职位类型的链接

单文件本地表单，内嵌城市/行业编码。新增的「职位类型编码」输入框填三级编码（如 Java = `100101`），生成的链接会带 `&position=100101`，采集脚本据此自动认出三级文件夹。编码从 `../references/job-taxonomy.md` 查。
