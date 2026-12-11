"""Stop DeepTutor's detached launcher from flashing a black console window.

Problem
-------
`deeptutor start --detach` re-launches itself through `subprocess.Popen` with
`CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS`.  On Windows the child is still
*console-subsystem* `python.exe`, so when the parent has no (or a hidden)
console Windows attaches a fresh, visible console window — the black window the
user sees every time DeepTutor starts.

Fix
---
Run the detached launcher through `pythonw.exe` (GUI subsystem) when it exists:
a window can never be created for it.  Everything the launcher needs is already
redirected to `data/user/runtime/launcher.log` by `_launch_detached`, so no
output is lost.

Usage
-----
    python apply-pythonw-launcher-patch.py [--home PATH] [--check] [--revert]

The script is idempotent: running it twice is a no-op.  Re-run it after every
`pip install -U deeptutor` upgrade (the patch lives inside site-packages).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ORIGINAL = """    command = [
        sys.executable,
        "-m",
        "deeptutor_cli.main",
"""

PATCHED = """    launcher_python = sys.executable
    if sys.platform == "win32":
        _pythonw = Path(sys.executable).with_name("pythonw.exe")
        if _pythonw.is_file():
            launcher_python = str(_pythonw)
    command = [
        launcher_python,
        "-m",
        "deeptutor_cli.main",
"""


def locate_launcher(home: Path) -> Path:
    candidates = sorted(home.glob(".venv/Lib/site-packages/deeptutor/runtime/launcher.py"))
    candidates += sorted(home.glob(".venv/lib/*/site-packages/deeptutor/runtime/launcher.py"))
    if not candidates:
        raise SystemExit(f"launcher.py not found under {home}")
    return candidates[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--home",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="DeepTutor install root (defaults to the parent of patches/)",
    )
    parser.add_argument("--check", action="store_true", help="report state, change nothing")
    parser.add_argument("--revert", action="store_true", help="restore the original file")
    args = parser.parse_args(argv)

    target = locate_launcher(args.home)
    backup = target.with_suffix(".py.orig")
    text = target.read_text(encoding="utf-8")
    patched = PATCHED in text

    if args.check:
        print(f"{target}\n  pythonw patch: {'applied' if patched else 'NOT applied'}")
        return 0 if patched else 1

    if args.revert:
        if not backup.is_file():
            raise SystemExit(f"no backup at {backup}")
        shutil.copyfile(backup, target)
        print(f"reverted {target} from {backup.name}")
        return 0

    if patched:
        print("already patched — nothing to do")
        return 0

    if ORIGINAL not in text:
        raise SystemExit(
            "unexpected launcher.py layout (upstream changed); aborting without writing"
        )

    if not backup.is_file():
        shutil.copyfile(target, backup)
        print(f"backup  -> {backup.name}")

    target.write_text(text.replace(ORIGINAL, PATCHED, 1), encoding="utf-8")
    print(f"patched -> {target}")
    print("restart DeepTutor for it to take effect")
    return 0


if __name__ == "__main__":
    sys.exit(main())
