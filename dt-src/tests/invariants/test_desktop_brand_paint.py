"""Exercise the native first frame on a private Windows desktop."""

import ctypes
from ctypes import wintypes as wt
import importlib.util
import json
import os
from pathlib import Path
from queue import Empty, Queue
import secrets
import struct
import subprocess
import sys
from threading import Thread
import time


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def observe_child(helper, icon, output):
    # Electron suppresses the managed interpreter's console. Exercise that
    # exact native startup setting when showing the popup.
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    gui = ctypes.WinDLL("user32", use_last_error=True)
    gui.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gui.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    gui.FindWindowW.restype = wt.HWND
    gui.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    gui.IsWindowVisible.argtypes = [wt.HWND]
    gui.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    gui.GetDC.argtypes = [wt.HWND]
    gui.GetDC.restype = wt.HDC
    gui.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    gdi.GetPixel.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    gdi.GetPixel.restype = wt.DWORD
    with subprocess.Popen(
        [sys._base_executable, "-I", "-S", "-B", str(helper), str(icon)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        startupinfo=startup,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as child:
        lines = Queue()
        Thread(
            target=lambda: lines.put(child.stdout.readline().decode().strip()), daemon=True
        ).start()
        hwnd = None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and child.poll() is None:
            hwnd = gui.FindWindowW("LucernStartupBrand", None)
            owner = wt.DWORD()
            if hwnd:
                gui.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value == child.pid and gui.IsWindowVisible(hwnd):
                    break
            hwnd = None
            time.sleep(0.015)
        try:
            signal = lines.get(timeout=1)
        except Empty:
            signal = None
        colors = set()
        if hwnd:
            rect = wt.RECT()
            assert gui.GetClientRect(hwnd, ctypes.byref(rect))
            dc = gui.GetDC(hwnd)
            try:
                # The test reads only the center of this child's icon, above its label.
                for x in range(44 * rect.right // 100, 56 * rect.right // 100, 3):
                    for y in range(35 * rect.bottom // 100, 52 * rect.bottom // 100, 3):
                        colors.add(gdi.GetPixel(dc, x, y))
            finally:
                gui.ReleaseDC(hwnd, dc)
        child.stdin.close()
        child.wait(timeout=5)
        Path(output).write_text(
            json.dumps(
                {
                    "signal": signal,
                    "owned_visible": bool(hwnd),
                    "colors": sorted(colors),
                    "exit": child.returncode,
                    "diagnostic": child.stderr.read().decode(errors="replace"),
                }
            ),
            encoding="utf8",
        )


def test_native_brand_reports_only_visible_icon_pixels(tmp_path):
    import pytest

    if os.name != "nt":
        pytest.skip("Requires native Windows desktop and GDI")
    from deeptutor.services.sandbox.win_job import WindowsJob

    desktop = Path(__file__).resolve().parents[2] / "apps/desktop"
    native = load_script("native_test_process", desktop / "scripts/windows-startup-process.py")
    gui = ctypes.WinDLL("user32", use_last_error=True)
    gui.CreateDesktopW.argtypes = [
        wt.LPCWSTR,
        wt.LPCWSTR,
        ctypes.c_void_p,
        wt.DWORD,
        wt.DWORD,
        ctypes.c_void_p,
    ]
    gui.CreateDesktopW.restype = wt.HANDLE
    gui.CloseDesktop.argtypes = [wt.HANDLE]
    name = "LucernPaintTest" + secrets.token_hex(8)
    window_station = gui.CreateDesktopW(name, None, None, 0, 0x01FF, None)
    assert window_station
    # A valid, completely white icon has a successful DrawIconEx and no visible mark.
    white = tmp_path / "blank.ico"
    dib = struct.pack("<IiiHHIIiiII", 40, 32, 64, 1, 32, 0, 32 * 32 * 4, 0, 0, 0, 0)
    bitmap = dib + bytes([255]) * (32 * 32 * 4) + bytes(4 * 32)
    white.write_bytes(
        struct.pack("<HHHBBBBHHII", 0, 1, 1, 32, 32, 0, 0, 1, 32, len(bitmap), 22) + bitmap
    )
    helper = desktop / "src/win-brand-splash.py"
    try:
        for label, icon in (
            ("brand", desktop / "assets/icon.ico"),
            ("blank", white),
            ("missing", tmp_path / "missing.ico"),
        ):
            output = tmp_path / (label + ".json")
            job = WindowsJob.desktop_lifetime()
            try:
                proc = native.DesktopProcess(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        str(helper),
                        str(icon),
                        str(output),
                    ],
                    cwd=tmp_path,
                    desktop="WinSta0\\" + name,
                    env=dict(os.environ),
                    job=job,
                )
                try:
                    assert proc.wait(15) == 0
                finally:
                    proc.close()
            finally:
                job.close()
            evidence = json.loads(output.read_text(encoding="utf8"))
            assert evidence["owned_visible"] == (label != "missing"), evidence
            assert (evidence["signal"] == "painted") == (label == "brand"), evidence
            assert evidence["exit"] == (1 if label == "missing" else 0), evidence
            foreground = [
                color
                for color in evidence["colors"]
                if color != 0xFFFFFFFF and min(color.to_bytes(4, "little")[:3]) < 224
            ]
            assert bool(foreground) == (label == "brand"), evidence
    finally:
        gui.CloseDesktop(window_station)


if __name__ == "__main__":
    observe_child(*sys.argv[1:])
