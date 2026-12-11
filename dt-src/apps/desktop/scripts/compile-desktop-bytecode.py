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


def sources(root, items):
    for item in items:
        if item.is_dir():
            for source in item.rglob("*.py"):
                if not {"__pycache__", "tests", "test", "site-packages"}.intersection(
                    source.relative_to(root).parts
                ):
                    yield source
        elif item.is_file():
            yield item


def build(core, stdlib, site, *, archive_timestamps=False):
    destination = core / "deeptutor" / "_desktop_startup.zip"
    project = [core / "deeptutor"]
    standard = [
        path
        for path in stdlib.iterdir()
        if path.name
        not in {
            "site-packages",
            "dist-packages",
            "test",
            "turtledemo",
            "tkinter",
            "idlelib",
            "ensurepip",
        }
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
            for kind, root, entries in (
                ("core", core, project),
                ("stdlib", stdlib, standard),
                ("site", site, third_party),
            ):
                for source in sorted(sources(root, entries)):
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
                        archive.write(bytecode, token + ".pyc")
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
            archive.writestr(
                "startup-index.json",
                json.dumps(
                    {
                        "magic": importlib.util.MAGIC_NUMBER.hex(),
                        "optimize": sys.flags.optimize,
                        "modules": index,
                    },
                    separators=(",", ":"),
                ),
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
