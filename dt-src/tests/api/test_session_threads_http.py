"""HTTP FastAPI contract test for GET /api/sessions/{session_id}/threads (Fix 5B)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import sessions as sessions_router


class _MemorySessionStore:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = {row["session_id"]: row for row in rows}

    async def get_session(self, session_id: str) -> dict[str, Any] | None:
        return self.rows.get(session_id)

    async def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        return []

    async def list_sessions(self, *, limit: int, offset: int) -> list[dict[str, Any]]:
        ordered = sorted(self.rows.values(), key=lambda r: -float(r.get("updated_at") or 0))
        return ordered[offset : offset + limit]


def test_get_session_threads_http_returns_200_with_threads_object(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _MemorySessionStore(
        [
            {
                "id": "root-sess",
                "session_id": "root-sess",
                "title": "Main chat",
                "last_message": "Hello",
                "message_count": 2,
                "created_at": 1796054100.125,
                "updated_at": 1796054110.5,
                "status": "idle",
                "preferences": {},
            },
            {
                "id": "thread-1",
                "session_id": "thread-1",
                "title": "Little Tutor",
                "last_message": "Explain equation",
                "message_count": 1,
                "created_at": 1796054117.7075584,
                "updated_at": 1796054120.25,
                "status": "completed",
                "preferences": {
                    "parent_session_id": "root-sess",
                    "session_kind": "selection_tutor",
                    "tutor_scope": "selection",
                    "tutor_selected_text": "Attention(Q,K,V)",
                },
            },
        ]
    )
    monkeypatch.setattr(sessions_router, "get_session_store", lambda: store)

    app = FastAPI()
    app.include_router(sessions_router.router, prefix="/api/sessions")
    client = TestClient(app)

    # Empty threads list for a session with no child threads -> HTTP 200 {"threads": []}
    res_empty = client.get("/api/sessions/thread-1/threads")
    assert res_empty.status_code == 200
    assert res_empty.json() == {"threads": []}

    # Populated threads list with float timestamps -> HTTP 200 {"threads": [...]}
    res_pop = client.get("/api/sessions/root-sess/threads")
    assert res_pop.status_code == 200
    payload = res_pop.json()
    assert isinstance(payload, dict)
    assert len(payload["threads"]) == 1
    assert payload["threads"][0]["session_id"] == "thread-1"
