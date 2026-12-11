"""Report which local patches are currently applied.

Every patch script in patches/ is idempotent and is expected to support
``--check`` (and, for the ones that can be undone safely, ``--revert``).
This wrapper runs ``--check`` for each one and prints a summary.

Contract (this is what makes the report trustworthy):

* ``--check`` MUST be read-only. A check that mutates the install is reported
  as a failure, not as "applied".
* The subprocess exit code is authoritative. A script that exits non-zero is
  never counted as applied, whatever it printed.
* Unknown output is "unclear" and therefore a failure. Silence is not success.
* A script that prints "would update 0 file(s)" has nothing left to do and
  counts as applied; "would update N file(s)" (N>0) counts as missing.

Exit codes: 0 = every patch verified applied, 2 = missing/unclear/failed.

Usage:
    .venv\\Scripts\\python.exe tests\\verify_patches.py
    DEEPTUTOR_HOME=C:\\path\\to\\deeptutor-home ...
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import re
import subprocess
import sys

from _paths import install_root

MUTATION_WARNING = re.compile(r"^(?:patched|backup ->|copied|wrote|updated \d+ file)", re.I)


def snapshot(root: pathlib.Path) -> dict[str, str]:
    """Hash every file under the install's site-packages, so a --check that
    writes something cannot pass unnoticed."""
    site = root / ".venv" / "Lib" / "site-packages"
    digest: dict[str, str] = {}
    if not site.exists():
        return digest
    for path in site.rglob("*"):
        if not path.is_file():
            continue
        try:
            digest[str(path.relative_to(site))] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
    return digest


def classify(proc: subprocess.CompletedProcess[str]) -> str:
    joined = f"{proc.stdout}\n{proc.stderr}".lower()

    if proc.returncode != 0:
        return "failed"

    would_update = re.search(r"would update (\d+) file", joined)
    if would_update:
        return "applied" if int(would_update.group(1)) == 0 else "missing"

    if "not applied" in joined or "not found" in joined or "error" in joined:
        return "missing"
    if "already patched" in joined or "nothing to do" in joined:
        return "applied"
    if re.search(r"\bapplied\b", joined):
        return "applied"
    return "unclear"


def main() -> int:
    root = install_root()
    py = root / ".venv" / "Scripts" / "python.exe"
    python = str(py) if py.exists() else sys.executable

    installed_patches = root / "patches"
    package_patches = pathlib.Path(__file__).resolve().parent.parent / "patches"

    source = installed_patches if installed_patches.exists() else package_patches
    if source != installed_patches:
        print(f"NOTE: using patch scripts from {source}")
        print("      (they resolve paths relative to their own location, so they must be")
        print("       copied into the install root first:  patches/  ->  <root>/patches/)")
        print()

    patches = sorted(source.glob("apply-*.py"))
    if not patches:
        print(f"no patch scripts found under {source}")
        return 2

    print(f"install root: {root}")
    print(f"patch source: {source}")
    print()

    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    # Let the patch scripts resolve the same install even when they are executed
    # from the review package instead of <root>/patches/.
    env["DEEPTUTOR_HOME"] = str(root)

    before = snapshot(root)

    applied: list[str] = []
    missing: list[str] = []
    unclear: list[str] = []
    failed: list[str] = []

    for patch in patches:
        try:
            proc = subprocess.run(
                [python, str(patch), "--check"],
                capture_output=True, text=True, timeout=180, env=env, cwd=str(root),
            )
        except subprocess.TimeoutExpired:
            failed.append(patch.name)
            print(f"[  failed] {patch.name}  (timeout)")
            continue

        status = classify(proc)
        output = (proc.stdout + proc.stderr).strip().splitlines()
        tail = output[-1] if output else ""
        {"applied": applied, "missing": missing, "unclear": unclear, "failed": failed}[status].append(patch.name)
        print(f"[{status:>8}] {patch.name}" + (f"  ({tail})" if tail else ""))

    after = snapshot(root)
    mutated = sorted(set(before) | set(after))
    changed = [p for p in mutated if before.get(p) != after.get(p)]
    if changed:
        print()
        print(f"MUTATION: --check changed {len(changed)} file(s) — checks must be read-only:")
        for rel in changed[:10]:
            print(f"  {rel}")
        failed.append("<--check mutated the install>")

    # The profile-link patch renames the chunk it patches, so re-check by content.
    web = root / ".venv" / "Lib" / "site-packages" / "deeptutor_web"
    profile_chunks = list(web.rglob("app/(utility)/profile/page-*.js")) if web.exists() else []
    if profile_chunks and any("修改密码" in p.read_text(encoding="utf-8", errors="ignore") for p in profile_chunks):
        if "apply-profile-password-link-patch.py" in missing:
            missing.remove("apply-profile-password-link-patch.py")
            applied.append("apply-profile-password-link-patch.py")
            print("[ applied] apply-profile-password-link-patch.py  (verified by chunk content: 修改密码 present)")

    print()
    print(f"applied: {len(applied)}/{len(patches)}")
    if unclear:
        print("unclear (exit 0 but no recognisable status):", ", ".join(unclear))
    if failed:
        print("failed:", ", ".join(failed))
    if missing:
        print("missing:", ", ".join(missing))
        print("hint: patches must be re-applied after every `pip install -U deeptutor`.")

    return 0 if not (missing or unclear or failed) else 2


if __name__ == "__main__":
    raise SystemExit(main())
