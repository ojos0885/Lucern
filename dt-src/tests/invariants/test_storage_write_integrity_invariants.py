"""Audit 6. A partial write must not destroy unrelated or newer state."""

from concurrent.futures import ThreadPoolExecutor
import errno
import json
import multiprocessing
import os
from pathlib import Path
from threading import Barrier

import pytest

from deeptutor.core.errors import AccessError
from deeptutor.services.config import capabilities_settings as capabilities
from deeptutor.services.config.model_catalog import ModelCatalogService
from deeptutor.services.courses import CourseService
from deeptutor.services.learning_journal.store import LearningJournalStore
from deeptutor.services.path_service import PathService
from deeptutor.services.settings.interface_settings import atomic_update
from deeptutor.services.settings.provider_edit import merge_provider_edit
from deeptutor.utils.config_manager import ConfigManager


@pytest.mark.parametrize("kind", ["courses", "interface"])
@pytest.mark.parametrize("damage", [None, b'{"unfinished":', b"[]", b"\xff"])
def test_unreadable_document_never_becomes_a_write_base(tmp_path, monkeypatch, kind, damage):
    courses = CourseService(tmp_path / "courses")
    if kind == "courses":
        target = courses.index_file
        courses.create(name="Existing")

        def edit():
            courses.create(name="Added")

    else:
        target = tmp_path / "interface.json"
        target.write_text('{"theme":"dark","language":"en"}', encoding="utf-8")

        def edit():
            atomic_update(target, lambda current: {**current, "language": "zh"})

    original = target.read_bytes()
    with monkeypatch.context() as fault:
        if damage is None:
            if kind == "courses":
                read = Path.read_text

                def read_text(path, *args, **kwargs):
                    if path == target:
                        raise PermissionError("transient read failure")
                    return read(path, *args, **kwargs)

                fault.setattr(Path, "read_text", read_text)
            else:
                from deeptutor.services.settings import interface_settings

                fault.setattr(interface_settings, "open", _deny_read, raising=False)
        else:
            target.write_bytes(damage)
        before = target.read_bytes()
        with pytest.raises(AccessError) as error:
            edit()
        assert error.value.status_code == 503
        assert target.read_bytes() == before

    if damage is not None:
        target.write_bytes(original)
    edit()
    if kind == "courses":
        assert [c.name for c in courses.list_courses()] == ["Existing", "Added"]
    else:
        assert json.loads(target.read_bytes()) == {"theme": "dark", "language": "zh"}


def test_preferences_survive_a_reader_during_replacement(tmp_path, monkeypatch):
    target = tmp_path / "interface.json"
    target.write_text('{"language":"en"}', encoding="utf-8")
    replace = os.replace
    attempts = []
    mutations = []

    def update(current):
        mutations.append(current.copy())
        return {**current, "theme": "dark"}

    with target.open("rb") as reader:

        def replace_then_release(src, dst, *args, **kwargs):
            if Path(dst) != target:
                return replace(src, dst, *args, **kwargs)
            attempts.append(src)
            try:
                return replace(src, dst, *args, **kwargs)
            finally:
                if not reader.closed:
                    assert json.load(reader) == {"language": "en"}
                    reader.close()

        # Windows denies replacing this file while the reader is open.
        monkeypatch.setattr(os, "replace", replace_then_release)
        saved = atomic_update(target, update)

    assert mutations == [{"language": "en"}]
    assert len(attempts) == (2 if os.name == "nt" else 1)
    assert len(set(map(Path, attempts))) == 1
    assert json.loads(target.read_bytes()) == saved == {"language": "en", "theme": "dark"}


def test_preferences_do_not_retry_disk_errors_or_discard_the_old_file(tmp_path, monkeypatch):
    target = tmp_path / "interface.json"
    before = b'{"language":"en"}'
    target.write_bytes(before)
    attempts = []

    def full_disk(src, dst, *args, **kwargs):
        assert Path(dst) == target
        attempts.append(Path(src))
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(os, "replace", full_disk)
    with pytest.raises(AccessError) as error:
        atomic_update(target, lambda current: {**current, "theme": "dark"})

    assert error.value.status_code == 503
    assert len(attempts) == 1
    assert not attempts[0].exists()
    assert target.read_bytes() == before


def _deny_read(*args, **kwargs):
    raise PermissionError("transient read failure")


@pytest.fixture
def yaml_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(capabilities, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(ConfigManager, "_instance", None)
    main = ConfigManager(tmp_path).config_path
    main.parent.mkdir(parents=True, exist_ok=True)
    main.write_bytes(b"other: true\n")
    agents = main.with_name("agents.yaml")
    agents.write_bytes(b"# keep formatting\r\ncapabilities: {}\r\n")
    return agents, main


def test_concurrent_capability_patches_compose(yaml_paths):
    start = Barrier(2, timeout=10)

    def patch(fields):
        start.wait()
        capabilities.save_capabilities_settings({"visualize": fields})

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(patch, [{"max_tokens": 32000}, {"temperature": 0.7}]))
    assert capabilities.get_visualize_params() == {"max_tokens": 32000, "temperature": 0.7}


@pytest.mark.parametrize("existing", [True, False])
def test_second_replace_failure_rolls_back_first_file(yaml_paths, monkeypatch, existing):
    agents, main = yaml_paths
    if not existing:
        agents.unlink()
    before = {p: p.read_bytes() for p in yaml_paths if p.exists()}
    replace = os.replace

    attempts = 0

    def fail_main(src, dst):
        nonlocal attempts
        if Path(dst) == main:
            assert b"22000" in agents.read_bytes()
            raise OSError("main publish failed")
        if Path(dst) == agents:
            attempts += 1
            if attempts == 2:
                raise PermissionError("one transient sharing violation during rollback")
        return replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_main)
    with pytest.raises(OSError, match="main publish failed"):
        capabilities.save_capabilities_settings({"solve": {"max_tokens": 22000, "max_rounds": 9}})
    assert attempts == (3 if existing else 1)
    assert {p: p.read_bytes() for p in yaml_paths if p.exists()} == before
    assert all(p in yaml_paths or p.suffix == ".lock" for p in main.parent.iterdir())


def test_two_stale_provider_previews_commit_only_their_own_patch(tmp_path):
    store = ModelCatalogService(tmp_path / "catalog.json")
    initial = store.load()
    initial["connections"] = [{"id": key, "provider": "custom"} for key in ("a", "b")]
    initial["services"]["llm"]["profiles"] = [
        {"id": key, "binding": "custom", "connection_id": key, "models": []}
        for key in ("a", "b")
    ]
    store.save(initial)
    ready = Barrier(2, timeout=10)

    def patch(key):
        proposed = merge_provider_edit(
            store.load(),
            "llm",
            {"id": key, "label": key, "connection_id": key},
            connection={"id": key, "name": "edited-" + key},
        )
        ready.wait()  # Both previews predate either commit.
        store.apply(proposed)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(patch, ["a", "b"]))
    saved = store.load()
    assert [p.get("label") for p in saved["services"]["llm"]["profiles"]] == ["a", "b"]
    assert [c["name"] for c in saved["connections"]] == ["edited-a", "edited-b"]


def test_late_commands_cannot_address_a_new_record(tmp_path, monkeypatch):
    paths = PathService(workspace_root=tmp_path / "data")
    monkeypatch.setattr("deeptutor.services.learning_journal.store.get_path_service", lambda: paths)
    store = LearningJournalStore()
    old = store.add_record(title="A", insight="first", manual=True)
    assert old.record_id == "lr_0001"
    assert store.delete_record(old.record_id).accepted
    reopened = LearningJournalStore()
    new = reopened.add_record(title="B", insight="second", manual=True)
    assert new.record_id == "lr_0002"
    before = reopened.journal_path().read_bytes()
    assert not reopened.update_record(old.record_id, title="stale").accepted
    assert not reopened.delete_record(old.record_id).accepted
    assert reopened.journal_path().read_bytes() == before
    assert reopened.load().records[0].title == "B"


def _save_in_separate_process(root, field, start):
    # An independent interpreter has its own RLocks and ConfigManager cache.
    capabilities.PROJECT_ROOT = root
    ConfigManager.reset_for_tests()
    ConfigManager(root)
    patch = (
        {"max_tokens": 30000, "max_rounds": 9}
        if field == "a"
        else {"temperature": 0.6, "max_replans": 3}
    )
    start.wait()
    capabilities.save_capabilities_settings({"solve": patch})
    start.wait()
    atomic_update(root / "interface.json", lambda old: {**old, field: True})


@pytest.mark.skipif(os.name != "nt", reason="mandatory byte-range locking on Windows")
def test_first_writers_lock_the_empty_file_without_a_racy_initial_write(tmp_path):
    import msvcrt

    from deeptutor.services.file_io import file_write_lock

    document = tmp_path / "interface.json"
    lock = document.with_suffix(".lock")
    with file_write_lock(document), lock.open("r+b") as contender:
        # The very first write must already be protected. Two processes can
        # both observe an empty file, then one flushes over a locked byte.
        assert lock.stat().st_size == 0
        with pytest.raises(OSError):
            msvcrt.locking(contender.fileno(), msvcrt.LK_NBLCK, 1)

    with lock.open("r+b") as contender:
        msvcrt.locking(contender.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(contender.fileno(), msvcrt.LK_UNLCK, 1)


def test_process_local_locks_are_not_the_only_write_guard(tmp_path, yaml_paths):
    context = multiprocessing.get_context("spawn")
    start = context.Barrier(2, timeout=20)
    writers = [
        context.Process(target=_save_in_separate_process, args=(tmp_path, key, start))
        for key in ("a", "b")
    ]
    for process in writers:
        process.start()
    try:
        for process in writers:
            process.join(timeout=40)
            assert process.exitcode == 0
    finally:
        for process in writers:
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
    assert capabilities.get_solve_params() == {
        "max_tokens": 30000,
        "temperature": 0.6,
        "max_rounds": 9,
        "max_replans": 3,
    }
    assert json.loads((tmp_path / "interface.json").read_bytes()) == {"a": True, "b": True}


def test_courses_with_same_clock_tick_keep_creation_order_after_rename(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr("deeptutor.services.courses.time", SimpleNamespace(time=lambda: 1234.0))
    store = CourseService(tmp_path / "courses")
    first = store.create(name="Zoology")
    second = store.create(name="Algebra")
    assert first.created_at == second.created_at
    store.update(first.id, name="World history")
    reopened = CourseService(tmp_path / "courses")
    assert [course.id for course in reopened.list_courses()] == [first.id, second.id]
