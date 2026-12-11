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
