"""远端只读探针：确认机器身份、磁盘、已有权重、工具链、在跑的服务。

密码从环境变量 WB_PW 读，不落盘。
运行：WB_PW='...' py12/python.exe scripts/_probe_tmp.py
"""

import os
import sys

import paramiko

sys.stdout.reconfigure(encoding="utf-8")

HOST = "connect.westd.seetacloud.com"
PORT = 29008
USER = "root"
PW = os.environ["WB_PW"]

CMDS = [
    (
        "身份",
        "hostname; "
        "nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader; "
        "echo '-- cgroup memory.max --'; cat /sys/fs/cgroup/memory.max; "
        "echo '-- cgroup cpu.max --'; cat /sys/fs/cgroup/cpu.max",
    ),
    (
        "磁盘",
        "df -h / /root/autodl-tmp 2>&1",
    ),
    (
        "数据盘顶层与占用",
        "ls -la /root/autodl-tmp/ 2>&1 | head -30; "
        "echo '-- du 顶层（大的在最后）--'; "
        "du -sh /root/autodl-tmp/* 2>/dev/null | sort -h | tail -15",
    ),
    (
        "已有大 gguf（>1G）",
        "find /root/autodl-tmp -maxdepth 5 -name '*.gguf' -size +1G -printf '%10s %p\\n' 2>/dev/null | sort -n | tail -20",
    ),
    (
        "strata-dl 是否已存在",
        "ls -la /root/autodl-tmp/strata-dl/ 2>&1 | head -15; "
        "echo '-- IQ3_S --'; "
        "ls -l /root/autodl-tmp/strata-dl/IQ3_S/ 2>&1 | head -10",
    ),
    (
        "modelscope 工具链",
        "command -v modelscope || echo 'MISSING modelscope'; "
        "modelscope --version 2>&1 | head -3; "
        "echo '-- python --'; "
        "command -v python3 || echo 'python3 不在 PATH'; "
        "/root/miniconda3/bin/python -c 'import modelscope;print(\"modelscope\", modelscope.__version__)' 2>&1 | tail -3",
    ),
    (
        "strata 引擎是否装过",
        "command -v strata || echo 'MISSING strata'; "
        "ls -d /root/autodl-tmp/strata* 2>/dev/null; "
        "ls /root/autodl-tmp/strata-facts 2>/dev/null | head -5",
    ),
    (
        "正在跑的服务",
        "ps aux | grep -Ei 'vllm|strata|serve' | grep -v grep | head -8",
    ),
    (
        "网络加速配置",
        "ls -l /etc/network_turbo 2>&1; echo '-- 内容 --'; head -20 /etc/network_turbo 2>/dev/null",
    ),
    (
        "并发下载工具",
        "command -v aria2c && aria2c --version | head -2 || echo 'MISSING aria2c'; "
        "echo '-- axel --'; command -v axel || echo 'MISSING axel'; "
        "echo '-- hf 工具 --'; command -v hf || echo 'MISSING hf'; "
        "command -v huggingface-cli || echo 'MISSING huggingface-cli'",
    ),
    (
        "modelscope download 的并发参数",
        "modelscope download --help 2>&1 | head -60",
    ),
]


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            HOST,
            port=PORT,
            username=USER,
            password=PW,
            look_for_keys=False,
            allow_agent=False,
            timeout=20,
            banner_timeout=30,
            auth_timeout=30,
        )
    except paramiko.AuthenticationException:
        print("AUTH FAILED: 密码被拒")
        return 2
    except Exception as exc:  # noqa: BLE001
        print("CONNECT FAILED:", type(exc).__name__, exc)
        return 3

    print("CONNECTED", HOST, PORT)
    for name, cmd in CMDS:
        print("\n" + "=" * 62)
        print("###", name)
        print("=" * 62)
        try:
            _, stdout, stderr = client.exec_command(cmd, timeout=90)
            out = stdout.read().decode("utf-8", "replace")
            err = stderr.read().decode("utf-8", "replace")
            rc = stdout.channel.recv_exit_status()
        except Exception as exc:  # noqa: BLE001
            print("CMD FAILED:", type(exc).__name__, exc)
            continue
        if out.strip():
            print(out.rstrip())
        if err.strip():
            print("[stderr]", err.rstrip())
        print("[rc=%d]" % rc)

    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
