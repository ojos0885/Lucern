from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_symbol_glossary_selection_and_lookup_fsrs_trigger(
    tmp_path: Path,
) -> None:
    from deeptutor.reading.symbol_glossary import (
        SYMBOL_GLOSSARY_FILENAME,
        record_symbol_lookup,
        select_relevant_symbols,
    )

    class _FakeReadingStore:
        def __init__(self, root: Path) -> None:
            self._root = root

        def _dir(self, mid: str) -> Path:
            d = self._root / mid
            d.mkdir(parents=True, exist_ok=True)
            return d

    fake_store = _FakeReadingStore(tmp_path / "reading")
    glossary_payload = {
        "material_id": "paper_1",
        "entries": [
            {
                "id": "s1",
                "kind": "symbol",
                "symbol": r"\alpha_{ij}",
                "plain_symbol": "α_ij",
                "definition": "Normalized attention weight between token i and j",
                "first_locator": 3,
                "unit_kind": "page",
                "context_quote": "where α_ij denotes normalized attention weight",
                "occurrences": [3, 7],
            },
            {
                "id": "s2",
                "kind": "symbol",
                "symbol": "d_k",
                "plain_symbol": "d_k",
                "definition": "Dimension of key vectors",
                "first_locator": 2,
                "unit_kind": "page",
                "context_quote": "where d_k is dimension of key vectors",
                "occurrences": [2],
            },
        ],
    }
    (fake_store._dir("paper_1") / SYMBOL_GLOSSARY_FILENAME).write_text(
        json.dumps(glossary_payload, ensure_ascii=False), encoding="utf-8"
    )

    selected = select_relevant_symbols(
        glossary_payload, query="为什么 α_ij 需要除以 sqrt(d_k)?", limit=4
    )
    assert len(selected) == 2

    # Synergy #3: repeated lookup triggers FSRS suggestion on 2nd lookup
    r1 = record_symbol_lookup(fake_store, "paper_1", r"\alpha_{ij}")
    assert r1["lookup_count"] == 1 and r1["suggest_fsrs_card"] is False
    r2 = record_symbol_lookup(fake_store, "paper_1", r"\alpha_{ij}")
    assert r2["lookup_count"] == 2 and r2["suggest_fsrs_card"] is True


def test_symbol_glossary_lookup_route_stages_fsrs_card_with_frontend_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRIT-02 invariant: exact frontend payload creates real staged card & returns staged_card_id."""
    import sqlite3
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers import reading as reading_router_mod
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    class _MockReadingStore:
        def __init__(self, root: Path) -> None:
            self._root = root

        def _dir(self, mid: str) -> Path:
            d = self._root / mid
            d.mkdir(parents=True, exist_ok=True)
            return d

        def manifest(self, mid: str):
            return SimpleNamespace(
                material_id=mid,
                title="Attention Is All You Need",
                filename="attention.pdf",
            )

    db_path = tmp_path / "chat_history.db"
    session_store = SQLiteSessionStore(db_path=db_path)
    reading_store = _MockReadingStore(tmp_path / "reading")

    monkeypatch.setattr(reading_router_mod, "_store", lambda: reading_store)
    monkeypatch.setattr(reading_router_mod, "assert_learning_material", lambda _mid: None)
    monkeypatch.setattr(
        "deeptutor.services.session.sqlite_store.get_sqlite_session_store",
        lambda: session_store,
    )

    app = FastAPI()
    app.include_router(reading_router_mod.router, prefix="/api/reading")
    client = TestClient(app)

    # Exact payload shape sent by dt-src/web/lib/symbol-glossary-api.ts
    resp = client.post(
        "/api/reading/materials/paper_attn/symbol-glossary/lookup",
        json={
            "symbol": r"\alpha_{ij}",
            "plain_symbol": "α_ij",
            "definition": "Normalized attention weight between query i and key j",
            "first_locator": 4,
            "create_fsrs_card": True,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["lookup_count"] == 1
    assert body.get("staged_card_id"), f"Expected staged_card_id in response: {body}"
    assert body["staged_card"]["draft_id"] == body["staged_card_id"]

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT draft_id, locator, material_id, source_kind FROM practice_staged_cards WHERE draft_id = ?",
            (body["staged_card_id"],),
        ).fetchone()
    assert row is not None
    assert row[1] == 4
    assert row[2] == "paper_attn"
    assert row[3] == "symbol_glossary"
