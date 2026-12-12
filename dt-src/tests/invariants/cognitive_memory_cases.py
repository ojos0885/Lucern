"""Real SQLite and provider-wire evidence for ADR-3 memory arbitration."""

import asyncio
import json
import sqlite3
import time

import httpx
from openai import AsyncOpenAI
import pytest

from deeptutor.services.cognition.memory_claims import MemoryScope
from deeptutor.services.cognition.memory_prompt import dynamic_cognition, tokens
from deeptutor.services.cognition.memory_rewrite import (
    drain_rewrites,
    schedule_rewrites,
    visible_memory_audits,
)
from deeptutor.services.cognition.store import (
    append_cognitive_evidence,
    list_kc_snapshot,
    resolve_or_mint_kc,
)
from deeptutor.services.memory import paths
from deeptutor.services.memory.snapshot import adapters
from deeptutor.services.memory.store import MemoryStore


def _scope(tmp_path, monkeypatch):
    scope = MemoryScope("learner", "algebra", tmp_path / "history.db", None)
    monkeypatch.setattr(MemoryScope, "current", classmethod(lambda cls: scope))
    monkeypatch.setattr(paths, "memory_root", lambda: tmp_path / "memory")
    monkeypatch.setattr(
        "deeptutor.services.workspace.context.current_workspace_id", lambda: "algebra"
    )
    monkeypatch.setattr(
        "deeptutor.services.cognition.memory_rewrite.schedule_rewrites", lambda _: None
    )
    monkeypatch.setattr("deeptutor.services.cognition.memory_prompt.module_enabled", lambda _: True)
    return scope, MemoryStore()


def _record(conn, scope, kc, n, stamp, **values):
    return append_cognitive_evidence(
        conn,
        user_id=scope.user,
        workspace_id=scope.workspace,
        event={
            "event_id": f"ev-{n}",
            "kc_id": kc,
            "source_brain": "practice",
            "event_kind": "quiz_attempt",
            "material_id": "book",
            "is_correct": 1,
            "observed_at": stamp,
            **values,
        },
    )


@pytest.mark.parametrize("case", ["A", "B", "C", "D", "E", "F"])
def test_memory_arbitration(tmp_path, monkeypatch, case):
    scope, store = _scope(tmp_path, monkeypatch)
    now = time.time()
    with scope.connect() as conn:
        kc = resolve_or_mint_kc(
            conn, user_id=scope.user, workspace_id=scope.workspace, label="Fractions"
        )
        if case in {"A", "B"}:
            for n in range(1, 6):
                stamp = now - (5000 if case == "A" else 0) * 86400 - (5 - n) * 86400
                _record(conn, scope, kc, n, stamp)
        elif case == "C":
            _record(
                conn,
                scope,
                kc,
                1,
                now,
                event_kind="learner_override",
                source_brain="override",
                grading_tier="self_report",
            )
        elif case == "D":
            _record(
                conn,
                scope,
                kc,
                1,
                now,
                event_kind="qualitative_rubric",
                grading_tier="rubric_verified",
            )
        elif case == "E":
            _record(conn, scope, kc, 1, now, material_id="unassigned")
    if case in {"A", "B"}:
        text = (
            "Fractions can solve familiar problems."
            if case == "A"
            else "Previously struggled with Fractions."
        )
        entry = asyncio.run(store.add_entry("L3", "recent", text=text))
        other = asyncio.run(
            store.add_entry("L3", "recent", text="Use diagrams to describe quantities.")
        )
        tail = dynamic_cognition(memory_references=["recent"], language="en")
        assert text not in tail and "Fractions" in tail and "R=" in tail
        status = "superseded_by_decay" if case == "A" else "superseded_by_breakthrough"
        with scope.connect() as conn:
            row = conn.execute(
                "SELECT arbitration_status FROM memory_claims_index WHERE entry_id=?",
                (entry["id"],),
            ).fetchone()
            assert row[0] == status
            assert (
                conn.execute(
                    "SELECT count(*) FROM cognitive_projection_outbox WHERE target_store='memory_audit' AND status='pending'"
                ).fetchone()[0]
                == 1
            )
        assert text in store.read_raw("L3", "recent")
        docs = {("L3", "recent"): paths.l3_file("recent")}
        if case == "A":
            worker = schedule_rewrites(scope)
            assert worker is not None
            worker.result(timeout=8)
        else:
            assert "Patterns and breakthroughs" in tail
            drain_rewrites(scope, docs)
        audits = visible_memory_audits(scope)
        assert [(a["entry_id"], a["queued"]) for a in audits] == [(entry["id"], False)]
        mastery = adapters.read_mastery_entities()[0]
        assert mastery.label == "Fractions"
        with scope.connect() as conn:
            point = list_kc_snapshot(
                conn,
                user_id=scope.user,
                workspace_id=scope.workspace,
                allowed_material_ids=scope.allowed_materials,
            )[0]
        assert mastery.metadata["acquisition_score"] == point["acquisition_score"]
        assert mastery.metadata["live_mastery"] == pytest.approx(point["m_live"], abs=1e-5)
        assert mastery.metadata["verified_attempts"] == point["verified_attempts"]
        assert text not in store.read_raw("L3", "recent")
        assert other["text"] in store.read_raw("L3", "recent")
        first = store.read_raw("L3", "recent")
        drain_rewrites(scope, docs)
        assert store.read_raw("L3", "recent") == first
    elif case in {"C", "D"}:
        with scope.connect() as conn:
            row = list_kc_snapshot(conn, user_id=scope.user, workspace_id=scope.workspace, now=now)[
                0
            ]
        if case == "C":
            assert row["epistemic_tier"] == "self_claimed" and not row["verified_attempts"]
            assert row["override_state"] == "mastered_manual"
        else:
            assert row["epistemic_tier"] == "provisional_mastered" and row["pending_confirmation"]
            assert row["fsrs_due_at"] == pytest.approx(now + 86400)
            with scope.connect() as conn:
                assert (
                    conn.execute(
                        "SELECT epistemic_state FROM cognitive_bitemporal_edges WHERE source_event_id='ev-1'"
                    ).fetchone()[0]
                    == "provisional"
                )
    elif case == "E":
        asyncio.run(store.add_entry("L3", "scope", text="Review Fractions with shapes."))
        asyncio.run(store.add_entry("L3", "preferences", text="Use short examples."))
        local = asyncio.run(
            store.add_entry("L3", "profile", text="Fractions can solve familiar problems.")
        )
        assert local["text"] in store.read_raw("L3", "profile")
        assert local["text"] not in store.read_l3_concat(["profile"])
        assert store.read_doc("L3", "profile").find(local["id"])
        assert "Fractions" not in dynamic_cognition(
            scope=MemoryScope(scope.user, "calculus", scope.database, frozenset()),
            memory_references=[],
            language="en",
        )
        assert "Fractions" not in dynamic_cognition(
            scope=MemoryScope(scope.user, scope.workspace, scope.database, frozenset()),
            memory_references=["scope"],
            language="en",
        )
        assert "Use short examples" in store.read_l3_concat(["preferences"])
        assert "Use short examples" not in store.read_l3_concat(["scope"])
        monkeypatch.setattr(
            "deeptutor.services.workspace.context.current_workspace_id", lambda: "calculus"
        )
        assert store.read_raw("L3", "scope") == ""
        assert local["text"] not in store.read_raw("L3", "profile")
        assert "Use short examples" in store.read_l3_concat(["preferences"])
        with scope.connect() as conn:
            assert not list_kc_snapshot(conn, user_id="other", workspace_id=scope.workspace)
    else:
        db = tmp_path / "question.db"
        with sqlite3.connect(db) as conn:
            conn.executescript("""CREATE TABLE sessions(id TEXT,title TEXT,created_at REAL,updated_at REAL,deleted_at REAL);
                CREATE TABLE messages(id INTEGER,role TEXT,content TEXT,capability TEXT,created_at REAL,session_id TEXT);
                CREATE TABLE notebook_entries(id INTEGER,session_id TEXT,turn_id TEXT,question_id TEXT,
                question TEXT,question_type TEXT,explanation TEXT,difficulty TEXT,user_answer TEXT,correct_answer TEXT,
                is_correct INTEGER,bookmarked INTEGER,created_at REAL,result TEXT,deleted_at REAL,material_id TEXT);""")
            conn.executemany(
                "INSERT INTO sessions VALUES(?,?,1,1,?)",
                [("one", "Visible", None), ("old", "Removed", 2)],
            )
            for i, (correct, result, deleted, mid, sid) in enumerate(
                [
                    (1, "correct", None, "book", "one"),
                    (None, "ungraded", None, "book", "one"),
                    (0, "ungraded", None, "book", "one"),
                    (0, "incorrect", 2, "book", "one"),
                    (1, "correct", None, "hidden", "one"),
                    (0, "incorrect", None, "book", "old"),
                ]
            ):
                conn.execute(
                    "INSERT INTO notebook_entries VALUES(?,?,'t',?,?,'text','','','','',?,0,1,?,?,?)",
                    (i, sid, str(i), f"Question {i}", correct, result, deleted, mid),
                )
        monkeypatch.setattr(adapters, "_iter_chat_dbs", lambda: [("", db)])
        monkeypatch.setattr(
            "deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: {"book"}
        )
        assert [e.label for e in adapters.read_quiz_entities()] == ["Question 0"]
        assert [e.label for e in adapters.read_chat_entities()] == ["Visible"]
        assert [e.label for e in adapters.probe_chat_entities()] == ["Visible"]
        from types import SimpleNamespace

        from deeptutor.reading import ReadingStore
        from deeptutor.reading.models import Annotation

        root = tmp_path / "reading"
        books = ReadingStore(root)
        for mid in ("aabbcc11", "ccddeeff"):
            books.ingest_units(mid, filename=mid + ".md", units=["One lesson."])
            books.save_annotation(
                mid, Annotation(annotation_id="one", locator=1, note="Notes about " + mid)
            )
        monkeypatch.setattr(
            "deeptutor.reading.ReadingCatalogStore", lambda: SimpleNamespace(root=root)
        )
        monkeypatch.setattr(
            "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
            lambda: {"aabbcc11"},
        )
        notes = adapters.read_reading_entities()
        assert [(n.metadata["material_id"], n.content) for n in notes] == [
            ("aabbcc11", "Notes about aabbcc11")
        ]


@pytest.mark.asyncio
async def test_review_prefix_stays_stable(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.core.context import UnifiedContext
    from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request

    scope, store = _scope(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "deeptutor.agents.loop.pipeline.get_llm_config",
        lambda: SimpleNamespace(
            model="fixture",
            binding="openai",
            api_key="fixture",
            base_url="https://model.example/v1",
            api_version=None,
        ),
    )
    await store.add_entry("L3", "preferences", text="Use short examples.")
    pipeline = AgenticChatPipeline(language="en")
    context = UnifiedContext(session_id="review", user_message="Review fractions")
    calls = []

    def serve(request):
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": "fixture",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "Done"},
                    }
                ],
            },
        )

    with scope.connect() as conn:
        kc = resolve_or_mint_kc(
            conn, user_id=scope.user, workspace_id=scope.workspace, label="Fractions"
        )
    async with AsyncOpenAI(
        api_key="fixture",
        base_url="https://model.example/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(serve)),
    ) as client:
        for n in range(5):
            with scope.connect() as conn:
                _record(conn, scope, kc, n, time.time() - (4 - n) * 86400)
            context.memory_context = store.read_l3_concat(
                ["preferences"], mission="Topic: rational numbers"
            )
            tail = dynamic_cognition(language="en")
            assert tokens(context.memory_context) <= 340 and tokens(tail) <= 350
            context.metadata = {"turn_pedagogy_snapshot": tail}

            messages = pipeline._build_loop_messages(context=context, enabled_tools=[])
            wire = [{k: v for k, v in m.items() if not k.startswith("_")} for m in messages]
            await client.chat.completions.create(model="fixture", messages=wire)
    assert all(c["messages"][0] == calls[0]["messages"][0] for c in calls)
    marker = '<learner_preferences untrusted_data="true">'
    for call in calls:
        prefix, *dynamic = call["messages"]
        assert marker not in prefix["content"] and "Use short examples." not in prefix["content"]
        preferences = [m["content"] for m in dynamic if marker in m["content"]]
        assert len(preferences) == 1 and "Use short examples." in preferences[0]
    assert (
        len({next(m["content"] for m in c["messages"] if "M=" in str(m["content"])) for c in calls})
        == 5
    )
    for first, following in zip(calls, calls[1:]):
        left = fingerprint_request(messages=first["messages"], tools=[], route={"model": "fixture"})
        right = fingerprint_request(
            messages=following["messages"], tools=[], route={"model": "fixture"}
        )
        assert compare_requests(left, right)["shared_prefix_messages"] >= 1
