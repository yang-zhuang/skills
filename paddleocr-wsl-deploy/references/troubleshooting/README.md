# 故障速查索引

> 按**症状**查，不按时间顺序。每条都指向具体文档的对应小节。

## 第一步：判断你在哪个阶段

部署是线性的，先确认卡在哪一步：

```bash
# 1) WSL 能用吗
wsl -l -v

# 2) 里面有 GPU 吗
wsl -d Ubuntu -u <user> -- nvidia-smi -L

# 3) Python 版本对吗
wsl -d Ubuntu -u <user> -- bash -lc "python3 --version"

# 4) PaddleOCR 装了吗
wsl -d Ubuntu -u <user> -- bash -lc "source ~/venvs/paddleocr/bin/activate && paddleocr --version"

# 5) 能跑吗（Paddle 认不认 GPU）
wsl -d Ubuntu -u <user> -- bash -lc \
  "source ~/venvs/paddleocr/bin/activate && python -c 'import paddle; paddle.set_device(\"gpu:0\"); print(paddle.device.get_device())'"
```

## 症状 → 文档

| 你看到的 | 去哪 |
|---|---|
| `wsl.exe` 无法运行 / 拒绝访问 / `0x80070005` | [`01-wsl-setup.md`](01-wsl-setup.md) |
| `wsl --list` 打出 usage 而不是发行版列表 | [`01-wsl-setup.md`](01-wsl-setup.md) §症状-2 |
| `pip install` 找不到 `paddlepaddle-gpu` 的轮子 | [`02-python-env.md`](02-python-env.md) |
| `python3 --version` 是 3.14 | [`02-python-env.md`](02-python-env.md) |
| pip 卡住 / 连接超时 / 不走代理 | [`02-python-env.md`](02-python-env.md) §代理 |
| **推理跑几分钟无输出，GPU 只有 5%，CPU 200%** | [`03-pipeline-stall.md`](03-pipeline-stall.md) ← **最常见** |
| 日志最后一行是 `creation.py:1088 ... to_tensor` 就没了 | [`03-pipeline-stall.md`](03-pipeline-stall.md) |
| `EngineCore failed to start` / `Engine core initialization failed` | [`04-vllm-startup.md`](04-vllm-startup.md) |
| `_find_compiler` / `ninja: build stopped` | [`04-vllm-startup.md`](04-vllm-startup.md) §坑2 |
| `CUDA compiler and CUDA toolkit headers are incompatible` | [`04-vllm-startup.md`](04-vllm-startup.md) §坑3 |
| `The model 'PaddleOCR-VL-1.8-0.9B' does not exist` | [`04-vllm-startup.md`](04-vllm-startup.md) §坑4 |
| `mm_processor_kwargs are disabled by default` | [`04-vllm-startup.md`](04-vllm-startup.md) §坑5 |
| `CUDA out of memory`（vLLM 起来后跑 OCR 时） | [`04-vllm-startup.md`](04-vllm-startup.md) §显存 |
| 显存被占满但没进程在跑 / 越跑越慢 | [`05-zombie-processes.md`](05-zombie-processes.md) |
| `pkill -f xxx` 把自己的 shell 也杀了 | [`05-zombie-processes.md`](05-zombie-processes.md) §坑 |
| **PowerShell 脚本报「字符串缺少终止符」/ 中文乱码** | [`06-powershell-encoding.md`](06-powershell-encoding.md) |

## 症状 → 快速命令（不改文件就能查）

```bash
# GPU 是否真的在干活（修复后应有 60%+ 峰值）
nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,duty_cycle -l 1

# 有没有僵尸进程
ps -eo pid,comm,etime,pcpu,pmem,args | awk '$2 ~ /^python/'

# py-spy 看栈（最快定位）
sudo ~/venvs/paddleocr/bin/py-spy dump --pid <PID>
sudo ~/venvs/paddleocr/bin/py-spy dump --pid <PID> --native   # 含 C++ 层

# 内核层的 GPU 报错
dmesg | tail -30

# 版本自检（拆分后新增）
python scripts/diag/check_env.py
```

## 升级后出问题

看 [`../upgrade.md`](../upgrade.md)。

## 想了解"为什么这么设计"

看 [`../design-notes.md`](../design-notes.md)——记录了每次方案变更的原因和实测对比，避免被后人改回去。
