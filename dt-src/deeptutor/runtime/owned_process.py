"""Run one desktop service tree in a Windows kill-on-close Job Object."""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import contextmanager


@contextmanager
def supervisor_handle():
    """Pin the actual parent before starting a suspended child, independent of stdin."""
    import ctypes
    from ctypes import wintypes as wt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(wt.FILETIME)] * 4
    kernel.GetCurrentProcess.restype = wt.HANDLE
    kernel.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    kernel.WaitForSingleObject.restype = wt.DWORD
    kernel.CloseHandle.argtypes = [wt.HANDLE]

    def created(handle):
        times = [wt.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime

    pid = os.getppid()
    if pid <= 0 or int(os.environ.pop("LUCERN_SUPERVISOR_PID", str(pid))) != pid:
        raise RuntimeError("Unexpected desktop supervisor.")
    parent = kernel.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED
    if not parent:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        def exited(timeout_ms):
            result = kernel.WaitForSingleObject(parent, timeout_ms)
            if result not in (0, 258):
                raise ctypes.WinError(ctypes.get_last_error())
            return result == 0

        if created(parent) > created(kernel.GetCurrentProcess()) or exited(0):
            raise RuntimeError("Desktop supervisor exited before launch.")
        yield exited
    finally:
        kernel.CloseHandle(parent)


def main(argv: list[str] | None = None) -> int:
    command = sys.argv[1:] if argv is None else argv
    if os.name != "nt" or not command:
        raise ValueError("Expected a Windows desktop child command.")
    from deeptutor.services.sandbox.win_job import WindowsJob

    with supervisor_handle() as supervisor_exited:
        job = WindowsJob.desktop_lifetime()
        process = None
        try:
            if supervisor_exited(0):
                return 125
            process = subprocess.Popen(
                command,
                stdin=sys.stdin,
                stdout=sys.stdout,
                stderr=sys.stderr,
                creationflags=0x00000004 | subprocess.CREATE_NO_WINDOW,
            )
            job.attach_and_resume(process.pid)
            while not supervisor_exited(75):
                code = process.poll()
                if code is not None and (code != 0 or not job.active_count()):
                    return code
            return 125
        finally:
            job.close()
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=3)


if __name__ == "__main__":
    raise SystemExit(main())
