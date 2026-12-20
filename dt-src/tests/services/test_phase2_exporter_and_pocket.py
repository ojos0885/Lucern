from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
import urllib.request
import zipfile

import pytest

from deeptutor.services.practice.exporter import (
    build_apkg_bytes,
    build_csv_export,
    build_markdown_export,
    latex_to_anki_mathjax,
    load_export_rows,
    push_to_anki_connect,
)
from deeptutor.services.practice.pocket_server import (
    get_pocket_status,
    pop_pocket_scratchpads,
    start_pocket_session,
    stop_pocket_session,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_due_export_uses_the_scheduled_review_queue(tmp_path: Path) -> None:
    store = SQLiteSessionStore(tmp_path / "due.db")
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "algebra",
                "question_id": key,
                "question": key,
                "source": "import",
                "is_correct": correct,
                "result": result,
            }
            for key, correct, result in (
                ("unseen", False, "ungraded"),
                ("attempted", False, "wrong"),
                ("scheduled_later", True, "correct"),
            )
        ],
    )
    with sqlite3.connect(store.db_path) as conn:
        conn.execute(
            "UPDATE practice_review_state SET due_at=? WHERE entry_id="
            "(SELECT id FROM notebook_entries WHERE question_id='attempted')",
            (time.time() - 60,),
        )
    assert [row["question"] for row in load_export_rows(store.db_path, scope="due")] == ["attempted"]
    assert [row["question"] for row in load_export_rows(store.db_path, scope="mistakes")] == ["attempted"]
    assert load_export_rows(store.db_path, scope="all", entry_ids=[]) == []


def test_anki_connect_uses_the_direct_local_client(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = []

    def open_request(request, *, timeout):
        assert request.full_url == "http://127.0.0.1:8765"
        assert timeout == 4.0
        payload = json.loads(request.data)
        requests.append(payload["action"])
        result = 1 if payload["action"] == "createDeck" else [42]
        return io.BytesIO(json.dumps({"result": result, "error": None}).encode())

    def build_opener(proxy_handler, redirect_handler):
        assert proxy_handler.proxies == {}
        assert isinstance(redirect_handler, urllib.request.HTTPRedirectHandler)
        return SimpleNamespace(open=open_request)

    monkeypatch.setattr(urllib.request, "build_opener", build_opener)
    rows = [{
        "question": "Find the rank.",
        "options": {},
        "correct_answer": "3",
        "explanation": "",
        "citation": "Algebra · p.42",
        "kc_tag": "",
    }]
    assert push_to_anki_connect(rows)["added"] == 1
    assert requests == ["createDeck", "addNotes"]


@pytest.mark.asyncio
async def test_exporter_apkg_markdown_csv_and_mathjax(tmp_path: Path) -> None:
    assert (
        latex_to_anki_mathjax("Given $x^2 + 1 = 0$ and $$\\int_0^1 x dx$$")
        == "Given \\(x^2 + 1 = 0\\) and \\[\\int_0^1 x dx\\]"
    )

    store = SQLiteSessionStore(tmp_path / "export_test.db")
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "calc_book",
                "question_id": "q_calc_1",
                "question": "Evaluate $\\int_0^1 2x dx$",
                "question_type": "choice",
                "options": {"A": "0", "B": "1", "C": "2", "D": "4"},
                "correct_answer": "B",
                "explanation": "Antiderivative is $x^2$, so $1^2 - 0^2 = 1$.",
                "is_correct": False,
                "source": "immersive_reading",
                "material_id": "1234567890abcdef",
                "material_title": "Calculus Vol.1",
                "section_id": "42",
                "section_title": "p.42 [bbox:100,200,500,350]",
                "knowledge_point_id": "calc.definite_integral",
            }
        ],
    )

    rows = load_export_rows(store.db_path, scope="mistakes")
    assert len(rows) == 1
    assert rows[0]["citation"] == "Calculus Vol.1 · p.42"

    apkg = build_apkg_bytes(rows, deck_name="TARN · Calculus Mistakes")
    with zipfile.ZipFile(io.BytesIO(apkg), "r") as zf:
        assert "collection.anki2" in zf.namelist()
        assert "media" in zf.namelist()
        anki_bytes = zf.read("collection.anki2")

    anki_file = tmp_path / "verify.anki2"
    anki_file.write_bytes(anki_bytes)
    with sqlite3.connect(anki_file) as conn:
        flds, tags = conn.execute("SELECT flds, tags FROM notes").fetchone()
        assert "\\(\\int_0^1 2x dx\\)" in flds
        assert "Calculus Vol.1 · p.42" in flds
        assert "calc.definite_integral" in tags
        card_count = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        assert card_count == 1

    md = build_markdown_export(rows)
    assert "Calculus Vol.1 · p.42" in md
    csv_out = build_csv_export(rows)
    assert "calc.definite_integral" in csv_out

    from deeptutor.api.routers.question_notebook import EntryLinkMaterial

    link_mat = EntryLinkMaterial(
        status="ok",
        kind="reading",
        material_id="1234567890abcdef",
        title="Calculus Vol.1",
        section_id="42",
        page=42,
        bbox=[100, 200, 500, 350],
        workspace_id="ws-1",
    )
    assert link_mat.bbox == [100, 200, 500, 350]


async def _raw_http(port: int, method: str, path: str, body: dict | None = None, cookie: str = "") -> tuple[int, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    payload = json.dumps(body).encode("utf-8") if body is not None else b""
    hdrs = [
        f"{method} {path} HTTP/1.1",
        f"Host: 127.0.0.1:{port}",
        "Content-Type: application/json",
        f"Content-Length: {len(payload)}",
    ]
    if cookie:
        hdrs.append(f"Cookie: {cookie}")
    writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin-1") + payload)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    await writer.wait_closed()
    head_bytes, resp_body = raw.split(b"\r\n\r\n", 1)
    head_lines = head_bytes.decode("latin-1").split("\r\n")
    status = int(head_lines[0].split(" ")[1])
    resp_headers: dict[str, str] = {}
    for line in head_lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            resp_headers[k.strip().lower()] = v.strip()
    return status, resp_headers, resp_body


@pytest.mark.asyncio
async def test_pocket_one_time_pairing_delivers_a_scratchpad(tmp_path: Path) -> None:
    store = SQLiteSessionStore(tmp_path / "pocket_test.db")
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "alg",
                "question_id": "q_alg_1",
                "question": "Rank of identity matrix I_3?",
                "question_type": "short_answer",
                "correct_answer": "3",
                "explanation": "Three linearly independent rows.",
                "is_correct": False,
                "result": "wrong",
                "source": "deep_question",
            }
        ],
    )

    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE practice_review_state SET due_at=?", (time.time() - 60,))

    started = await start_pocket_session(store.db_path, workspace_id="ws1", bind_host="127.0.0.1")
    try:
        assert started["running"] is True
        assert started["qr_svg"] and "<svg" in started["qr_svg"]
        pair_url = started["pair_url"]
        assert pair_url is not None
        port = int(started["port"])
        pair_path = "/" + pair_url.split("/", 3)[3]

        # Unauthenticated /api/settings or /pocket is strictly blocked
        s_unauth, _, _ = await _raw_http(port, "GET", "/pocket")
        assert s_unauth == 401

        # First QR scan succeeds (302) and issues HttpOnly session cookie
        s_pair1, hdrs1, _ = await _raw_http(port, "GET", pair_path)
        assert s_pair1 == 302
        cookie_line = hdrs1["set-cookie"].split(";", 1)[0]
        assert cookie_line.startswith("tarn_pocket_sid=")

        # Second scan of same QR is immediately rejected (one-time token!)
        s_pair2, _, _ = await _raw_http(port, "GET", pair_path)
        assert s_pair2 == 403

        # Even WITH valid Pocket cookie, /api/settings is physically absent (404)
        s_settings, _, _ = await _raw_http(port, "GET", "/api/settings", cookie=cookie_line)
        assert s_settings == 404

        # Upload wireless handwritten scratchpad photo -> drained by desktop poll
        s_snap, _, _ = await _raw_http(
            port,
            "POST",
            "/pocket/api/scratchpad",
            body={"filename": "draft.png", "data_url": "data:image/png;base64,iVBORw0KGgo="},
            cookie=cookie_line,
        )
        assert s_snap == 200
        drained = pop_pocket_scratchpads(store.db_path)
        assert len(drained) == 1
        assert drained[0]["filename"] == "draft.png"
        assert pop_pocket_scratchpads(store.db_path) == []

        # The desktop now serves due cards to a paired session only.
        denied, _, _ = await _raw_http(port, "GET", "/pocket/api/due")
        assert denied == 401
        status, _, payload = await _raw_http(port, "GET", "/pocket/api/due", cookie=cookie_line)
        assert status == 200
        due = json.loads(payload)
        assert due["count"] == len(due["items"]) == 1
        assert due["items"][0]["question"] == "Rank of identity matrix I_3?"
        assert "correct_answer" not in due["items"][0]

        for retired in ("/pocket/app/", "/pocket/manifest.webmanifest"):
            status, _, _ = await _raw_http(port, "GET", retired, cookie=cookie_line)
            assert status == 404
    finally:
        stopped = await stop_pocket_session(store.db_path)
        assert stopped["running"] is False
        assert get_pocket_status(store.db_path)["running"] is False
