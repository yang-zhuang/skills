"""后台停留触发截屏记录器。

用途：用户在自己的浏览器里浏览岗位时，本脚本在后台静默运行，
只在"画面连续静止 idle 秒"且"与上一张存档不同"时存一张截图，
并写心跳日志。全程 OS 层截屏，不碰浏览器内部，不向平台发请求。

依赖：标准库 + Pillow（仅 Windows）。

CLI:
    python recorder.py <output_dir> [--idle 2] [--gap 3] [--window|--fullscreen]
                       [--title-any Edge BOSS] [--self-test] [--poll 0.5]

参数见 scripts/README.md。
"""

import argparse
import ctypes
from ctypes import wintypes
import os
import sys
import time
from datetime import datetime

try:
    from PIL import Image, ImageChops, ImageGrab
except ImportError:
    sys.stderr.write("缺少 Pillow。请先安装：pip install Pillow\n")
    sys.exit(2)

IS_WINDOWS = sys.platform == "win32"

# ---------------------------------------------------------------------------
# Windows 窗口定位（标准库 ctypes，不装第三方）
# ---------------------------------------------------------------------------

user32 = ctypes.windll.user32 if IS_WINDOWS else None

# Edge / Chrome 内核的真实顶层窗口类名是 Chrome_WidgetWin_1，
# 不是 MozillaWindowClass —— 后者是旧版 Firefox 的，别用错。
BROWSER_CLASSES = {"Chrome_WidgetWin_1", "MozillaWindowClass"}


def enable_dpi_aware():
    """切到物理像素坐标系，否则高分屏下窗口矩形是缩放后的逻辑坐标，裁剪会偏。"""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def list_visible_windows():
    """返回 [(hwnd, class, title, left, top, width, height), ...]。"""
    if not IS_WINDOWS:
        return []
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, title, n + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w > 200 and h > 200:
            out.append((hwnd, cls.value, title.value, rect.left, rect.top, w, h))
        return True

    user32.EnumWindows(_cb, 0)
    return out


def is_minimized(hwnd):
    return bool(IS_WINDOWS and user32.IsIconic(hwnd))


def get_browser_window(title_any):
    """找前台浏览器窗口；没有前台浏览器就退回可见的浏览器窗口。

    返回 (hwnd, left, top, w, h, title) 或 None。
    """
    wins = list_visible_windows()
    candidates = []
    for hwnd, cls, title, x, y, w, h in wins:
        by_class = cls in BROWSER_CLASSES
        by_title = any(k.lower() in title.lower() for k in title_any) if title_any else False
        if (by_class or by_title) and not is_minimized(hwnd):
            candidates.append((hwnd, x, y, w, h, title))

    if not candidates:
        return None

    fg = user32.GetForegroundWindow() if IS_WINDOWS else None
    for c in candidates:
        if c[0] == fg:
            return c
    # 前台不是浏览器（人没在看），返回 None，避免截到无关窗口
    return None


# ---------------------------------------------------------------------------
# 截屏与差异判断
# ---------------------------------------------------------------------------

def grab(window, title_any):
    """截一张图，返回 (PIL.Image, tag)。tag 用于文件名标注来源。"""
    if window == "fullscreen":
        return ImageGrab.grab().convert("RGB"), "fullscreen"

    found = get_browser_window(title_any)
    if found is None:
        return None, None
    _, x, y, w, h, _ = found
    return ImageGrab.grab(bbox=(x, y, x + w, y + h)).convert("RGB"), "window"


def significant_change(a, b, threshold=8, ratio=0.02):
    """判断两张图是否有显著变化。

    threshold: 单像素通道差异阈值（0-255），抑制在线状态点等微小抖动；
    ratio: 变化像素占比超过该值才算"画面变了"。
    """
    if a is None or b is None or a.size != b.size:
        return True
    diff = ImageChops.difference(a, b).convert("L").point(
        lambda v: 255 if v > threshold else 0
    )
    hist = diff.histogram()
    changed = sum(hist[255:])
    return changed / (a.width * a.height) > ratio


# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------

def write_heartbeat(path, count, status):
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(
                f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  "
                f"captured={count}  status={status}\n"
            )
    except OSError:
        pass


def run(args):
    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)
    hb_path = os.path.join(out_dir, "heartbeat.log")
    prefix = datetime.now().strftime("%Y%m%d_%H%M%S")

    print(f"输出目录：{out_dir}")
    print(f"模式：{'全屏' if args.fullscreen else '浏览器窗口'}  "
          f"静止阈值：{args.idle}s  最小间隔：{args.gap}s")

    # 自检：先确认能写、能截
    if not os.access(out_dir, os.W_OK):
        sys.stderr.write(f"目录不可写：{out_dir}\n")
        return 2
    test_path = os.path.join(out_dir, f"{prefix}_self_test.png")
    tag = "fullscreen" if args.fullscreen else "window"
    if args.self_test:
        img, src = grab("fullscreen" if args.fullscreen else "window", args.title_any)
        if img is None:
            sys.stderr.write(
                "自检失败：没找到前台浏览器窗口。请先打开浏览器并把它切到前台，"
                "或改用 --fullscreen 模式。\n"
            )
            return 3
        img.save(test_path)
        print(f"自检通过：{test_path} ({img.width}x{img.height})")
    else:
        with open(test_path, "wb") as f:
            f.write(b"")
        os.remove(test_path)

    last_saved = None       # 上一帧（用于比较画面是否变化）
    last_save_time = 0.0
    still_since = time.time()
    saved_this_still = False  # 当前静止画面是否已存档
    count = 0
    last_hb = 0.0

    print("开始记录。停止请按 Ctrl+C。")
    while True:
        try:
            img, src = grab("fullscreen" if args.fullscreen else "window", args.title_any)
            now = time.time()

            if img is None:
                # 浏览器不在前台：人没在看，不存，也不重置静止计时
                still_since = now
                time.sleep(args.poll)
                continue

            if last_saved is None:
                # 第一帧作为基准，不存
                last_saved = img
                still_since = now
                time.sleep(args.poll)
                continue

            if significant_change(last_saved, img):
                # 画面在动（滚动或翻页）：这是新画面，重置静止计时、
                # 更新基准、并允许下一次静止时存档。
                still_since = now
                last_saved = img
                saved_this_still = False
                time.sleep(args.poll)
                continue

            # 画面静止中：达到 idle 且与上次存档间隔 >= gap，则存一张。
            # saved_this_still 保证同一静止画面只存一次。
            idle_ok = (now - still_since) >= args.idle
            gap_ok = (now - last_save_time) >= args.gap
            if idle_ok and gap_ok and not saved_this_still:
                count += 1
                filename = (
                    f"shot_{count:03d}_{src}.png"
                    if src == "fullscreen"
                    else f"shot_{count:03d}.png"
                )
                img.save(os.path.join(out_dir, filename))
                last_save_time = now
                saved_this_still = True
                print(f"  [{count:03d}] {filename}")

            if now - last_hb >= 30:
                write_heartbeat(hb_path, count, "ok")
                last_hb = now

            time.sleep(args.poll)

        except KeyboardInterrupt:
            write_heartbeat(hb_path, count, "stopped")
            print(f"\n已停止。共存档 {count} 张。")
            return 0
        except Exception as exc:
            write_heartbeat(hb_path, count, f"error:{type(exc).__name__}")
            sys.stderr.write(f"运行异常：{exc}\n")
            return 4


def build_parser():
    p = argparse.ArgumentParser(description="后台停留触发截屏记录器")
    p.add_argument("output_dir", help="截图存档目录（每次会话用独立目录）")
    p.add_argument("--idle", type=float, default=2.0, help="画面静止多少秒才存档，默认 2")
    p.add_argument("--gap", type=float, default=3.0, help="两次存档最小间隔秒数，默认 3")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--window", action="store_true", help="只截前台浏览器窗口（默认）")
    mode.add_argument("--fullscreen", action="store_true", help="截全屏（窗口定位失败时用）")
    p.add_argument("--title-any", nargs="*", default=["Edge", "BOSS", "Chrome"],
                   help="窗口标题关键词，辅助识别浏览器，默认 Edge BOSS Chrome")
    p.add_argument("--self-test", action="store_true", help="启动时存一张测试图校验写入")
    p.add_argument("--poll", type=float, default=0.5, help="轮询间隔秒数，默认 0.5")
    return p


def main():
    enable_dpi_aware()
    args = build_parser().parse_args()
    if not IS_WINDOWS:
        sys.stderr.write("本脚本仅支持 Windows。\n")
        return 2
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
