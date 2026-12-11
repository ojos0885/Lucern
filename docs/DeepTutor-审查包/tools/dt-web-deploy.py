#!/usr/bin/env python
"""Build the DeepTutor web frontend from source and deploy it.

Why this exists
---------------
Until now every frontend change was made by editing compiled Next.js chunks in
``site-packages/deeptutor_web`` (see ``patches/apply-*.py``).  That works but it
is exactly the kind of thing that breaks on upgrade and cannot support real
feature work.

This tool closes the loop:

    build   -> npm run build inside the v1.6.15 source checkout (dt-src/web)
    deploy  -> copy ``.next/standalone`` into the packaged template, re-apply the
               frontend patches that this install depends on, drop the runtime
               cache so the launcher recopies, and restart the services
    status  -> compare template timestamp/hash with the source build
    revert  -> restore the template from a previous deploy backup

Typical use::

    python tools/dt-web-deploy.py build
    python tools/dt-web-deploy.py deploy --restart
    python tools/dt-web-deploy.py status

Every deploy backs up the previous template to ``backups/web-<ts>/`` so a bad
build is one command away from being undone.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
SRC = HOME.parent / "dt-src"
WEB = SRC / "web"
STANDALONE = WEB / ".next" / "standalone"
STATIC = WEB / ".next" / "static"
PUBLIC = WEB / "public"
SITE = HOME / ".venv" / "Lib" / "site-packages"
TEMPLATE = SITE / "deeptutor_web"
# Staging lives next to the live template on the same volume so the swap is two
# renames, not an 83 MB copy. Everything that can run while the app is up
# (copy the build, run the five frontend patches, prebuild the runtime copy)
# happens here; the stop window only carries the renames.
STAGING = SITE / "deeptutor_web.new"
TEMPLATE_OLD = SITE / "deeptutor_web.old"
TEMPLATE_OLD_PREV = SITE / "deeptutor_web.old.1"
RUNTIME = HOME / "data" / "user" / "runtime" / "web"
RUNTIME_STAGING = RUNTIME.with_name("web.new")
RUNTIME_OLD = RUNTIME.with_name("web.old")
# How many previous templates to keep on disk (current + one rollback slot).
# `deeptutor_web.old` is the last-good template; `deeptutor_web.old.1` is the one
# before it. Anything older is deleted right after a successful start, and the
# full `backups/web-<ts>` archive stays as the long-term rollback path.
KEEP_TEMPLATE_GENERATIONS = 2
# The stop window budget. Exceeding it is reported loudly: the previous
# implementation spent 78-80 s with the app down because the whole copy+patch
# sequence ran between stop and start.
STOP_WINDOW_BUDGET_S = 15.0
BACKUPS = HOME / "backups"
NODE_DIR = HOME / "node"
NPM_CACHE = HOME.parent / "npm-cache"
BUILD_LOG = HOME / "data" / "web-build.log"

# Frontend patches this install depends on.  Order matters: the cache-bust has
# to run last because it renames the profile chunk and rewrites references.
FRONTEND_PATCHES = [
    "apply-html-lang-patch.py",
    "apply-warmup-badge-patch.py",
    "apply-account-route-patch.py",
    "apply-profile-password-link-patch.py",
]
# Runs with --bump: content changed, so the chunk needs a new filename.
FRONTEND_BUMP = "apply-profile-chunk-cachebust.py"
PATCHES = HOME / "patches"


def log(msg: str) -> None:
    print(msg, flush=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(SRC), "rev-parse", "HEAD"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
        )
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


NPM = str(NODE_DIR / ("npm.cmd" if os.name == "nt" else "npm"))


def npm_cmd() -> str:
    """`npm` on Windows is `npm.cmd`; subprocess does not apply PATHEXT."""
    return NPM if Path(NPM).exists() else "npm"

def npm_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = str(NODE_DIR) + os.pathsep + env.get("PATH", "")
    env["npm_config_cache"] = str(NPM_CACHE)
    env["npm_config_userconfig"] = str(HOME.parent / "npmrc")
    env["NODE_OPTIONS"] = env.get("NODE_OPTIONS", "--max-old-space-size=6144")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# --------------------------------------------------------------------------- #
# build
# --------------------------------------------------------------------------- #

def cmd_build(args: argparse.Namespace) -> int:
    if not WEB.exists():
        log(f"source checkout not found: {WEB}")
        log("clone it first:  git clone --depth 1 --branch v1.6.15 "
            "https://github.com/HKUDS/DeepTutor.git dt-src")
        return 2
    if not (WEB / "node_modules").exists():
        log("web/node_modules missing -> npm install")
        r = subprocess.run([npm_cmd(), "install", "--no-audit", "--no-fund"],
                           cwd=WEB, env=npm_env())
        if r.returncode != 0:
            log("npm install failed")
            return r.returncode

    BUILD_LOG.parent.mkdir(parents=True, exist_ok=True)
    log(f"npm run build  (log: {BUILD_LOG})")
    started = datetime.now()
    with BUILD_LOG.open("w", encoding="utf-8", errors="replace") as fh:
        r = subprocess.run([npm_cmd(), "run", "build"], cwd=WEB, env=npm_env(),
                           stdout=fh, stderr=subprocess.STDOUT)
    seconds = (datetime.now() - started).total_seconds()
    if r.returncode != 0:
        log(f"build FAILED in {seconds:.0f}s - tail of {BUILD_LOG}:")
        tail = BUILD_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
        for line in tail:
            log("  " + line)
        return r.returncode

    server = STANDALONE / "server.js"
    if not server.exists():
        log(f"build finished but {server} is missing")
        return 3
    log(f"build ok in {seconds:.0f}s  server.js {server.stat().st_size} bytes")
    log(f"  standalone {_du(STANDALONE)}   .next/static {_du(STATIC)}")
    return 0


def _du(path: Path) -> str:
    if not path.exists():
        return "missing"
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            total += p.stat().st_size
    return f"{total / 1024 / 1024:.0f} MB"


# --------------------------------------------------------------------------- #
# deploy
# --------------------------------------------------------------------------- #

def stop_services() -> None:
    script = HOME / "desktop" / "stop-app.cmd"
    if script.exists():
        subprocess.run(["cmd", "/c", str(script)], env={**os.environ, "DT_NO_PAUSE": "1"})


def read_ports() -> tuple[int, int]:
    """(backend, frontend) —— 优先 data/ports.env，退回 8001/3782。"""
    backend, frontend = 8001, 3782
    env_file = HOME / "data" / "ports.env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "BACKEND_PORT" and value.strip().isdigit():
                backend = int(value.strip())
            elif key.strip() == "FRONTEND_PORT" and value.strip().isdigit():
                frontend = int(value.strip())
    return backend, frontend


def wait_for_ports(timeout: float = 90.0) -> bool:
    backend, frontend = read_ports()
    deadline = time.time() + timeout
    while time.time() < deadline:
        up = []
        for port in (backend, frontend):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.5)
                up.append(sock.connect_ex(("127.0.0.1", port)) == 0)
        if all(up):
            log(f"services up ({backend}/{frontend})")
            return True
        time.sleep(1.0)
    log(f"WARNING: {backend}/{frontend} still closed after {timeout:.0f}s "
        f"- see data/fast-start.out.log")
    return False


def start_services() -> None:
    script = HOME / "desktop" / "fast-start.cmd"
    # `fast-start.cmd` starts both services with `start /b`, which needs a
    # console host. DETACHED_PROCESS gives the script no console at all, so the
    # launcher exited 0 while both services silently never started — a deploy
    # then looked green with the app down. CREATE_NO_WINDOW is the detached-
    # but-console-ful variant: services start, the cmd exits on its own, and
    # their output goes to their own log files, so no caller pipe is held open.
    log_path = HOME / "data" / "fast-start.out.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as out:
        subprocess.Popen(
            ["cmd", "/c", str(script)],
            env={**os.environ, "DT_NO_PAUSE": "1"},
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    wait_for_ports()


def wait_for_ports_down(timeout: float = 20.0) -> bool:
    backend, frontend = read_ports()
    deadline = time.time() + timeout
    while time.time() < deadline:
        alive = []
        for port in (backend, frontend):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.3)
                alive.append(sock.connect_ex(("127.0.0.1", port)) == 0)
        if not any(alive):
            return True
        time.sleep(0.3)
    return False


def _clean_staging(path: Path) -> None:
    """Wipe a staging directory that the app never serves."""
    if path.exists():
        for attempt in range(6):
            try:
                shutil.rmtree(path)
                return
            except OSError:
                time.sleep(0.5)
        # Last resort: Windows sometimes keeps a handle on freshly written
        # files; rename it out of the way instead of failing the deploy.
        trash = path.with_name(path.name + f".trash-{int(time.time())}")
        path.rename(trash)
        shutil.rmtree(trash, ignore_errors=True)


def _rotate_template_generations() -> None:
    """Keep KEEP_TEMPLATE_GENERATIONS previous templates, delete the rest."""
    extra = sorted(
        p
        for p in SITE.glob("deeptutor_web.old*")
        if p.is_dir() and p.name not in {"deeptutor_web.old", "deeptutor_web.old.1"}
    )
    for stale in extra:
        shutil.rmtree(stale, ignore_errors=True)
    if KEEP_TEMPLATE_GENERATIONS < 2 and TEMPLATE_OLD_PREV.exists():
        shutil.rmtree(TEMPLATE_OLD_PREV, ignore_errors=True)


def stage_patches(stage: Path) -> dict[str, str]:
    """Run the five frontend patches against ``stage`` instead of the live app.

    Each patch resolves ``<home>/.venv/Lib/site-packages/deeptutor_web``; the
    ``DEEPTUTOR_WEB_TEMPLATE`` env var they now honour points them at the
    staging directory, so nothing under a running service is touched.
    """
    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8",
        "DEEPTUTOR_HOME": str(HOME),
        "DEEPTUTOR_WEB_TEMPLATE": str(stage),
    }
    results: dict[str, str] = {}
    for name in FRONTEND_PATCHES:
        script = PATCHES / name
        if not script.exists():
            log(f"  skip (missing) {name}")
            results[name] = "missing"
            continue
        # Some patches take ``--home``, some only read DEEPTUTOR_HOME; pass
        # the flag only when the script declares it so argparse stays happy.
        try:
            src = script.read_text(encoding="utf-8", errors="replace")
        except OSError:
            src = ""
        argv = [sys.executable, str(script)]
        if 'add_argument("--home"' in src:
            argv += ["--home", str(HOME)]
        r = subprocess.run(argv, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        out = (r.stdout or r.stderr or "").strip().splitlines()
        log(f"  {name}: rc={r.returncode} {out[-1] if out else ''}")
        results[name] = f"rc={r.returncode}"

    # Content of the profile chunk just changed -> new filename so browsers
    # that cached the old immutable bytes actually fetch the new card.
    bump = PATCHES / FRONTEND_BUMP
    if bump.exists():
        r = subprocess.run([sys.executable, str(bump), "--bump"],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        out = (r.stdout or r.stderr or "").strip().splitlines()
        log(f"  {FRONTEND_BUMP} --bump: rc={r.returncode} {out[-1] if out else ''}")
        results[FRONTEND_BUMP] = f"rc={r.returncode}"
    return results


def cmd_deploy(args: argparse.Namespace) -> int:
    server = STANDALONE / "server.js"
    if not server.exists():
        log("no build to deploy - run `dt-web-deploy.py build` first")
        return 2
    if not TEMPLATE.exists():
        log(f"packaged template not found: {TEMPLATE}")
        return 2

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = BACKUPS / f"web-{ts}"

    # Everything below until the swap runs against staging: the app keeps
    # serving the old build the whole time.
    log(f"staging build -> {STAGING}")
    if not args.dry_run:
        _clean_staging(STAGING)
        shutil.copytree(STANDALONE, STAGING, dirs_exist_ok=True)
        for src, dst in ((STATIC, STAGING / ".next" / "static"), (PUBLIC, STAGING / "public")):
            if src.exists():
                shutil.copytree(src, dst, dirs_exist_ok=True)
        (STAGING / "BUILD_INFO").write_text(
            "Generated by tools/dt-web-deploy.py from dt-src/web/.next/standalone.\n"
            f"commit: {git_commit()}\n"
            f"deployed_at: {ts}\n",
            encoding="utf-8",
        )

    log("re-applying frontend patches (on staging)")
    if not args.dry_run:
        stage_patches(STAGING)
        log(f"prebuilding runtime copy -> {RUNTIME_STAGING.name}")
        touched = build_runtime(STAGING, RUNTIME_STAGING)
        log(f"  runtime staged ({touched} file(s) with substituted placeholders)")

    if args.keep_running or args.dry_run:
        log("staged only (--keep-running/--dry-run): services untouched")
        return 0

    log(f"backup template -> {backup}")
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(TEMPLATE, backup)

    # ---- stop window -------------------------------------------------------
    # Only renames happen in here. Everything expensive already happened above.
    window_start = time.time()
    log("stopping services (swap window)")
    stop_services()
    if not wait_for_ports_down():
        log("WARNING: ports still open after stop; swap may fail")

    swapped: list[str] = []
    try:
        if TEMPLATE_OLD.exists():
            _clean_staging(TEMPLATE_OLD_PREV)
            TEMPLATE_OLD.rename(TEMPLATE_OLD_PREV)
        TEMPLATE.rename(TEMPLATE_OLD)
        swapped.append("template")
        STAGING.rename(TEMPLATE)
        swapped.append("template-new")
        if RUNTIME.exists():
            _clean_staging(RUNTIME_OLD)
            RUNTIME.rename(RUNTIME_OLD)
            swapped.append("runtime")
        if RUNTIME_STAGING.exists():
            RUNTIME_STAGING.rename(RUNTIME)
            swapped.append("runtime-new")
    except Exception as exc:  # noqa: BLE001 - rollback must catch everything
        log(f"swap failed: {exc}; rolling back")
        if "runtime-new" in swapped and RUNTIME.exists():
            RUNTIME.rename(RUNTIME_STAGING)
        if "runtime" in swapped and RUNTIME_OLD.exists():
            RUNTIME_OLD.rename(RUNTIME)
        if "template-new" in swapped and TEMPLATE.exists():
            TEMPLATE.rename(STAGING)
        if "template" in swapped and TEMPLATE_OLD.exists():
            TEMPLATE_OLD.rename(TEMPLATE)
        sync_runtime()
        start_services()
        return 3

    log("starting services")
    start_services()
    window = time.time() - window_start
    log(f"stop window: {window:.1f}s (budget {STOP_WINDOW_BUDGET_S:.0f}s)")
    if window > STOP_WINDOW_BUDGET_S:
        log(f"WARNING: stop window {window:.1f}s exceeds the {STOP_WINDOW_BUDGET_S:.0f}s budget")

    backend, frontend = read_ports()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        frontend_up = sock.connect_ex(("127.0.0.1", frontend)) == 0
    if not frontend_up:
        # The new build did not come up: put the previous template back, which
        # is why it is kept as `deeptutor_web.old` instead of being deleted.
        log("new build did not come up; reverting to the previous template")
        stop_services()
        if TEMPLATE_OLD.exists():
            _clean_staging(STAGING)
            TEMPLATE.rename(STAGING)
            TEMPLATE_OLD.rename(TEMPLATE)
        if RUNTIME_OLD.exists():
            _clean_staging(RUNTIME)
            RUNTIME_OLD.rename(RUNTIME)
        start_services()
        log(f"rolled back to {TEMPLATE_OLD_PREV.name if TEMPLATE_OLD_PREV.exists() else 'previous template'}")
        return 4

    # Post-start cleanup (outside the window): drop the old runtime copy and
    # trim template generations.
    _clean_staging(RUNTIME_OLD)
    _rotate_template_generations()

    # Windows defaults this pipe to cp1252 while the baseline prints Chinese -
    # a strict decode killed the reader thread and made a clean deploy look like
    # a failed patch run.
    check = subprocess.run([sys.executable, str(HOME / "tools" / "dt-baseline.py"), "--check"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if check.returncode != 0:
        log("WARNING: some patches are not applied after deploy - see dt-baseline.py --check")

    log("done")
    log(f"rollback: python tools/dt-web-deploy.py revert {backup.name}")
    return 0


def build_runtime(template: Path, dest: Path) -> int:
    """Materialise a runnable runtime copy from ``template`` at ``dest``.

    ``fast-start.cmd`` runs ``server.js`` straight from the runtime copy and
    never goes through the launcher, so the launcher's copy step has to be
    reproduced here - including the NEXT_PUBLIC_* placeholder substitution.
    Returns the number of files whose placeholders were replaced.
    """
    if not (template / "server.js").exists():
        log("  template has no server.js - skipping runtime sync")
        return 0
    api_base, auth_enabled = _runtime_flags()
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(template, dest)
    replacements = {
        "__NEXT_PUBLIC_API_BASE_PLACEHOLDER__": api_base,
        "__NEXT_PUBLIC_AUTH_ENABLED_PLACEHOLDER__": "true" if auth_enabled else "false",
    }
    touched = 0
    for root in (dest / ".next", dest / "server.js"):
        paths = [root] if root.is_file() else (root.rglob("*") if root.exists() else [])
        for path in paths:
            if not path.is_file() or path.suffix not in {".js", ".json", ".html", ".txt"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            updated = text
            for placeholder, value in replacements.items():
                updated = updated.replace(placeholder, value)
            if updated != text:
                path.write_text(updated, encoding="utf-8")
                touched += 1
    return touched


def sync_runtime() -> None:
    """In-place runtime rebuild used by ``revert`` and manual recovery."""
    touched = build_runtime(TEMPLATE, RUNTIME)
    log(f"  runtime copy rebuilt ({touched} file(s) with substituted placeholders)")


def _runtime_flags() -> tuple[str, bool]:
    system_json = HOME / "data" / "user" / "settings" / "system.json"
    auth_json = HOME / "data" / "user" / "settings" / "auth.json"
    port = 8001
    api_base = ""
    auth_enabled = False
    try:
        data = json.loads(system_json.read_text(encoding="utf-8"))
        port = int(data.get("backend_port") or port)
        api_base = (data.get("next_public_api_base_external")
                    or data.get("next_public_api_base") or "")
    except Exception:
        pass
    try:
        auth_enabled = bool(json.loads(auth_json.read_text(encoding="utf-8")).get("enabled"))
    except Exception:
        pass
    return (api_base or f"http://127.0.0.1:{port}"), auth_enabled


def _clean_template(template: Path) -> None:
    """Remove everything except the package marker file."""
    init_file = template / "__init__.py"
    init_text = init_file.read_text(encoding="utf-8") if init_file.exists() else ""
    for child in template.iterdir():
        if child.name == "__init__.py":
            continue
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)
    init_file.write_text(init_text, encoding="utf-8")


def cmd_revert(args: argparse.Namespace) -> int:
    name = args.backup
    if not name:
        candidates = sorted(BACKUPS.glob("web-*"))
        if not candidates:
            log("no template backups found")
            return 2
        found = candidates[-1]
        log(f"latest backup: {found.name}")
        name = found.name
    backup = BACKUPS / name
    if not backup.exists():
        log(f"backup not found: {backup}")
        return 2

    log(f"restore {backup} -> {TEMPLATE}")
    stop_services()
    _clean_template(TEMPLATE)
    shutil.copytree(backup, TEMPLATE, dirs_exist_ok=True)
    shutil.rmtree(RUNTIME, ignore_errors=True)
    (RUNTIME / ".deeptutor-web-runtime.json").unlink(missing_ok=True)
    log("done (runtime cache dropped; next start recopies)")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    print(f"{'source checkout':22} {SRC}")
    print(f"{'  commit':22} {git_commit()}")
    print(f"{'  build server.js':22} {STANDALONE / 'server.js'} "
          f"({'ok' if (STANDALONE / 'server.js').exists() else 'missing'})")
    print(f"{'packaged template':22} {TEMPLATE}")
    info = TEMPLATE / "BUILD_INFO"
    print(f"{'  BUILD_INFO':22} "
          + (" ".join(info.read_text(encoding='utf-8').split()) if info.exists() else "missing"))
    server = TEMPLATE / "server.js"
    if server.exists():
        st = server.stat()
        print(f"{'  server.js':22} {st.st_size} bytes  mtime {datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M:%S}")
        print(f"{'  sha256':22} {sha256_file(server)[:16]}")
    print(f"{'runtime copy':22} {RUNTIME} ({'present' if (RUNTIME / 'server.js').exists() else 'absent, will be recreated'})")
    backups = sorted(BACKUPS.glob("web-*"))
    print(f"{'template backups':22} {len(backups)}" + (f" (latest {backups[-1].name})" if backups else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="npm run build in the source checkout")
    b.set_defaults(func=cmd_build)

    d = sub.add_parser("deploy", help="copy the build into the packaged template")
    d.add_argument("--restart", action="store_true", help="start services afterwards")
    d.add_argument("--keep-running", action="store_true", help="do not stop services first")
    d.add_argument("--dry-run", action="store_true")
    d.set_defaults(func=cmd_deploy)

    r = sub.add_parser("revert", help="restore a template backup")
    r.add_argument("backup", nargs="?", help="backup folder name under backups/")
    r.set_defaults(func=cmd_revert)

    s = sub.add_parser("status", help="show source/template/runtime state")
    s.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
