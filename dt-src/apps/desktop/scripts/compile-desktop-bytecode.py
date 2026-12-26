"""Build a relocatable ZIP of standard CPython bytecode for a managed desktop install."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import py_compile
import shutil
import sys
import sysconfig
import tempfile
import zipfile

HOT_DISTRIBUTIONS = (
    "annotated_doc",
    "annotated_types",
    "anyio",
    "click",
    "fastapi",
    "h11",
    "httpcore",
    "httpx",
    "idna",
    "pydantic",
    "pydantic_core",
    "sniffio",
    "starlette",
    "typing_extensions",
    "typing_inspection",
    "uvicorn",
    "websockets",
    "yaml",
)


FIXED_ZIP_DATE_TIME = (2024, 1, 1, 0, 0, 0)

# Cold non-startup modules remain intact as .py source on disk, but are omitted
# from the startup bytecode ZIP so _desktop_startup.zip strictly precompiles the
# 3-second desktop cold-start hot path (server bootstrap, auth/settings/workspace
# init, and core ASGI/Pydantic deps). This cuts ~30+ MiB raw (~16-20 MiB compressed)
# across all channels and minimizes MSIX 64 KiB cross-version deltas without
# regressing first-frame startup latency.
COLD_STDLIB_EXCLUDES = frozenset(
    {
        "site-packages",
        "dist-packages",
        "test",
        "turtledemo",
        "tkinter",
        "idlelib",
        "ensurepip",
        "pydoc_data",
        "turtle.py",
        "_pyrepl",
        "_pydecimal.py",
        "unittest",
        "doctest.py",
        "pdb.py",
        "pydoc.py",
        "mailbox.py",
        "tarfile.py",
        "xmlrpc",
        "ftplib.py",
        "imaplib.py",
        "poplib.py",
        "smtplib.py",
        "telnetlib.py",
        "nntplib.py",
        "wave.py",
        "sunau.py",
        "aifc.py",
        "chunk.py",
        "sndhdr.py",
        "imghdr.py",
        "cProfile.py",
        "profile.py",
        "pstats.py",
        "trace.py",
        "timeit.py",
        "tabnanny.py",
        "pyclbr.py",
        "modulefinder.py",
        "venv",
        "dbm",
        "shelve.py",
        "curses",
        "msilib",
        "webbrowser.py",
        "antigravity.py",
        "this.py",
        "bdb.py",
        "cmd.py",
        "code.py",
        "codeop.py",
        "compileall.py",
        "filecmp.py",
        "fileinput.py",
        "getopt.py",
        "netrc.py",
        "plistlib.py",
        "rlcompleter.py",
        "sched.py",
        "smtpd.py",
        "symtable.py",
        "tty.py",
        "pty.py",
        "xdrlib.py",
        "zipapp.py",
        "xml",
        "lib2to3",
        "distutils",
        "wsgiref",
    }
)

# Top-level and nested deeptutor feature subtrees that are strictly lazy-loaded
# after cold start (DEEPTUTOR_DESKTOP_LAZY_ROUTERS=1) and never executed in the
# 3-second startup critical path.
COLD_CORE_PREFIXES = (
    ("deeptutor", "eval"),
    ("deeptutor", "agents"),
    ("deeptutor", "capabilities"),
    ("deeptutor", "learning"),
    ("deeptutor", "reading"),
    ("deeptutor", "video_learning"),
    ("deeptutor", "visualizers"),
    ("deeptutor", "tools"),
    ("deeptutor", "knowledge"),
    ("deeptutor", "notes"),
    ("deeptutor", "quality"),
    ("deeptutor", "tarn_core"),
    ("deeptutor", "textbook_struct"),
    ("deeptutor", "runtime", "agentic"),
    ("deeptutor", "utils", "latex"),
)

# Specific lightweight contract/practice modules eagerly imported during cold start
# (`deeptutor.api.main` -> `family_proxy` / `workspace` response schemas).
HOT_EXPLICIT_CORE_PATHS = frozenset(
    {
        ("deeptutor", "api", "contracts", "__init__.py"),
        ("deeptutor", "api", "contracts", "turn_protocol.py"),
        ("deeptutor", "api", "contracts", "responses", "__init__.py"),
        ("deeptutor", "api", "contracts", "responses", "workspace.py"),
        ("deeptutor", "services", "practice", "__init__.py"),
        ("deeptutor", "services", "practice", "family_proxy_server.py"),
    }
)

# Within deeptutor/api/routers/ (lazy-loaded on desktop), precompile only routers
# needed for initial bootstrap, auth, settings/UI paint, onboarding, family proxy, and workspace gate.
HOT_API_ROUTERS = frozenset(
    {
        "__init__.py",
        "auth.py",
        "family_proxy.py",
        "settings.py",
        "settings_domains",
        "workspace.py",
        "system.py",
        "onboarding.py",
        "modules.py",
        "dashboard.py",
        "warmup.py",
    }
)

# Within deeptutor/services/, precompile only cold-start infrastructure services
# (config, setup, diagnostics, settings, storage, workspace, backup, auth, net,
# lan_pairing.py, and lightweight top-level helpers like path_service.py / file_io.py).
HOT_SERVICES_ENTRIES = frozenset(
    {
        "__init__.py",
        "path_service.py",
        "file_io.py",
        "lan_pairing.py",
        "config",
        "setup",
        "diagnostics",
        "settings",
        "storage",
        "workspace",
        "backup",
        "auth",
        "net",
    }
)


def _is_excluded_core(parts):
    if parts in HOT_EXPLICIT_CORE_PATHS:
        return False
    if len(parts) >= 3 and parts[:3] == ("deeptutor", "api", "contracts"):
        return True
    if any(parts[: len(prefix)] == prefix for prefix in COLD_CORE_PREFIXES):
        return True
    if len(parts) >= 4 and parts[:3] == ("deeptutor", "api", "routers"):
        return parts[3] not in HOT_API_ROUTERS
    if len(parts) >= 3 and parts[:2] == ("deeptutor", "services"):
        return parts[2] not in HOT_SERVICES_ENTRIES
    return False


def _write_deterministic_stored(archive, arcname, data):
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_DATE_TIME)
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = 0o644 << 16
    archive.writestr(info, data, compress_type=zipfile.ZIP_STORED)


def sources(root, items, *, exclude_core=False):
    for item in items:
        if item.is_dir():
            for source in item.rglob("*.py"):
                rel_parts = source.relative_to(root).parts
                if {"__pycache__", "tests", "test", "site-packages"}.intersection(rel_parts):
                    continue
                if exclude_core and _is_excluded_core(rel_parts):
                    continue
                yield source
        elif item.is_file():
            yield item


def build(core, stdlib, site, *, archive_timestamps=False, math_cache=False):
    destination = core / "deeptutor" / "_desktop_startup.zip"
    project = [core / "deeptutor"]
    standard = [
        path
        for path in stdlib.iterdir()
        if path.name not in COLD_STDLIB_EXCLUDES
        and (path.suffix == ".py" or (path / "__init__.py").is_file())
    ]
    third_party = [
        site / name if (site / name).is_dir() else site / (name + ".py")
        for name in HOT_DISTRIBUTIONS
    ]
    groups = (("stdlib", stdlib, standard), ("site", site, third_party), ("core", core, project))
    _build_archive(destination, groups, archive_timestamps)
    if math_cache:
        # An isolated plot starts a new interpreter with bytecode writes disabled.
        # Keep this off the normal desktop startup path and inside the signed runtime.
        math_packages = [site / "mpmath", site / "sympy"]
        _build_archive(
            destination.with_name("_desktop_math.zip"),
            [("site", site, math_packages)],
            archive_timestamps,
        )


def _build_archive(destination, groups, archive_timestamps):
    index = {}
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / destination.name
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_STORED) as archive:
            # Order stable stdlib + site bytecode BEFORE volatile app core bytecode
            # so MSIX MakeAppx 64 KiB Deflate blocks stay aligned across minor updates.
            for kind, root, entries in groups:
                for source in sorted(sources(root, entries, exclude_core=(kind == "core"))):
                    relative = source.relative_to(root)
                    names = list(relative.with_suffix("").parts)
                    if names[-1] == "__init__":
                        names.pop()
                    if not names or not all(item.isidentifier() for item in names):
                        continue
                    name = ".".join(names)
                    token = "mod" + str(len(index))
                    bytecode = Path(directory) / f"{token}.pyc"
                    try:
                        py_compile.compile(
                            str(source),
                            cfile=str(bytecode),
                            dfile=relative.as_posix(),
                            doraise=True,
                            invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
                        )
                        raw_pyc = bytecode.read_bytes()
                        # Zero bytes [8:12] (source mtime) in the 16-byte TIMESTAMP .pyc header
                        # so unchanged stdlib/site bytecode is byte-for-byte identical across CI builds.
                        # DesktopImports validates source identity via startup-index.json, and both
                        # _WindowsBytecode and zipimport accept a zeroed timestamp when no .py is in zip.
                        if len(raw_pyc) >= 16:
                            raw_pyc = raw_pyc[:8] + b"\x00\x00\x00\x00" + raw_pyc[12:]
                        _write_deterministic_stored(archive, token + ".pyc", raw_pyc)
                    finally:
                        bytecode.unlink(missing_ok=True)
                    stat = source.stat()
                    if archive_timestamps and not source.is_symlink():
                        # The portable tar preserves seconds. Normalize the staged copy
                        # so a normal install matches exactly; later edits still hash.
                        stamp = stat.st_mtime_ns // 1_000_000_000 * 1_000_000_000
                        if stat.st_mtime_ns != stamp:
                            os.utime(source, ns=(stat.st_atime_ns, stamp))
                            stat = source.stat()
                    index[name] = [
                        kind,
                        relative.as_posix(),
                        stat.st_size,
                        stat.st_mtime_ns,
                        hashlib.sha256(source.read_bytes()).hexdigest(),
                        token,
                    ]
            _write_deterministic_stored(
                archive,
                "startup-index.json",
                json.dumps(
                    {
                        "magic": importlib.util.MAGIC_NUMBER.hex(),
                        "optimize": sys.flags.optimize,
                        "modules": index,
                    },
                    separators=(",", ":"),
                ).encode("utf-8"),
            )
        tmp_dest = destination.parent / f".{destination.name}.{os.getpid()}.tmp"
        try:
            shutil.copyfile(staged, tmp_dest)
            os.replace(tmp_dest, destination)
        except Exception:
            tmp_dest.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--runtime", type=Path)
    group.add_argument("--core", type=Path)
    args = parser.parse_args()
    if args.runtime:
        core = args.runtime / "core"
        python = args.runtime / "python"
        stdlib = python / (
            "Lib"
            if os.name == "nt"
            else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
        )
        site = stdlib / "site-packages"
    else:
        core = args.core
        stdlib = Path(sysconfig.get_path("stdlib"))
        site = Path(sysconfig.get_path("purelib"))
    build(
        core.resolve(),
        stdlib,
        site,
        archive_timestamps=args.runtime is not None,
        math_cache=args.runtime is not None and os.name == "nt",
    )
