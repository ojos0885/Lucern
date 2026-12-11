from __future__ import annotations

import asyncio
import io
from pathlib import Path
import sqlite3
import zipfile

import pytest

from deeptutor.services.practice.exporter import (
    build_apkg_bytes,
    list_export_filters,
    load_export_rows,
)
from deeptutor.services.practice.importing import preview as preview_import
from deeptutor.services.practice.pocket_server import (
    _classify_lan_ip,
    start_pocket_session,
    stop_pocket_session,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_apkg_bidirectional_roundtrip_and_scoped_export_filters(tmp_path: Path) -> None:
    store = SQLiteSessionStore(tmp_path / "r71_export.db")
    await store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "calc",
                "question_id": "q_calc_1",
                "question": "Compute $\\int_0^1 3x^2 dx$",
                "question_type": "short_answer",
                "correct_answer": "1",
                "explanation": "Antiderivative is $x^3$.",
                "is_correct": False,
                "result": "wrong",
                "source": "immersive_reading",
                "material_id": "mat_calc",
                "material_title": "Calculus",
                "knowledge_point_id": "calc.integrals",
            },
            {
                "origin_type": "external_import",
                "origin_ref": "alg",
                "question_id": "q_alg_1",
                "question": "What is $\\det(I_2)$?",
                "question_type": "short_answer",
                "correct_answer": "1",
                "explanation": "Identity matrix has determinant $1$.",
                "is_correct": False,
                "result": "wrong",
                "source": "immersive_reading",
                "material_id": "mat_alg",
                "material_title": "Linear Algebra",
                "knowledge_point_id": "alg.det",
            },
        ],
    )

    filters = list_export_filters(store.db_path)
    assert len(filters["materials"]) == 2
    assert {k["tag"] for k in filters["kcs"]} == {"calc.integrals", "alg.det"}

    only_calc = load_export_rows(store.db_path, scope="mistakes", material_id="mat_calc")
    assert len(only_calc) == 1
    assert only_calc[0]["kc_tag"] == "calc.integrals"

    only_det = load_export_rows(store.db_path, scope="mistakes", kc_tag="alg.det")
    assert len(only_det) == 1
    assert only_det[0]["question"] == "What is $\\det(I_2)$?"

    # Export to .apkg -> import back via importing.preview -> verify MathJax -> $...$ round-trip
    apkg = build_apkg_bytes(only_calc, deck_name="TARN · Calculus")
    imported = preview_import(apkg, "calculus.apkg")
    assert imported["errors"] == []
    assert len(imported["questions"]) == 1
    q0 = imported["questions"][0]
    assert "$\\int_0^1 3x^2 dx$" in q0["question"]
    assert q0["correct_answer"] == "1"
    assert "calc.integrals" in q0["tags"]

    # Also test Anki Cloze note inside an .apkg
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, flds TEXT, tags TEXT)")
    conn.execute(
        "INSERT INTO notes VALUES (1, ?, ?)",
        ("The {{c1::Bayes theorem::prob}} links prior and posterior.\x1fExtra note", " probability "),
    )
    raw_sqlite = conn.serialize()
    conn.close()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("collection.anki21", raw_sqlite)
    cloze_res = preview_import(buf.getvalue(), "cloze.apkg")
    assert len(cloze_res["questions"]) == 1
    assert cloze_res["questions"][0]["question_type"] == "fill_blank"
    assert cloze_res["questions"][0]["correct_answer"] == "Bayes theorem"


@pytest.mark.asyncio
async def test_pocket_nic_ranking_and_paired_capture_page(tmp_path: Path) -> None:
    p_wifi = _classify_lan_ip("192.168.1.42")
    p_clash = _classify_lan_ip("198.18.0.1")
    p_wsl = _classify_lan_ip("172.24.16.1")
    assert p_wifi[0] < p_wsl[0] < p_clash[0]
    assert p_wifi[1] is False
    assert p_clash[1] is True

    store = SQLiteSessionStore(tmp_path / "pocket_r71.db")
    started = await start_pocket_session(store.db_path, workspace_id="ws1", bind_host="127.0.0.1")
    try:
        assert isinstance(started["available_ips"], list)
        assert len(started["available_ips"]) >= 1
        port = int(started["port"])
        pair_path = "/" + str(started["pair_url"]).split("/", 3)[3]

        async def _req(path: str, cookie: str = "") -> tuple[int, dict[str, str], bytes]:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            hdrs = [f"GET {path} HTTP/1.1", f"Host: 127.0.0.1:{port}"]
            if cookie:
                hdrs.append(f"Cookie: {cookie}")
            writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin-1"))
            await writer.drain()
            raw = await reader.read()
            writer.close()
            await writer.wait_closed()
            head, body = raw.split(b"\r\n\r\n", 1)
            lines = head.decode("latin-1").split("\r\n")
            status = int(lines[0].split(" ")[1])
            rh = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip() for l in lines[1:] if ":" in l}
            return status, rh, body

        s1, h1, _ = await _req(pair_path)
        assert s1 == 302
        cookie = h1["set-cookie"].split(";", 1)[0]

        s_page, _, html_body = await _req("/pocket", cookie=cookie)
        assert s_page == 200
        assert b"/pocket/api/scratchpad" in html_body
        assert b'capture="environment"' in html_body
        assert b'<textarea id="draft"' in html_body
        assert b"serviceWorker" not in html_body
    finally:
        await stop_pocket_session(store.db_path)
