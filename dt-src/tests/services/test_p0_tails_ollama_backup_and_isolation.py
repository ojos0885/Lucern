"""Regression tests for P0 tails: local Ollama native `/api/chat` & tool parsers,
full portable backup coverage, multi-user SSE stream isolation, proxy-safe login
rate-limiting, WebSocket revocation, and runtime constraint hygiene.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import HTTPException
import httpx
import pytest

from deeptutor.agents.loop.dsml_tool_calls import (
    DSMLStreamFilter,
    extract_dsml_tool_calls,
)
from deeptutor.api.routers import auth as auth_router
from deeptutor.api.utils.task_log_stream import KnowledgeTaskStreamManager
from deeptutor.services.llm.local_concurrency import (
    build_ollama_native_chat_payload,
    ollama_native_chat_url,
)
from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
from tests.backup_v2_fixture import export_snapshot, restore_snapshot

# ---------------------------------------------------------------------------
# 1. Qwen <tool_call> & Llama <function=...> text tool-call fallback parsers
# ---------------------------------------------------------------------------


def test_qwen_tool_call_extraction_and_stream_filter():
    raw = (
        "Let me search the textbook.\n"
        '<tool_call>\n```json\n{"name": "rag_search", "arguments": {"query": "Bayes theorem", "top_k": 3}}\n```\n</tool_call>\n'
        "Checking results."
    )
    calls, cleaned = extract_dsml_tool_calls(raw)
    assert len(calls) == 1
    assert calls[0]["name"] == "rag_search"
    assert json.loads(calls[0]["arguments"]) == {"query": "Bayes theorem", "top_k": 3}
    assert "<tool_call>" not in cleaned
    assert "Let me search the textbook." in cleaned
    assert "Checking results." in cleaned

    # Streaming filter strips tag payload across arbitrary chunk boundaries
    filt = DSMLStreamFilter()
    out = ""
    for i in range(0, len(raw), 7):
        out += filt.feed(raw[i : i + 7])
    out += filt.flush()
    assert "<tool_call>" not in out
    assert "rag_search" not in out
    assert "Let me search the textbook." in out
    assert "Checking results." in out


def test_llama_function_tool_call_extraction_and_stream_filter():
    raw = (
        "I will verify the integral now. "
        '<function=python_eval>{"code": "import sympy; print(sympy.integrate(sympy.Symbol(\'x\'), sympy.Symbol(\'x\')))"}</function>'
        " Done."
    )
    calls, cleaned = extract_dsml_tool_calls(raw)
    assert len(calls) == 1
    assert calls[0]["name"] == "python_eval"
    assert "sympy.integrate" in json.loads(calls[0]["arguments"])["code"]
    assert "<function=" not in cleaned
    assert "I will verify the integral now." in cleaned

    filt = DSMLStreamFilter()
    emitted = "".join(filt.feed(raw[i : i + 5]) for i in range(0, len(raw), 5)) + filt.flush()
    assert "<function=" not in emitted
    assert "python_eval" not in emitted
    assert "I will verify the integral now." in emitted
    assert "Done." in emitted


# ---------------------------------------------------------------------------
# 2. Ollama native `/api/chat` payload translation & streaming/404 fallback
# ---------------------------------------------------------------------------


def test_ollama_native_url_and_payload_preserves_num_ctx_images_tools_and_format():
    assert ollama_native_chat_url("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/api/chat"
    assert ollama_native_chat_url("http://localhost:11434/v1/") == "http://localhost:11434/api/chat"
    assert ollama_native_chat_url("http://localhost:11434") == "http://localhost:11434/api/chat"

    payload = build_ollama_native_chat_payload(
        {
            "model": "qwen2.5:14b",
            "temperature": 0.2,
            "max_tokens": 1024,
            "messages": [
                {"role": "system", "content": "Be concise."},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Solve this figure."},
                        {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJDRA=="}},
                    ],
                },
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {"name": "rag_search", "parameters": {"type": "object"}},
                }
            ],
            "response_format": {"type": "json_object"},
        },
        context_window=32768,
        stream=True,
    )
    assert payload["model"] == "qwen2.5:14b"
    assert payload["stream"] is True
    assert payload["options"]["num_ctx"] == 32768
    assert payload["options"]["temperature"] == 0.2
    assert payload["options"]["num_predict"] == 1024
    assert payload["format"] == "json"
    assert len(payload["tools"]) == 1
    assert payload["messages"][1]["content"] == "Solve this figure."
    assert payload["messages"][1]["images"] == ["QUJDRA=="]


@pytest.mark.asyncio
async def test_openai_compat_ollama_native_stream_and_thinking_deltas(monkeypatch):
    provider = OpenAICompatProvider(
        api_key="ollama",
        api_base="http://127.0.0.1:11434/v1",
        default_model="qwen3:8b",
        provider_name="ollama",
        context_window=16384,
    )

    captured_url: dict[str, str] = {}
    captured_json: dict[str, object] = {}

    ndjson_lines = [
        json.dumps({"message": {"role": "assistant", "thinking": "Step 1: ", "content": ""}, "done": False}),
        json.dumps({"message": {"role": "assistant", "content": "Answer is 42."}, "done": False}),
        json.dumps(
            {
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "prompt_eval_count": 120,
                "eval_count": 35,
            }
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        captured_url["url"] = str(request.url)
        captured_json.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, content=("\n".join(ndjson_lines) + "\n").encode("utf-8"))

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def patched_async_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_async_client)

    content_chunks: list[str] = []
    thinking_chunks: list[str] = []

    async def on_content(delta: str) -> None:
        content_chunks.append(delta)

    async def on_thinking(delta: str) -> None:
        thinking_chunks.append(delta)

    res = await provider._call_ollama_native(
        {"model": "qwen3:8b", "messages": [{"role": "user", "content": "hi"}]},
        stream=True,
        on_content_delta=on_content,
        on_reasoning_delta=on_thinking,
    )
    assert res is not None
    assert captured_url["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured_json["options"]["num_ctx"] == 16384  # type: ignore[index]
    assert "".join(thinking_chunks) == "Step 1: "
    assert "".join(content_chunks) == "Answer is 42."
    assert res.content == "Answer is 42."
    assert res.usage is not None
    assert res.usage["prompt_tokens"] == 120
    assert res.usage["completion_tokens"] == 35


@pytest.mark.asyncio
async def test_openai_compat_ollama_native_returns_none_on_404_for_transparent_v1_fallback(monkeypatch):
    provider = OpenAICompatProvider(
        api_key="ollama",
        api_base="http://127.0.0.1:11434/v1",
        default_model="qwen3:8b",
        provider_name="ollama",
    )

    transport = httpx.MockTransport(lambda _req: httpx.Response(404, text="not found"))
    real_async_client = httpx.AsyncClient

    def patched_async_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_async_client)

    res = await provider._call_ollama_native(
        {"model": "qwen3:8b", "messages": [{"role": "user", "content": "hi"}]},
        stream=False,
    )
    assert res is None


# ---------------------------------------------------------------------------
# 3. Full Portable Backup round-trip for ALL active SQLite DBs + sync_blobs
# ---------------------------------------------------------------------------


def _seed_sqlite(path: Path, marker: str) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT)")
        conn.execute("INSERT INTO kv VALUES ('marker', ?)", (marker,))
        conn.commit()
    finally:
        conn.close()


def test_portable_backup_roundtrips_all_active_dbs_and_sync_blobs(tmp_path: Path):
    expected_dbs = {
        "question_notebook.sqlite3",
        "mastery.sqlite3",
        "chat.db",
        "assessment.db",
        "vision_ocr_cache.sqlite3",
        "paper_workbench.sqlite3",
        "usage.sqlite3",
        "beta_funnel_telemetry.sqlite3",
        "_outcomes.sqlite3",
    }

    src_root = tmp_path / "source/data/user"
    src_root.mkdir(parents=True)
    for db_name in expected_dbs:
        _seed_sqlite(src_root / db_name, f"val-{db_name}")
    blob_dir = src_root / "sync_blobs"
    blob_dir.mkdir()
    (blob_dir / "blob1.bin").write_bytes(b"hello-sync-blob")

    archive, manifest = export_snapshot(src_root.parent.parent)
    archived_paths = {item["path"] for item in manifest["files"]}
    for db_name in expected_dbs:
        assert f"data/user/{db_name}" in archived_paths
    assert "data/user/sync_blobs/blob1.bin" in archived_paths

    dst_root = tmp_path / "destination/data/user"
    restore_snapshot(archive, dst_root.parent)
    for db_name in expected_dbs:
        conn = sqlite3.connect(str(dst_root / db_name))
        try:
            val = conn.execute("SELECT v FROM kv WHERE k = 'marker'").fetchone()[0]
        finally:
            conn.close()
        assert val == f"val-{db_name}"
    assert (dst_root / "sync_blobs" / "blob1.bin").read_bytes() == b"hello-sync-blob"


# ---------------------------------------------------------------------------
# 4. KnowledgeTaskStreamManager multi-user isolation & memory cap
# ---------------------------------------------------------------------------


def test_task_stream_manager_enforces_owner_isolation_and_bounds_empty_buffers():
    mgr = KnowledgeTaskStreamManager()
    mgr.ensure_task("task-alice", owner_user_id="user-alice")
    mgr.emit_log("task-alice", "Indexing private textbook")

    # Owner and admin allowed; different user denied
    mgr.assert_task_access("task-alice", user_id="user-alice")
    mgr.assert_task_access("task-alice", user_id="user-admin", is_admin=True)
    with pytest.raises(PermissionError):
        mgr.assert_task_access("task-alice", user_id="user-bob")

    # Singleton accessor still intact
    assert KnowledgeTaskStreamManager.get_instance() is not None

    # Flooding unsubscribed empty task IDs is strictly bounded
    for idx in range(mgr._MAX_RETAINED_TASKS * 4):
        mgr.ensure_task(f"flood-{idx}", owner_user_id="user-alice")
    assert mgr.retained_task_count() <= mgr._MAX_RETAINED_TASKS * 2 + 1


# ---------------------------------------------------------------------------
# 5. Auth loopback-proxy login rate-limit & active WebSocket revocation
# ---------------------------------------------------------------------------


def test_login_rate_limit_resolves_loopback_forwarded_ip_and_avoids_cross_account_dos(monkeypatch):
    auth_router.reset_login_rate_limiter()
    try:
        req = SimpleNamespace(
            client=SimpleNamespace(host="127.0.0.1"),
            headers={"x-forwarded-for": "198.51.100.42, 127.0.0.1"},
        )
        # Default secure posture ignores spoofable proxy headers until explicitly enabled.
        monkeypatch.delenv("DEEPTUTOR_TRUST_PROXY_HEADERS", raising=False)
        assert auth_router._login_client_ip(req) == "127.0.0.1"

        # When trusted reverse-proxy mode is explicitly enabled, loopback proxy resolves rightmost hop.
        monkeypatch.setenv("DEEPTUTOR_TRUST_PROXY_HEADERS", "1")
        assert auth_router._login_client_ip(req) == "198.51.100.42"

        # When proxy strips X-Forwarded-For, loopback proxy cap (200) lets innocent user log in
        # even after attacker exhausts 10 failed tries on victim account.
        for _ in range(auth_router._LOGIN_MAX_FAILURES_PER_ACCOUNT):
            auth_router._record_login_failure("127.0.0.1", "victim")

        with pytest.raises(HTTPException) as exc:
            auth_router._check_login_rate_limit("127.0.0.1", "victim")
        assert exc.value.status_code == 429

        # Another account through the same local Next.js proxy is NOT locked out!
        auth_router._check_login_rate_limit("127.0.0.1", "innocent_user")
    finally:
        auth_router.reset_login_rate_limiter()


@pytest.mark.asyncio
async def test_revoke_user_websockets_closes_matching_sockets():
    class _FakeWs:
        def __init__(self) -> None:
            self.close = AsyncMock()

    ws_dev1 = _FakeWs()
    ws_dev2 = _FakeWs()
    ws_other = _FakeWs()

    auth_router._register_active_websocket("uid-rev-test", ws_dev1, device_credential_id="dev-1")  # type: ignore[arg-type]
    auth_router._register_active_websocket("uid-rev-test", ws_dev2, device_credential_id="dev-2")  # type: ignore[arg-type]
    auth_router._register_active_websocket("uid-other-user", ws_other, device_credential_id="dev-9")  # type: ignore[arg-type]

    # Device-scoped revocation closes ONLY dev-1
    closed_dev = await auth_router.revoke_user_websockets(
        "uid-rev-test",
        reason="Device revoked",
        device_credential_id="dev-1",
    )
    assert closed_dev == 1
    ws_dev1.close.assert_awaited_once()
    ws_dev2.close.assert_not_awaited()
    ws_other.close.assert_not_awaited()

    # Full user revocation (password change / delete) closes remaining sockets for that user only
    closed_all = await auth_router.revoke_user_websockets("uid-rev-test", reason="Password changed")
    assert closed_all == 1
    ws_dev2.close.assert_awaited_once()
    ws_other.close.assert_not_awaited()

    # Cleanup
    await auth_router.revoke_user_websockets("uid-other-user")


# ---------------------------------------------------------------------------
# 6. Discontinued ecdsa removed from runtime constraints
# ---------------------------------------------------------------------------


def test_windows_runtime_constraints_removes_discontinued_ecdsa():
    constraints = (
        Path(__file__).resolve().parents[2]
        / "requirements"
        / "windows-py313-runtime-constraints.txt"
    ).read_text(encoding="utf-8")
    for line in constraints.splitlines():
        stripped = line.strip().lower()
        if not stripped or stripped.startswith("#"):
            continue
        assert not stripped.startswith("ecdsa"), f"Discontinued ecdsa pin still present: {line}"
