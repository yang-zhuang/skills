# 取源：论文 PDF 从哪来、怎么确认拿对了

> **谁读**：编排器在第 0 步读（`state.json` 还不存在、`unpack_pdf` 还没跑的时候）。
> 五个角色（classify / selector / draft / evaluator / reviser）**不读本文件**——他们拿到的是 `input/` 里已经验收过的材料。

流水线从 `unpack_pdf.py <source.pdf>` 开始，但"source.pdf 从哪来"以前完全没写。这一页补的就是这段。

## 1. 先判属于哪种输入

| 用户给的是 | 做法 |
|---|---|
| 本地 PDF 路径 | 跳到 §4 验收，`unpack_pdf` 直接吃 |
| arXiv 链接 / ID / 标题 | §2 下载（标题要先换成 ID） |
| 标题，没有链接 | 先用 `arxiv-paper-search` 搜到 ID，再回来走 §2。**不要凭记忆拼 ID** |
| OpenReview / 会议官网 / 出版社 | §2 直链模式。出版社 PDF 要登录或订阅时，请用户自己下载后给路径 |
| 正文只有 HTML 版 | 不能替代 PDF。页码溯源是硬契约，HTML 没有页码 |

## 2. 下载：一条命令

```bash
# 默认取最新版
python scripts/fetch_pdf.py 2406.06484 runs/task-008/input/source.pdf

# 指定版本（比如要复现别人稿子里的页码）
python scripts/fetch_pdf.py 2406.06484v3 runs/task-008/input/source.pdf

# 只查版本，不下载
python scripts/fetch_pdf.py --list 2406.06484

# 非 arXiv 直链
python scripts/fetch_pdf.py https://openreview.net/pdf?id=xxxx runs/task-008/input/source.pdf
```

脚本吃这些写法：`2406.06484`、`2406.06484v3`、`https://arxiv.org/abs/2406.06484v3`、`https://arxiv.org/pdf/2406.06484`、`arxiv.org/pdf/2406.06484v3.pdf`。

**注意**：`unpack_pdf.py` 会把 source.pdf 复制进 `input/`，所以下载路径随便放都行，但建议直接下到 `runs/<task_id>/input/source.pdf`，少一次复制。

## 3. 版本：唯一能让整篇稿子页码作废的东西

同一篇 arXiv 有多个版本，**页码、附录编号、甚至章节顺序都会变**。

真实事故（2026-12-03）：task-007 的 DeltaNet 粗读用的是 **v6（25 页）**；task-008 做精讲时手工要了 **v3（28 页）**，因为只有 v3 的附录 A 有完整的 WY 归纳证明。两份稿子里的 `(p.19)` 指向的不是同一页，交叉引用必须换算。

规则：

- **版本只认 `vN`**，不认文件名、不认下载日期、不认 sha256（见 §5）。
- 指定旧版时，脚本会打印 `[注意] 指定 v3，而 arXiv 最新是 v6`。**这句警告要抄进 `meta.json` 的 `depth_reason` 或 `type_rationale`**，否则下一个人不知道你为什么不取最新版。
- 稿子里引用别处的页码时，写成 `(p.19, v3)` 这种带版本的形式，别只写页码。

## 4. 通道：本机实测（2026-12-04，同一篇 439KB 的 PDF）

| 通道 | 实测速度 | 439KB 耗时 | 说明 |
|---|---|---|---|
| **curl + 用户代理 `127.0.0.1:7897`** | **530–695 KB/s** | **0.83 s** | 最快。脚本默认自动探测到这个端口 |
| curl + WorkBuddy 注入的 `56835` | 56.6 KB/s | 7.77 s | 环境变量里的代理，慢 9 倍 |
| curl 强制直连 `--noproxy '*'` | 29–110 KB/s | 4–15 s | 波动大，最慢 |
| `browser`（开浏览器从 Edge 缓存复制） | ~0.6 MB/s | — | 兜底，见 `arxiv-paper-search` |
| `requests` + 同一代理 | 0.03 MB/s | — | 库+代理 CONNECT 隧道的固有毛病，别用 |

**一个容易踩的坑**：Python 的 `urllib` / `requests` 会**静默读取** `HTTP_PROXY` / `HTTPS_PROXY` 环境变量。工作台会话里这个变量常被注入成一条慢隧道，于是代码"能跑但极慢"，还看不出原因。所以：

- 下载一律走**系统 curl**（Windows 10+ 自带），不用 Python 的 HTTP 栈；
- 代理选择顺序是 `--proxy` 显式指定 > **探测本地常见端口**（7897 / 7890 / 10809 / 1080）> 环境变量 > 直连；
- 速度低于 40 KB/s 且没走本地代理时，脚本会打 `[warn]` 提示换 `--proxy`。

要强制直连加 `--no-proxy`；要指定别的端口加 `--proxy http://127.0.0.1:7890`。

## 5. 验收：下载成功 ≠ 能用

脚本当场查四样，全过才返回 0：

| 检查 | 判据 | 不过说明什么 |
|---|---|---|
| 文件头 | 前 5 字节是 `%PDF-` | 下到的是 HTML 落地页或被网关改写 |
| 文件尾 | 末尾 2KB 内有 `%%EOF` | 传输被截断（只下了半截） |
| 页数 | PyMuPDF 打开后 > 0 页 | 文件损坏 |
| 文本层 | 交给 `unpack_pdf` 查（阈值 200 字符/页的一半） | 扫描版，本 skill 不支持 |

**sha256 不能当版本指纹。** 实测：同一个 `2406.06484v3` 两次下载，字节数（439,743）、页数（28）、逐页文本、PDF 元数据全部一致，**sha256 却不同**（`6c4af243…` vs `af6911d4…`）。推断是 arXiv 侧重新出过文件。所以：

- 版本 → 只信 `vN`；
- sha256 → 只用于回答"`unpack` 进去的就是这次下的这份吗"，写进 `meta.json` 备查，别拿来判断版本。

## 6. 失败对照表

| 症状 | 真正原因 | 处理 |
|---|---|---|
| `schannel: failed to receive handshake` | Windows schannel TLS 栈与 arXiv 握手失败（DESIGN v1.4 首次记录） | 换 `export.arxiv.org` 镜像（脚本已自动降级），或走代理 |
| HTTP 403 | 没带 User-Agent，被当爬虫 | 脚本固定带 UA；自己 curl 时加 `-A` |
| 下下来打不开、看到 HTML | 拿到的是 abs 落地页或登录页 | 查 `Content-Type`；从 abs 页找真正的 `/pdf/` 链接 |
| `%%EOF` 缺失 | 传了一半 | 重下；先 `--no-proxy` 再换 `--proxy` |
| 0 字节 / 极慢 | 通道选错（环境变量里的慢代理） | `--proxy http://127.0.0.1:7897` |
| 能下但 `unpack_pdf` 报"扫描版" | 老论文是扫描件 | 换 arXiv 的 LaTeX 源重编译，或找有文本层的版本；实在没有再找用户 |
| 页数比预期少/多 | 版本不对 | `--list` 查版本，`--version vN` 指定 |

## 7. 必须写进 `meta.json` 的四个字段

下载成功后脚本会直接打印这四行，照抄进 `runs/<task_id>/meta.json`：

```json
"arxiv_id": "2406.06484",
"arxiv_version": "v3",
"source_url": "https://arxiv.org/pdf/2406.06484v3",
"pdf_sha256": "6c4af24367d769dba24942512eea9a2f75c4526f2ba0a0d95066b7923967b4bc"
```

`unpack_pdf.py` 自己写的 `pdf_sha256` 是**实际拆页那份**的哈希；两者不一致就说明 unpack 吃错了文件。非 arXiv 来源把 `arxiv_id` / `arxiv_version` 留空，`source_url` 写实际直链。

## 8. 不要做的事

- **不猜 arXiv ID**。看着像 `2406.xxxxx` 就填，下到的是另一篇论文，后面全错。
- **不拿 abs 页面当 PDF**。`/abs/` 是摘要页，`/pdf/` 才是正文。
- **不用 HTML 版替代 PDF**（ar5iv、alphaxiv 等）。页码对不上，`(p.19)` 全部失效，而页码溯源是本 skill 两档都要查的硬契约。
- **不为"让它跑起来"手改 `meta.json` 的版本字段**。版本是事实，不是开关。
- **不在下载失败时改用摘要 + 联网搜索硬写稿**。素材不够就停下报告，这是方针铁律。
