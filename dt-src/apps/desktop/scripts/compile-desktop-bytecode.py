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
# from the startup bytecode ZIP to keep the archive lean and diff-friendly.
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
    }
)

COLD_CORE_PREFIXES = (
    ("deeptutor", "eval"),
    ("deeptutor", "learning", "atlas", "kc_templates"),
)


def _is_excluded_core(parts):
    return any(parts[: len(prefix)] == prefix for prefix in COLD_CORE_PREFIXES)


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


def build(core, stdlib, site, *, archive_timestamps=False):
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
    index = {}
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / destination.name
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_STORED) as archive:
            # Order stable stdlib + site bytecode BEFORE volatile app core bytecode
            # so MSIX MakeAppx 64 KiB Deflate blocks stay aligned across minor updates.
            for kind, root, entries in (
                ("stdlib", stdlib, standard),
                ("site", site, third_party),
                ("core", core, project),
            ):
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
    build(core.resolve(), stdlib, site, archive_timestamps=args.runtime is not None)
