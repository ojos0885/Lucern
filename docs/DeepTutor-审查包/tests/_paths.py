"""Shared helpers for the review-package test scripts."""

from __future__ import annotations

import os
import pathlib
import sys


def install_root() -> pathlib.Path:
    """Locate the DeepTutor install root (the folder holding .venv / data / local-embed).

    Order:
      1. DEEPTUTOR_HOME environment variable
      2. walk up from this file looking for .venv/Scripts/python.exe
      3. walk up from the current directory
    """
    env = os.environ.get("DEEPTUTOR_HOME")
    if env:
        candidate = pathlib.Path(env).resolve()
        if (candidate / ".venv").exists():
            return candidate

    def find_upwards(start: pathlib.Path) -> pathlib.Path | None:
        for parent in [start, *start.parents]:
            if (parent / ".venv" / "Scripts" / "python.exe").exists():
                return parent
            if (parent / "data" / "user" / "settings").is_dir():
                return parent
        return None

    for start in (pathlib.Path(__file__).resolve().parent, pathlib.Path.cwd()):
        found = find_upwards(start)
        if found is not None:
            return found

    raise SystemExit(
        "cannot locate the DeepTutor install root; set DEEPTUTOR_HOME to the folder "
        "that contains .venv / data / local-embed"
    )


def add_site_packages(root: pathlib.Path) -> None:
    site = root / ".venv" / "Lib" / "site-packages"
    if site.exists() and str(site) not in sys.path:
        sys.path.insert(0, str(site))
