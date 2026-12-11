"""Show a pixel-matched Lucern brand card while the Chromium splash starts on Windows."""

import ctypes
from ctypes import wintypes as wt
import sys
import threading

USER = ctypes.WinDLL("user32", use_last_error=True)
GDI = ctypes.WinDLL("gdi32", use_last_error=True)
KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    DWM = ctypes.WinDLL("dwmapi", use_last_error=True)
except OSError:
    DWM = None
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WindowClass(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("proc", WNDPROC),
        ("class_extra", ctypes.c_int),
        ("window_extra", ctypes.c_int),
        ("instance", wt.HINSTANCE),
        ("icon", wt.HICON),
        ("cursor", wt.HANDLE),
        ("background", wt.HBRUSH),
        ("menu", wt.LPCWSTR),
        ("name", wt.LPCWSTR),
    ]


class Paint(ctypes.Structure):
    _fields_ = [
        ("dc", wt.HDC),
        ("erase", wt.BOOL),
        ("rect", wt.RECT),
        ("restore", wt.BOOL),
        ("update", wt.BOOL),
        ("reserved", wt.BYTE * 32),
    ]


def rgb(r: int, g: int, b: int) -> int:
    return (b << 16) | (g << 8) | r


def bind(dll, name, result, *args):
    method = getattr(dll, name)
    method.argtypes = args
    method.restype = result
    return method


load_icon = bind(
    USER,
    "LoadImageW",
    wt.HANDLE,
    wt.HINSTANCE,
    wt.LPCWSTR,
    wt.UINT,
    ctypes.c_int,
    ctypes.c_int,
    wt.UINT,
)
create = bind(
    USER,
    "CreateWindowExW",
    wt.HWND,
    wt.DWORD,
    wt.LPCWSTR,
    wt.LPCWSTR,
    wt.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wt.HWND,
    wt.HANDLE,
    wt.HINSTANCE,
    ctypes.c_void_p,
)
default_proc = bind(
    USER, "DefWindowProcW", ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM
)
begin_paint = bind(USER, "BeginPaint", wt.HDC, wt.HWND, ctypes.POINTER(Paint))
end_paint = bind(USER, "EndPaint", wt.BOOL, wt.HWND, ctypes.POINTER(Paint))
fill = bind(USER, "FillRect", ctypes.c_int, wt.HDC, ctypes.POINTER(wt.RECT), wt.HBRUSH)
draw_icon = bind(
    USER,
    "DrawIconEx",
    wt.BOOL,
    wt.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wt.HICON,
    ctypes.c_int,
    ctypes.c_int,
    wt.UINT,
    wt.HBRUSH,
    wt.UINT,
)
draw_text = bind(
    USER,
    "DrawTextW",
    ctypes.c_int,
    wt.HDC,
    wt.LPCWSTR,
    ctypes.c_int,
    ctypes.POINTER(wt.RECT),
    wt.UINT,
)
post = bind(USER, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
destroy = bind(USER, "DestroyWindow", wt.BOOL, wt.HWND)
position = bind(
    USER,
    "SetWindowPos",
    wt.BOOL,
    wt.HWND,
    wt.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wt.UINT,
)
get_pixel = bind(GDI, "GetPixel", wt.DWORD, wt.HDC, ctypes.c_int, ctypes.c_int)
visible = bind(USER, "IsWindowVisible", wt.BOOL, wt.HWND)
update = bind(USER, "UpdateWindow", wt.BOOL, wt.HWND)
get_message = bind(
    USER, "GetMessageW", ctypes.c_int, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT
)
dispatch = bind(USER, "DispatchMessageW", ctypes.c_ssize_t, ctypes.POINTER(wt.MSG))
create_brush = bind(GDI, "CreateSolidBrush", wt.HBRUSH, wt.DWORD)
select = bind(GDI, "SelectObject", wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
set_bk_mode = bind(GDI, "SetBkMode", ctypes.c_int, wt.HDC, ctypes.c_int)
set_text_color = bind(GDI, "SetTextColor", wt.DWORD, wt.HDC, wt.DWORD)
get_text_extent = bind(
    GDI,
    "GetTextExtentPoint32W",
    wt.BOOL,
    wt.HDC,
    wt.LPCWSTR,
    ctypes.c_int,
    ctypes.POINTER(wt.SIZE),
)
make_font = bind(
    GDI, "CreateFontW", wt.HANDLE, *([ctypes.c_int] * 5), *([wt.DWORD] * 8), wt.LPCWSTR
)
delete = bind(GDI, "DeleteObject", wt.BOOL, wt.HGDIOBJ)
flush = bind(GDI, "GdiFlush", wt.BOOL)
module = bind(KERNEL, "GetModuleHandleW", wt.HINSTANCE, wt.LPCWSTR)
register = bind(USER, "RegisterClassW", wt.ATOM, ctypes.POINTER(WindowClass))

if DWM is not None:
    try:
        dwm_set_attr = bind(
            DWM,
            "DwmSetWindowAttribute",
            ctypes.c_long,
            wt.HWND,
            wt.DWORD,
            ctypes.c_void_p,
            wt.DWORD,
        )
    except AttributeError:
        dwm_set_attr = None
else:
    dwm_set_attr = None


def visible_mark(color):
    # Resampling a light icon can produce near-white pixels on warm paper (#FDFBF7).
    return color != 0xFFFFFFFF and min(color & 255, (color >> 8) & 255, (color >> 16) & 255) < 224


def measure(dc, text: str) -> tuple[int, int]:
    sz = wt.SIZE()
    if get_text_extent(dc, text, len(text), ctypes.byref(sz)):
        return sz.cx, sz.cy
    return 0, 0


def main(icon_file):
    # Match splash.html's exact logical size (560x368), warm paper palette, rounded corners,
    # 96px brand mark, "Lucern | 澄灯" lockup, tagline, and footer status so handoff is seamless.
    try:
        USER.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor V2
        scale = USER.GetDpiForSystem() / 96
    except AttributeError:
        scale = 1

    def px(v: float) -> int:
        return max(1, round(v * scale))

    width, height, size = px(560), px(368), px(96)
    icon = load_icon(None, icon_file, 1, size, size, 0x10)  # IMAGE_ICON | LR_LOADFROMFILE
    if not icon:
        return 1

    font_en = make_font(-px(21), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI Variable Display")
    font_zh = make_font(-px(14), 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")
    font_sub = make_font(-px(11), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
    font_status = make_font(-px(11), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")

    bg_brush = create_brush(rgb(0xFD, 0xFB, 0xF7))
    border_brush = create_brush(rgb(0xE9, 0xE6, 0xE0))
    rule_brush = create_brush(rgb(0xD8, 0xD5, 0xD0))
    track_brush = create_brush(rgb(0xEF, 0xEC, 0xE7))
    bar_brush = create_brush(rgb(0xDF, 0xAA, 0x58))

    painted = False
    area = wt.RECT()
    if not USER.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        area.right, area.bottom = USER.GetSystemMetrics(0), USER.GetSystemMetrics(1)

    @WNDPROC
    def procedure(hwnd, message, wparam, lparam):
        nonlocal painted
        if message == 0x000F:  # WM_PAINT
            paint = Paint()
            dc = begin_paint(hwnd, ctypes.byref(paint))
            if not dc:
                return 0
            set_bk_mode(dc, 1)  # TRANSPARENT

            # Warm paper surface matching splash.html
            content = wt.RECT(0, 0, width, height)
            fill(dc, ctypes.byref(content), bg_brush)

            # Subtle 1px frame matching splash.html body::after
            b = px(1)
            fill(dc, ctypes.byref(wt.RECT(0, 0, width, b)), border_brush)
            fill(dc, ctypes.byref(wt.RECT(0, height - b, width, height)), border_brush)
            fill(dc, ctypes.byref(wt.RECT(0, 0, b, height)), border_brush)
            fill(dc, ctypes.byref(wt.RECT(width - b, 0, width, height)), border_brush)

            # Brand mark (96px centered in stage with padding-bottom: 42px)
            stage_h = height - px(42)
            block_h = size + px(22) + px(46)
            top = max(px(28), (stage_h - block_h) // 2)
            left = (width - size) // 2
            drawn = draw_icon(dc, left, top, icon, size, size, 0, None, 3)

            # Brand lockup: "Lucern  |  澄灯"
            lockup_y = top + size + px(22)
            en_text = "Lucern"
            zh_text = "澄灯"
            gap = px(10)
            rule_w = px(1)
            rule_h = px(13)

            prior = select(dc, font_en) if font_en else None
            en_w, en_h = measure(dc, en_text)
            if font_zh:
                select(dc, font_zh)
            zh_w, zh_h = measure(dc, zh_text)

            total_w = en_w + gap + rule_w + gap + zh_w
            start_x = (width - total_w) // 2
            row_h = max(en_h, zh_h)

            if font_en:
                select(dc, font_en)
            set_text_color(dc, rgb(0x16, 0x14, 0x12))
            en_rect = wt.RECT(start_x, lockup_y, start_x + en_w + px(4), lockup_y + row_h + px(2))
            draw_text(dc, en_text, -1, ctypes.byref(en_rect), 0x0020)

            rule_x = start_x + en_w + gap
            rule_y = lockup_y + max(0, (row_h - rule_h) // 2)
            fill(dc, ctypes.byref(wt.RECT(rule_x, rule_y, rule_x + rule_w, rule_y + rule_h)), rule_brush)

            if font_zh:
                select(dc, font_zh)
            set_text_color(dc, rgb(0x65, 0x5C, 0x52))
            zh_x = rule_x + rule_w + gap
            zh_y = lockup_y + max(0, (row_h - zh_h) // 2) + px(1)
            zh_rect = wt.RECT(zh_x, zh_y, zh_x + zh_w + px(8), zh_y + zh_h + px(2))
            draw_text(dc, zh_text, -1, ctypes.byref(zh_rect), 0x0020)

            # Tagline matching splash.html .brand-sub
            if font_sub:
                select(dc, font_sub)
            set_text_color(dc, rgb(0x9A, 0x90, 0x83))
            sub_y = lockup_y + row_h + px(8)
            sub_rect = wt.RECT(0, sub_y, width, sub_y + px(20))
            draw_text(dc, "A quiet light for deep minds", -1, ctypes.byref(sub_rect), 0x0001 | 0x0020)

            # Footer: subtle progress track + status text matching splash.html
            track_w = px(216)
            track_h = px(2)
            track_x = (width - track_w) // 2
            track_y = height - px(52)
            fill(dc, ctypes.byref(wt.RECT(track_x, track_y, track_x + track_w, track_y + track_h)), track_brush)
            bar_w = px(84)
            bar_x = track_x + (track_w - bar_w) // 2
            fill(dc, ctypes.byref(wt.RECT(bar_x, track_y, bar_x + bar_w, track_y + track_h)), bar_brush)

            if font_status:
                select(dc, font_status)
            set_text_color(dc, rgb(0x8C, 0x83, 0x77))
            st_y = track_y + track_h + px(9)
            st_rect = wt.RECT(0, st_y, width, height - px(10))
            draw_text(dc, "正在启动本地工作台", -1, ctypes.byref(st_rect), 0x0001 | 0x0020)

            if prior:
                select(dc, prior)

            # Confirm foreground in the icon itself.
            has_foreground = bool(drawn) and any(
                visible_mark(get_pixel(dc, left + x, top + y))
                for y in range(size // 8, size, max(1, size // 8))
                for x in range(size // 8, size, max(1, size // 8))
            )
            presented = end_paint(hwnd, ctypes.byref(paint)) and flush()
            if not painted and has_foreground and presented and visible(hwnd):
                painted = True
                try:
                    sys.stdout.write("painted\n")
                    sys.stdout.flush()
                except (BrokenPipeError, OSError):
                    post(hwnd, 0x0010, 0, 0)
            return 0
        if message == 0x0010:  # WM_CLOSE
            destroy(hwnd)
            return 0
        if message == 0x0002:  # WM_DESTROY
            USER.PostQuitMessage(0)
            return 0
        return default_proc(hwnd, message, wparam, lparam)

    instance = module(None)
    win_class = WindowClass()
    win_class.proc, win_class.instance = procedure, instance
    win_class.background, win_class.name = bg_brush, "LucernStartupBrand"
    if not register(ctypes.byref(win_class)):
        return 1
    hwnd = create(
        0x08000080,
        win_class.name,
        "Lucern",
        0x80000000,  # NOACTIVATE | TOOLWINDOW, WS_POPUP
        area.left + (area.right - area.left - width) // 2,
        area.top + (area.bottom - area.top - height) // 2,
        width,
        height,
        None,
        None,
        instance,
        None,
    )
    if not hwnd:
        return 1

    # Enable Windows 11 native rounded corners (DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2).
    if dwm_set_attr is not None:
        try:
            pref = ctypes.c_int(2)
            dwm_set_attr(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        except Exception:
            pass

    def observe_owner():
        try:
            sys.stdin.buffer.read()
        finally:
            post(hwnd, 0x0010, 0, 0)

    threading.Thread(target=observe_owner, daemon=True).start()
    if not position(
        hwnd, None, 0, 0, 0, 0, 0x0057
    ):  # SHOWWINDOW | NOACTIVATE | NOMOVE | NOSIZE | NOZORDER
        destroy(hwnd)
        return 1
    update(hwnd)
    msg = wt.MSG()
    while get_message(ctypes.byref(msg), None, 0, 0) > 0:
        USER.TranslateMessage(ctypes.byref(msg))
        dispatch(ctypes.byref(msg))

    for obj in (font_en, font_zh, font_sub, font_status, bg_brush, border_brush, rule_brush, track_brush, bar_brush):
        if obj:
            delete(obj)
    USER.DestroyIcon.argtypes = [wt.HICON]
    USER.DestroyIcon(icon)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
