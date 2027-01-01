from importlib import machinery, util
import json
import os
from pathlib import Path
import sys
import zipimport

import pytest

from deeptutor.runtime.desktop_imports import DesktopImports, _WindowsBytecode


@pytest.mark.parametrize("portable", [False, True])
@pytest.mark.parametrize("archive_factory", [zipimport.zipimporter, _WindowsBytecode])
def test_compiled_package_keeps_resources_source_provenance_and_normal_fallback(
    tmp_path, monkeypatch, archive_factory, portable
):
    from importlib import resources

    compiler = (
        Path(__file__).resolve().parents[2] / "apps/desktop/scripts/compile-desktop-bytecode.py"
    )
    spec = util.spec_from_file_location("_startup_compiler", compiler)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    core, std, site = (tmp_path / item for item in ("core", "stdlib", "site"))
    package = core / "deeptutor"
    package.mkdir(parents=True)
    example = std / "example_desktop_fixture"
    example.mkdir(parents=True)
    site.mkdir()
    (example / "__init__.py").write_text("value = 'original'\n", encoding="utf-8")
    (example / "sample.txt").write_text("package resource", encoding="utf-8")
    (example / "fresh.py").write_text("value = 10\n", encoding="utf-8")
    fresh_module = example / "fresh.py"
    stamp = 1_725_000_000_345_600_000
    os.utime(fresh_module, ns=(stamp, stamp))
    original_stamp = fresh_module.stat().st_mtime_ns
    module.build(core, std, site, archive_timestamps=portable)
    expected = original_stamp // 1_000_000_000 * 1_000_000_000 if portable else original_stamp
    assert fresh_module.stat().st_mtime_ns == expected
    archive = archive_factory(str(package / "_desktop_startup.zip"))
    index = json.loads(archive.get_data("startup-index.json"))
    assert index["modules"]["example_desktop_fixture.fresh"][3] == expected
    finder = DesktopImports(
        archive,
        index["modules"],
        {"core": str(core), "stdlib": str(std), "site": str(site)},
    )
    monkeypatch.syspath_prepend(str(std))
    monkeypatch.setattr(sys, "meta_path", [finder, *sys.meta_path])
    try:
        import example_desktop_fixture  # type: ignore[import-not-found]

        assert example_desktop_fixture.value == "original"
        assert example_desktop_fixture.__file__ == str(example / "__init__.py")
        assert (
            resources.files(example_desktop_fixture).joinpath("sample.txt").read_text()
            == "package resource"
        )
        fresh_module.write_text("value = 99\n", encoding="utf-8")
        os.utime(fresh_module, ns=(stamp, stamp + 5_000_000_000))
        from example_desktop_fixture import fresh  # type: ignore[import-not-found]

        assert fresh.value == 99 and type(fresh.__loader__) is machinery.SourceFileLoader
        override = tmp_path / "override"
        override.mkdir()
        (override / "example_desktop_fixture.py").write_text(
            "value = 'override'\n", encoding="utf-8"
        )
        monkeypatch.syspath_prepend(str(override))
        assert finder.find_spec("example_desktop_fixture", None) is None
    finally:
        if isinstance(archive, _WindowsBytecode):
            archive.stream.close()
        sys.modules.pop("example_desktop_fixture.fresh", None)
        sys.modules.pop("example_desktop_fixture", None)


def test_startup_zip_orders_stdlib_before_core_and_excludes_cold_subtrees(tmp_path):
    import zipfile

    compiler = (
        Path(__file__).resolve().parents[2] / "apps/desktop/scripts/compile-desktop-bytecode.py"
    )
    spec = util.spec_from_file_location("_startup_compiler_det", compiler)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)

    core, std, site = (tmp_path / item for item in ("core", "stdlib", "site"))
    (core / "deeptutor" / "api").mkdir(parents=True)
    (core / "deeptutor" / "eval").mkdir(parents=True)
    (core / "deeptutor" / "learning" / "atlas" / "kc_templates").mkdir(parents=True)
    (std / "pydoc_data").mkdir(parents=True)
    site.mkdir(parents=True)

    (core / "deeptutor" / "__init__.py").write_text("X = 1\n", encoding="utf-8")
    (core / "deeptutor" / "api" / "hello.py").write_text("MSG = 'v1'\n", encoding="utf-8")
    (core / "deeptutor" / "eval" / "bench.py").write_text("BENCH = 1\n", encoding="utf-8")
    (core / "deeptutor" / "learning" / "atlas" / "kc_templates" / "tpl.py").write_text(
        "TPL = 1\n", encoding="utf-8"
    )
    (std / "std_sample.py").write_text("STD = 123\n", encoding="utf-8")
    (std / "pydoc_data" / "__init__.py").write_text("DOC = 1\n", encoding="utf-8")
    (std / "turtle.py").write_text("TURTLE = 1\n", encoding="utf-8")

    module.build(core, std, site, archive_timestamps=True)
    zip_path = core / "deeptutor" / "_desktop_startup.zip"
    with zipfile.ZipFile(zip_path) as zf:
        index1 = json.loads(zf.read("startup-index.json"))
        infos = zf.infolist()
        assert all(info.date_time == (2024, 1, 1, 0, 0, 0) for info in infos)
        std_tok = index1["modules"]["std_sample"][5]
        core_tok = index1["modules"]["deeptutor.api.hello"][5]
        assert int(std_tok.removeprefix("mod")) < int(core_tok.removeprefix("mod"))
        assert "pydoc_data" not in index1["modules"]
        assert "turtle" not in index1["modules"]
        assert "deeptutor.eval.bench" not in index1["modules"]
        assert "deeptutor.learning.atlas.kc_templates.tpl" not in index1["modules"]
        std_bytes_1 = zf.read(std_tok + ".pyc")

    # Mutating app code + shifting stdlib mtime must leave stdlib .pyc bytes bit-identical!
    (core / "deeptutor" / "api" / "hello.py").write_text(
        "MSG = 'v2-longer-edit'\n", encoding="utf-8"
    )
    os.utime(std / "std_sample.py", (1_700_000_000, 1_700_000_000))
    module.build(core, std, site, archive_timestamps=True)
    with zipfile.ZipFile(zip_path) as zf:
        index2 = json.loads(zf.read("startup-index.json"))
        std_tok_2 = index2["modules"]["std_sample"][5]
        assert std_tok_2 == std_tok
        assert zf.read(std_tok_2 + ".pyc") == std_bytes_1


def test_packaged_math_workers_use_an_independent_relocatable_cache(tmp_path, monkeypatch):
    """SymPy imports count against the same two seconds as the plot itself."""
    import sysconfig
    import zipfile

    from deeptutor.runtime import desktop_imports

    compiler = (
        Path(__file__).resolve().parents[2] / "apps/desktop/scripts/compile-desktop-bytecode.py"
    )
    spec = util.spec_from_file_location("_worker_compiler", compiler)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    core, std, site = (tmp_path / item for item in ("core", "stdlib", "site"))
    package = core / "deeptutor"
    package.mkdir(parents=True)
    std.mkdir()
    for name in ("sympy", "mpmath", "other"):
        dependency = site / name
        (dependency / "tests").mkdir(parents=True)
        (dependency / "__init__.py").write_text("value = 20\n", encoding="utf-8")
        (dependency / "tests/test_dummy.py").write_text("value = 21\n", encoding="utf-8")
    module.build(core, std, site, archive_timestamps=True, math_cache=True)
    with zipfile.ZipFile(package / "_desktop_startup.zip") as startup:
        assert "sympy" not in json.loads(startup.read("startup-index.json"))["modules"]
    with zipfile.ZipFile(package / "_desktop_math.zip") as cache:
        assert set(json.loads(cache.read("startup-index.json"))["modules"]) == {"mpmath", "sympy"}

    monkeypatch.syspath_prepend(str(site))
    monkeypatch.setattr(sysconfig, "get_path", lambda _: str(site))
    monkeypatch.setattr(sys, "meta_path", sys.meta_path.copy())
    desktop_imports.enable_math(str(core))
    finder = next(
        f for f in sys.meta_path if isinstance(f, DesktopImports) and "mpmath" in f.modules
    )
    try:
        found = finder.find_spec("sympy", None)
        assert found.loader.get_code("sympy").co_filename == str(site / "sympy/__init__.py")
        (site / "sympy/__init__.py").write_text("value = 3300\n", encoding="utf-8")
        assert finder.find_spec("sympy", None) is None  # never run stale code
    finally:
        if isinstance(finder.archive, _WindowsBytecode):
            finder.archive.stream.close()


def test_lazy_desktop_import_defers_stream_cleanup_and_heavy_providers(tmp_path):
    """Stream and worker helpers must stay off the desktop readiness path."""
    import subprocess

    root = Path(__file__).resolve().parents[2]
    env = {
        **os.environ,
        "DEEPTUTOR_HOME": str(tmp_path),
        "DEEPTUTOR_DATA_DIR": str(tmp_path / "data"),
        "DEEPTUTOR_DESKTOP_LAZY_ROUTERS": "1",
        "DEEPTUTOR_DESKTOP_WARM_AFTER_HOME": "1",
        "DEEPTUTOR_DESKTOP_INSTANCE": "startup-test",
        "PYTHONPATH": str(root),
    }
    probe = """
import sys
import deeptutor.api.main
from deeptutor.runtime.memory_reclaim import should_use_ephemeral_worker

assert should_use_ephemeral_worker("pdf", estimated_pages=120, rss_bytes=1)[0]
cold = {
    "deeptutor.api.routers._streaming", "deeptutor.api.routers._websocket",
    "deeptutor.api.routers._stream_cleanup", "deeptutor.core.pure_math_sandbox",
    "deeptutor.api.routers.unified_ws", "deeptutor.api.routers.mastery_path",
    "jsonschema", "numpy", "scipy", "pandas", "torch", "onnxruntime",
    "transformers", "sentence_transformers", "litellm",
}
loaded = sorted(cold.intersection(sys.modules))
if loaded:
    raise RuntimeError(f"Unexpected cold-start imports: {loaded}")
assert not should_use_ephemeral_worker("sympy", code="1+1", rss_bytes=1)[0]
assert "deeptutor.core.pure_math_sandbox" in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
def windows_startup_archives(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from zipfile import ZipFile

    from deeptutor.runtime import desktop_imports

    package = tmp_path / "deeptutor"
    package.mkdir()
    opened, registered = [], []

    def track(filename):
        archive = _WindowsBytecode(filename)
        opened.append(archive.stream)
        return archive

    def create(index, name="_desktop_startup.zip"):
        path = package / name
        with ZipFile(path, "w") as archive:
            if index is not None:
                archive.writestr("startup-index.json", index)
        return path

    monkeypatch.setattr(sys, "meta_path", list(sys.meta_path))
    monkeypatch.setattr(desktop_imports, "os", SimpleNamespace(name="nt", path=os.path))
    monkeypatch.setattr(desktop_imports, "atexit", SimpleNamespace(register=registered.append))
    monkeypatch.setattr(desktop_imports, "_WindowsBytecode", track)
    try:
        yield desktop_imports, create, opened, registered
    finally:
        for stream in opened:
            stream.close()


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "truncated",
        "array",
        "abi",
        "optimize",
        "numeric",
        "boolean",
        "modules",
        "shape",
        "depth",
    ],
)
def test_rejected_windows_startup_zip_is_closed_immediately(
    tmp_path, windows_startup_archives, fault
):
    desktop, create, opened, registered = windows_startup_archives
    valid = {"magic": util.MAGIC_NUMBER.hex(), "optimize": sys.flags.optimize}
    payload = {
        "missing": None,
        "truncated": "{",
        "array": "[]",
        "abi": json.dumps({**valid, "magic": "old", "modules": {}}),
        "optimize": json.dumps({**valid, "optimize": sys.flags.optimize + 1, "modules": {}}),
        "numeric": json.dumps({**valid, "optimize": float(sys.flags.optimize), "modules": {}}),
        "boolean": json.dumps({**valid, "optimize": bool(sys.flags.optimize), "modules": {}}),
        "modules": json.dumps(valid),
        "shape": json.dumps({**valid, "modules": []}),
        "depth": "[" * (sys.getrecursionlimit() + 10) + "]" * (sys.getrecursionlimit() + 10),
    }[fault]
    path = create(payload)
    before = list(sys.meta_path)
    desktop.enable(str(tmp_path))
    assert sys.meta_path == before
    assert len(opened) == 1 and opened[0].fp is None
    assert registered == []
    # Windows must allow the next verified installation to replace the archive.
    path.rename(path.with_suffix(".old"))


def test_repeated_enable_owns_one_handle_per_distinct_archive(tmp_path, windows_startup_archives):
    desktop, create, opened, registered = windows_startup_archives
    payload = json.dumps(
        {"magic": util.MAGIC_NUMBER.hex(), "optimize": sys.flags.optimize, "modules": {}}
    )
    create(payload)
    create(payload, "_desktop_math.zip")
    before = len(sys.meta_path)
    for _ in range(3):
        desktop.enable(str(tmp_path))
        desktop.enable_math(str(tmp_path))
    assert len(sys.meta_path) == before + 2
    assert len(opened) == len(registered) == 2
    assert all(stream.fp is not None for stream in opened)
    for close in registered:
        close()
    assert all(stream.fp is None for stream in opened)


def test_simultaneous_cache_enable_discards_the_losing_handle(
    tmp_path, monkeypatch, windows_startup_archives
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    desktop, create, opened, registered = windows_startup_archives
    create(
        json.dumps(
            {"magic": util.MAGIC_NUMBER.hex(), "optimize": sys.flags.optimize, "modules": {}}
        )
    )
    factory = desktop._WindowsBytecode
    barrier = Barrier(2)

    def concurrent_open(filename):
        archive = factory(filename)
        barrier.wait(timeout=5)
        return archive

    monkeypatch.setattr(desktop, "_WindowsBytecode", concurrent_open)
    before = len(sys.meta_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(desktop.enable, str(tmp_path)) for _ in range(2)]
        for result in results:
            result.result(timeout=10)
    assert len(sys.meta_path) == before + 1
    assert len(registered) == 1
    assert sum(stream.fp is not None for stream in opened) == 1


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        (None, {}),
        (None, ["core"]),
        (0, "missing"),
        (0, []),
        (1, None),
        (1, "demo/other.py"),
        (1, "demo/../demo/leaf.py"),
        (4, None),
        (4, "not-a-digest"),
        (5, "../mod0"),
        (5, {}),
    ],
)
def test_malformed_cache_rows_fall_back_without_redirecting_source(tmp_path, field, bad):
    import hashlib

    package = tmp_path / "demo"
    package.mkdir()
    leaf = package / "leaf.py"
    leaf.write_bytes(b"value = 1\n")
    (package / "other.py").write_bytes(b"value = 1\n")
    stat = leaf.stat()
    digest = hashlib.sha256(leaf.read_bytes()).hexdigest()
    row = ["core", "demo/leaf.py", stat.st_size, stat.st_mtime_ns, digest, "mod0"]
    key = "demo.leaf"
    modules = {key: row.copy()}
    finder = DesktopImports(None, modules, {"core": str(tmp_path)})
    assert finder.find_spec(key, [str(package)]).origin == str(leaf)
    if field is None:
        modules[key] = bad
    else:
        row[field] = bad
        modules[key] = row
    assert finder.find_spec(key, [str(package)]) is None
    assert machinery.PathFinder.find_spec(key, [str(package)]).origin == str(leaf)


@pytest.mark.parametrize(
    "fault", [NotImplementedError("unsupported ZIP method"), RuntimeError("encrypted ZIP record")]
)
def test_unreadable_cached_record_uses_same_source_file(tmp_path, monkeypatch, fault):
    import hashlib
    from zipfile import ZipFile

    package = tmp_path / "demo"
    package.mkdir()
    leaf = package / "leaf.py"
    leaf.write_bytes(b"value = 42\n")
    archive_file = tmp_path / "cache.zip"
    with ZipFile(archive_file, "w") as archive:
        archive.writestr("mod0.pyc", b"unreadable")
    archive = _WindowsBytecode(archive_file)

    def fail(_name):
        raise fault

    try:
        monkeypatch.setattr(archive.stream, "read", fail)
        stat = leaf.stat()
        digest = hashlib.sha256(leaf.read_bytes()).hexdigest()
        row = ["core", "demo/leaf.py", stat.st_size, stat.st_mtime_ns, digest, "mod0"]
        finder = DesktopImports(archive, {"demo.leaf": row}, {"core": str(tmp_path)})
        spec = finder.find_spec("demo.leaf", [str(package)])
        module = util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.value == 42
        assert module.__file__ == str(leaf)
    finally:
        archive.stream.close()


def test_desktop_checks_the_staged_router_index_before_compilation():
    # Check the payload after pruning, including --assemble. The checkout
    # and a previously staged runtime can have different router sources.
    script = Path(__file__).resolve().parents[2] / "apps/desktop/scripts/build-runtime.mjs"
    assembly = script.read_text(encoding="utf-8").split("await pruneRuntime(", 1)[1]
    before_compile, sep, _ = assembly.partition("compile-desktop-bytecode.py")
    assert sep
    check = [line for line in before_compile.splitlines() if "build_router_index.py" in line]
    assert len(check) == 1
    assert "run(python," in check[0] and "path.join(runtime," in check[0]
    assert "core/scripts/build_router_index.py" in check[0] and "--check" in check[0]


def test_desktop_release_gates_every_runtime_build_on_an_up_to_date_router_index():
    import yaml

    from deeptutor.api.router_index_fingerprint import validate_router_index

    src = Path(__file__).resolve().parents[2]
    validate_router_index(src / "deeptutor/api")
    workflows = src.parent / ".github/workflows"
    jobs = yaml.safe_load((workflows / "desktop-release.yml").read_bytes())["jobs"]
    preflight = jobs["preflight"]
    assert not preflight.get("continue-on-error")
    checks = [
        step
        for step in preflight["steps"]
        if "scripts/build_router_index.py --check" in step.get("run", "")
    ]
    assert len(checks) == 1 and "if" not in checks[0] and not checks[0].get("continue-on-error")
    builders = [
        job
        for job in jobs.values()
        if any("npm run build:runtime" in step.get("run", "") for step in job.get("steps", []))
    ]
    assert builders
    for builder in builders:
        needs = builder.get("needs", [])
        assert "preflight" in ([needs] if isinstance(needs, str) else needs)


def test_desktop_handoff_health_budget_and_cancellation_cover_all_supervisor_calls():
    import re

    source = Path(__file__).resolve().parents[2] / "apps/desktop/src"
    modules = [path.read_text(encoding="utf-8") for path in source.rglob("*.mjs")]
    calls = [
        arguments
        for module in modules
        for arguments in re.findall(r"\.runtimeHealth\(([^)]*)\)", module)
    ]
    assert calls and all(".signal" in args for args in calls)

    runtime = (source / "runtime.mjs").read_text(encoding="utf-8")
    host = (source / "backup-host.mjs").read_text(encoding="utf-8")
    probe = re.search(r"async ownedBackendReady\([^)]*timeoutMs\s*=\s*(\d+)", runtime)
    rpc = re.search(r"Maintenance request timed out\..*?,\s*(\d+)\)", host)
    assert probe and rpc
    retries = [
        int(budget)
        for module in modules
        for budget in re.findall(r"\.ownedBackendReady\(\{[^}]*retryTimeoutMs:\s*(\d+)", module)
    ]
    assert retries
    assert int(probe[1]) + max(retries) < int(rpc[1])


def test_desktop_preview_consumers_cannot_reuse_loaded_without_admission():
    """Both managed and attached Windows launches must share invalidation handling."""
    import re

    source = Path(__file__).resolve().parents[2] / "apps/desktop/src"
    consumers = {}
    for path in source.rglob("*"):
        if path.suffix not in {".mjs", ".js", ".cjs"} or path.name == "desktop-navigation.mjs":
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"\bprepareDesktopPage\s*\(", text):
            consumers[path.name] = text

    assert {"main.mjs", "attached.mjs"} <= consumers.keys()
    for name, text in consumers.items():
        assert re.search(r"\b(handoffDesktopPage|paintAttachedDesktopPage)\s*\(", text), name
        raw_frame = r"\b(?:preload|prepared|preparedPage)\??\.(?:frame|loaded)\b"
        assert not re.search(raw_frame, text), name


@pytest.mark.parametrize("archive_factory", [zipimport.zipimporter, _WindowsBytecode])
def test_misdirected_startup_token_cannot_execute_a_different_module(
    tmp_path, monkeypatch, archive_factory
):
    import hashlib
    import py_compile
    from zipfile import ZipFile

    package = tmp_path / "demo"
    package.mkdir()
    target = package / "leaf.py"
    archive_file = tmp_path / "cache.zip"
    with ZipFile(archive_file, "w") as archive:
        for i, name in enumerate(("leaf", "other")):
            path = package / f"{name}.py"
            path.write_bytes(f"value = {i}\n".encode())
            bytecode = py_compile.compile(
                str(path),
                dfile=f"demo/{name}.py",
                doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
            )
            archive.write(bytecode, f"mod{i}.pyc")
            Path(bytecode).unlink()

    stat = target.stat()
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    row = ["core", "demo/leaf.py", stat.st_size, stat.st_mtime_ns, digest, "mod0"]
    archive = archive_factory(str(archive_file))
    finder = DesktopImports(archive, {"demo.leaf": row}, {"core": str(tmp_path)})
    fallbacks = []
    original = machinery.SourceFileLoader.get_code

    def record(loader, name):
        if name == "demo.leaf":
            fallbacks.append(loader.path)
        return original(loader, name)

    monkeypatch.setattr(machinery.SourceFileLoader, "get_code", record)
    try:
        for token in ("mod0", "mod1"):
            row[-1] = token
            spec = finder.find_spec("demo.leaf", [str(package)])
            module = util.module_from_spec(spec)
            spec.loader.exec_module(module)
            assert module.value == 0
            assert module.__file__ == str(target)
            assert fallbacks == ([] if token == "mod0" else [str(target)])
    finally:
        if isinstance(archive, _WindowsBytecode):
            archive.stream.close()


@pytest.mark.parametrize("kind", ["startup", "math"])
def test_failed_exit_registration_cannot_publish_a_closed_importer(
    tmp_path, monkeypatch, windows_startup_archives, kind
):
    desktop, create, opened, registered = windows_startup_archives
    name = f"_desktop_{kind}.zip"
    payload = json.dumps(
        {"magic": util.MAGIC_NUMBER.hex(), "optimize": sys.flags.optimize, "modules": {}}
    )
    path = create(payload, name)
    activate = desktop.enable if kind == "startup" else desktop.enable_math
    before = list(sys.meta_path)

    def reject(close):
        raise MemoryError("cannot allocate shutdown callback")

    with monkeypatch.context() as patch:
        patch.setattr(desktop.atexit, "register", reject)
        with pytest.raises(MemoryError, match="shutdown callback"):
            activate(str(tmp_path))
    assert sys.meta_path == before
    assert len(opened) == 1 and opened[0].fp is None
    assert registered == []
    path.rename(path.with_suffix(".old"))
    create(payload, name)
    activate(str(tmp_path))
    assert len(opened) == 2 and opened[1].fp is not None
    assert len(sys.meta_path) == len(before) + 1
    assert len(registered) == 1
    registered[0]()
    assert opened[1].fp is None


@pytest.mark.parametrize("method", ["enable", "enable_math"])
def test_missing_desktop_cache_does_not_load_archive_readers(tmp_path, method):
    import subprocess

    root = Path(__file__).resolve().parents[2]
    probe = """
import sys
sys.path.insert(0, sys.argv[1])
import deeptutor.runtime
before = set(sys.modules)
from deeptutor.runtime import desktop_imports
getattr(desktop_imports, sys.argv[3])(sys.argv[2])
assert not any(isinstance(x, desktop_imports.DesktopImports) for x in sys.meta_path)
extra = (set(sys.modules) - before) & {'zipfile', 'lzma', 'bz2', 'sysconfig'}
assert not extra, sorted(extra)
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-c", probe, str(root), str(tmp_path), method],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stderr
