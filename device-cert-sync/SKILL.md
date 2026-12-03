---
name: device-cert-sync
description: 设备校准证书的 AI 归档与本地/NAS 双向同步。对「未归档PDF」里的证书 PDF 用多模态大模型逐页提取字段（图片输入），与仪器设备一览表 Excel 匹配出「编号」，按「类别/设备/发布日期YYMMDD」目录树归档改名，回填台账（证书编号+四个日期，按编号定位行），并在本地树与 NAS 共享盘之间做支持增/删/改/改名识别的断点续传同步。This skill should be used when 用户提到：设备证书归档、证书PDF改名、仪器设备一览表回填、校准证书提取、未归档PDF、设备证书同步NAS、证书台账匹配。关键词：设备证书、一览表、归档、NAS 同步、证书编号、校准日期。
agent_created: true
---

# device-cert-sync：设备证书 AI 归档 + 本地/NAS 同步

## 它解决什么

人工把新校准证书 PDF 丢进「未归档PDF」→ AI 提取字段 → 匹配台账拿到「编号」→
改名归档到 `类别/设备/发布日期YYMMDD/` → 回填台账 → 本地与 NAS 双向同步。
支持本地任意增删改（含改名），删除有回收站缓冲，台账有历史快照。

本 skill **自包含**：全部脚本在 `scripts/`，拿到手即可用，不依赖仓库里其他内容。

## 用户说「把 A 同步到 B」时，先判断是哪一种

这句话至少有三种含义，选错就白干一轮。**动手前先把你的判断说给用户听，让他有机会纠正**：

> 「我理解你要的是把文件搬过去，不碰台账、也不跑 AI。对吗？」

| 用户实际想要 | 该跑什么 | 怎么判断 |
|---|---|---|
| 让 B 和 A 一样，**并且**新证书要归档进台账 | `sync_all.py` | 默认就是这种；没特别说明时选它 |
| 只搬文件，不碰台账、不跑 AI | `sync_all.py --no-ai` | 用户说了「只同步」「先别动台账」「别跑模型」 |
| 任意两个目录对拷，跟本 skill 的台账无关 | `fast-file-sync` skill | A 或 B 不是配置里的 `local_tree` / `nas_root` |

**为什么默认选 `sync_all.py`**：`sync_engine.py push` 只搬文件，收件箱里的新 PDF 不会被提取、
不会被归档改名、台账也不会回填。用户说「同步」的时候通常默认这些会顺带做掉，只跑 push 会留下
「文件到了、证书没进台账」的半成品——这比没跑更麻烦，因为文件时间戳已经变新，事后很难看出漏了哪几份。

**第三类不要硬凑**：`sync_engine.py` 的路径来自 `settings.yaml`，没有命令行参数可以临时换目录。
「同步到任意位置」不属于本 skill 的能力范围，不要为了完成一次任务去改 `settings.yaml` 的
`local_tree` / `nas_root`——那会让后续每一轮的台账、回收站、清单都跟着跑到别处去。

## 首次使用（4 步）

1. **装依赖**：Python 3.10+，`pip install openpyxl pyyaml requests pymupdf`
2. **写配置**：把 `scripts/settings.example.yaml` 复制为 `scripts/settings.yaml`，
   改 4 个必填项：`local_tree`（本地树）、`nas_root`（NAS 树）、`endpoint`（多模态模型端点）、`model`。
   `settings.yaml` 是本机的私密配置，不随包发送；真实端点只写这里，绝不写进 `settings.example.yaml`。
3. **生成归档映射**：在 `scripts/` 下运行 `python build_mapping.py`，产出 `device_mapping.yaml`。
   这个文件不随包发送，首次必须生成；缺它时 `03_output.py` 会给出明确提示。
4. **初始化与建基线**：在 `scripts/` 下依次运行
   ```
   python init_nas.py                    # 上载本地树到 NAS，可断点续传
   python sync_engine.py push --refresh  # 建立基线清单（首趟全量，之后增量）
   ```

之后日常只需双击 `scripts/sync.bat` 或运行 `python scripts/sync_all.py`。

## 配置怎么改（哪些该改，哪些别为一次任务改）

详见 `references/使用说明.md`。`settings.yaml` 的字段分两类，处理方式完全不同：

| 字段 | 什么时候改 | 说明 |
|---|---|---|
| `col_number`、`col_name`、`col_cert` 等 7 个列名 | 换单位、表头变了 | 按表头原文写，中间有空格也照抄 |
| `ledger_sheet`、`ledger_header_row` | 台账格式变了 | 第 1 行是大标题就填 2 |
| `endpoint`、`model`、`thinking` | 换模型或换服务器 | 端点必须支持图片输入（image_url） |
| `trash_keep_days`、`history_recent_days` | 调整保留策略 | 随时可改，下次运行生效 |
| `local_tree`、`nas_root` | **位置真的变了才改** | 见下 |

`local_tree` / `nas_root` 是长期位置，一改，台账、回收站、清单、归档树全都跟着走。
**只是这一次想搬到别处**，别动它——用 `fast-file-sync` 搬，本 skill 的配置保持原样。

另外三个文件：
- `category_codes.yaml`：设备类型代码 → 类别文件夹（改完重跑 `build_mapping.py`）
- `device_mapping.yaml`：由 `build_mapping.py` 生成，不手改、不随包发送
- `settings.yaml`：本机私密配置（真实端点与路径），不随包发送

## 跑得快是怎么做到的（不需要改系统设置）

`sync_all.py` 全程**只起一个 Python 进程**，按需加载子脚本：

- 收件箱为空时不导入 `pymupdf` / `openpyxl`，空跑一轮只做两次目录扫描
- 有 PDF 时才加载 01/02/03，`openpyxl`（近 400 个模块文件）整轮只导入一次
- 某步失败立即中止并返回非 0，不会带着半截状态往下跑
- **扫描是并发目录枚举**（`os.scandir` + 16 线程递归）：跨 SMB 扫 NAS 全树
  （15,650 文件 / 5,590 目录）从串行的 424 秒降到 **9 秒**。慢的从来不是数据量，
  是「问一次等一次」；目录枚举在 Windows 上自带每个文件的大小/修改时间，不产生额外往返

不需要让接收者去关杀毒软件或加白名单——那种做法换台机器就失效。想核实耗时，
直接看每轮末尾的「全部完成，用时 X 分钟」。

## 设计要点（为什么这么做）

- **图片输入**：模型看的是 PDF 渲染页（150dpi JPEG），不是文本层
- **到期日期代码算**：发布日期+有效期−1天，月末钳位，不交给模型
- **匹配按编号定位行**：不按模型给的行号写 Excel，人工编辑过表格也不会写错行
- **同步以清单为参照系**：路径+大小+SHA256；改名=旧路径消失+新路径哈希相同，直接改名不进回收站
- **收件箱允许子文件夹**：人工可在 `未归档PDF/` 下按类别分堆（如 `胶凝/`），递归扫描，子目录里的 PDF 一样处理；归档时只用文件名，不会把子目录带进类别树
- **收件箱绝不清空**：归档成功才移出；未匹配/多候选原地保留等人工
- **只处理当下收件箱里的 PDF**：旧匹配记录不会在下一份新证书到来时覆盖人工改过的台账
- **断点身份=文件名+大小+修改时间**：同名 PDF 被换掉会重新提取，不会误跳过
- **删除进回收站**（默认 30 天），台账覆盖前自动快照（近 90 天全留，更早同月留一版）
- **同步失败不更新清单**：下次重跑继续；本地未推改动被 NAS 覆盖前先送本地回收站；`~$` Office 锁文件不进 NAS
- **覆盖不留空**：同名归档被新证书覆盖前旧版进本地回收站；本地修改推 NAS 前 NAS 旧版进回收站
- **`_sync` 永不上 NAS**：清单、回收站、台账历史只属于本地这一侧。`init_nas.py` 的 robocopy
  与 Python 回退两条路径都按 `config.is_meta()` 统一排除（早先 robocopy 只排除 `~$` 锁文件，
  会把本地清单一起搬到 NAS，读到错误的一侧状态）
- **单进程顺序执行**：五步共用一个 Python 解释器，依赖只导入一次（详见上一节）

## 目录约定

路径（`local_tree` / `nas_root`）在 `settings.yaml` 里填；目录名常量（`_sync`、`回收站`、
`台账历史`）在 `config.py` 里改。

```
本地树/
├── 武汉岩联仪器设备一览表-最新.xlsx   ← 行政一眼看到的
├── 未归档PDF/                        ← 人工入口
├── 1.管道检测/ … 16.消防设备/         ← 归档树
└── _sync/                            ← 清单、回收站、台账历史（勿手改）
```

## 中间产物自动清理（不需要人记着删）

跑批会临时产生证书渲染图片和逐份记录，这些都留在 `scripts/out/`。**程序自己在每轮结束时收尾**，
不管的话几个月就能攒出几百 MB，没人敢动。规则：

| 产物 | 什么时候清 | 例外 |
|---|---|---|
| `out/pages/<证书>/*.jpg` | 该份提取成功后**当场删**；每轮结束再扫一遍，把历次遗留的全删掉 | 提取失败的那份保留（记录里 `pages_kept` 写着位置），便于对照模型看到了什么 |
| `out/01_extract.jsonl`、`out/02_match.jsonl` | 每轮结束收敛成「每个文件只留最新一条」，并丢掉已不在收件箱的记录 | 记录永不整份删除，续传靠它 |
| 本地树里 `武汉岩联仪器设备一览表-<日期>.xlsx` 及 `-未回填` 版 | 新版写出后，删掉**非本次**的旧日期副本（每对约 1.1 MB，还会被 push 到 NAS） | 台账原件 `-最新.xlsx`、`_sync/台账历史` 不参与清理，那才是长期记录 |

所以正常跑完，`out/pages/` 是**空的**，两个 JSONL 的行数不超过收件箱 PDF 份数，
本地树根目录只有**当天**那一对日期副本。NAS 上的旧副本由 push 同步删除（进 NAS 回收站，可恢复）。
排查时想看图片，加 `--keep-pages`（`python 01_extract.py --keep-pages`），跑完手动看一眼再删。

## 发包前清理（发给别人之前必做）

随包保留：`SKILL.md`、`references/`、`scripts/` 下全部 `.py`、`prompts/`、
`settings.example.yaml`（端点保持占位）、`category_codes.yaml`、`sync.bat`。

不要随包发送（都是本机运行产生的私密文件或临时文件）：
- `scripts/settings.yaml`：含本机路径和真实模型端点，接收者从模板自行复制
- `scripts/device_mapping.yaml`：含本机台账与目录结构，接收者首次运行 `build_mapping.py` 生成
- `scripts/out/`：本机的续传记录（`01_extract.jsonl`、`02_match.jsonl`），图片已由程序自动清空
- 任何 `.xlsx` / `.pdf` / `.jpg` / `.jsonl` 台账或证书样本

## 依赖

Python 3.10+；`openpyxl`、`pyyaml`、`requests`、`pymupdf`；一个 OpenAI 兼容的多模态端点（配置在 config.py）。

## 大批量初始上载

初始上载/大目录复制**优先复用同库的 `fast-file-sync` skill**（robocopy /MT:32 多线程，含三种介质 profile 与三层校验）：

```
powershell -ExecutionPolicy Bypass -File <skills>/fast-file-sync/scripts/fast_copy.ps1 ^
    -Source <本地树> -Destination <NAS树> -Profile nas
```

管线内 `init_nas.py` 已内置同样逻辑：本机有 robocopy 就走 /MT:32，无 robocopy 回退 Python 单线程断点续传；
两条路径都按同一份 `config.is_meta()` 跳过 `_sync`（清单/回收站/台账历史）与 `~$` 锁文件。
日常增量同步不走 robocopy（需要改名识别与回收站语义），走本 skill 的 sync_engine.py。
