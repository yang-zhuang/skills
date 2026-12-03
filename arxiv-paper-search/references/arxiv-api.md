# arXiv 官方 API 用法（查表版）

> 快照日期：2026-11-27。本文只做“AI 可直接查”的压缩整理；**与官方不一致时一律以官方为准**。
> 报错或遇到新字段，按下面的官方网址回查，不要凭记忆改脚本。

## 0. 官方网址（出错先点这里）

| 用途 | 网址 |
|---|---|
| API 总览、合规要求、致谢声明 | https://info.arxiv.org/help/api/index.html |
| 基础说明、调用礼貌、社区 | https://info.arxiv.org/help/api/basics.html |
| **用户手册：语法、参数、示例（最常用）** | https://info.arxiv.org/help/api/user-manual.html |
| API 使用条款 | https://info.arxiv.org/help/api/tou.html |
| arXiv 标识符与版本号规则 | https://info.arxiv.org/help/arxiv_identifier_for_services.html |
| 批量数据 / OAI-PMH | https://info.arxiv.org/help/bulk_data.html 、 https://info.arxiv.org/help/oa/index.html |

官方要求：使用 arXiv 数据的产品应标注 “Thank you to arXiv for use of its open access interoperability.”；商业项目还需先读总览页与品牌指南。

## 1. 接口与参数

接口：`http://export.arxiv.org/api/query`（本 skill 脚本默认用同样路径的 https，已实测可用），GET 或 POST 均可。

| 参数 | 默认值 | 说明 |
|---|---|---|
| `search_query` | 无 | 搜索表达式 |
| `id_list` | 无 | 逗号分隔的 arXiv id；查具体论文/版本时**优先用它**，不要写 `id:xxx` |
| `start` | `0` | **0 起**的起始索引：本次从第几条结果开始返回 |
| `max_results` | `10` | 本次返回条数；上限 30000，但必须按 **≤2000 一片**分片；超过 1000 条建议细化查询；超大规模用 OAI-PMH |
| `sortBy` | `relevance` | `relevance` / `lastUpdatedDate` / `submittedDate` |
| `sortOrder` | 降序 | `ascending` / `descending` |

`search_query` 和 `id_list` 同时给时：返回“在 id_list 里且匹配 search_query”的论文（id_list 当过滤器）。

## 2. `search_query` 语法

### 2.1 字段前缀

| 前缀 | 含义 | 例子 |
|---|---|---|
| `ti` | 标题 | `ti:"Attention Is All You Need"` |
| `au` | 作者 | `au:del_maestro` |
| `abs` | 摘要 | `abs:transformer` |
| `co` | 评论 | `co:23 pages` |
| `jr` | 期刊引用 | `jr:Nature` |
| `cat` | 学科类别 | `cat:cs.CL` |
| `rn` | 报告号 | `rn:xyz` |
| `id` | arXiv id | 一般改用 `id_list` |
| `all` | 以上所有字段一起搜 | `all:electron` |

### 2.2 布尔运算符与分组

只有三个：`AND`、`OR`、`ANDNOT`（官方写法是 ANDNOT，不是 `NOT`）。

官方示例：

```text
search_query=all:electron
search_query=all:electron+AND+all:proton
search_query=au:del_maestro+AND+ti:checkerboard
search_query=au:del_maestro+ANDNOT+ti:checkerboard
search_query=au:del_maestro+ANDNOT+(ti:checkerboard+OR+ti:Pyrochlore)
```

### 2.3 URL 编码

| 字符 | 编码 | 用途 |
|---|---|---|
| `(` `)` | `%28` `%29` | 布尔分组、决定优先级 |
| `"` | `%22` | 多词短语 |
| 空格 | `+` | 连接多个词/字段 |

**本 skill 的做法**：把原始查询字符串交给 `requests` 的 `params` 参数，由 requests 编码一次。不要先手工 `quote()` 再交给 requests——历史上就因为双重编码出过 bug（`refactor/v3` 的 `065ac9d` 修过这个问题）。用 `--dry-run` 可以看到最终 URL。

### 2.4 日期过滤

官方格式：`submittedDate:[YYYYMMDDTTTT TO YYYYMMDDTTTT]`，`TTTT` 是 GMT 的 24 小时时分。

```text
submittedDate:[202301010600+TO+202401010600]
```

常见坑：只写 8 位 `20250101` 不是官方完整写法；本 skill 统一补成 `202501010000` / `202512312359`。旧项目 `Arxiv-Paper-Collector` 的 `src/api_client.py:44-47` 就漏过 `0000` 后缀。

## 3. 分段取结果（start + max_results）

**arXiv API 没有 `page` 参数**。官方把分段取结果叫 "paging"，靠的是 `start`（0 起索引）+ `max_results`（本次条数）两个参数，不要去找 `page=2` 这种写法。连续取三段就是：

```text
...&start=0&max_results=10   -> 第 1-10 条
...&start=10&max_results=10  -> 第 11-20 条
...&start=20&max_results=10  -> 第 21-30 条
```

本 skill 的 `--page-size` = 每次请求的 `max_results`，`--pages` = 连续发几次请求，`--start` = 起始索引，`--max` = 总条数上限。这些都是**客户端自己的循环控制**，不是 API 参数；脚本每次请求打印一行 `start=... got=...` 进度，只把结果写进候选清单，**不写台账**（台账在初筛时才登记）。

## 4. 返回内容（Atom 1.0）

每个 `<entry>` 是一篇论文（错误也会以一个 entry 返回，要靠 id 是否存在来甄别）。可用字段：

| 元素 | 说明 |
|---|---|
| `<title>` | 标题 |
| `<id>` | `http://arxiv.org/abs/...` |
| `<published>` | v1 提交时间 |
| `<updated>` | 当前版本提交时间 |
| `<summary>` | 摘要 |
| `<author>/<name>` | 作者，可多个 |
| `<link>` | `rel=alternate` 摘要页；`title=pdf` 的 PDF 链接；`title=doi` 的 DOI |
| `<category>` | 类别，可多个 |
| `<arxiv:primary_category>` | 主类别 |
| `<arxiv:comment>` / `<arxiv:journal_ref>` / `<arxiv:doi>` | 补充信息 |

`arxiv_id` 从 `<id>` 尾部取；PDF 链接优先取 `<link type="application/pdf">`，没有时按 id 拼 `https://arxiv.org/pdf/<id>.pdf`。

## 5. 礼貌调用与限制的真实范围

官方明确要求：`export.arxiv.org/api/query` 搜索接口连续调用之间加 **3 秒延迟**；同一个查询一天内结果不变，**应缓存**，不必重复请求。本 skill 搜索阶段的 `--rate-limit` 默认 3 秒，台账兼做缓存与去重。

**PDF 下载不是 API 调用**：`download_pdfs.py` 访问 `arxiv.org/pdf/<id>`，不经过 API 端点，不受上面那条 3 秒硬性限制约束；脚本仍默认每篇等 3 秒（礼貌，可用 `--rate-limit 0` 关闭）。

若 curl / requests 被限流或代理异常，用 `--downloader browser` 切到系统浏览器打开 PDF、从 Edge 缓存复制出文件，作为兜底通道（实测约 0.6 MB/s，比 curl+代理慢，但访问行为更接近真人）。三种后端用 `--downloader` 或环境变量 `ARXIV_DOWNLOADER` 切换，详见 `SKILL.md` 的“下载后端”小节。

## 6. 正反例

**对**：多词标题加引号，交给脚本编码。

```bash
python scripts/search_arxiv.py --title "Attention Is All You Need" --max 5 --dry-run
```

**错**：把整句话塞进 `--keywords` 当普通关键词，结果变成“每个词都要同时命中标题或摘要”，不是精确标题。

```bash
python scripts/search_arxiv.py --keywords "Attention Is All You Need" --max 5
```

**对**：排除词用脚本的 `--exclude`（内部生成官方 `ANDNOT`）。

```bash
python scripts/search_arxiv.py --keywords "reinforcement" --exclude "survey" --max 5
```

**错**：自己拼 `NOT` 或先编码再传给脚本。官方没有 `NOT`，双重编码会返回空结果。

```text
search_query=all:reinforcement+NOT+all:survey      # 官方不支持
search_query=ti:%22attention%22                    # 再经 requests 编码会变成双重编码
```
