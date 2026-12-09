# PaddleOCR-VL-1.8 官方命令原文摘录

本文件摘录官方文档中的可运行命令，供执行时照抄。命令原文来源见 `official_docs_and_upgrade.md` 第一节；采集于 2026-12-07，对应 PaddleOCR 3.8 系列。升级时以官方最新页面为准并同步更新本文件。

## 一、安装（本地手动路径）

```bash
# 创建虚拟环境
python -m venv .venv_paddleocr
source .venv_paddleocr/bin/activate

# Ubuntu / Debian 系统依赖
sudo apt-get update
sudo apt-get install -y libgl1 libgomp1

# GPU（CUDA 12.6 源）
python -m pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/

# 或 x64 CPU
python -m pip install paddlepaddle==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/

# PaddleOCR-VL 基础包（CPU / GPU 共用）
python -m pip install -U "paddleocr[doc-parser]>=3.9.0,<4.0.0"
```

CPU 与 GPU 版 PaddlePaddle 不允许同时安装。

## 二、本地 CLI 推理

```bash
# 基本用法（默认 v1.8 产线，自动选 GPU 0，否则 CPU）
paddleocr doc_parser -i document.pdf --save_path output

# 官方 demo 图
paddleocr doc_parser -i https://paddle-model-ecology.bj.bcebos.com/paddlex/imgs/demo_image/paddleocr_vl_demo.png --save_path ./output

# 显式指定产线版本与几何矫正
paddleocr doc_parser -i page.png --pipeline_version v1.8 --use_layout_deform True

# 文档方向分类 / 文本图像矫正
paddleocr doc_parser -i page.png --use_doc_orientation_classify True --save_path ./output
paddleocr doc_parser -i page.png --use_doc_unwarping True --save_path ./output

# 关闭版面分析
paddleocr doc_parser -i page.png --use_layout_detection False --save_path ./output

# 切换到 Transformers 引擎
paddleocr doc_parser -i page.png --engine transformers --save_path ./output
```

几何矫正参数默认值：`use_layout_deform=False`、`layout_deform_conf_thresh=0.9`、`layout_deform_min_roll=2.0`、`layout_deform_min_shear=2.0`、`layout_deform_min_keystone=2.0`。

## 三、Python API 推理

```python
from pathlib import Path
from paddleocr import PaddleOCRVL

output_dir = Path("./output")
output_dir.mkdir(parents=True, exist_ok=True)

pipeline = PaddleOCRVL()   # 默认 v1.8；可传 device="cpu" / "xpu" / "dcu" / "metax_gpu"
output = pipeline.predict(
    "https://paddle-model-ecology.bj.bcebos.com/paddlex/imgs/demo_image/paddleocr_vl_demo.png"
)
for res in output:
    res.print()
    res.save_to_json(save_path=output_dir)
    res.save_to_markdown(save_path=output_dir)
    res.save_to_word(save_path=output_dir)
```

多页 PDF 与后处理（合并跨页表格、重排标题层级）：

```python
output = pipeline.predict(input="./your_pdf_file.pdf")
pages_res = list(output)

# 合并跨页表格 + 重建多级标题
output = pipeline.restructure_pages(pages_res, merge_tables=True, relevel_titles=True)

for res in output:
    res.save_to_markdown(save_path=output_dir)
    res.save_to_json(save_path=output_dir)
```

几何矫正：

```python
pipeline = PaddleOCRVL(pipeline_version="v1.8")
results = pipeline.predict("page.png", use_layout_deform=True)
```

批量推理（传目录或列表，比逐个循环快）：

```python
output = pipeline.predict("imgs")
output = pipeline.predict(["imgs/file1.png", "imgs/file2.png", "imgs/file3.png"])
```

## 四、vLLM 服务（GPU，WSL 内 Docker）

镜像仓库：`ccr-2vdh3abv-pub.cnc.bj.baidubce.com`。Docker >= 19.03，驱动支持 CUDA 12.6+。

通过 PaddleOCR 启动服务：

```bash
docker run --rm --gpus 'device=0' --network host \
    ccr-2vdh3abv-pub.cnc.bj.baidubce.com/paddlepaddle/paddleocr-genai-vllm-server:paddleocr3.8-nvidia-gpu-vllm0.19.0 \
    paddleocr genai_server --model_name PaddleOCR-VL-1.8-0.9B \
        --backend vllm --host 127.0.0.1 --port 8118
```

直接通过 vLLM 启动（加载本地模型包）：

```bash
mkdir -p models
curl -fL https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PaddleOCR-VL-1.8_infer.tar \
    | tar -xf - -C models

docker run --rm --gpus 'device=0' --network host \
    --mount "type=bind,source=$PWD/models/PaddleOCR-VL-1.8_infer,target=/model,readonly" \
    ccr-2vdh3abv-pub.cnc.bj.baidubce.com/paddlepaddle/paddleocr-genai-vllm-server:paddleocr3.8-nvidia-gpu-vllm0.19.0 \
    vllm serve /model --served-model-name PaddleOCR-VL-1.8-0.9B \
        --trust-remote-code --max-num-batched-tokens 16384 \
        --no-enable-prefix-caching --mm-processor-cache-gb 0 \
        --host 127.0.0.1 --port 8118
```

客户端调用：

```bash
curl -fsS http://127.0.0.1:8118/v1/models
paddleocr doc_parser -i document.pdf --pipeline_version v1.8 \
    --vl_rec_backend vllm-server --vl_rec_server_url http://127.0.0.1:8118/v1 \
    --save_path output
```

## 五、Transformers 识别单个区域（独立环境）

Python 3.11+：

```bash
python -m pip install "transformers[torch,vision]==5.25.0"
```

```python
import os
import torch
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor

checkpoint = os.environ.get("PADDLEOCR_VL_MODEL", "PaddlePaddle/PaddleOCR-VL-1.8")
device = "cuda" if torch.cuda.is_available() else "cpu"
dtype = torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
model = AutoModelForImageTextToText.from_pretrained(checkpoint, dtype=dtype).to(device).eval()
processor = AutoProcessor.from_pretrained(checkpoint)

messages = [{
    "role": "user",
    "content": [
        {"type": "image", "image": Image.open("test.png").convert("RGB")},
        {"type": "text", "text": "OCR:"},
    ],
}]
inputs = processor.apply_chat_template(
    messages, add_generation_prompt=True, tokenize=True, return_dict=True,
    return_tensors="pt",
    processor_kwargs={
        "images_kwargs": {
            "size": {
                "shortest_edge": processor.image_processor.size["shortest_edge"],
                "longest_edge": 1280 * 28 * 28,
            }
        },
    },
).to(device)

with torch.inference_mode():
    output = model.generate(**inputs, max_new_tokens=512)
tokens = output[0, inputs["input_ids"].shape[-1]:].tolist()
print(processor.decode(tokens, skip_special_tokens=True))
```

注意：直接用 Transformers 跑 VLM 只识别单个区域，不等同于完整 PaddleOCR-VL 流程（缺版面分析与阅读顺序）。完整文档解析请用 `paddleocr doc_parser`。

## 六、模型下载与离线

- 首次运行时 PaddleOCR-VL 自动下载官方模型，需联网并预留时间。
- 多页后处理模型包（离线 Python 环境提前下载解压，设环境变量指向含 `bundle.json` 的目录）：

```bash
# URL
https://paddle-model-ecology.bj.bcebos.com/paddlex/PaddleX3.0/doc_postprocess/PaddleOCR-VL-1.8-doc-postprocess-models.tar.gz

# 环境变量
export PADDLEX_DOC_POSTPROCESS_MODELS=/path/to/dir/containing/bundle.json
```

## 七、硬件要求速查

| 推理方式 | 要求 |
| --- | --- |
| PaddlePaddle | CC >= 7.0，CUDA >= 11.8 |
| Transformers | CC >= 7.0，CUDA >= 11.8 |
| vLLM 0.19.0 CUDA 12.9 发行版 | CC >= 7.0 |
| SGLang | 8.0 <= CC < 12.0，CUDA >= 12.6 |
| FastDeploy | 8.0 <= CC < 12.0，CUDA >= 12.6 |

x64 CPU 支持 PaddlePaddle / Transformers / PaddlePaddle+llama.cpp；不支持 vLLM / SGLang / FastDeploy。官方未给最低显存数值，仅说明 32 GB V100（CC 7.0）完成过单卡验证。
