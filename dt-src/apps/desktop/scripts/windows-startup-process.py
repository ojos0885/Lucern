"""Launch a suspended Windows process on an explicit desktop and own its handles."""

import ctypes
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import subprocess
import sys
import time


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("reserved", wt.LPWSTR),
        ("desktop", wt.LPWSTR),
        ("title", wt.LPWSTR),
        ("x", wt.DWORD),
        ("y", wt.DWORD),
        ("width", wt.DWORD),
        ("height", wt.DWORD),
        ("console_x", wt.DWORD),
        ("console_y", wt.DWORD),
        ("fill", wt.DWORD),
        ("flags", wt.DWORD),
        ("show", wt.WORD),
        ("reserved_bytes", wt.WORD),
        ("reserved_ptr", ctypes.c_void_p),
        ("stdin", wt.HANDLE),
        ("stdout", wt.HANDLE),
        ("stderr", wt.HANDLE),
    ]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", wt.HANDLE), ("thread", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL.CreateProcessW.argtypes = [
    wt.LPCWSTR,
    wt.LPWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wt.BOOL,
    wt.DWORD,
    ctypes.c_void_p,
    wt.LPCWSTR,
    ctypes.POINTER(StartupInfo),
    ctypes.POINTER(ProcessInfo),
]
KERNEL.CloseHandle.argtypes = [wt.HANDLE]
KERNEL.GetProcessTimes.argtypes = [wt.HANDLE, *([ctypes.POINTER(wt.FILETIME)] * 4)]
KERNEL.GetProcessId.argtypes = [wt.HANDLE]
KERNEL.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
KERNEL.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
KERNEL.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]


def process_creation(handle):
    times = [wt.FILETIME() for _ in range(4)]
    if not KERNEL.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
        raise ctypes.WinError(ctypes.get_last_error())
    stamp = times[0]
    return ((stamp.dwHighDateTime << 32) | stamp.dwLowDateTime) / 1e7 - 11644473600


class DesktopProcess:
    def __init__(self, args, *, cwd, env, desktop, job):
        self.handle = None
        startup = StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        startup.desktop = desktop
        info = ProcessInfo()
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
        block = ctypes.create_unicode_buffer(
            "\0".join(f"{k}={v}" for k, v in sorted(env.items(), key=lambda item: item[0].upper()))
            + "\0\0"
        )
        if not KERNEL.CreateProcessW(
            args[0],
            command,
            None,
            None,
            False,
            0x08000404,
            block,
            str(cwd),
            ctypes.byref(startup),
            ctypes.byref(info),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.created = process_creation(info.process)
            if not job.kernel.AssignProcessToJobObject(job.handle, info.process):
                raise ctypes.WinError(ctypes.get_last_error())
            if job.kernel.ResumeThread(info.thread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            KERNEL.TerminateProcess(info.process, 1)
            KERNEL.CloseHandle(info.process)
            raise
        finally:
            KERNEL.CloseHandle(info.thread)
        self.pid = info.pid
        self.handle = info.process

    def poll(self):
        code = wt.DWORD()
        if not KERNEL.GetExitCodeProcess(self.handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return None if code.value == 259 else code.value

    def wait(self, timeout):
        if KERNEL.WaitForSingleObject(self.handle, round(timeout * 1000)) != 0:
            raise TimeoutError("Owned shortcut process did not finish")
        return self.poll()

    def close(self):
        if self.handle:
            KERNEL.CloseHandle(self.handle)
            self.handle = None


class ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("size", wt.DWORD),
        ("mask", wt.DWORD),
        ("hwnd", wt.HWND),
        ("verb", wt.LPCWSTR),
        ("file", wt.LPCWSTR),
        ("parameters", wt.LPCWSTR),
        ("directory", wt.LPCWSTR),
        ("show", ctypes.c_int),
        ("instance", wt.HINSTANCE),
        ("item_list", ctypes.c_void_p),
        ("cls", wt.LPCWSTR),
        ("cls_key", wt.HKEY),
        ("hot_key", wt.DWORD),
        ("icon", wt.HANDLE),
        ("process", wt.HANDLE),
    ]


def shortcut_info(link):
    info = ShellExecuteInfo()
    info.size = ctypes.sizeof(info)
    info.mask = 0x40 | 0x100 | 0x400  # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
    info.file = str(link)
    info.verb = "open"
    info.directory = str(link.parent)
    info.show = 1
    return info


def dispatch(link, result):
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    shell.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    info = shortcut_info(link)
    # Shell handlers use a COM STA. Count its initialization in the independent dispatch clock.
    began = time.time()
    ole = ctypes.OleDLL("ole32")
    ole.CoInitializeEx(None, 0x2 | 0x4)  # APARTMENTTHREADED | DISABLE_OLE1DDE
    try:
        open_startup_link(shell, info, result, began)
    finally:
        ole.CoUninitialize()


def open_startup_link(shell, info, result, began):
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not info.process:
        raise RuntimeError("Shell did not return a process for the native shortcut")
    try:
        created = process_creation(info.process)
        data = dict(pid=KERNEL.GetProcessId(info.process), created=created, dispatched=began)
        staged = result.with_suffix(".tmp")
        staged.write_text(json.dumps(data), encoding="ascii")
        staged.replace(result)
    finally:
        KERNEL.CloseHandle(info.process)


# Only these isolated loopback settings change between complete, cold app runs.
PORT_KEYS = (
    "DT_BACKEND_PORT",
    "DT_FRONTEND_PORT",
    "DT_EMBEDDING_PORT",
    "DT_SPLASH_PORT",
    "SPLASH_PORT",
    "LUCERN_BENCH_DEBUG_PORT",
)


def serve_shortcut(link, directory):
    """Keep a single shell STA alive while launching a fresh product each time."""
    import re

    shell = ctypes.WinDLL("shell32", use_last_error=True)
    shell.ShellExecuteExW.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    ole = ctypes.OleDLL("ole32")
    ole.CoInitializeEx(None, 0x6)
    request = directory / "request.json"
    try:
        (directory / "ready").touch()
        while not (directory / "stop").exists():
            if not request.exists():
                time.sleep(0.015)
                continue
            data = json.loads(request.read_text(encoding="ascii"))
            request.unlink()
            receipt = data["receipt"]
            if not re.fullmatch(r"shortcut-dispatch-[a-f0-9]{24}\.json", receipt):
                raise ValueError("Invalid shortcut receipt name")
            for key in PORT_KEYS:
                value = data[key]
                if not value.isdecimal() or not 24000 <= int(value) < 40000:
                    raise ValueError("Unexpected benchmark loopback port")
                os.environ[key] = value
            info = shortcut_info(link)
            open_startup_link(shell, info, directory.parent / receipt, time.time())
    finally:
        ole.CoUninitialize()


if __name__ == "__main__":
    if sys.argv[1] == "--resident":
        serve_shortcut(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        dispatch(Path(sys.argv[1]), Path(sys.argv[2]))
