from unittest.mock import Mock
import asyncio
from contextvars import copy_context

import pytest

from deeptutor.modules import catalog


def test_navigation_keeps_module_selection_without_running_environment_diagnostics(monkeypatch):
    from deeptutor.__version__ import __version__

    monkeypatch.setattr(catalog, "source_checkout", lambda: False)
    monkeypatch.setattr(catalog, "installed", lambda name: name != "courses")
    monkeypatch.setattr(catalog, "selection", lambda: {"knowledge": False})
    module_versions = {m["distribution"]: __version__ for m in catalog.manifests().values()}
    module_versions["deeptutor-solve"] = "0.0.1"
    monkeypatch.setattr(catalog, "_package_version", module_versions.get)
    monkeypatch.setattr(catalog.shutil, "which", lambda name: None)
    full = catalog.module_statuses()
    assert any(row["issues"] for row in full)

    monkeypatch.setattr(catalog, "_package_version", module_versions.__getitem__)
    monkeypatch.setattr(catalog.shutil, "which", Mock(side_effect=AssertionError))
    navigation = catalog.module_statuses(navigation_only=True)
    assert navigation == [
        {key: row[key] for key in ("id", "installed", "enabled", "navigation")} for row in full
    ]
    rows = {row["id"]: row for row in navigation}
    assert rows["core"]["enabled"]
    assert not rows["courses"]["installed"]
    assert not rows["solve"]["enabled"]
    assert not rows["reading"]["enabled"]  # Reading depends on disabled knowledge.


def test_validation_reuses_selection_and_restores_it_after_errors(monkeypatch):
    selected = {}
    read_selection = Mock(side_effect=lambda: dict(selected))
    monkeypatch.setattr(catalog, "selection", read_selection)
    monkeypatch.setattr(catalog, "source_checkout", lambda: True)

    with pytest.raises(RuntimeError, match="invalid registry"):
        with catalog.module_validation_snapshot():
            assert catalog.module_enabled("solve")
            assert catalog.module_enabled("solve")
            read_selection.assert_called_once_with()
            selected["solve"] = False
            with catalog.module_validation_snapshot():
                assert not catalog.module_enabled("solve")
            assert catalog.module_enabled("solve")
            assert not catalog.module_enabled("solve", selected={"solve": False})
            raise RuntimeError("invalid registry")

    assert not catalog.module_enabled("solve")


def test_inherited_worker_context_expires_with_snapshot(monkeypatch):
    selected = {}
    monkeypatch.setattr(catalog, "selection", lambda: dict(selected))
    monkeypatch.setattr(catalog, "source_checkout", lambda: True)
    with catalog.module_validation_snapshot():
        inherited = copy_context()
        assert inherited.run(catalog.module_enabled, "solve")
    selected["solve"] = False
    assert not inherited.run(catalog.module_enabled, "solve")
    selected["solve"] = True
    assert inherited.run(catalog.module_enabled, "solve")


@pytest.mark.asyncio
async def test_background_task_does_not_keep_startup_module_selection(monkeypatch):
    selected = {}
    monkeypatch.setattr(catalog, "selection", lambda: dict(selected))
    monkeypatch.setattr(catalog, "source_checkout", lambda: True)
    ready = asyncio.Event()

    async def background():
        await ready.wait()
        return catalog.module_enabled("solve")

    with catalog.module_validation_snapshot():
        task = asyncio.create_task(background())
        assert catalog.module_enabled("solve")
    selected["solve"] = False
    ready.set()
    assert not await task

