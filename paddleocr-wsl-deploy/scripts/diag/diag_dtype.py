"""Report the dtype of loaded model parameters.

0.9B params in fp32 ~= 3.6GB, in bf16 ~= 1.8GB. On a 6GB card that
difference decides whether the model fits at all.
"""

import sys
from pathlib import Path

import paddle

from paddleocr import PaddleOCRVL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _versions import PIPELINE_VERSION  # noqa: E402

paddle.set_device("gpu:0")

print(f"[info] global device={paddle.device.get_device()}")

p = PaddleOCRVL(pipeline_version=PIPELINE_VERSION, device="gpu:0", vl_rec_max_concurrency=1)

inner = p.paddlex_pipeline
vl = inner.vl_rec_model
model = vl.infer

counts = {}
total_params = 0
for _name, param in model.named_parameters():
    dtype = str(param.dtype)
    counts[dtype] = counts.get(dtype, 0) + 1
    total_params += 1

print(f"[info] param count={total_params} dtype histogram={counts}")

for name, param in model.named_parameters():
    if "embed_tokens" in name:
        print(f"[info] {name}: dtype={param.dtype} shape={param.shape} place={param.place}")

print(f"[info] vram_allocated={paddle.device.cuda.memory_allocated() / 1024**2:.0f}MiB")
print(f"[info] vram_reserved={paddle.device.cuda.max_memory_reserved() / 1024**2:.0f}MiB")
p.close()
print("[done]")
