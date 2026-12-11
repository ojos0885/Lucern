"""Owner-only files and directories for credentials, logs and runtime state."""

from __future__ import annotations

import contextlib
import ctypes
from functools import lru_cache
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid

SECRET_FILE_MODE = 0o600
SECRET_DIR_MODE = 0o700


class PrivateFileError(OSError):
    """The OS could not enforce owner-only access."""


@lru_cache(maxsize=1)
def _acl_tools() -> tuple[Path, str]:
    if os.name != "nt":
        raise PrivateFileError("Windows account identity is unavailable")
    system_dir = ctypes.create_unicode_buffer(32768)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not 0 < kernel.GetSystemDirectoryW(system_dir, len(system_dir)) < len(system_dir):
        raise PrivateFileError("Cannot locate Windows ACL tools")
    directory = Path(system_dir.value)
    system_root = os.environ.get("SystemRoot") or str(directory.parent)
    try:
        result = subprocess.run(
            [str(directory / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=10,
            env={"SystemRoot": system_root},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PrivateFileError("Cannot determine the current Windows account SID") from exc
    sid = re.search(rb"\bS-1-(?:\d+-)*\d+\b", result.stdout)
    if sid is None:
        raise PrivateFileError("Cannot determine the current Windows account SID")
    return directory / "icacls.exe", sid.group().decode("ascii")


def current_user_sid() -> str:
    return _acl_tools()[1]


@contextlib.contextmanager
def _windows_descriptor(*, directory: bool):
    # An inherited ACE can be removed by icacls /inheritance:r, but /grant:r
    # leaves other explicit principals on legacy files. Replace the whole DACL
    # in one call without changing the owner or transiently restoring inheritance.
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    descriptor = ctypes.c_void_p()
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
    ]
    convert.restype = wintypes.BOOL
    flags = "OICI" if directory else ""
    if not convert(f"D:P(A;{flags};FA;;;{current_user_sid()})", 1, ctypes.byref(descriptor), None):
        raise PrivateFileError("Cannot create an owner-only Windows ACL")
    try:
        yield descriptor
    finally:
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree.restype = ctypes.c_void_p
        kernel.LocalFree(descriptor)


def _single_windows_acl(path: Path, *, directory: bool) -> None:
    from ctypes import wintypes

    set_acl = ctypes.WinDLL("advapi32", use_last_error=True).SetFileSecurityW
    set_acl.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    set_acl.restype = wintypes.BOOL
    with _windows_descriptor(directory=directory) as descriptor:
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION.
        if not set_acl(str(path), 0x80000004, descriptor):
            raise PrivateFileError("Cannot apply an owner-only Windows ACL")


def _private_temp(path: Path) -> tuple[int, Path]:
    if os.name != "nt":
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        return fd, Path(name)

    from ctypes import wintypes
    import msvcrt

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("sd", ctypes.c_void_p), ("inherit", wintypes.BOOL)]

    # A public parent must not let a reader open the empty staging file before
    # icacls runs and then read later writes through that previously opened handle.
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(SecurityAttributes),
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create.restype = wintypes.HANDLE
    with _windows_descriptor(directory=False) as descriptor:
        attrs = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
        # GENERIC_WRITE, share read/write/delete, CREATE_NEW, FILE_ATTRIBUTE_NORMAL.
        handle = create(str(temp), 0x40000000, 7, ctypes.byref(attrs), 1, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise PrivateFileError("Cannot create a private staging file")
    try:
        return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY), temp
    except BaseException:
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle(handle)
        temp.unlink(missing_ok=True)
        raise


@lru_cache(maxsize=512)
def _private_windows_dir(path: Path, identity: tuple[int, int, int]) -> None:
    # A fresh directory at a recently used path must receive a fresh DACL.
    _single_windows_acl(path, directory=True)


def checked_private_path(path: Path) -> Path:
    """Validate every existing component, including dangling links and junctions."""
    path = Path(path)
    if ".." in path.parts:
        raise PrivateFileError("A private path must not traverse a parent")
    absolute = path.absolute()
    if sys.platform == "darwin" and len(absolute.parts) > 1 and absolute.parts[1] in {"tmp", "var"}:
        # macOS supplies these root-owned aliases even for the native TMPDIR.
        alias = Path("/") / absolute.parts[1]
        info = alias.lstat()
        if stat.S_ISLNK(info.st_mode) and info.st_uid == 0:
            target = alias.parent / os.readlink(alias)
            if target == Path("/private") / alias.name:
                absolute = target.joinpath(*absolute.parts[2:])
    for item in (*reversed(absolute.parents), absolute):
        try:
            info = item.lstat()
        except FileNotFoundError:
            break
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise PrivateFileError("A private path cannot contain a link or reparse point")
    return absolute


def _plain_path(path: Path, *, directory: bool) -> os.stat_result:
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not expected(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise PrivateFileError("A private path must be a regular directory or file")
    return info


def ensure_private_directory(path: Path) -> Path:
    path = checked_private_path(path)
    temp_root = Path(tempfile.gettempdir()).resolve()
    if path == Path(path.anchor) or path == temp_root:
        raise PrivateFileError("Use a dedicated private directory")
    path.mkdir(parents=True, exist_ok=True, mode=SECRET_DIR_MODE)
    info = _plain_path(path, directory=True)
    if os.name == "nt":
        _private_windows_dir(
            path.absolute(),
            (info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", info.st_ctime_ns)),
        )
    elif stat.S_IMODE(info.st_mode) != SECRET_DIR_MODE:
        path.chmod(SECRET_DIR_MODE)
    return path


def ensure_private_file(path: Path) -> Path:
    path = checked_private_path(path)
    try:
        info = _plain_path(path, directory=False)
    except FileNotFoundError:
        return path
    if os.name == "nt":
        _single_windows_acl(path, directory=False)
    elif stat.S_IMODE(info.st_mode) != SECRET_FILE_MODE:
        path.chmod(SECRET_FILE_MODE)
    return path


def restrict_new_file(path: Path) -> None:
    """Restrict a freshly created empty file before publishing sensitive bytes."""
    path = checked_private_path(path)
    _plain_path(path, directory=False)
    if os.name != "nt":
        path.chmod(SECRET_FILE_MODE)
        return
    icacls, sid = _acl_tools()
    system_root = os.environ.get("SystemRoot") or str(icacls.parent.parent)
    try:
        subprocess.run(
            [str(icacls), str(path), "/inheritance:r", "/grant:r", f"*{sid}:(F)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=10,
            env={"SystemRoot": system_root},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PrivateFileError("Cannot restrict the new private file") from exc


def write_private_text(path: Path, text: str) -> None:
    """Flush an owner-only sibling and atomically replace the destination."""
    # services.__init__ imports PathService, which imports this module.
    from deeptutor.services.file_io import _atomic_replace

    path = checked_private_path(path)
    ensure_private_directory(path.parent)
    fd, temp = _private_temp(path)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n", closefd=False) as handle:
            restrict_new_file(temp)
            handle.write(text)
            handle.flush()
            os.fsync(fd)
        os.close(fd)
        fd = -1
        _atomic_replace(temp, checked_private_path(path))
        if os.name == "posix":
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)
        temp.unlink(missing_ok=True)


def write_secret_text(path: Path, text: str) -> None:
    write_private_text(path, text)
