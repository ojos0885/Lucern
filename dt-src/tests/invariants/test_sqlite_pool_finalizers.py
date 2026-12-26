"""Registry operations may trigger cyclic collection on the same Python thread."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest


@pytest.mark.parametrize("kind", ["idle_bucket", "abandoned_lease"])
def test_pool_cleanup_during_registry_update_keeps_committed_rows_and_releases_handles(
    tmp_path, kind
):
    # Bound the *child* lifetime. A lock regression must fail, never hang the suite.
    program = """
        import gc
        from pathlib import Path
        import sys
        from deeptutor.services.storage import sqlite_conn as db

        gc.disable()
        path = Path(sys.argv[1])
        lease = db.connect_sqlite(path)
        assert isinstance(lease, db._PooledSqliteConnection)
        lease.execute("CREATE TABLE progress (page INTEGER)")
        lease.execute("INSERT INTO progress VALUES (7)")
        lease.commit()
        key = id(lease._entry)
        if sys.argv[2] == "idle_bucket":
            lease.close()
            pending = [db._THREAD_LOCAL.state]
            del db._THREAD_LOCAL.state
        else:
            lease.execute("INSERT INTO progress VALUES (999)")
            pending = [lease]
        pending.append(pending)
        del pending, lease
        assert key in db._POOL_REGISTRY
        with db._POOL_REGISTRY_LOCK:
            print("collecting", flush=True)
            gc.collect()
            assert key not in db._POOL_REGISTRY
        with db.open_sqlite(path) as reader:
            assert reader.execute("SELECT page FROM progress").fetchall() == [(7,)]
        db.close_thread_local_connections(path_prefix=path)
        path.unlink()
    """
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(program), str(tmp_path / "progress.db"), kind],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "LUCERN_SQLITE_POOL": "1"},
        capture_output=True,
        text=True,
        timeout=18,
        check=False,
    )
    assert result.returncode == 0, result.stderr
