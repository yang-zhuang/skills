"""ffmpeg 引导：探测已有 ffmpeg，没有就从 PyPI 的 imageio-ffmpeg 下载一个。

用法（在 scripts/ 目录下执行）：
    python get_ffmpeg.py

查找顺序：
1. scripts/tools/ffmpeg.exe（本包自带/已下载）
2. 系统 PATH 里的 ffmpeg
3. 已安装的 imageio_ffmpeg 包里的二进制
都没有才走下载：pip 装 imageio-ffmpeg（清华镜像，实测 3 秒），复制其 exe 到 scripts/tools/。

原因：ffmpeg.exe 101MB，超过 GitHub 单文件 100MB 硬限制，git 仓库里放不下。
"""

import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
TARGET = HERE / "tools" / "ffmpeg.exe"


def check(label: str, path: str) -> bool:
    try:
        result = __import__("subprocess").run(
            [path, "-version"], capture_output=True, timeout=20)
        ok = result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    print(f"[{'OK' if ok else 'NO'}] {label}: {path}")
    return ok


def main() -> int:
    if TARGET.exists() and check("包内 tools/", str(TARGET)):
        print("ffmpeg 已就绪，无需操作。")
        return 0

    which = shutil.which("ffmpeg")
    if which and check("系统 PATH", which):
        print("系统已有 ffmpeg，无需下载（包内 tools/ 保持为空）。")
        return 0

    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        print("未找到 ffmpeg，开始下载（PyPI imageio-ffmpeg，清华镜像，约 39MB）...")
        import subprocess
        r = subprocess.run([sys.executable, "-m", "pip", "install",
                            "imageio-ffmpeg",
                            "-i", "https://pypi.tuna.tsinghua.edu.cn/simple"])
        if r.returncode != 0:
            print("pip 安装失败，手动处理：从任意 ffmpeg 发行版取 ffmpeg.exe "
                  "放到 scripts/tools/ffmpeg.exe")
            return 1
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(exe, TARGET)
    if check("下载后包内 tools/", str(TARGET)):
        print(f"完成：ffmpeg 已就位于 {TARGET}")
        return 0
    print("复制后校验失败，请手动检查。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
