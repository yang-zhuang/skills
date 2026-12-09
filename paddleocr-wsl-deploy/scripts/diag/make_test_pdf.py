"""生成多页测试 PDF（同一张真实文档重复 N 页）。"""

import io
import os
import sys
import urllib.request

from PIL import Image

URL = "https://paddle-model-ecology.bj.bcebos.com/paddlex/imgs/demo_image/paddleocr_vl_demo.png"

n = int(sys.argv[1]) if len(sys.argv) > 1 else 4
out = sys.argv[2] if len(sys.argv) > 2 else fos.path.expanduser("~/test{n}p.pdf")

data = urllib.request.urlopen(URL, timeout=90).read()
img = Image.open(io.BytesIO(data)).convert("RGB")
img.save(out, save_all=True, append_images=[img] * (n - 1))
print(f"saved {out} with {n} pages, size={img.size}")
