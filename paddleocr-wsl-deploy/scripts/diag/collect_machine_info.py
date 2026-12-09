#!/usr/bin/env python3
"""Collect hardware and environment info for PaddleOCR-VL deployment.

Runs on Windows (host) or inside WSL/Linux (guest). Uses only the Python
standard library. Writes a Markdown report and a JSON report into --output-dir,
each stamped with a UTC timestamp so repeated runs never overwrite each other.

Usage (Windows host, Git Bash or PowerShell):
    python collect_machine_info.py --output-dir ./machine_info --side windows

Usage (inside WSL):
    python3 collect_machine_info.py --output-dir ./machine_info --side wsl

Auto-detect side is the default if --side is omitted.
"""

import argparse
import datetime
import json
import os
import platform
import shutil
import subprocess
import sys

TIMEOUT = 25


def run(cmd, shell=False):
    """Run a command and return stdout+stderr as text, or '' on failure."""
    try:
        proc = subprocess.run(
            cmd,
            shell=shell,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=TIMEOUT,
        )
        out = proc.stdout.decode("utf-8", errors="replace")
        if not out.strip() and proc.returncode != 0:
            return ""
        return out.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def first_line(text):
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def put(result, key, value):
    result[key] = "" if value is None else str(value).strip()


def detect_side(explicit):
    if explicit in ("windows", "wsl"):
        return explicit
    if platform.system() == "Windows":
        return "windows"
    # A WSL guest reports "Microsoft" or "WSL" somewhere in the kernel release.
    kernel = platform.release().lower()
    if "microsoft" in kernel or "wsl" in kernel:
        return "wsl"
    return "wsl"  # generic Linux is treated the same as WSL


# --------------------------------------------------------------------------
# Windows host collectors
# --------------------------------------------------------------------------

def ps(query):
    """Run a PowerShell -Command and return trimmed text.

    Force UTF-8 for the console output encoding: on Chinese Windows the
    default OEM codepage mangles CJK text such as "专业版" in OS captions.
    """
    prefix = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
    cmd = [
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        prefix + query
    ]
    return run(cmd)


def collect_windows():
    r = {}
    put(r, "os", first_line(ps(
        "(Get-CimInstance Win32_OperatingSystem).Caption"
    )))
    put(r, "cpu", first_line(ps(
        "(Get-CimInstance Win32_Processor | Select-Object -First 1).Name"
    )))
    put(r, "cpu_cores", ps(
        "(Get-CimInstance Win32_Processor | Select-Object -First 1).NumberOfCores"
    ))
    put(r, "cpu_logical_processors", ps(
        "(Get-CimInstance Win32_Processor | Select-Object -First 1).NumberOfLogicalProcessors"
    ))
    put(r, "memory_gb", ps(
        "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,2)"
    ))
    gpu = ps(
        "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }"
    )
    put(r, "gpu", " | ".join(x.strip() for x in gpu.splitlines() if x.strip()))
    put(r, "python", sys.version.split()[0])

    wsl_exe = shutil.which("wsl.exe") or shutil.which("wsl")
    if wsl_exe:
        wsl_version_out = run([wsl_exe, "--version"])
        wsl_status_out = run([wsl_exe, "--status"])
        wsl_distros_out = run([wsl_exe, "-l", "-v"])
        # wsl.exe on PATH but all probes silent -> blocked, not "not installed".
        if not any([wsl_version_out, wsl_status_out, wsl_distros_out]):
            put(r, "wsl_version", "PRESENT_BUT_UNPROBABLE (blocked by policy or WSL disabled)")
        else:
            put(r, "wsl_version", first_line(wsl_version_out) or "(probe returned empty)")
        put(r, "wsl_status", wsl_status_out)
        put(r, "wsl_distros", wsl_distros_out)
    else:
        put(r, "wsl_version", "NOT_INSTALLED")
        put(r, "wsl_status", "")
        put(r, "wsl_distros", "")
    return r


# --------------------------------------------------------------------------
# WSL / Linux guest collectors
# --------------------------------------------------------------------------

def read_file(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def collect_wsl():
    r = {}
    os_release = read_file("/etc/os-release")
    pretty = ""
    for line in os_release.splitlines():
        if line.startswith("PRETTY_NAME="):
            pretty = line.split("=", 1)[1].strip().strip('"')
            break
    put(r, "os", pretty or platform.platform())
    put(r, "kernel", platform.platform())

    cpuinfo = read_file("/proc/cpuinfo")
    model = ""
    for line in cpuinfo.splitlines():
        if line.startswith("model name"):
            model = line.split(":", 1)[1].strip()
            break
    put(r, "cpu", model or first_line(run(["lscpu"])))
    put(r, "cpu_logical_processors", os.cpu_count() or "")

    meminfo = read_file("/proc/meminfo")
    mem_kb = ""
    for line in meminfo.splitlines():
        if line.startswith("MemTotal:"):
            mem_kb = line.split()[1]
            break
    if mem_kb.isdigit():
        put(r, "memory_gb", round(int(mem_kb) / 1024 / 1024, 2))
    else:
        put(r, "memory_gb", "")

    smi = shutil.which("nvidia-smi")
    if smi:
        put(r, "gpu", run([smi, "--query-gpu=name,memory.total,driver_version",
                           "--format=csv,noheader"]))
        put(r, "gpu_visible", "YES")
    else:
        put(r, "gpu", "")
        put(r, "gpu_visible", "NO")

    nvcc = shutil.which("nvcc")
    put(r, "cuda", first_line(run([nvcc, "--version"])) if nvcc else "")
    put(r, "python", sys.version.split()[0])
    put(r, "docker", first_line(run(["docker", "--version"])))
    return r


# --------------------------------------------------------------------------
# Report rendering
# --------------------------------------------------------------------------

LABELS = {
    "os": "操作系统",
    "kernel": "内核",
    "cpu": "CPU 型号",
    "cpu_cores": "物理核心数",
    "cpu_logical_processors": "逻辑处理器数",
    "memory_gb": "内存 (GB)",
    "gpu": "GPU / 显卡",
    "gpu_visible": "WSL 内可见 NVIDIA GPU",
    "cuda": "CUDA (nvcc)",
    "python": "Python 版本",
    "docker": "Docker 版本",
    "wsl_version": "WSL 版本",
    "wsl_status": "WSL 状态",
    "wsl_distros": "WSL 发行版列表",
}


def cell(text):
    return str(text).replace("\r", "").replace("\n", " / ").replace("|", "\\|")


def render_markdown(side, stamp, data):
    title = "Windows 宿主机配置" if side == "windows" else "WSL 子系统配置"
    lines = [
        "# PaddleOCR-VL 部署环境记录：{}".format(title),
        "",
        "- 采集时间 (UTC)：{}".format(stamp),
        "- 采集端：{}".format(side),
        "",
        "| 项目 | 值 |",
        "| --- | --- |",
    ]
    for key, label in LABELS.items():
        if key in data:
            value = data[key] if str(data[key]).strip() else "（未获取）"
            lines.append("| {} | {} |".format(label, cell(value)))
    lines.append("")
    lines.append("## 用途")
    lines.append("")
    lines.append("部署前存档基线；升级或换机器时重新采集，对比 CPU/GPU/驱动/内存变化。")
    lines.append("GPU 路线要求 WSL 内 `nvidia-smi` 能列出显卡，Compute Capability >= 7.0。")
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="./machine_info",
                        help="Directory to write reports into")
    parser.add_argument("--side", choices=["windows", "wsl", "auto"],
                        default="auto", help="Which side to collect")
    parser.add_argument("--tag", default="",
                        help="Optional tag appended to the file names")
    args = parser.parse_args()

    side = detect_side(args.side)
    data = collect_windows() if side == "windows" else collect_wsl()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    os.makedirs(args.output_dir, exist_ok=True)
    suffix = "_{}".format(args.tag) if args.tag else ""
    base = "machine_info_{}_{}{}".format(side, stamp, suffix)

    md_path = os.path.join(args.output_dir, base + ".md")
    json_path = os.path.join(args.output_dir, base + ".json")

    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(side, stamp, data))

    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump({
            "collected_at_utc": stamp,
            "side": side,
            "data": data,
        }, fh, ensure_ascii=False, indent=2)

    print("[OK] Markdown report: {}".format(md_path))
    print("[OK] JSON report:    {}".format(json_path))
    print("[OK] side={}  cpu={}  gpu={}".format(
        side,
        data.get("cpu", "")[:60] or "(unknown)",
        (data.get("gpu", "")[:60] or "(none)").replace("\n", " "),
    ))


if __name__ == "__main__":
    main()
