"""Real SQLite and on-disk fault injection for migration and single-DB rescue."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import threading

import pytest

from deeptutor.services.diagnostics import sqlite_preflight as rescue
from deeptutor.services.path_service import get_path_service
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.workspace import data_migration as migration
from deeptutor.services.workspace.context import workspace_context
from deeptutor.services.workspace.models import WorkspaceError
from deeptutor.services.workspace.session_transfer import transfer_sessions
from tests.services.workspace.test_data_scope import account as account


def _seed(db):
    SQLiteSessionStore(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        initialize_practice(conn)
        conn.executescript("""
            INSERT INTO sessions(id, created_at, updated_at) VALUES ('s',1,1), ('other',1,1);
            INSERT INTO turns(id,session_id,status,created_at,updated_at)
                VALUES ('t','s','completed',1,1);
            INSERT INTO turn_submissions(client_submission_id,workspace_id,request_digest,session_id,turn_id)
                VALUES ('client','A','digest','s','t');
            INSERT INTO messages(id,session_id,role,created_at) VALUES(41,'s','user',1);
            INSERT INTO notebook_entries(id,session_id,origin_ref,question_id,question,created_at,updated_at)
                VALUES (7,'s','s','q','Question',1,1);
            INSERT INTO practice_review_events(request_id,entry_id,rating,answer,reviewed_at,outcome_json)
                VALUES ('event',7,'good','/files/outputs/answer.txt',1,'{}');
            INSERT INTO assessment_attempts(attempt_id,notebook_entry_id,session_id,origin_ref,
                question_id,source,assessment_type,result,occurred_at,assessment_json)
                VALUES ('attempt',7,'s','s','q','chat','quiz','correct',1,'{}');
            UPDATE practice_review_state SET review_count=13 WHERE entry_id=7;
            INSERT INTO practice_hint(entry_id,level,content,created_at) VALUES(7,1,'hint',1);
        """)


def test_session_move_keeps_children_and_rebinds_receipts(tmp_path):
    source, target = tmp_path / "source.db", tmp_path / "target.db"
    _seed(source)
    assert transfer_sessions(source, target, ["s"], "B") == 1
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        for table, key, expected in (
            ("sessions", "id", "s"),
            ("messages", "id", 41),
            ("turns", "id", "t"),
            ("turn_submissions", "client_submission_id", "client"),
            ("notebook_entries", "id", 7),
            ("practice_review_events", "request_id", "event"),
            ("practice_review_state", "entry_id", 7),
            ("practice_hint", "entry_id", 7),
            ("assessment_attempts", "attempt_id", "attempt"),
        ):
            sql = f"SELECT {key} FROM {table} WHERE {key}=?"
            assert not src.execute(sql, (expected,)).fetchall()
            assert dst.execute(sql, (expected,)).fetchall() == [(expected,)]
        assert src.execute("SELECT id FROM sessions").fetchall() == [("other",)]
        assert dst.execute("SELECT workspace_id,request_digest,session_id,turn_id FROM turn_submissions").fetchall() == [
            ("B", "digest", "s", "t")
        ]
        assert dst.execute("SELECT entry_id,answer FROM practice_review_events").fetchall() == [
            (7, "/files/outputs/answer.txt?dt_workspace=B")
        ]
        assert dst.execute("SELECT review_count FROM practice_review_state").fetchone() == (13,)
        for conn in (src, dst):
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()


@pytest.mark.parametrize(("ref", "value"), [
    ("sessions(id)", "s"), ("messages(id)", 41), ("turns", "t"),
    ("notebook_entries(id)", 7), ("practice_review_events(request_id)", "event"),
    ("assessment_attempts(attempt_id)", "attempt"),
])
def test_unknown_child_stops_entire_transfer(tmp_path, ref, value):
    source, target = tmp_path / "source.db", tmp_path / "target.db"
    _seed(source)
    SQLiteSessionStore(target)
    with closing(sqlite3.connect(source)) as conn, conn:
        conn.execute(f'CREATE TABLE "extra history"(parent REFERENCES {ref} ON DELETE CASCADE)')
        conn.execute('INSERT INTO "extra history" VALUES (?)', (value,))
    with pytest.raises(WorkspaceError, match="extra history"):
        transfer_sessions(source, target, ["s"], "B")
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        assert src.execute('SELECT * FROM "extra history"').fetchall() == [(value,)]
        assert src.execute("SELECT request_id FROM practice_review_events").fetchall() == [("event",)]
        assert src.execute("SELECT id FROM sessions ORDER BY id").fetchall() == [("other",), ("s",)]
        assert dst.execute("SELECT count(*) FROM sessions").fetchone() == (0,)


def test_unrelated_child_does_not_block_move(tmp_path):
    source, target = tmp_path / "source.db", tmp_path / "target.db"
    _seed(source)
    with closing(sqlite3.connect(source)) as conn, conn:
        conn.execute("CREATE TABLE extra(parent REFERENCES sessions(id) ON DELETE CASCADE)")
        conn.execute("INSERT INTO extra VALUES ('other')")
    assert transfer_sessions(source, target, ["s"], "B") == 1
    with closing(sqlite3.connect(source)) as src:
        assert src.execute("SELECT * FROM extra").fetchall() == [("other",)]


def test_composite_fk_blocks_descendant_cascade(tmp_path):
    source, target = tmp_path / "s.db", tmp_path / "t.db"
    _seed(source)
    with closing(sqlite3.connect(source)) as conn, conn:
        conn.executescript("""
            CREATE TABLE more(a,b,FOREIGN KEY(a,b) REFERENCES practice_hint ON DELETE CASCADE);
            INSERT INTO more VALUES (7,1);
        """)
    with pytest.raises(WorkspaceError, match="more"):
        transfer_sessions(source, target, ["s"], "B")
    with closing(sqlite3.connect(source)) as conn:
        assert conn.execute("SELECT * FROM more").fetchall() == [(7, 1)]
        assert conn.execute("SELECT entry_id,level FROM practice_hint").fetchall() == [(7, 1)]


@pytest.mark.parametrize("conflict", ["submission", "review"])
def test_existing_business_key_rolls_back_both_databases(tmp_path, conflict):
    source, target = tmp_path / "s.db", tmp_path / "t.db"
    _seed(source)
    SQLiteSessionStore(target)
    with closing(sqlite3.connect(target)) as conn, conn:
        conn.execute("INSERT INTO sessions(id,created_at,updated_at) VALUES ('prior',1,1)")
        if conflict == "submission":
            conn.execute("""INSERT INTO turn_submissions(client_submission_id,request_digest,session_id)
                            VALUES ('client','other-digest','prior')""")
        else:
            conn.executescript("""
                INSERT INTO notebook_entries(id,session_id,origin_ref,question_id,question,created_at,updated_at)
                    VALUES (8,'prior','prior','q','Previous',1,1);
                INSERT INTO practice_review_events(request_id,entry_id,rating,answer,reviewed_at,outcome_json)
                    VALUES ('event',8,'good','previous',1,'{}');
            """)
    with pytest.raises(WorkspaceError):
        transfer_sessions(source, target, ["s"], "B")
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        assert src.execute("SELECT request_digest FROM turn_submissions").fetchall() == [("digest",)]
        assert src.execute("SELECT request_id FROM practice_review_events").fetchall() == [("event",)]
        assert dst.execute("SELECT id FROM sessions").fetchall() == [("prior",)]
        assert not dst.execute("SELECT * FROM turns").fetchall()
        if conflict == "submission":
            assert dst.execute("SELECT request_digest FROM turn_submissions").fetchall() == [
                ("other-digest",)
            ]
        else:
            assert dst.execute("SELECT answer FROM practice_review_events").fetchall() == [
                ("previous",)
            ]


def _books(account):
    target = account.create_workspace("Destination")["workspace_id"]
    source = get_path_service().get_book_dir()
    with workspace_context(target):
        dest = get_path_service().get_book_dir()
    (source / "nested").mkdir(parents=True, exist_ok=True)
    (source / "nested" / "book.md").write_text("/files/outputs/file", encoding="utf-8")
    return target, source, dest


def _fail_status(monkeypatch, phase):
    write = migration.atomic_write_json

    def fail(path, data):
        if path.name == "operation.json" and data.get("status") == phase:
            raise OSError(phase)
        write(path, data)

    monkeypatch.setattr(migration, "atomic_write_json", fail)


@pytest.mark.parametrize("phase", ["committed", "completed", "cache"])
def test_forward_only_after_commit(account, monkeypatch, phase):
    target, source, dest = _books(account)
    _seed(get_path_service().get_chat_history_db())
    with workspace_context(target):
        target_db = get_path_service().get_chat_history_db()
    with monkeypatch.context() as fault:
        _fail_status(fault, phase)
        if phase == "cache":
            def fail():
                raise OSError("cache")
            fault.setattr(migration, "_clear_store_caches", fail)
        fault.setattr(migration, "_remove_installed", lambda *a: pytest.fail("postcommit rollback"))
        with pytest.raises(OSError, match=phase):
            migration.migrate_data("", target, ["book", "chat"])
    op = migration.operations()[0]
    assert op["status"] in {"committed", "cleanup_required"}
    assert (dest / "nested/book.md").read_text() == f"/files/outputs/file?dt_workspace={target}"
    for _ in range(2):
        with closing(sqlite3.connect(target_db)) as conn:
            assert conn.execute("SELECT request_id FROM practice_review_events").fetchall() == [
                ("event",)
            ]
        assert migration.recover_operation(op["id"])["status"] == "completed"
        assert (dest / "nested/book.md").is_file()
        assert not source.exists()


@pytest.mark.parametrize("change", ["extra", "edit", "none"])
def test_forward_cleanup_checks_every_current_source_file(account, monkeypatch, change):
    target, source, dest = _books(account)
    with monkeypatch.context() as fault:
        _fail_status(fault, "committed")
        with pytest.raises(OSError):
            migration.migrate_data("", target, ["book"])
    op = migration.operations()[0]
    assert op["status"] == "cleanup_required"
    if change == "none":
        assert migration.recover_operation(op["id"])["status"] == "completed"
        assert not source.exists()
    else:
        new = source / ("late" if change == "extra" else "nested/book.md")
        new.write_text("new")
        with pytest.raises(WorkspaceError):
            migration.recover_operation(op["id"])
        assert new.read_text() == "new"
        assert (source / "nested/book.md").is_file()
    assert (dest / "nested/book.md").is_file()


def test_compensated_failure_cannot_erase_later_writer(account, monkeypatch):
    target, source, dest = _books(account)
    with monkeypatch.context() as fault:
        _fail_status(fault, "transferring")
        with pytest.raises(OSError):
            migration.migrate_data("", target, ["book"])
    op = migration.operations()[0]
    assert op["status"] == "failed"
    assert not (dest / "nested/book.md").exists()
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "new").write_text("later")
    (dest / "nested").mkdir()
    (dest / "nested/book.md").write_text("reused path")
    for _ in range(2):
        assert migration.recover_operation(op["id"])["status"] == "failed"
        assert (dest / "new").read_text() == "later"
        assert (dest / "nested/book.md").read_text() == "reused path"
        assert (source / "nested/book.md").is_file()


@pytest.mark.parametrize("change", ["extra", "edit"])
def test_uninstall_refuses_foreign_bytes(account, monkeypatch, change):
    target, source, dest = _books(account)
    write = migration.atomic_write_json
    late = dest / ("late" if change == "extra" else "nested/book.md")

    def fail(path, data):
        if path.name == "operation.json" and data.get("status") == "transferring":
            late.write_text("new")
            raise OSError("late writer")
        write(path, data)

    monkeypatch.setattr(migration, "atomic_write_json", fail)
    with pytest.raises(WorkspaceError):
        migration.migrate_data("", target, ["book"])
    op = migration.operations()[0]
    assert op["status"] == "recovery_required"
    with pytest.raises(WorkspaceError):
        migration.recover_operation(op["id"])
    assert late.read_text() == "new"
    assert (dest / "nested/book.md").is_file()
    assert (source / "nested/book.md").is_file()


@pytest.mark.parametrize("committed", [False, True])
def test_interruption_at_transfer_boundary(account, monkeypatch, committed):
    from deeptutor.services.workspace import session_transfer

    target, source, dest = _books(account)
    src_db = get_path_service().get_chat_history_db()
    _seed(src_db)
    with workspace_context(target):
        dst_db = get_path_service().get_chat_history_db()
    transfer = session_transfer.transfer_sessions

    def interrupt(*args):
        if committed:
            transfer(*args)
        raise KeyboardInterrupt()

    monkeypatch.setattr(session_transfer, "transfer_sessions", interrupt)
    with pytest.raises(KeyboardInterrupt):
        migration.migrate_data("", target, ["book", "chat"])
    op = migration.operations()[0]
    assert op["status"] == "transferring"
    for _ in range(2):
        result = migration.recover_operation(op["id"])
        assert result["status"] == ("completed" if committed else "recovered")
        assert (dest / "nested/book.md").exists() is committed
        assert (source / "nested/book.md").exists() is not committed
    with closing(sqlite3.connect(dst_db if committed else src_db)) as conn:
        assert conn.execute("SELECT request_id FROM practice_review_events").fetchall() == [("event",)]


def test_double_journal_failure_recovers_persisted_intent(account, monkeypatch):
    target, source, dest = _books(account)
    _seed(get_path_service().get_chat_history_db())
    write = migration.atomic_write_json

    def fail(path, data):
        if data.get("status") in {"committed", "cleanup_required"}:
            raise OSError("disk full")
        write(path, data)

    with monkeypatch.context() as fault:
        fault.setattr(migration, "atomic_write_json", fail)
        with pytest.raises(OSError, match="disk full"):
            migration.migrate_data("", target, ["book", "chat"])
    op = migration.operations()[0]
    assert op["status"] == "transferring"
    assert (source / "nested/book.md").exists()
    assert migration.recover_operation(op["id"])["status"] == "completed"
    assert not source.exists()
    assert (dest / "nested/book.md").exists()
    with workspace_context(target), closing(sqlite3.connect(get_path_service().get_chat_history_db())) as conn:
        assert conn.execute("SELECT client_submission_id FROM turn_submissions").fetchall() == [
            ("client",)
        ]


def test_later_feature_conflict_prevents_any_source_cleanup(account, monkeypatch):
    target, source, dest = _books(account)
    later = migration._feature_path(get_path_service(), "reading")
    later.mkdir(exist_ok=True)
    (later / "existing").write_text("keep")
    with monkeypatch.context() as fault:
        _fail_status(fault, "committed")
        with pytest.raises(OSError):
            migration.migrate_data("", target, ["book", "reading"])
    op = migration.operations()[0]
    (later / "new").write_text("late")
    with pytest.raises(WorkspaceError):
        migration.recover_operation(op["id"])
    assert (source / "nested/book.md").is_file() and (dest / "nested/book.md").is_file()
    assert (later / "new").read_text() == "late"
    assert (later / "existing").read_text() == "keep"


def test_partial_cleanup_retries_only_remaining_files(account, monkeypatch):
    target, source, dest = _books(account)
    (source / "empty/deeper").mkdir(parents=True)
    (source / "another").write_text("two")
    unlink = Path.unlink
    removed = []

    def fail_second(path, *args, **kwargs):
        if path.is_relative_to(source):
            if removed:
                raise OSError("locked")
            removed.append(path)
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", fail_second)
        with pytest.raises(OSError, match="locked"):
            migration.migrate_data("", target, ["book"])
    op = migration.operations()[0]
    assert op["status"] == "cleanup_required" and len(removed) == 1
    assert not removed[0].exists()
    assert migration.recover_operation(op["id"])["status"] == "completed"
    assert (dest / "another").read_text() == "two" and (dest / "nested/book.md").is_file()
    assert not source.exists()


def test_foreign_generation_cannot_authorize_uninstall(account, monkeypatch):
    target, source, dest = _books(account)
    write = migration.atomic_write_json

    def stop_before_transfer(path, data):
        if data.get("status") == "transferring":
            raise KeyboardInterrupt()
        write(path, data)

    monkeypatch.setattr(migration, "atomic_write_json", stop_before_transfer)
    with pytest.raises(KeyboardInterrupt):
        migration.migrate_data("", target, ["book"])
    op = migration.operations()[0]
    journal = migration._journal_root() / op["id"] / "operation.json"
    row = migration._read_journal(journal)
    record = row["installed_files"]["book"]
    installed = dest / "nested/book.md"
    assert record["sha256"] == {"nested/book.md": migration._hash(installed)}
    record["operation_id"] = "0" * 32
    write(journal, row)
    with pytest.raises(WorkspaceError, match="Installation record"):
        migration.recover_operation(op["id"])
    assert installed.is_file() and (source / "nested/book.md").is_file()


def _incident(tmp_path, monkeypatch):
    home = tmp_path / "home"
    original = home / "data/user/chat_history.db"
    original.parent.mkdir(parents=True)
    with closing(sqlite3.connect(original)) as conn, conn:
        conn.execute("CREATE TABLE notes(body TEXT)")
        conn.execute("INSERT INTO notes VALUES ('old')")
    monkeypatch.setattr(rescue, "_find_sqlite3_cli", lambda: None)
    record = rescue.quarantine_and_recover_class_a(
        original, home=home, user_root=tmp_path, error_detail="exercise recovery"
    )
    candidate = Path(record["tier2"]["path"])
    assert record["tier2"]["ok"]
    return original, candidate.parent, candidate


@pytest.mark.parametrize("apply_first", [False, True])
def test_pending_and_applied_incidents_preserve_new_real_wal(tmp_path, monkeypatch, apply_first):
    original, directory, candidate = _incident(tmp_path, monkeypatch)
    if apply_first:
        assert rescue.apply_recovered_database(directory, candidate)["applied"]
    with closing(sqlite3.connect(original)) as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE IF NOT EXISTS notes(body TEXT)")
        conn.execute("INSERT INTO notes VALUES ('new')")
        conn.commit()
        files = [Path(str(original) + s) for s in ("", "-wal", "-shm")]
        before = [p.read_bytes() for p in files]
        assert before[1]
        with pytest.raises((ValueError, RuntimeError, sqlite3.DatabaseError)):
            rescue.apply_recovered_database(directory, candidate)
        assert rescue.main([
            "--home", str(tmp_path / "home"), "--apply-recovery", str(directory), str(candidate)
        ]) == 1
        assert [p.read_bytes() for p in files] == before
        assert conn.execute("SELECT body FROM notes ORDER BY rowid DESC LIMIT 1").fetchone() == ("new",)
        assert (directory / "pending").exists() is not apply_first


def test_rescue_serializes_competing_consumers(tmp_path, monkeypatch):
    original, directory, candidate = _incident(tmp_path, monkeypatch)
    barrier = threading.Barrier(2)

    def apply():
        barrier.wait(timeout=10)
        try:
            return rescue.apply_recovered_database(directory, candidate)["applied"]
        except (ValueError, RuntimeError, sqlite3.DatabaseError):
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(apply) for _ in range(2)]
        assert sorted(f.result(timeout=20) for f in futures) == [False, True]
    assert original.is_file() and not (directory / "pending").exists()
    assert json.loads((directory / "applied.json").read_text())["applied"]


@pytest.mark.parametrize("damage", ["quarantine", "candidate", "different", "sidecar", "copy"])
def test_reject_bad_rescue_before_publishing(tmp_path, monkeypatch, damage):
    original, directory, candidate = _incident(tmp_path, monkeypatch)
    if damage == "quarantine":
        (directory / original.name).write_bytes(b"changed")
    if damage == "candidate":
        with closing(sqlite3.connect(candidate)) as conn, conn:
            conn.execute("INSERT INTO notes VALUES ('foreign')")
    if damage == "different":
        foreign = tmp_path / "other.db"
        foreign.write_bytes(candidate.read_bytes())
        candidate = foreign
    if damage == "copy":
        def fail(*args, **kwargs):
            raise OSError("copy failed")
        monkeypatch.setattr(rescue.shutil, "copyfile", fail)
    journal = Path(str(original) + "-journal")
    if damage == "sidecar":
        journal.write_bytes(b"unresolved")
    with pytest.raises((ValueError, RuntimeError, OSError, sqlite3.DatabaseError)):
        rescue.apply_recovered_database(directory, candidate)
    if damage == "sidecar":
        assert journal.read_bytes() == b"unresolved"
    assert not original.exists()
    assert (directory / "pending").exists()
    assert not (directory / "applied.json").exists()


def test_cli_rejects_wrong_home_and_replayed_receipt(tmp_path, monkeypatch, capsys):
    original, directory, candidate = _incident(tmp_path, monkeypatch)
    args = ["--apply-recovery", str(directory), str(candidate)]
    assert rescue.main(["--home", str(tmp_path), *args]) == 1
    assert not original.exists() and (directory / "pending").exists()
    args = ["--home", str(tmp_path / "home"), *args]
    assert rescue.main(args) == 0
    assert json.loads(capsys.readouterr().out)["applied"]
    # Model a crash after the receipt but before retiring the pending marker.
    (directory / "pending").touch()
    original.rename(tmp_path / "moved.db")
    assert rescue.main(args) == 1
    assert not original.exists()
    assert (directory / "applied.json").is_file()


@pytest.mark.parametrize("fault", ["manifest", "pending", "during_copy", "replace", "receipt"])
def test_rescue_interrupted_steps_are_fail_closed(tmp_path, monkeypatch, fault):
    original, directory, candidate = _incident(tmp_path, monkeypatch)
    pending = directory / "pending"
    receipt = directory / "applied.json"
    if fault == "manifest":
        manifest = directory / "incident.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["original_path"] = str(original.parent / "other" / original.name)
        (original.parent / "other").mkdir()
        manifest.write_text(json.dumps(data), encoding="utf-8")
    elif fault == "pending":
        pending.unlink()
    elif fault == "during_copy":
        copy = rescue.shutil.copyfile

        def late_writer(src, dst):
            copy(src, dst)
            original.write_bytes(b"new primary")
            Path(str(original) + "-wal").write_bytes(b"late WAL")

        monkeypatch.setattr(rescue.shutil, "copyfile", late_writer)
    elif fault == "replace":
        def fail_replace(*args):
            raise OSError("replace")

        monkeypatch.setattr(rescue.os, "replace", fail_replace)
    else:
        def fail_receipt(path, data):
            assert path == receipt and original.is_file() and pending.exists()
            raise OSError("receipt")

        monkeypatch.setattr(rescue, "atomic_write_json", fail_receipt)
    with pytest.raises((ValueError, OSError)):
        rescue.apply_recovered_database(directory, candidate)
    assert pending.exists() is (fault != "pending")
    assert not receipt.exists() and not list(original.parent.glob(".apply-*"))
    if fault == "receipt":
        assert original.read_bytes() == candidate.read_bytes()
        with pytest.raises(ValueError):
            rescue.apply_recovered_database(directory, candidate)
    elif fault == "during_copy":
        assert original.read_bytes() == b"new primary"
        assert Path(str(original) + "-wal").read_bytes() == b"late WAL"
    else:
        assert not original.exists()
        assert not (original.parent / "other" / original.name).exists()
