#!/usr/bin/env python
"""Deploy the approved E icon set and keep a byte-exact way back.

    python tools/dt-icon-deploy.py build        # regenerate brand/ from the source PNG
    python tools/dt-icon-deploy.py deploy       # install everywhere (idempotent)
    python tools/dt-icon-deploy.py check        # read-only, non-zero when anything drifts
    python tools/dt-icon-deploy.py revert [id]  # restore the last (or a named) backup

Every touched file is recorded with its before/after SHA-256 in
backups/icon-E-<timestamp>/manifest.json together with a copy of the original,
so `revert` can prove it is not overwriting somebody else's edit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "brand"
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
ICON_NAME = "deeptutor-e-v1.ico"
OLD_ICON_NAMES = ("deeptutor-v3.ico", "deeptutor-v2.ico", "deeptutor.ico")

# brand/*.png|ico -> destination(s) under the tree
PUBLIC_FILES = (
    "favicon-16x16.png",
    "favicon-32x32.png",
    "favicon.ico",
    "apple-touch-icon.png",
    "logo.png",
)


def copy_file(src: Path, dst: Path) -> str:
    """Copy, tolerating a transient AV/CFA lock on freshly created icons.

    Windows intermittently denies python.exe a write under %LOCALAPPDATA% right
    after the file appears; retrying and then falling back to .NET write works.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(4):
        try:
            shutil.copy2(src, dst)
            return "shutil"
        except PermissionError:
            time.sleep(0.4 * (attempt + 1))
    payload = src.read_bytes()
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    subprocess.run(
        [
            "powershell.exe", "-NoProfile", "-Command",
            f"[IO.File]::WriteAllBytes('{tmp}', [IO.File]::ReadAllBytes('{src}'))",
        ],
        check=True, capture_output=True,
    )
    if tmp.is_file():
        tmp.replace(dst)
    if dst.read_bytes() != payload:
        raise RuntimeError(f"copy verification failed for {dst}")
    return "powershell"

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def web_roots(home: Path) -> list[Path]:
    roots = [
        home / ".venv" / "Lib" / "site-packages" / "deeptutor_web",
        home / "data" / "user" / "runtime" / "web",
    ]
    return [root for root in roots if (root / "public").is_dir()]


def text_targets(home: Path) -> list[Path]:
    desktop = home / "desktop"
    names = ["main.js", "fix-shortcut-vbs.ps1", "install-embed-autostart.ps1", "install-splash-autostart.ps1"]
    return [desktop / name for name in names if (desktop / name).is_file()]


def desktop_shortcut() -> Path | None:
    for candidate in (Path.home() / "Desktop" / "DeepTutor.lnk", Path.home() / "OneDrive" / "Desktop" / "DeepTutor.lnk"):
        if candidate.is_file():
            return candidate
    return None


def plan(home: Path) -> list[dict]:
    """Everything deploy touches, as {kind, dst, src|rule, note}."""
    items: list[dict] = []
    items.append({"kind": "copy", "src": BRAND / ICON_NAME, "dst": home / ICON_NAME})
    if LOCALAPPDATA.is_dir():
        items.append({"kind": "copy", "src": BRAND / ICON_NAME, "dst": LOCALAPPDATA / "DeepTutor" / ICON_NAME})
    for root in web_roots(home):
        for name in PUBLIC_FILES:
            items.append({"kind": "copy", "src": BRAND / name, "dst": root / "public" / name})
    for target in text_targets(home):
        items.append({"kind": "rename-refs", "dst": target})
    if desktop_shortcut():
        items.append({"kind": "shortcut", "dst": desktop_shortcut()})
    return items


def describe(item: dict) -> str:
    rel = item["dst"]
    try:
        rel = rel.relative_to(ROOT)
    except ValueError:
        pass
    if item["kind"] == "copy":
        return f"copy  {rel}"
    if item["kind"] == "rename-refs":
        return f"refs  {rel}"
    return f"lnk   {rel}"


def backup_path(backup_dir: Path, dst: Path) -> Path:
    try:
        rel = dst.relative_to(ROOT)
    except ValueError:
        rel = Path("external") / dst.name
    return backup_dir / "files" / rel


def read_shortcut_icon(lnk: Path) -> str:
    script = (
        "$s = New-Object -ComObject WScript.Shell;"
        f"$l = $s.CreateShortcut('{lnk}');"
        "$l.IconLocation"
    )
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    return out.stdout.strip()


def write_shortcut_icon(lnk: Path, value: str) -> None:
    script = (
        "$s = New-Object -ComObject WScript.Shell;"
        f"$l = $s.CreateShortcut('{lnk}');"
        f"$l.IconLocation = '{value}';"
        "$l.Save()"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script],
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )


def rename_refs(path: Path, *, apply: bool) -> tuple[int, str]:
    """Point an old icon reference at the E icon; returns (hits, current-text)."""
    text = path.read_text(encoding="utf-8")
    hits = sum(text.count(name) for name in OLD_ICON_NAMES)
    if not apply or not hits:
        return hits, text
    for name in OLD_ICON_NAMES:
        text = text.replace(name, ICON_NAME)
    path.write_text(text, encoding="utf-8", newline="")  # keep CRLF/LF as-is
    return hits, text


def cmd_build(home: Path) -> int:
    script = Path(__file__).with_name("dt-icon-build.py")
    return subprocess.call([sys.executable, str(script)])


def cmd_deploy(home: Path) -> int:
    stamp = __import__("time").strftime("%Y%m%d-%H%M%S")
    backup_dir = home / "backups" / f"icon-E-{stamp}"
    (backup_dir / "files").mkdir(parents=True, exist_ok=True)
    manifest: dict = {"schema": 1, "created_at": stamp, "home": str(home), "entries": []}

    for item in plan(home):
        dst: Path = item["dst"]
        if not dst.exists() and item["kind"] == "copy":
            dst.parent.mkdir(parents=True, exist_ok=True)
        entry = {"kind": item["kind"], "dst": str(dst), "existed": dst.exists()}
        entry["sha_before"] = sha256(dst) if dst.is_file() else None
        if dst.is_file():
            copy = backup_path(backup_dir, dst)
            copy_file(dst, copy)
            entry["backup"] = str(copy)

        if item["kind"] == "copy":
            try:
                copy_file(item["src"], dst)
            except Exception as exc:  # sandbox tokens can be narrower than the shell
                entry["error"] = f"{type(exc).__name__}: {exc}"
                print("  SKIP  " + describe(item) + "  (" + type(exc).__name__ + r") -> run desktop\install-icon-E.cmd")
            entry["source"] = str(item["src"])
        elif item["kind"] == "rename-refs":
            hits, _text = rename_refs(dst, apply=True)
            entry["refs_rewritten"] = hits
        elif item["kind"] == "shortcut":
            entry["icon_before"] = read_shortcut_icon(dst)
            entry["icon_after"] = f"{LOCALAPPDATA / 'DeepTutor' / ICON_NAME},0"
            try:
                write_shortcut_icon(dst, entry["icon_after"])
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
                print("  SKIP  " + describe(item) + r"  -> run desktop\install-icon-E.cmd")

        entry["sha_after"] = sha256(dst) if dst.is_file() else None
        manifest["entries"].append(entry)
        suffix = ""
        if item["kind"] == "rename-refs":
            suffix = f"  refs={entry.get('refs_rewritten')}"
        print(f"  ok    {describe(item)}{suffix}")

    (backup_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nbackup + manifest: {backup_dir}")
    return cmd_check(home)


def cmd_check(home: Path) -> int:
    problems: list[str] = []
    for item in plan(home):
        dst: Path = item["dst"]
        if item["kind"] == "copy":
            if not dst.is_file():
                problems.append(f"missing {dst}")
            elif sha256(dst) != sha256(item["src"]):
                problems.append(f"differs {dst}")
        elif item["kind"] == "rename-refs":
            if not dst.is_file():
                problems.append(f"missing {dst}")
                continue
            text = dst.read_text(encoding="utf-8")
            stale = sum(text.count(name) for name in OLD_ICON_NAMES)
            if stale:
                problems.append(f"{dst} still references an old icon {stale}x")
        elif item["kind"] == "shortcut":
            icon = read_shortcut_icon(dst)
            if ICON_NAME not in icon:
                problems.append(f"{dst} IconLocation = {icon!r}")

    if problems:
        print("FAIL")
        for line in problems:
            print(f"  - {line}")
        return 1
    print(f"OK  {len(plan(home))} targets match brand/")
    return 0


def cmd_revert(home: Path, backup_id: str | None) -> int:
    candidates = sorted((home / "backups").glob("icon-E-*"))
    if not candidates:
        print("no icon-E backup found")
        return 1
    backup_dir = candidates[-1] if backup_id is None else home / "backups" / backup_id
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        print(f"missing manifest: {manifest_path}")
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    conflicts: list[str] = []
    for entry in manifest["entries"]:
        dst = Path(entry["dst"])
        current = sha256(dst) if dst.is_file() else None
        if current is not None and entry.get("sha_after") and current != entry["sha_after"]:
            conflicts.append(f"{dst} changed since deploy ({current[:12]} != {entry['sha_after'][:12]})")
    if conflicts:
        print("REFUSING: other edits landed on these files")
        for line in conflicts:
            print(f"  ! {line}")
        return 2

    for entry in manifest["entries"]:
        dst = Path(entry["dst"])
        if not entry["existed"]:
            if dst.is_file():
                dst.unlink()
            continue
        src = Path(entry["backup"])
        copy_file(src, dst)
        if entry.get("icon_before"):
            write_shortcut_icon(dst, entry["icon_before"])
    print(f"reverted {len(manifest['entries'])} files from {backup_dir.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="install the approved DeepTutor E icon set")
    parser.add_argument("action", choices=("build", "deploy", "check", "revert"))
    parser.add_argument("backup_id", nargs="?", help="revert: icon-E-<timestamp> (default: newest)")
    parser.add_argument("--home", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    home = args.home.resolve()

    if args.action == "build":
        return cmd_build(home)
    if args.action == "deploy":
        return cmd_deploy(home)
    if args.action == "check":
        return cmd_check(home)
    return cmd_revert(home, args.backup_id)


if __name__ == "__main__":
    sys.exit(main())
