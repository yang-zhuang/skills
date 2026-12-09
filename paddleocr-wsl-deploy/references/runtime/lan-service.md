# 局域网 OCR 服务（网页 + API）

> 给不会写代码的同事用网页；给要接入自己系统的用 API。同一套后端。
>
> **前提**：vLLM 服务必须先起来（`scripts/serve/start_vllm.sh`），因为 VLM 走 HTTP 后端才能绕开本地推理卡死。

---

## 1. 架构

```
同事浏览器 ──┐
             ├──> Windows:8200 ──(portproxy)──> WSL:8200 (ocr_server.py)
程序 curl  ──┘                                        │
                                                      └──HTTP──> WSL:8118 (vLLM, 只管 VLM 识别)
                                                                  └ Paddle 版面模型（本地 GPU）
```

**为什么需要两层服务**：
- vLLM（8118）只会"认一块图"，不懂 PDF 拆页、版面分析、拼 Markdown
- ocr_server（8200）才提供"丢 PDF 进去，拿 zip 出来"的完整能力

---

## 2. 启动服务

```bash
# ① 先确认 vLLM 在跑
curl -s http://127.0.0.1:8118/v1/models | head -c 100

# ② 装依赖（只需一次）
source ~/venvs/paddleocr/bin/activate
uv pip install fastapi uvicorn python-multipart

# ③ 起 OCR 服务（0.0.0.0 = 允许局域网访问）
python scripts/serve/ocr_server.py --host 0.0.0.0 --port 8200
```

**自检**：
```bash
curl http://127.0.0.1:8200/api/health
```

**预期**：
```json
{"service":"ok","vllm_backend":true,"vllm_url":"http://127.0.0.1:8118/v1",
 "vllm_detail":"models=['PaddleOCR-VL-1.8-0.9B', 'PaddlePaddle/PaddleOCR-VL']",
 "pipeline_version":"v1.8"}
```

---

## 3. 局域网配置（关键，不做则外部访问不到）

**原因**：WSL2 默认 NAT 网络，局域网机器访问不到 WSL 的内部 IP（如 `172.30.x.x`）。
必须让 Windows 把 8200 转发进 WSL。

### Windows 10：端口转发（必须管理员）

```powershell
# 右键 PowerShell → 以管理员身份运行，然后：
powershell -ExecutionPolicy Bypass -File scripts\serve\lan_forward.ps1
```

脚本会自动：取 WSL IP → 验证服务在线 → 删旧转发 → 加新转发 → 防火墙放行 → 打印访问地址。

**手动等价命令**（若不想用脚本）：
```powershell
# 1. 取 WSL IP
wsl -d Ubuntu -u yz -- hostname -I

# 2. 转发（把 <WSL_IP> 换成上一步结果）
netsh interface portproxy delete v4tov4 listenport=8200 listenaddress=0.0.0.0
netsh interface portproxy add v4tov4 listenport=8200 listenaddress=0.0.0.0 connectport=8200 connectaddress=<WSL_IP>

# 3. 防火墙
New-NetFirewallRule -DisplayName "PaddleOCR-8200" -Direction Inbound -LocalPort 8200 -Protocol TCP -Action Allow -Profile Any
```

### Windows 11（22H2+）：可以用镜像网络，一劳永逸

```ini
# C:\Users\<用户名>\.wslconfig
[wsl2]
networkingMode=mirrored
```

然后 `wsl --shutdown` 重启。之后 WSL 共享宿主网络，**不需要端口转发**，直接用 Windows 局域网 IP 访问。

> 本机是 **Windows 10 Build 19045**，不支持 mirrored，只能用端口转发。

### 重要：WSL 重启后 IP 会变

每次 `wsl --shutdown` 或重启电脑后，重跑一次 `lan_forward.ps1` 即可。

---

## 4. 网页用法（给同事）

浏览器打开：**`http://<Windows局域网IP>:8200`**

本机实测地址：`http://192.168.110.71:8200`

**已验证**（2026-12-08）：从**另一台电脑**的浏览器访问 `http://192.168.110.71:8200`，
页面正常渲染；`/api/health` 返回 `{"service":"ok","vllm_backend":true,...}`。
说明端口转发 + 防火墙规则均已生效，跨机器可用。

操作：
1. 点击选择或拖入 PDF / 图片
2. 需要矫正拍照倾斜 → 勾选「矫正拍照倾斜页面」
3. 点「开始解析」（未选文件时按钮是灰的，正常）
4. 等进度（2 页 PDF 约 16~20 秒）
5. 点「下载结果 zip」

**浏览器提示「不安全」是正常的**：HTTP 无证书，局域网内部使用不影响。
**不要在公网暴露**——服务没有鉴权。

**限制**：单文件 ≤ 200MB；文件类型 pdf/png/jpg/jpeg/bmp/webp。

---

## 5. API 用法（给程序）

### 5.0 最快方式：用现成客户端（不用写代码）

`scripts/serve/api_client.py` 已封装「上传 → 轮询 → 下载 → 解压 → 预览」，**装个 requests 就能跑**：

```bash
pip install requests

# 单个 PDF
python scripts/serve/api_client.py --file 合同.pdf

# 扫描图片
python scripts/serve/api_client.py --file 扫描件.jpg --out ./结果

# 手机拍的倾斜文档（开矫正）
python scripts/serve/api_client.py --file 拍照.png --deform

# 连接局域网服务器 + 批量
python scripts/serve/api_client.py \
  --file a.pdf b.jpg c.png \
  --server http://192.168.110.71:8200 \
  --out ./结果
```

**实测输出**：
```
[ok] 服务 http://127.0.0.1:8200 / pipeline v1.8 / models=['PaddleOCR-VL-1.8-0.9B', ...]

[1/4] 上传 test2p.pdf (1.0 MB) ...
      job_id = f6a931b07644
[2/4] 等待解析 ...
        0.0s  解析文档
      完成 16.0s，2 页
[3/4] 下载结果 ...
[4/4] 解压 ...
      共 2 个文件：1 个 md，1 张图

  ── result/test2p/test2p.md  (5394 字符) ──
  │ # 助力双方交往 搭建友谊桥梁
  │ 本报记者 沈小晓 任彦 黄培昭
  │ <div style="text-align: center;"><img src="imgs/img_in_image_box_758_196_1471_673.jpg" ...
  │ ... 共 133 行
  [img] result/test2p/imgs/img_in_image_box_758_196_1471_673.jpg (99400 字节)

=== 完成 1/1 ===
结果目录: /home/yz/result
```

**PDF 和扫描图片走同一个接口、同一个参数**——服务端会自动判断：
- `.pdf` → 用 pypdfium2 逐页渲染成图像（扫描版 PDF 也走这条，无需额外参数）
- 图片 → 直接读入

**退出码**：0 = 全部成功，1 = 有失败（便于脚本串联）。

### 5.1 手动调用：提交任务

```bash
curl -X POST http://192.168.110.71:8200/api/ocr \
  -F "file=@文档.pdf" \
  -F "use_layout_deform=false"
```

**响应**：
```json
{"job_id": "968f5e932d07", "status": "queued"}
```

### 5.2 手动调用：轮询状态

```bash
curl http://192.168.110.71:8200/api/status/968f5e932d07
```

**运行中**：
```json
{"status":"running","progress":"解析文档","pages":2,"filename":"文档.pdf"}
```

**完成**：
```json
{"status":"done","progress":"完成","pages":2,"elapsed":19.5,"filename":"文档.pdf"}
```

**失败**：
```json
{"status":"error","progress":"失败","error":"RuntimeError: ..."}
```

### 5.3 下载结果

```bash
curl -o result.zip http://192.168.110.71:8200/api/download/968f5e932d07
```

### 5.4 Python 客户端示例

```python
import time
import requests

BASE = "http://192.168.110.71:8200"

with open("文档.pdf", "rb") as f:
    r = requests.post(f"{BASE}/api/ocr", files={"file": f},
                      data={"use_layout_deform": "false"}, timeout=60)
job = r.json()["job_id"]

while True:
    s = requests.get(f"{BASE}/api/status/{job}", timeout=10).json()
    if s["status"] == "running":
        print(s.get("progress"), flush=True)
        time.sleep(2)
        continue
    if s["status"] == "error":
        raise RuntimeError(s["error"])
    break

r = requests.get(f"{BASE}/api/download/{job}", timeout=120)
open("result.zip", "wb").write(r.content)
print("saved result.zip", s.get("elapsed"), "s")
```

### 5.5 API 一览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/` | 网页界面 |
| POST | `/api/ocr` | 上传文件（multipart: `file`, `use_layout_deform`），返回 `job_id` |
| GET | `/api/status/{job_id}` | 查进度 |
| GET | `/api/download/{job_id}` | 下载 zip（完成后） |
| GET | `/api/health` | 服务与 vLLM 后端健康检查 |

---

## 6. 输出内容（zip 里是什么）

实测（2 页 PDF，19.5 秒）：

```
result.zip (103,464 字节)
├── test2p/test2p.md                          15,180 字节
└── test2p/imgs/img_in_image_box_758_196_1471_673.jpg   99,400 字节
```

`.md` 内容样例：

```markdown
# 助力双方交往 搭建友谊桥梁

本报记者 沈小晓 任彦 黄培昭

<div style="text-align: center;"><img src="imgs/img_in_image_box_758_196_1471_673.jpg" alt="Image" width="47%" /></div>

在厄立特里亚不久前举办的第六届中国风筝文化节上，当地小学生体验风筝制作。
...
## “学好中文,我们的未来不是梦”
```

**图片是真文件**，不是占位符。文件名里的 `758_196_1471_673` 是原图坐标（x1_y1_x2_y2）。

---

## 7. 并发与资源

| 项 | 说明 |
|---|---|
| 并发 | **单卡串行**（`ThreadPoolExecutor(max_workers=1)`），同时只跑一个任务，避免 6GB 显存被打爆 |
| 排队 | 多任务提交会排队，状态显示 `queued` / `排队中` |
| 显存 | vLLM 约 5.1GB + Paddle 版面模型，合计约 5.8GB / 6GB |
| 建议 | 多人使用时按提交顺序处理，2 页文档约 20 秒，10 页约 1.5 分钟 |

---

## 8. 常见问题

| 症状 | 原因 | 解决 |
|---|---|---|
| 同事打不开网页 | 没做端口转发 | 管理员跑 `lan_forward.ps1` |
| 转发做了还是打不开 | 防火墙没放行 | 脚本已含；手动加 `New-NetFirewallRule` |
| 本机能开、别人不能 | WSL IP 变了 | 重跑 `lan_forward.ps1` |
| `pages: 0` / zip 只有 20 多字节 | 直接传了 PDF 路径给 pipeline | 已修（服务内先渲染成图像数组） |
| 上传报 413 | 文件超 200MB | 拆分文件，或改 `MAX_UPLOAD_MB` |
| 上传报 400 不支持类型 | 格式不在白名单 | 转成 pdf/png/jpg |
| `/api/health` 里 `vllm_backend: false` | vLLM 没起 | `bash scripts/serve/start_vllm.sh` |
| 任务一直 `queued` | 前一个任务还在跑 | 等；或查 `ps` 有没有卡住的进程 |
| 服务占显存不放 | 正常（pipeline 常驻） | 不用时 Ctrl+C 停服务 |

---

## 9. 安全提醒

- 服务**没有鉴权**，任何能访问 8200 的人都能用。仅限可信局域网。
- 不要把 8200 映射到公网。
- 上传的文件落在 `/tmp/paddleocr_jobs/<job_id>/`，可定期清理：
  ```bash
  find /tmp/paddleocr_jobs -maxdepth 1 -type d -mtime +1 -exec rm -rf {} +
  ```
