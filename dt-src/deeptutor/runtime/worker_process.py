"""Private ``python -m`` entry point for isolated worker calls."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import sys
import traceback
from typing import Any


def _resolve(callable_path: str):
    module_name, separator, attribute = callable_path.rpartition(":")
    if not separator or not module_name or not attribute:
        raise ValueError("callable_path must use 'package.module:callable' syntax")
    target = getattr(importlib.import_module(module_name), attribute)
    if not callable(target):
        raise TypeError(f"{callable_path!r} does not resolve to a callable")
    return target


def _execute(request: dict[str, Any]) -> dict[str, Any]:
    try:
        result = _resolve(str(request["callable_path"]))(
            *tuple(request.get("args") or ()),
            **dict(request.get("kwargs") or {}),
        )
        return {"ok": True, "result": result}
    except BaseException as exc:  # noqa: BLE001 - this is a process boundary
        attrs = {}
        filename = getattr(exc, "filename", None)
        if filename is not None:
            attrs["filename"] = str(filename)
        return {
            "ok": False,
            "message": str(exc),
            "module": type(exc).__module__,
            "type": type(exc).__name__,
            "traceback": traceback.format_exc(),
            "attrs": attrs,
        }


def main(argv: list[str] | None = None) -> int:
    # -I removes the current working directory and environment import paths.
    # Load only the trusted installed package beside this entry point.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from deeptutor.runtime import worker_ipc

    if sys.argv[1:] if argv is None else argv:
        return 2
    try:
        with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as response:
            os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
            key = sys.stdin.buffer.read(worker_ipc.KEY_SIZE)
            if len(key) != worker_ipc.KEY_SIZE:
                return 1
            request = worker_ipc.decode(key, sys.stdin.buffer, b"request")
            if not isinstance(request, dict):
                return 1
            envelope = _execute(request)
            response.write(worker_ipc.encode(key, envelope, b"response"))
        return 0
    except (ValueError, OSError, TypeError, RecursionError):
        return 1


if __name__ == "__main__":  # pragma: no cover - exercised through subprocess
    raise SystemExit(main())
