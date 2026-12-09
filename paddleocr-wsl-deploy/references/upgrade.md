# 升级指南（PaddleOCR 包 / 模型升级后如何适配）

> 设计目标：**PaddleOCR 发新版时，改 1 个文件 + 跑 2 条命令就能验证，不用翻文档。**
>
> 当前版本快照见 `reference/official_docs_and_upgrade.md`。

---

## 1. 升级只做这三步

```bash
# ① 改版本配置（唯一真相源）
vim config/versions.env

# ② 自检：装的 / 下载的 / 服务起的，是否与配置一致
python scripts/diag/check_env.py

# ③ 端到端实跑验证
bash scripts/diag/verify_deploy.sh
```

**②③ 都必须绿，才算升级完成。** 只看"pip 没报错"不算。

---

## 2. `config/versions.env` 每个字段怎么改

| 字段 | 什么时候改 | 怎么确认该填什么 |
|---|---|---|
| `PADDLEOCR_PKG_RANGE` | PaddleOCR 发包 | `pip index versions paddleocr`，或看 PyPI 页面 |
| `PADDLE_GPU_VERSION` | PaddlePaddle 发版 | 官方 cu126 索引目录里的版本号 |
| `PADDLE_GPU_INDEX` | 换 CUDA 版本 | 与 Windows 驱动匹配（如驱动支持 CUDA 12.6 → cu126） |
| `PYTHON_VERSION` | PaddleOCR 放宽/收紧支持范围 | 包元数据的 `Requires-Python` |
| `PADDLEOCR_PIPELINE_VERSION` | 新版 pipeline（v1.8 → v2.0） | 见下方「探测可用版本」 |
| `PADDLEOCR_VL_MODEL` | 换模型（0.9B → 更大） | `ls ~/.paddlex/official_models/` |
| `VLLM_HF_MODEL` | 换 HF 仓库 | HuggingFace 上 `PaddlePaddle/*` 系列 |
| `VLLM_SERVED_NAME` | 模型名变了 | PaddleOCR 客户端请求的名字（404 时会打印） |
| `VLLM_GPU_UTIL` 等 | 换显卡 | 按显存调，见 `troubleshooting/04-vllm-startup.md` §坑6 |

### 探测可用 pipeline 版本

```bash
source ~/venvs/paddleocr/bin/activate
python -c "from paddleocr._constants import _AVAILABLE_PIPELINE_VERSIONS as v; print(v)"
```

**预期**：`['v1', 'v1.5', 'v1.6', 'v1.8']`

`ocr_vllm.py` 在 `PADDLEOCR_PIPELINE_VERSION` 未设置时会回退到**探测到的最新版本**，
所以不填也能跑，但**建议显式填**，避免自动跳版本导致输出格式突变。

### 探测已下载的模型

```bash
ls -la ~/.paddlex/official_models/ | grep PaddleOCR
du -sh ~/.paddlex/official_models/PaddleOCR-VL-*
```

**预期**：`PaddleOCR-VL-1.8`（约 1.92GB）

### 探测 vLLM 实际注册的模型名

```bash
curl -s http://127.0.0.1:8118/v1/models \
  | python -c "import sys,json;print([m['id'] for m in json.load(sys.stdin)['data']])"
```

`ocr_vllm.py` 会先查这个接口再决定请求名，所以服务端起什么名字都能适配。

---

## 3. 升级后必须回归的 6 项

`verify_deploy.sh` 已包含前 5 项；第 6 项需人工确认输出质量。

| # | 检查 | 通过标准 |
|---|---|---|
| 1 | `paddle.device.is_compiled_with_cuda()` | `True` |
| 2 | `paddle.device.get_device()` | `gpu:0` |
| 3 | 模型权重能加载 | 日志出现 `All model checkpoint weights were used` |
| 4 | 版面模型输出框数 | 官方 demo 图 **31 个框**（换模型/换版本会变，记录新值） |
| 5 | 端到端输出 | `.md` 非零字节 + `imgs/` 下有真实 jpg |
| 6 | **人工核对内容** | 标题层级正确、正文顺序正确、无重复段落 |

**第 4 项特别注意**：31 这个数字是 `PP-DocLayoutV4` 在当前版本的实测值。
换成 V5 或改阈值后会变，**升级后重新记录，并更新 `SKILL.md` 的验收基线**。

---

## 4. 私有 API 变更风险表

以下 API 不在 PaddleOCR 公开文档里，升级后**可能改名或改签名**。脚本已加保护，但升级后建议主动核一遍。

| API | 用在 | 变了的症状 | 应对 |
|---|---|---|---|
| `pipeline.paddlex_pipeline.restructure_pages` | `ocr_vllm.py` 跨页合并 | `AttributeError` | 脚本降级为逐页输出；手动核对新签名 |
| `inner.crop_by_boxes` | `ocr_document_gpu.py` 裁剪 | `AttributeError` | 回退到矩形裁剪（质量下降） |
| `PaddleOCRVLBlock` | 两个 driver 都在用 | `ImportError` | 查 `paddlex/inference/pipelines/paddleocr_vl/result.py` 新位置 |
| `model.generate(inputs, **kwargs)` | 本地 driver | 签名变化 | 查 `paddlex/inference/models/doc_vlm/modeling/` |
| `convert_otsl_to_html` | 表格转 HTML | 输出格式变 | 查 `pipelines/paddleocr_vl/utils.py` |
| `plan_page_correction` | 形变矫正 | 参数顺序变 | 查 `components/common/page_rectify.py` |
| `render_pdf_page_to_numpy` | PDF 渲染 | 签名变 | 查 `inference/utils/pdf_rendering.py` |

**通用排查法**：任何 `ImportError` / `AttributeError`，先用这条定位

```bash
python -c "import paddlex, os; print(os.path.dirname(paddlex.__file__))"
# 然后在那个目录下 grep 函数名
grep -rn "def restructure_pages" <paddlex_dir>
```

---

## 5. 升级后性能基线会变

记录新版本的耗时，与旧版对比。**当前基线**（RTX 3050 6GB，官方 demo 图 1524×1368）：

| 场景 | 旧版实测 |
|---|---|
| vLLM 后端，单页 | 9.6s |
| vLLM 后端，2 页 PDF | 19.6s（合并 16.2s） |
| 本地 driver，单页 | 82.8s |
| 本地 driver，2 页 PDF | 163.9s |
| 版面检测 | 1.63s / 31 框 |
| 单块 VLM（本地） | 2~5s |
| vLLM 服务启动 | 约 3 分钟（含下载） |

**若新版明显变慢（超 2 倍）**，先怀疑：
1. 模型换成更大参数（0.9B → 更大）
2. pipeline 版本变化导致分块策略变了（块数变多）
3. vLLM 参数没跟着调（`max_model_len` / `gpu_util`）

---

## 6. 升级踩坑记录（每次升级后追加）

### 2026-12-08：初版部署

- `paddleocr` 官方文档写 `>=3.9.0`，但 PyPI 最新只有 **3.8.0**；正文又说 3.8.0 默认用 VL-1.8。
  → 以 `>=3.8.0,<4.0.0` 为准。
- `paddlepaddle-gpu==3.2.1` 在 cu126 索引下**没有 Python 3.14 轮子**。
  → 必须用 3.12（`uv python install 3.12`）。
- vLLM 从 **0.11.1** 起原生支持 PaddleOCR-VL，**不需要官方 Docker 镜像**。
- vLLM 0.34 需要 `--trust-request-mm-kwargs`，否则 PaddleOCR 客户端 400。

---

## 7. 升级前的保底动作

```bash
# 备份当前能用的配置
cp config/versions.env config/versions.env.bak.$(date +%Y%m%d)

# 记录当前可用状态（出问题可回滚对照）
python scripts/diag/check_env.py | tee /tmp/env_before_upgrade.txt
```

**回滚方式**：把 `versions.env.bak.*` 恢复，重装对应版本即可。
vLLM venv 和 paddleocr venv 是独立的，可以只回滚其中一个。
