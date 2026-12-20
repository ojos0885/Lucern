"""The first desktop navigation exercises package exports, file locks and learner scope."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading


def test_public_exports_survive_simultaneous_desktop_imports():
    source = """
import importlib, concurrent.futures, threading, sys
packages = ["deeptutor.reading", "deeptutor.learning"]
for name in packages:
    pkg = importlib.import_module(name)
    assert name + ".models" not in sys.modules, name
    assert set(pkg.__all__) <= set(dir(pkg))
names = packages + [p+".models" for p in packages] + [
    "deeptutor.reading.service", "deeptutor.reading.store",
    "deeptutor.reading.export", "deeptutor.reading.search",
]
barrier = threading.Barrier(len(names))
def load(name):
    barrier.wait(timeout=15)
    pkg = importlib.import_module(name)
    if name in packages:
        for item in pkg.__all__:
            assert getattr(pkg, item) is not None, item
with concurrent.futures.ThreadPoolExecutor(len(names)) as pool:
    list(pool.map(load, names))
for name in packages:
    pkg = importlib.import_module(name)
    for item in pkg.__all__:
        symbol = getattr(pkg, item)
        assert symbol is getattr(pkg, item)
"""
    subprocess.run(
        [sys.executable, "-c", source],
        cwd=Path(__file__).resolve().parents[2],
        check=True,
        timeout=55,
    )


def test_local_waiters_take_real_file_lock_in_turn(tmp_path, monkeypatch):
    from deeptutor.utils import file_lock as locks

    owner_ready = threading.Event()
    release = threading.Event()
    others = threading.Event()
    entered = threading.Event()
    attempts = []

    class Probe:
        LK_LOCK = 1
        LK_UNLCK = 0

        @classmethod
        def locking(cls, fd, mode, n):
            attempts.append(mode)
            if mode == cls.LK_LOCK and owner_ready.is_set():
                entered.set()

    monkeypatch.setattr(locks, "msvcrt", Probe)
    monkeypatch.setattr(locks, "fcntl", None)
    path = tmp_path / "profile.lock"

    def hold():
        with locks.exclusive_lock(path):
            owner_ready.set()
            assert release.wait(5)

    def next_worker():
        assert owner_ready.wait(5)
        others.set()
        with locks.exclusive_lock(path):
            assert release.is_set()

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(hold), pool.submit(next_worker)
        try:
            assert others.wait(4)
            assert not entered.wait(0.05)
        finally:
            release.set()
        a.result(timeout=5)
        b.result(timeout=5)
    assert attempts == [1, 0, 1, 0]


def test_topic_does_not_borrow_a_different_learners_curve(monkeypatch):
    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS, normalize_fsrs_weights
    from deeptutor.multi_user import context
    from deeptutor.services.cognition.store import _weights
    from deeptutor.services.workspace import get_content_workspace_service

    monkeypatch.setattr(context, "current_account_id", lambda: "learner-a")
    monkeypatch.setattr(get_content_workspace_service(), "is_single_workspace_mode", lambda: True)
    monkeypatch.setattr("deeptutor.services.workspace.context.current_workspace_id", lambda: "")
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute(
            "CREATE TABLE practice_personalized_fsrs "
            "(singleton_id INTEGER, weights_json TEXT, active INTEGER, reset_at REAL)"
        )
        personal = list(DEFAULT_FSRS_WEIGHTS)
        personal[0] *= 1.25
        conn.execute(
            "INSERT INTO practice_personalized_fsrs VALUES(1, ?, 1, NULL)", (json.dumps(personal),)
        )
        assert _weights(conn, learner_id="learner-a") == normalize_fsrs_weights(personal)
        assert _weights(conn, learner_id="learner-b") == DEFAULT_FSRS_WEIGHTS
        conn.execute("UPDATE practice_personalized_fsrs SET active=0, reset_at=100")
        assert _weights(conn, learner_id="learner-a") == DEFAULT_FSRS_WEIGHTS


def test_http_and_websocket_guards_leave_loop_free_and_recheck_each_request(monkeypatch):
    import asyncio

    from deeptutor.api import local_origin_guard as guard

    owner = threading.get_ident()
    checked, allowed, sent = [], [], []

    def evaluate(scope):
        checked.append(threading.get_ident())
        if len(checked) % 2 == 0:
            return 403, "Not permitted"
        return None

    async def downstream(scope, receive, send):
        assert threading.get_ident() == owner
        allowed.append(scope["type"])

    async def send(event):
        sent.append(event)

    async def probe():
        middleware = guard.LocalOriginHostGuardMiddleware(downstream)
        for protocol in ("http", "websocket"):
            for _ in range(2):
                await middleware({"type": protocol, "path": "/api/modules"}, None, send)

    monkeypatch.setattr(guard, "_evaluate_scope", evaluate)
    asyncio.run(probe())
    assert len(checked) == 4 and owner not in checked
    assert allowed == ["http", "websocket"]
    assert sent[0]["status"] == 403
    assert sent[-1]["code"] == 4003


def test_slim_catalog_preserves_every_install_state_without_mounting_courses(tmp_path):
    from types import SimpleNamespace

    from deeptutor.learning.atlas.pack_manager import AtlasPackManager

    builtins = tmp_path / "atlas"
    calls = []

    def get_registry():
        calls.append(True)
        return SimpleNamespace(is_subject_installed=lambda sid: sid == "h_math")

    mgr = AtlasPackManager(
        packs_root=tmp_path / "packs",
        builtin_atlas_dir=builtins,
        registry_getter=get_registry,
        offline_only=True,
    )
    initial = mgr.get_catalog_view()
    assert initial["installed_count"] == 0 and initial["total_count"] == 10
    records = {}
    for entry in initial["packs"]:
        sid = entry["subject_id"]
        p = tmp_path / "courses" / sid
        p.mkdir(parents=True)
        records[sid] = {"active_dir": str(p), "version": entry["version"], "local_size_bytes": 20}
    mgr._write_installed_index(records)
    full = mgr.get_catalog_view()
    assert full["installed_count"] == 10 and full["total_installed_bytes"] == 200
    assert all(entry["installed_source"] == "pack" for entry in full["packs"])
    records["h_math"]["active_dir"] = str(tmp_path / "missing")
    mgr._write_installed_index(records)
    missing = mgr.get_catalog_view()
    assert missing["installed_count"] == 9 and missing["missing_restored_subjects"] == ["h_math"]
    assert calls == []

    # A source install must still distinguish an available directory from a mounted subject.
    for sid in ("h_math", "h_chem"):
        folder = builtins / "subjects" / sid
        folder.mkdir(parents=True)
        (folder / "curriculum_plan.json").write_text("{}", encoding="utf8")
    mgr._write_installed_index({})
    view = mgr.get_catalog_view()
    assert calls == [True]
    assert [item["subject_id"] for item in view["packs"] if item["installed"]] == ["h_math"]
