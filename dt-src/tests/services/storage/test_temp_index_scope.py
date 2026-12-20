from pathlib import Path

import pytest

from deeptutor.services.storage.sqlite_conn import (
    checkpoint_and_close_sqlite_pool,
    open_sqlite,
    temporary_sqlite_directory,
)


def test_temp_index_removed_after_failure_and_sibling_does_not_close(tmp_path: Path) -> None:
    persistent = tmp_path / "library.sqlite"
    try:
        with open_sqlite(persistent) as library:
            library.execute("CREATE TABLE data(v)")
            with pytest.raises(ValueError, match="parse interrupted"):
                with temporary_sqlite_directory(dir=tmp_path) as folder:
                    with open_sqlite(Path(folder) / "partial.sqlite") as db:
                        db.execute("CREATE TABLE scratch(k)")
                    raise ValueError("parse interrupted")
            assert not Path(folder).exists()
            library.execute("INSERT INTO data VALUES(2)")
        with open_sqlite(persistent) as library:
            assert library.execute("SELECT v FROM data").fetchone()[0] == 2
    finally:
        checkpoint_and_close_sqlite_pool(persistent)
