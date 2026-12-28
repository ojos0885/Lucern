"""Cross-cutting contracts behind the desktop integration and workflow tests."""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import sqlite3
import sys
from threading import Event

import pytest

_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def backend():
    """Walk the shipped Python tree, including new modules and untracked local edits."""
    return {
        p.relative_to(_ROOT): p.read_text(encoding="utf-8-sig")
        for p in (_ROOT / "deeptutor").rglob("*.py")
        if "__pycache__" not in p.parts
    }


def test_windows_lock_files_are_not_touched_before_the_lease(backend):
    """A write/flush/read before taking the byte lock can bypass the waiting policy."""
    unsafe = []
    seen = 0
    for path, source in backend.items():
        if "msvcrt" not in source:
            continue
        for func in ast.walk(ast.parse(source)):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            calls = [c for c in ast.walk(func) if isinstance(c, ast.Call)]
            for call in calls:
                if (
                    ast.unparse(call.func) != "msvcrt.locking"
                    or len(call.args) < 2
                    or ast.unparse(call.args[1]) not in {"msvcrt.LK_LOCK", "msvcrt.LK_NBLCK"}
                ):
                    continue
                seen += 1
                descriptor = ast.unparse(call.args[0])
                handle = descriptor.removesuffix(".fileno()")
                for prior in calls:
                    if prior.lineno >= call.lineno:
                        continue
                    op = ast.unparse(prior.func)
                    on_handle = op in {
                        f"{handle}.{m}"
                        for m in ("write", "read", "readinto", "truncate", "writelines")
                    }
                    on_fd = (
                        op in {"os.read", "os.write", "os.ftruncate"}
                        and prior.args
                        and ast.unparse(prior.args[0]) == descriptor
                    )
                    if on_handle or on_fd:
                        unsafe.append(f"{path}:{prior.lineno} {op} before lock at {call.lineno}")
    assert seen, "expected the production Windows locking adapters"
    assert not unsafe, "\n".join(unsafe)


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows mandatory byte locks")
def test_material_writer_waits_for_first_holder_of_an_empty_file(tmp_path):
    """No mocked locking. Hold the real Windows byte range past EOF on another handle."""
    import msvcrt

    from deeptutor.reading.material_lock import material_lock

    lock = tmp_path / ".writer-locks" / "chapter.lock"
    lock.parent.mkdir()
    starting = Event()

    def writer():
        starting.set()
        with material_lock(tmp_path, "chapter"):
            with material_lock(tmp_path, "chapter"):
                with lock.open("r+b") as competitor, pytest.raises(OSError):
                    msvcrt.locking(competitor.fileno(), msvcrt.LK_NBLCK, 1)
            return True

    with ThreadPoolExecutor(max_workers=1) as pool, lock.open("w+b") as holder:
        msvcrt.locking(holder.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            future = pool.submit(writer)
            assert starting.wait(5)
            with pytest.raises(TimeoutError):
                future.result(timeout=0.15)
        finally:
            msvcrt.locking(holder.fileno(), msvcrt.LK_UNLCK, 1)
        assert future.result(timeout=5)
        msvcrt.locking(holder.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(holder.fileno(), msvcrt.LK_UNLCK, 1)


def test_every_pool_registry_with_finalizers_is_reentrant(backend):
    registries = {p: s for p, s in backend.items() if "_POOL_REGISTRY_LOCK" in s}
    assert registries
    for path, source in registries.items():
        # A finalizer may run in this thread on any allocation during eviction.
        assert not re.search(r"_POOL_REGISTRY_LOCK\s*=\s*(?:threading\.)?Lock\s*\(", source), path
        assert not re.search(r"\bin\s+_POOL_REGISTRY\.(?:items|values|keys)\(", source), path


def test_attempt_history_breaks_timestamp_ties_across_all_readers(backend):
    inspected = []
    for path, source in backend.items():
        if "assessment_attempts" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, (ast.Constant, ast.JoinedStr)):
                continue
            stmt = str(node.value) if isinstance(node, ast.Constant) else ast.unparse(node)
            if not re.search(r"\bfrom\s+assessment_attempts\b", stmt, re.I):
                continue
            if not re.search(r"\border\s+by\s+(?:\w+\.)?occurred_at\b", stmt, re.I):
                continue
            # Projecting just the timestamp for a maximum has no tie to resolve.
            if re.search(r"\bselect\s+occurred_at\s+from\b", stmt, re.I):
                continue
            inspected.append(path)
            assert re.search(
                r"\boccurred_at(?:\s+(?:desc|asc))?\s*,\s*(?:\w+\.)?(?:rowid|attempt_key|id)\b",
                stmt,
                re.I,
            ), (path, node.lineno)
    assert inspected


def test_review_forecasts_always_distinguish_unseen_cards(backend):
    # Check every aggregate producer including merges at the API boundary.
    due = [p for p, s in backend.items() if '"projected_retrievability":' in s]
    exams = [p for p, s in backend.items() if '"predicted_exam_retrievability":' in s]
    assert due and exams
    for path in due:
        assert '"reviewed_due_count":' in backend[path], path
        assert '"reviewed_due_retrievability":' in backend[path], path
    for path in exams:
        assert "has_review_history(" in backend[path], path
        assert '"reviewed_card_count":' in backend[path], path
        assert '"reviewed_exam_recall_pct":' in backend[path], path


def test_all_outline_entrypoints_keep_evidence_and_topic(backend):
    callers = 0
    for path, source in backend.items():
        name = "stage_outline_node_to_fsrs_card"
        if name not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == name:
                assert any(kw.arg == "verified_quote" for kw in node.keywords), (path, node.lineno)
                callers += 1
            if isinstance(node, ast.FunctionDef) and node.name == name:
                arguments = {
                    k.arg: ast.unparse(k.value)
                    for k in ast.walk(node)
                    if isinstance(k, ast.keyword)
                }
                assert "verified_quote" in arguments.get("source_excerpt", ""), path
                assert "outline_topic_tag" in arguments.get("knowledge_point_id", ""), path
    assert callers


def test_every_limited_chat_emitter_carries_the_same_check_to_replay(backend):
    producers = []
    streams = []
    for path, source in backend.items():
        if re.search(r'["\x27]reply_scope["\x27]\s*:\s*_reply_scope', source):
            producers.append(path)
            assert "group_hint(" in source and "division_review(" in source, path
            assert re.search(
                r'["\x27]group_step_language["\x27]\s*:.{0,180}not _strict_lock_problem_guard',
                source,
                re.S,
            ), path
        if "HintBodyStream(" in source:
            for item in ast.walk(ast.parse(source)):
                if isinstance(item, ast.Call) and ast.unparse(item.func).endswith("HintBodyStream"):
                    streams.append(path)
                    assert any(k.arg == "group_language" for k in item.keywords), path
    assert producers and streams


@pytest.fixture(scope="module")
def desktop_views():
    # The production web sources are part of the packaged Windows application.
    web = _ROOT / "web"
    return {
        p.relative_to(web): p.read_text(encoding="utf-8-sig")
        for folder in ("app", "components", "features", "hooks", "lib")
        for p in (web / folder).rglob("*.ts*")
        if p.suffix in {".ts", ".tsx"}
        and not p.name.endswith((".d.ts", ".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx"))
    }


def test_all_python_views_ignore_superseded_runs(desktop_views):
    runners = {
        p: s for p, s in desktop_views.items() if re.search(r"await\s+runPyodideCode\s*\(", s)
    }
    assert runners
    for path, source in runners.items():
        # A panel cancels in-flight work. A notebook compares the live cell task
        # before publishing. Both prevent stale Python results reaching a new edit.
        cancels = (
            ".signal.aborted" in source
            and ".abort()" in source
            and "onResultChange(null)" in source
        )
        isolated = bool(
            re.search(r"\.current\.get\([^)]*\)\s*!==\s*task", source)
            and "source: task.source" in source
        )
        # Isolated grading compares two fixed input batches. It returns a
        # grade to its caller and never publishes into an editable view.
        grading = (
            "[plan.reference, plan.student]" in source
            and re.search(r"await\s+runPyodideCode\([^;]*fresh:\s*true", source)
            and "useState(" not in source
        )
        assert cancels or isolated or grading, path


def test_shipped_science_presets_and_fare_controls_do_not_fork(desktop_views):
    # Every registered definition must be the one exercised by the two-language
    # runtime sweeps in desktop-lab-boundaries.spec.ts.
    for preset in ("rlc_oscillator", "logistic_growth"):
        definitions = [
            path
            for path, source in desktop_views.items()
            for _ in re.finditer(rf"""\bid:\s*["']{preset}["']""", source)
        ]
        assert definitions == [Path("features/lab/model/lab-presets.ts")], definitions
    controls = []
    for path, source in desktop_views.items():
        for tag in re.findall(r"<input\b[\s\S]{0,1600}?/>", source):
            if "value={simTicketPrice}" in tag:
                controls.append(path)
                assert "step={1}" in tag and "aria-valuetext" in tag, path
    assert controls


def test_all_initial_transfer_schemas_can_serve_the_first_queue(backend):
    """The first read can precede any later ADD COLUMN in a second connection."""
    ddl = re.compile(
        r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
        r"practice_transfer_challenges\s*\([^;]+\)\s*;",
        re.I,
    )
    inspected = []
    for path, source in backend.items():
        if "practice_transfer_challenges" not in source:
            continue
        for match in ddl.finditer(source):
            inspected.append(path)
            db = sqlite3.connect(":memory:")
            try:
                db.execute(match.group())
                columns = {
                    row[1]: row[4]
                    for row in db.execute("PRAGMA table_info(practice_transfer_challenges)")
                    if row[3]
                }
                assert {
                    "question_mode": "'choice'",
                    "expected_answer": "''",
                    "key_concepts_json": "'[]'",
                    "prompt_hint": "''",
                }.items() <= columns.items(), path
            finally:
                db.close()
    assert inspected


def test_status_producers_do_not_coerce_an_absent_leader_to_an_outage(backend):
    producers = []
    for path, source in backend.items():
        if "leader_healthy" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values, strict=True):
                if not isinstance(key, ast.Constant) or key.value != "leader_healthy":
                    continue
                producers.append(path)
                assert not (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id == "bool"
                ), (path, node.lineno)
    assert producers


def test_all_stored_page_speech_routes_bound_synthesis_and_read_verified_text(backend):
    handlers = []
    for path, source in backend.items():
        if "/read-aloud" not in source:
            continue
        for fn in ast.walk(ast.parse(source)):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not any("/read-aloud" in ast.unparse(d) for d in fn.decorator_list):
                continue
            handlers.append(path)
            body = ast.unparse(fn)
            assert "assert_learning_material(" in body and ".unit_text(" in body, path
            assert "payload.text" not in body, path
            assert re.search(
                r"await asyncio\.wait_for\(synthesize_speech\(\w+\), timeout=[^)]+\)", body
            ), path
    assert handlers
