"""PaddleOCR-VL 局域网 OCR 服务：网页 + API 双入口。

给谁用：
    - 不会写代码的同事 → 浏览器打开 http://<host>:8200 ，拖 PDF，下载 zip
    - 要接入自己系统的 → POST /api/ocr 上传，拿 task_id，GET /api/result/{id} 取结果

依赖的服务：本地 vLLM（scripts/serve/start_vllm.sh）必须已在跑，
    因为 VLM 走 HTTP 后端才能避开 Paddle 本地推理的卡死问题。

启动（在 WSL 内，paddleocr venv 激活）：
    python scripts/serve/ocr_server.py --host 0.0.0.0 --port 8200

局域网访问：
    在 Windows 侧 ipconfig 查 WSL 的 IP（或 wsl hostname -I），
    同事浏览器打开 http://<WSL_IP>:8200
    注意 Windows 防火墙需放行该端口。
"""

import argparse
import io
import json
import os
import shutil
import sys
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import paddle

paddle.set_device("gpu:0")

# ---- 依赖检查放在导入 paddleocr 之前，给出明确提示 ----
try:
    from fastapi import FastAPI, File, Form, HTTPException, UploadFile
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
except ImportError:  # pragma: no cover
    print("[FAIL] 缺少 fastapi/uvicorn，请先安装：")
    print("       pip install fastapi uvicorn python-multipart")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _versions import (  # noqa: E402
    CLIENT_CONCURRENCY,
    PIPELINE_VERSION,
    resolve_served_name,
    vllm_server_url,
)

from paddleocr import PaddleOCRVL  # noqa: E402

MAX_UPLOAD_MB = 200
JOB_ROOT = Path(os.environ.get("OCR_JOB_DIR", "/tmp/paddleocr_jobs"))
JOB_ROOT.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="PaddleOCR-VL", description="PDF/扫描件 → Markdown + 图片")

# 单卡串行：同一时刻只跑一个 OCR 任务，避免 6GB 显存被打爆
_EXECUTOR = ThreadPoolExecutor(max_workers=1)
_JOBS = {}
_JOBS_LOCK = threading.Lock()
_PIPELINE = None
_PIPELINE_LOCK = threading.Lock()


def get_pipeline():
    """懒加载并复用 pipeline（加载约 2~3 秒，不要每次请求都建）。"""
    global _PIPELINE
    with _PIPELINE_LOCK:
        if _PIPELINE is None:
            server = vllm_server_url()
            served = resolve_served_name(server)
            print(f"[info] building pipeline: {server} model={served}", flush=True)
            _PIPELINE = PaddleOCRVL(
                pipeline_version=PIPELINE_VERSION,
                device="gpu:0",
                vl_rec_backend="vllm-server",
                vl_rec_server_url=server,
                vl_rec_api_model_name=served,
                vl_rec_max_concurrency=CLIENT_CONCURRENCY,
            )
        return _PIPELINE


def set_job(job_id, **fields):
    with _JOBS_LOCK:
        job = _JOBS.setdefault(job_id, {})
        job.update(fields)
        job["updated_at"] = time.time()
        return dict(job)


def get_job(job_id):
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        return dict(job) if job else None


def load_pages(source, max_render_pixels=2000000):
    """把 PDF/图片转成 RGB numpy 数组列表。

    必须自己渲染 PDF：pipeline.predict 直接吃 PDF 路径会返回 0 页
    （实测 pages=0、zip 22 字节空包）。
    """
    import numpy as np
    from PIL import Image

    src = Path(source)
    payload = src.read_bytes()
    if payload[:5] != b"%PDF-":
        return [np.array(Image.open(io.BytesIO(payload)).convert("RGB"))]

    import pypdfium2 as pdfium

    from paddlex.inference.utils.pdf_rendering import render_pdf_page_to_numpy

    doc = pdfium.PdfDocument(payload)
    pages = [
        render_pdf_page_to_numpy(doc[i], page_index=i, max_pixels=max_render_pixels)
        for i in range(len(doc))
    ]
    doc.close()
    return pages


def run_ocr_job(job_id, src_path, out_dir, options):
    """后台线程：跑完整 OCR，结果落到 out_dir，最后打包 zip。"""
    try:
        set_job(job_id, status="running", progress="加载模型")
        pipeline = get_pipeline()

        set_job(job_id, progress="渲染页面")
        images = load_pages(src_path)
        if not images:
            set_job(job_id, status="error", progress="失败", error="文件没有可解析的页面")
            return

        set_job(job_id, progress="解析文档", pages=len(images))
        pages = list(
            pipeline.predict(
                images,
                use_layout_deform=options.get("use_layout_deform", False),
            )
        )
        if not pages:
            set_job(job_id, status="error", progress="失败", error="解析返回 0 页，请检查文档")
            return

        set_job(job_id, progress="生成 Markdown", pages=len(pages))
        stem = Path(src_path).stem
        result_dir = out_dir / stem
        result_dir.mkdir(parents=True, exist_ok=True)

        if len(pages) > 1 and options.get("merge_pages", True):
            try:
                if hasattr(pipeline.paddlex_pipeline, "restructure_pages"):
                    pages = list(
                        pipeline.paddlex_pipeline.restructure_pages(
                            pages,
                            merge_tables=True,
                            relevel_titles=True,
                            concatenate_pages=True,
                            use_doc_postprocess=False,
                        )
                    )
            except Exception as exc:
                set_job(job_id, warning=f"跨页合并跳过: {type(exc).__name__}")

        for page in pages:
            page.save_to_markdown(save_path=str(result_dir))
            md = ""
            if hasattr(page, "_to_markdown"):
                md = (page._to_markdown() or {}).get("markdown_texts", "") or ""
            md_path = result_dir / f"{stem}.md"
            md_path.write_text(md, encoding="utf-8")
            # 清掉 sdk 自己命名的时间戳 md，避免重复
            for entry in result_dir.glob("*.md"):
                if entry.name != f"{stem}.md":
                    try:
                        entry.unlink()
                    except OSError:
                        pass

        zip_path = out_dir / f"{stem}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _dirs, files in os.walk(result_dir):
                for name in files:
                    full = Path(root) / name
                    zf.write(full, full.relative_to(result_dir.parent))

        set_job(
            job_id,
            status="done",
            progress="完成",
            zip=str(zip_path),
            result_dir=str(result_dir),
            elapsed=round(time.time() - _JOBS[job_id].get("started_at", time.time()), 1),
        )
    except Exception as exc:
        set_job(job_id, status="error", progress="失败", error=f"{type(exc).__name__}: {exc}")


# ----------------------------------------------------------------- 网页入口
INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>PaddleOCR-VL 文档解析</title>
<style>
 body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; max-width: 720px;
        margin: 48px auto; padding: 0 20px; color: #222; }
 h1 { font-size: 22px; }
 .drop { border: 2px dashed #bbb; border-radius: 10px; padding: 36px; text-align: center;
         color: #666; cursor: pointer; transition: .15s; }
 .drop.over { border-color: #2b7de9; background: #f2f7ff; color: #2b7de9; }
 button { margin-top: 16px; padding: 10px 22px; font-size: 15px; border: none;
          border-radius: 6px; background: #2b7de9; color: #fff; cursor: pointer; }
 button:disabled { background: #aaa; cursor: not-allowed; }
 #log { margin-top: 20px; font-size: 14px; line-height: 1.7; white-space: pre-wrap; }
 .ok { color: #1a7f37; } .err { color: #cf222e; } .dim { color: #666; }
 a.dl { display: inline-block; margin-top: 12px; padding: 10px 20px;
        background: #1a7f37; color: #fff; text-decoration: none; border-radius: 6px; }
</style>
</head>
<body>
<h1>PaddleOCR-VL 文档解析</h1>
<p class="dim">支持 PDF（含扫描件）与图片，输出 Markdown + 文档内嵌图片。</p>

<div class="drop" id="drop">
  <div id="hint">点击选择文件，或把 PDF / 图片拖到这里</div>
  <input type="file" id="file" accept=".pdf,.png,.jpg,.jpeg,.bmp,.webp" hidden>
</div>

<div>
  <label><input type="checkbox" id="deform"> 矫正拍照倾斜页面（慢一些）</label>
</div>

<button id="go" disabled>开始解析</button>
<div id="log"></div>

<script>
const drop = document.getElementById('drop');
const fileInput = document.getElementById('file');
const go = document.getElementById('go');
const log = document.getElementById('log');
const hint = document.getElementById('hint');
let picked = null;

function show(msg, cls) {
  log.innerHTML = '<span class="' + (cls || '') + '">' + msg + '</span>';
}

drop.onclick = () => fileInput.click();
drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
drop.ondragleave = () => drop.classList.remove('over');
drop.ondrop = e => {
  e.preventDefault(); drop.classList.remove('over');
  if (e.dataTransfer.files.length) pick(e.dataTransfer.files[0]);
};
fileInput.onchange = () => { if (fileInput.files.length) pick(fileInput.files[0]); };

function pick(f) {
  if (f.size > 200 * 1024 * 1024) { show('文件超过 200MB', 'err'); return; }
  picked = f;
  hint.textContent = f.name + '  (' + (f.size / 1024 / 1024).toFixed(1) + ' MB)';
  go.disabled = false;
  show('', '');
}

go.onclick = async () => {
  if (!picked) return;
  go.disabled = true;
  show('上传中…', 'dim');
  const form = new FormData();
  form.append('file', picked);
  form.append('use_layout_deform', document.getElementById('deform').checked ? 'true' : 'false');

  let jobId;
  try {
    const r = await fetch('/api/ocr', { method: 'POST', body: form });
    if (!r.ok) throw new Error(await r.text());
    jobId = (await r.json()).job_id;
  } catch (e) { show('提交失败: ' + e.message, 'err'); go.disabled = false; return; }

  while (true) {
    await new Promise(r => setTimeout(r, 1500));
    const s = await (await fetch('/api/status/' + jobId)).json();
    if (s.status === 'running') { show(s.progress + '…', 'dim'); continue; }
    if (s.status === 'error') { show('失败: ' + s.error, 'err'); go.disabled = false; return; }
    if (s.status === 'done') {
      show('完成，用时 ' + s.elapsed + ' 秒，共 ' + s.pages + ' 页', 'ok');
      const a = document.createElement('a');
      a.className = 'dl'; a.href = '/api/download/' + jobId;
      a.textContent = '下载结果 zip';
      log.appendChild(document.createElement('br'));
      log.appendChild(a);
      go.disabled = false;
      return;
    }
  }
};
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index():
    return INDEX_HTML


# ------------------------------------------------------------------ API 入口
@app.post("/api/ocr")
async def api_ocr(
    file: UploadFile = File(...),
    use_layout_deform: str = Form("false"),
):
    """上传文档，返回 job_id。客户端轮询 /api/status/{job_id}。"""
    name = file.filename or "upload"
    suffix = Path(name).suffix.lower()
    if suffix not in (".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".webp"):
        raise HTTPException(400, f"不支持的文件类型: {suffix}")

    job_id = uuid.uuid4().hex[:12]
    job_dir = JOB_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    src_path = job_dir / name

    size = 0
    with open(src_path, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_MB * 1024 * 1024:
                f.close()
                shutil.rmtree(job_dir, ignore_errors=True)
                raise HTTPException(413, f"文件超过 {MAX_UPLOAD_MB}MB")
            f.write(chunk)

    set_job(
        job_id,
        status="queued",
        progress="排队中",
        filename=name,
        size=size,
        started_at=time.time(),
        use_layout_deform=(use_layout_deform.lower() == "true"),
    )
    _EXECUTOR.submit(
        run_ocr_job,
        job_id,
        src_path,
        job_dir,
        {"use_layout_deform": use_layout_deform.lower() == "true", "merge_pages": True},
    )
    return JSONResponse({"job_id": job_id, "status": "queued"})


@app.get("/api/status/{job_id}")
def api_status(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "job 不存在")
    return JSONResponse(
        {
            k: job.get(k)
            for k in ("status", "progress", "pages", "elapsed", "error", "filename", "warning")
            if job.get(k) is not None
        }
    )


@app.get("/api/download/{job_id}")
def api_download(job_id: str):
    job = get_job(job_id)
    if not job or job.get("status") != "done":
        raise HTTPException(404, "结果未就绪")
    zip_path = Path(job["zip"])
    if not zip_path.is_file():
        raise HTTPException(404, "结果文件已丢失")
    return StreamingResponse(
        io.BytesIO(zip_path.read_bytes()),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_path.name}"'},
    )


@app.get("/api/health")
def api_health():
    """给运维用：服务 + vLLM 后端是否活着。"""
    server = vllm_server_url()
    backend_ok = True
    backend_detail = ""
    try:
        import urllib.request

        with urllib.request.urlopen(server.rstrip("/") + "/models", timeout=3) as resp:
            ids = [m.get("id") for m in json.loads(resp.read())["data"]]
        backend_detail = f"models={ids}"
    except Exception as exc:
        backend_ok = False
        backend_detail = f"{type(exc).__name__}: {exc}"
    return JSONResponse(
        {
            "service": "ok",
            "vllm_backend": backend_ok,
            "vllm_url": server,
            "vllm_detail": backend_detail,
            "pipeline_version": PIPELINE_VERSION,
        }
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = 局域网可访问")
    parser.add_argument("--port", type=int, default=8200)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    try:
        import uvicorn
    except ImportError:
        print("[FAIL] 缺少 uvicorn：pip install uvicorn")
        return 1

    print(f"[info] vLLM 后端: {vllm_server_url()}", flush=True)
    print(f"[info] pipeline: {PIPELINE_VERSION}", flush=True)
    print(f"[info] 网页/API: http://{args.host}:{args.port}", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
