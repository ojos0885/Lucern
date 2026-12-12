"""Local voice discovery without importing any synthesis engine or adapter."""

from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import sys


def is_local_onnx_runtime_available() -> bool:
    try:
        return all(find_spec(name) is not None for name in ("numpy", "onnxruntime"))
    except (ImportError, ValueError, OSError):
        return False


def _win_powershell_exe() -> str | None:
    if sys.platform != "win32":
        return None
    found = shutil.which("powershell.exe") or shutil.which("powershell")
    if found:
        return found
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    candidate = Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(candidate) if candidate.is_file() else None


def _macos_say_exe() -> str | None:
    if sys.platform != "darwin":
        return None
    return "/usr/bin/say" if Path("/usr/bin/say").is_file() else shutil.which("say")


def is_os_native_tts_supported() -> bool:
    if sys.platform == "win32":
        return _win_powershell_exe() is not None
    if sys.platform == "darwin":
        return _macos_say_exe() is not None
    return False
