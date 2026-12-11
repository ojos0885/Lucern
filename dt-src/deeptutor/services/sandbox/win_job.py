"""Keep an opted-in Windows subprocess tree inside one bounded, unnamed Job Object."""

import ctypes
from ctypes import wintypes as wt

CREATE_SUSPENDED = 0x00000004
ACTIVE_PROCESS_LIMIT = 16
KILL_ON_CLOSE = 0x2000
LIMIT_PROCESS_MEMORY = 0x0100
LIMIT_JOB_MEMORY = 0x0200
LIMIT_JOB_TIME = 0x0004
LIMIT_ACTIVE_PROCESS = 0x0008
_INVALID_HANDLE = ctypes.c_void_p(-1).value


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64),
        ("job_time", ctypes.c_int64),
        ("flags", wt.DWORD),
        ("working_set_min", ctypes.c_size_t),
        ("working_set_max", ctypes.c_size_t),
        ("active_processes", wt.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority", wt.DWORD),
        ("scheduling", wt.DWORD),
    ]


class _JobAccounting(ctypes.Structure):
    _fields_ = [
        ("user_time", ctypes.c_int64),
        ("kernel_time", ctypes.c_int64),
        ("period_user_time", ctypes.c_int64),
        ("period_kernel_time", ctypes.c_int64),
        ("faults", wt.DWORD),
        ("total", wt.DWORD),
        ("active", wt.DWORD),
        ("terminated", wt.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicLimits),
        ("io", ctypes.c_uint64 * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ]


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("size", wt.DWORD),
        ("usage", wt.DWORD),
        ("thread_id", wt.DWORD),
        ("process_id", wt.DWORD),
        ("base_priority", wt.LONG),
        ("delta_priority", wt.LONG),
        ("flags", wt.DWORD),
    ]


class WindowsJob:
    def __init__(self, *, memory_mb: int, cpu_seconds: int):
        self._open(memory_mb, cpu_seconds)

    @classmethod
    def desktop_lifetime(cls):
        job = cls.__new__(cls)
        job._open(None, None)
        return job

    def _open(self, memory_mb: int | None, cpu_seconds: int | None):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, result, args in (
            ("CreateJobObjectW", wt.HANDLE, [ctypes.c_void_p, wt.LPCWSTR]),
            (
                "SetInformationJobObject",
                wt.BOOL,
                [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD],
            ),
            ("AssignProcessToJobObject", wt.BOOL, [wt.HANDLE, wt.HANDLE]),
            ("TerminateJobObject", wt.BOOL, [wt.HANDLE, wt.UINT]),
            (
                "QueryInformationJobObject",
                wt.BOOL,
                [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p],
            ),
            ("CloseHandle", wt.BOOL, [wt.HANDLE]),
            ("OpenProcess", wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]),
            ("OpenThread", wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]),
            ("ResumeThread", wt.DWORD, [wt.HANDLE]),
            ("CreateToolhelp32Snapshot", wt.HANDLE, [wt.DWORD, wt.DWORD]),
            ("Thread32First", wt.BOOL, [wt.HANDLE, ctypes.POINTER(_ThreadEntry)]),
            ("Thread32Next", wt.BOOL, [wt.HANDLE, ctypes.POINTER(_ThreadEntry)]),
        ):
            function = getattr(self.kernel, name)
            function.restype, function.argtypes = result, args
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        info = _ExtendedLimits()
        info.basic.flags = KILL_ON_CLOSE
        if memory_mb is not None and cpu_seconds is not None:
            info.basic.flags = (
                KILL_ON_CLOSE
                | LIMIT_JOB_TIME
                | LIMIT_ACTIVE_PROCESS
                | LIMIT_PROCESS_MEMORY
                | LIMIT_JOB_MEMORY
            )
            info.basic.job_time = max(1, cpu_seconds) * 10_000_000
            info.basic.active_processes = ACTIVE_PROCESS_LIMIT
            info.process_memory = max(1, memory_mb) * 1024 * 1024
            info.job_memory = info.process_memory
        if not self.kernel.SetInformationJobObject(
            self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            err = ctypes.get_last_error()
            self.close()
            raise ctypes.WinError(err)

    def attach_and_resume(self, pid: int) -> None:
        """The sole thread from CREATE_SUSPENDED cannot execute before containment."""
        process = self.kernel.OpenProcess(
            0x0001 | 0x0100, False, pid
        )  # PROCESS_TERMINATE | PROCESS_SET_QUOTA
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, process):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.kernel.CloseHandle(process)
        snapshot = self.kernel.CreateToolhelp32Snapshot(0x0004, 0)  # TH32CS_SNAPTHREAD
        if snapshot == _INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            entry = _ThreadEntry()
            entry.size = ctypes.sizeof(entry)
            found = self.kernel.Thread32First(snapshot, ctypes.byref(entry))
            while found:
                if entry.process_id == pid:
                    thread = self.kernel.OpenThread(0x0002, False, entry.thread_id)
                    if not thread:
                        raise ctypes.WinError(ctypes.get_last_error())
                    try:
                        if self.kernel.ResumeThread(thread) == 0xFFFFFFFF:
                            raise ctypes.WinError(ctypes.get_last_error())
                        return
                    finally:
                        self.kernel.CloseHandle(thread)
                found = self.kernel.Thread32Next(snapshot, ctypes.byref(entry))
            raise OSError("Cannot locate the sandbox process's suspended main thread")
        finally:
            self.kernel.CloseHandle(snapshot)

    def active_count(self) -> int:
        counters = _JobAccounting()
        if not self.kernel.QueryInformationJobObject(
            self.handle, 1, ctypes.byref(counters), ctypes.sizeof(counters), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.active

    def terminate(self) -> None:
        if self.handle and not self.kernel.TerminateJobObject(self.handle, 124):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
