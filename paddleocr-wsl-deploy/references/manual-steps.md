# 必须由人工完成的步骤（清单）

> 这份清单回答一个问题：**哪些事脚本替你做不了，你必须自己动手？**
>
> 每一步都写明：为什么必须人工、用哪个文件、在哪运行、预期看到什么、失败怎么办。
>
> **除此之外的步骤都已脚本化**，见文末「已自动化的部分」。

---

## 总览

| # | 步骤 | 为什么必须人工 | 用哪个文件 | 在哪运行 | 约耗时 |
|---|---|---|---|---|---|
| 1 | 启用 WSL 功能 + 安装 Ubuntu | 沙箱拦截 `wsl.exe`；需管理员；需重启 | `scripts/install/install_wsl.ps1` | **管理员** PowerShell | 5 分钟 + 重启 |
| 2 | 首次启动 Ubuntu，设用户名密码 | **交互式输入**，无法脚本化 | 无（手动点图标） | 开始菜单 | 2 分钟 |
| 3 | 配置局域网端口转发 | 需要管理员权限 | `scripts/serve/lan_forward.ps1` | **管理员** PowerShell | 1 分钟 |
| 4 | 启动 vLLM 服务 | 需要常驻进程，且要看日志确认 | `scripts/serve/start_vllm.sh` | WSL | 3 分钟 |
| 5 | 启动 OCR 服务（对外提供） | 同上 | `scripts/serve/ocr_server.py` | WSL | 20 秒 |
| 6 | 升级时修改版本号 | 需人判断目标版本 | `config/versions.env` | 任意编辑器 | 1 分钟 |

**可选但建议**：机器重启后上述服务不会自动起来，见本文件最后一节「自启动」。

---

## 1. 启用 WSL 并安装 Ubuntu

**为什么必须人工**
- 智能体沙箱把 `wsl.exe` 列入程序黑名单，Bash / PowerShell 两个通道都会被拒（`0x80070005`）
- 需要管理员权限启用 Windows 功能
- 结束时必须重启电脑

**用哪个文件**
```
<script根目录>\scripts\install\install_wsl.ps1
```
（`<script根目录>` 就是本 skill 所在的文件夹，例如 `C:\Users\123\Desktop\skill\paddleocr-wsl-deploy`）

**怎么运行**

1. 按 `Win + X` → 选「Windows PowerShell (管理员)」
2. 粘贴（把路径换成你的实际位置）：

```powershell
powershell -ExecutionPolicy Bypass -File "C:\Users\123\Desktop\skill\paddleocr-wsl-deploy\scripts\install\install_wsl.ps1"
```

**预期看到**
```
正在启用 Windows Subsystem for Linux ...
正在启用 VirtualMachinePlatform ...
请求的操作成功完成。更改将在重新启动后生效。
```

**然后必须重启电脑。**

**如果失败**

| 报错 | 原因 | 处理 |
|---|---|---|
| `需要管理员权限` | 窗口不是管理员 | 重开管理员 PowerShell |
| `0x80070005` | 权限或安全软件拦截 | 关掉杀软再试 |
| `0x80370102` | BIOS 虚拟化未开 | 进 BIOS 开 VT-x / AMD-V |
| 找不到文件 | 路径不对 | 在资源管理器里打开 skill 目录，确认 `scripts\install\install_wsl.ps1` 存在 |

**等价的手动命令**（不想用脚本时）：
```powershell
dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
# 重启后
wsl --update
wsl --install -d Ubuntu --web-download
wsl --set-default-version 2
```

---

## 2. 首次启动 Ubuntu，设置用户名密码

**为什么必须人工**
Ubuntu 第一次启动会进入交互式初始化，要求**输入 UNIX 用户名和密码**（密码输入时不显示字符）。
这是终端交互，脚本无法代替。

**用哪个文件**
无。手动从开始菜单点 **Ubuntu** 图标，或运行：

```powershell
wsl -d Ubuntu
```

**预期看到**
```
Installing, this may take a few minutes...
Please create a default UNIX user account. The username does not need to match your Windows username.
For more information visit: https://aka.ms/wslusers
Enter new UNIX username: ▊
```

**按提示输入**：先输用户名（如 `yz`），回车；再输两次密码（输的时候看不见字符，是正常的）。

**成功后看到**
```
Installation successful!
```

**重要**：记住这个用户名。后面所有命令里的 `-u <用户名>` 都要用它。
本 skill 的脚本示例统一用 `yz`，**你的可能不同，要替换**。

**如果失败**

| 现象 | 处理 |
|---|---|
| 卡在 `Installing...` 很久 | 正常，首次解压要几分钟 |
| 提示用户名已存在 | 换一个 |
| 忘记密码 | `wsl -d Ubuntu -u root passwd <用户名>` 重置 |
| 直接进了 root shell 没有提示 | 说明跳过初始化，可手动建用户：`adduser <名字>` |

**验证**：
```powershell
wsl -l -v
```
预期 `Ubuntu  Running  2`

---

## 3. 配置局域网端口转发

**为什么必须人工**
`netsh interface portproxy` 和防火墙规则都需要**管理员权限**。

**用哪个文件**
```
<script根目录>\scripts\serve\lan_forward.ps1
```

**前提**：① WSL 已装好 ② OCR 服务已在 WSL 里跑起来（见第 5 步） ③ 知道你的 Windows 局域网 IP

**怎么运行**

管理员 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File "C:\Users\123\Desktop\skill\paddleocr-wsl-deploy\scripts\serve\lan_forward.ps1"
```

**预期看到**
```
[1/4] Resolving WSL IP ...
      WSL IP = 172.30.179.242
[2/4] Checking if the OCR service listens on 8200 inside WSL ...
      Service is up.
[3/4] Adding portproxy 8200 -> 172.30.179.242:8200 ...
      OK
[4/4] Adding firewall rule PaddleOCR-WSL-8200 ...
      OK

=== Current portproxy rules ===
0.0.0.0         8200        172.30.179.242  8200

=== Address for colleagues ===
  Web : http://192.168.110.71:8200
  API : http://192.168.110.71:8200/api/ocr
```

**关键**：最后那个 `http://192.168.x.x:8200` 就是给同事的地址。

**注意**：脚本必须保持**纯 ASCII**。如果自己改脚本加了中文，Windows PowerShell 5.1 会报
「字符串缺少终止符」——原因和修法见 `troubleshooting/06-powershell-encoding.md`。

**如果失败**

| 报错 | 原因 | 处理 |
|---|---|---|
| `需要管理员权限` | 窗口不是管理员 | 重开 |
| `取不到 WSL IP` | WSL 没启动 | `wsl -l -v` 确认 |
| `portproxy add failed` | 端口被占用或服务异常 | `netsh interface portproxy show v4tov4` 查看现状 |
| 配置成功但同事打不开 | 公司安全软件拦 / 不在同一网段 | 让同事 `ping 192.168.x.x` 先确认连通 |

**每次 WSL 重启后要重跑**（WSL 的 IP 会变）。脚本会自动删掉旧规则，重复跑是安全的。

**验证方式**：从另一台电脑（或手机）浏览器打开 `http://192.168.x.x:8200/api/health`，
能看到 JSON 就说明通了。本机测试不算数——本机走的是 localhost 转发，绕过了 portproxy。

---

## 4. 启动 vLLM 服务

**为什么必须人工**
需要常驻后台运行，且首次启动要看日志确认没报错（有 5 个已知坑，见 `troubleshooting/04-vllm-startup.md`）。

**用哪个文件**
```
<script根目录>/scripts/serve/start_vllm.sh
```

**怎么运行**（WSL 里）

```bash
cd /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy
bash scripts/serve/start_vllm.sh
```

**要一直开着这个终端**，或者用后台方式：
```bash
nohup bash scripts/serve/start_vllm.sh > /tmp/vllm.log 2>&1 &
```

**预期看到**（关键三行）
```
Resolved architecture: PaddleOCRVLForConditionalGeneration
Using FLASH_ATTN attention backend out of potential backends
INFO:     Application startup complete.
```

**首次会下载约 2GB 权重**，走 hf-mirror，约 3 分钟。

**验证**
```bash
curl -s http://127.0.0.1:8118/v1/models | head -c 120
```
预期包含 `"id":"PaddleOCR-VL-1.8-0.9B"`。

**如果失败**：五个坑逐个对应 → `troubleshooting/04-vllm-startup.md`

---

## 5. 启动 OCR 服务（对外提供）

**为什么必须人工**
需要常驻，并且要确认 GPU 显存够（vLLM 已占约 5.1GB）。

**用哪个文件**
```
<script根目录>/scripts/serve/ocr_server.py
```

**怎么运行**（WSL 里，paddleocr venv 激活）

```bash
source ~/venvs/paddleocr/bin/activate
cd /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy
python scripts/serve/ocr_server.py --host 0.0.0.0 --port 8200
```

`--host 0.0.0.0` 是**必须的**——写 `127.0.0.1` 的话局域网访问不到。

**预期看到**
```
[info] vLLM 后端: http://127.0.0.1:8118/v1
[info] pipeline: v1.8
[info] 网页/API: http://0.0.0.0:8200
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8200
```

**验证**
```bash
curl -s http://127.0.0.1:8200/api/health
```
预期 `"service":"ok"` 且 `"vllm_backend":true`。

**首次运行前要装依赖**（只需一次）：
```bash
source ~/venvs/paddleocr/bin/activate
uv pip install fastapi uvicorn python-multipart
```

---

## 6. 升级时修改版本号

**为什么必须人工**
需要人判断要升到哪个版本，脚本不能替你决定。

**用哪个文件**
```
<script根目录>/config/versions.env
```

**怎么改**：用任意编辑器打开，改对应字段（每个字段的含义见文件内注释）。

**改完必须执行**：
```bash
python scripts/diag/check_env.py      # 看是否匹配
bash scripts/diag/verify_deploy.sh    # 端到端验证
```

详细升级流程见 `upgrade.md`。

---

## 已自动化的部分（不用你手动做）

| 事项 | 谁做 |
|---|---|
| 装 Python 3.12 + 建 venv | `scripts/install/deploy_resume.sh` |
| 配 pip 代理（动态取网关） | 同上 |
| 装 paddlepaddle-gpu + paddleocr | 同上 |
| 装 vLLM | `scripts/install/install_vllm.sh` |
| 首次模型下载 | 首次调用时自动 |
| 采集硬件配置 | `scripts/diag/collect_machine_info.py` |
| 清理残留进程 | `scripts/diag/clean_and_verify.sh` |
| 端到端验证 | `scripts/diag/verify_deploy.sh` |
| 版本自检 | `scripts/diag/check_env.py` |
| PDF 渲染、版面分析、Markdown 生成 | OCR 服务自动 |

---

## 自启动（可选，减少每次手动）

默认情况下，**机器重启后服务不会自动起来**。三种做法：

### 方案 A：WSL 里用 systemd（推荐）

WSL 已支持 systemd（`ps -p 1 -o comm=` 返回 `systemd`）。创建：

```bash
sudo tee /etc/systemd/system/paddleocr-vllm.service > /dev/null <<'EOF'
[Unit]
Description=PaddleOCR-VL vLLM server
After=network.target

[Service]
Type=simple
User=yz
Environment=HF_ENDPOINT=https://hf-mirror.com
Environment=VLLM_USE_FLASHINFER_SAMPLER=0
ExecStart=/bin/bash /mnt/c/Users/123/Desktop/skill/paddleocr-wsl-deploy/scripts/serve/start_vllm.sh
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now paddleocr-vllm
```

**注意**：`User=` 要换成你自己的 WSL 用户名。

### 方案 B：Windows 任务计划程序

触发器设为「登录时」，动作：
- 程序：`wsl.exe`
- 参数：`-d Ubuntu -u <用户名> -- bash -c "cd /mnt/c/.../paddleocr-wsl-deploy && bash scripts/serve/start_vllm.sh"`

再加一个任务跑 `lan_forward.ps1`（需勾选「使用最高权限运行」）。

### 方案 C：手动（当前默认）

重启后按第 3、4、5 步各跑一次。约 4 分钟。

> **提醒**：无论哪种方案，WSL 重启后 IP 会变，**端口转发必须重跑**。
> 可以用任务计划程序在开机时跑 `lan_forward.ps1` 解决。
