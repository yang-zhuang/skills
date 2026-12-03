"""探测本机可见窗口，找出 Edge / BOSS 窗口的句柄与屏幕矩形。

用途：验证"只截浏览器窗口"的第一步（拿窗口坐标）在本机是否可行。
只读，不改任何东西。
"""

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32


def enable_dpi_aware():
    # 不声明 DPI 感知时，高分屏下 GetWindowRect 拿到的是缩放后的逻辑坐标，
    # 按它裁剪会偏。这里切到物理像素坐标系。
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def list_visible_windows():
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


def main():
    enable_dpi_aware()
    wins = list_visible_windows()
    print(f"可见且面积>200x200 的窗口共 {len(wins)} 个\n")

    keywords = ("edge", "boss", "zhipin")
    print("== 疑似浏览器窗口 ==")
    hit = 0
    for hwnd, cls, title, x, y, w, h in wins:
        is_browser = cls == "MozillaWindowClass" or any(k in title.lower() for k in keywords)
        if is_browser:
            hit += 1
            print(f"hwnd={hwnd}  class={cls}")
            print(f"  title={title!r}")
            print(f"  rect=({x},{y})  size={w}x{h}\n")
    if hit == 0:
        print("没有找到 Edge/BOSS 窗口。请先打开 Edge 再跑一次。\n")

    fg = user32.GetForegroundWindow()
    print(f"当前前台窗口 hwnd={fg}")


if __name__ == "__main__":
    main()
