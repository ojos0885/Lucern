"""Concurrent first writes must retain each billed attempt exactly once."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

from deeptutor.services.llm import usage_ledger


@pytest.mark.parametrize("trial", range(3))
def test_simultaneous_first_writers_and_duplicate_delivery(tmp_path, trial):
    path = tmp_path / f"ledger-{trial}.db"
    start = threading.Barrier(12)

    def record(i):
        start.wait(timeout=10)
        usage_ledger.record_call(path, {"call_id": f"c-{i}", "total_tokens": i + 1}, started_at=i)
        usage_ledger.record_call(path, {"call_id": f"c-{i}", "total_tokens": i + 1}, started_at=i)

    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(record, range(12)))
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert db.execute("SELECT COUNT(*), SUM(json_extract(usage_json, '$.total_tokens')) FROM llm_calls").fetchone() == (12, 78)


def test_short_existing_lock_recovers_without_losing_legacy_row(tmp_path):
    path = tmp_path / "ledger.db"
    usage_ledger.record_call(path, {"call_id": "legacy", "total_tokens": 5}, started_at=1)
    blocker = sqlite3.connect(path)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(usage_ledger.record_call, path, {"call_id": "new", "total_tokens": 7}, started_at=2)
            time.sleep(0.35)
            assert not future.done()
            blocker.rollback()
            future.result(timeout=6)
    finally:
        blocker.close()
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT call_id,json_extract(usage_json,'$.total_tokens') FROM llm_calls ORDER BY started_at").fetchall() == [("legacy", 5), ("new", 7)]


@pytest.mark.parametrize("code", [sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED])
def test_persistent_lock_is_bounded_and_propagated(monkeypatch, tmp_path, code):
    elapsed = [0.0]
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(kwargs["timeout"])
        elapsed[0] += 1.0
        error = sqlite3.OperationalError("locked")
        error.sqlite_errorcode = code
        raise error

    monkeypatch.setattr(usage_ledger, "_record_call_once", fail)
    monkeypatch.setattr(usage_ledger.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(usage_ledger.time, "sleep", lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        usage_ledger.record_call(tmp_path / "usage.db", {"call_id": "failed"}, started_at=1)
    assert len(attempts) == 5 and max(attempts) <= 0.25


def test_non_lock_database_errors_are_not_retried(monkeypatch, tmp_path):
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(1)
        error = sqlite3.OperationalError("disk full")
        error.sqlite_errorcode = sqlite3.SQLITE_FULL
        raise error

    monkeypatch.setattr(usage_ledger, "_record_call_once", fail)
    with pytest.raises(sqlite3.OperationalError, match="disk full"):
        usage_ledger.record_call(tmp_path / "usage.db", {"call_id": "failed"}, started_at=1)
    assert attempts == [1]


def test_distinct_processes_initializing_same_ledger(tmp_path):
    worker = tmp_path / "worker.py"
    repo_root = str(Path(__file__).resolve().parents[3])
    worker.write_text(f'''from pathlib import Path
import sys,time
sys.path.insert(0, {repo_root!r})
from deeptutor.services.llm.usage_ledger import record_call
root=Path(sys.argv[1]); i=sys.argv[2]
(root/('ready-'+i)).touch()
deadline=time.monotonic()+45
while not (root/'start').exists():
    if time.monotonic()>deadline:raise TimeoutError('parent did not release workers')
    time.sleep(.01)
record_call(root/'usage.db',{{'call_id':i,'total_tokens':10}},started_at=int(i))
record_call(root/'usage.db',{{'call_id':i,'total_tokens':10}},started_at=int(i))
''', encoding="utf8")
    children = [subprocess.Popen([sys.executable, str(worker), str(tmp_path), str(i)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(6)]
    try:
        deadline = time.monotonic() + 45
        while len(list(tmp_path.glob("ready-*"))) != 6:
            if time.monotonic() > deadline:
                raise TimeoutError("workers did not initialize")
            time.sleep(0.01)
        (tmp_path / "start").touch()
        for child in children:
            stdout, stderr = child.communicate(timeout=45)
            assert child.returncode == 0, stdout + stderr
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.communicate(timeout=5)
    with sqlite3.connect(tmp_path / "usage.db") as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert db.execute("SELECT COUNT(*),SUM(json_extract(usage_json,'$.total_tokens')) FROM llm_calls").fetchone() == (6, 60)
