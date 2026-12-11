#!/usr/bin/env python
"""Force an explicit MinerU CLI backend for DeepTutor local parsing.

Why: MinerU 3.4+ defaults to ``hybrid-engine`` (a 1.2B VLM). On a CPU-only
machine that means a multi-GB download and minutes per page. DeepTutor's local
parser calls ``mineru -p <file> -o <dir>`` without a backend flag, so this patch
appends ``--backend <value>`` (default ``pipeline``), overridable with the
``DEEPTUTOR_MINERU_BACKEND`` environment variable (``default`` = no flag).

Usage:
    python patches/apply-mineru-backend-patch.py           # apply
    python patches/apply-mineru-backend-patch.py --check   # exit 1 if missing
"""

from __future__ import annotations

import os
import argparse
import shutil
import sys
from pathlib import Path


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


TARGET = (
    _home_root()
    / ".venv/Lib/site-packages/deeptutor/services/parsing/engines/mineru/local.py"
)
MARKER = "[deeptutor-local-patch]"
ORIGINAL = '        cmd = [mineru_cmd, "-p", str(source_file), "-o", str(temp_output)]\n'
PATCHED = ORIGINAL + (
    "        # " + MARKER + " force an explicit backend; MinerU >= 3.4 defaults\n"
    "        # to hybrid-engine (VLM weights), impractical on CPU-only machines.\n"
    '        _mineru_backend = os.getenv("DEEPTUTOR_MINERU_BACKEND", "pipeline").strip()\n'
    '        if _mineru_backend and _mineru_backend.lower() != "default":\n'
    '            cmd.extend(["--backend", _mineru_backend])\n'
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="do not write, only report")
    ap.add_argument("--revert", action="store_true", help="refused: no inverse edit is provided")
    args = ap.parse_args()

    if args.revert:
        print(
            "revert not supported: removing this patch means deleting the inserted "
            "block from local.py. Reinstall deeptutor (pip install -U) or restore a "
            "backup you made yourself."
        )
        return 1

    if not TARGET.exists():
        print(f"target not found: {TARGET}")
        return 2
    text = TARGET.read_text(encoding="utf-8")

    if MARKER in text:
        print("already patched")
        return 0
    if ORIGINAL not in text:
        print("target snippet not found - MinerU parser changed upstream?")
        return 2

    if args.check:
        print("NOT patched")
        return 1

    backup = TARGET.with_name(TARGET.name + ".orig-mineru_backend")
    if not backup.exists():
        shutil.copy2(TARGET, backup)
        print(f"backup -> {backup.name}")
    TARGET.write_text(text.replace(ORIGINAL, PATCHED, 1), encoding="utf-8")
    print("patched: --backend appended to mineru invocation")
    return 0


if __name__ == "__main__":
    sys.exit(main())