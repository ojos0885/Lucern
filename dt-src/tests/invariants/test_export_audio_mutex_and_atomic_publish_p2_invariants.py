"""Regression boundaries for Audit #6, P2-C. Exercise real archives, tasks and stores."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
from types import SimpleNamespace
import zipfile

import pytest


def _row(index=1, **fields):
    return {
        "id": index,
        "question": "Solve $x+1=2$",
        "options": {},
        "correct_answer": "1",
        "explanation": "",
        "citation": "",
        "kc_tag": "math",
        "lapses": 0,
        **fields,
    }


@pytest.mark.parametrize("size", [40, 41, 100])
def test_worksheet_qr_covers_only_the_advertised_range(monkeypatch, size):
    from deeptutor.services.practice import exporter, pocket_server

    payloads = []

    def qr(data):
        payloads.append(json.loads(data))
        return "<svg/>"

    monkeypatch.setattr(pocket_server, "generate_qr_svg", qr)
    rows = [_row(i, question="Question") for i in range(1, size + 1)]
    doc = exporter.build_blank_self_test_html(rows, include_qr=True, language="en")
    assert doc.count("data-q-index=") == size
    assert payloads[0]["ids"] == list(range(1, 41))
    assert payloads[0]["truncated"] is (size > 40)
    assert payloads[0]["total"] == size
    assert "Q1–Q40" in doc and ("truncated" in doc) is (size > 40)
    exporter.build_blank_self_test_html(rows, include_qr=False)
    assert len(payloads) == 1


@pytest.mark.parametrize("failure", ["parse", "missing", "convert", "unsafe"])
def test_worksheet_reports_both_sections_and_preserves_delimiters(monkeypatch, failure):
    from deeptutor.services.practice.exporter import build_blank_self_test_html
    from deeptutor.utils.latex import print_math

    def convert(tex, *, display):
        if tex == "x":
            return "<math><mi>x</mi></math>"
        if failure == "missing":
            raise ModuleNotFoundError("latex2mathml")
        if failure == "convert":
            raise ValueError("invalid")
        return "<math><meta/></math>" if failure == "unsafe" else "<math>"

    monkeypatch.setattr(print_math, "to_mathml", convert)
    rows = [
        _row(question=r"Find \(a<b\)", options={"A": "$y$"}),
        _row(2, question="$x$"),
        _row(3, question="Answer", correct_answer="$$z$$", explanation=r"\[p>q\]"),
    ]
    doc = build_blank_self_test_html(rows, include_qr=False, language="en")
    header = doc.split("<body", 1)[1].split("<h2>", 1)[0]
    assert "Q1, Q3" in header and "Q2" not in header
    assert ("unavailable" in header) == (failure == "missing")
    for raw in (r"\(a&lt;b\)", "$y$", "$$z$$", r"\[p&gt;q\]", "<mi>x</mi>"):
        assert raw in doc
    assert "<meta/>" not in doc


def _rewrite_notes(archive, change):
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        conn = sqlite3.connect(":memory:")
        conn.deserialize(zipped.read("collection.anki2"))
    try:
        change(conn)
        conn.commit()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as zipped:
            zipped.writestr("collection.anki2", conn.serialize())
        return stream.getvalue()
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_a4_selects_and_renders_off_the_request_loop(tmp_path, monkeypatch):
    from deeptutor.api.routers.practice import ecosystem_routes as route
    from deeptutor.multi_user import learning_access
    from deeptutor.services.practice import exporter

    main_thread = threading.get_ident()
    calls = []
    monkeypatch.setattr(
        route, "get_sqlite_session_store", lambda: SimpleNamespace(db_path=tmp_path / "db")
    )
    monkeypatch.setattr(learning_access, "assigned_reading_material_ids", lambda: None)

    def select(*args, **kwargs):
        calls.append(("select", threading.get_ident()))
        return [_row()]

    def render(rows, **kwargs):
        calls.append(("render", threading.get_ident()))
        return "<html>rendered</html>"

    monkeypatch.setattr(exporter, "load_export_rows", select)
    monkeypatch.setattr(exporter, "build_blank_self_test_html", render)
    response = await route.export_blank_self_test_endpoint()
    assert b"rendered" in response.body
    assert [op for op, _ in calls] == ["select", "render"]
    assert all(worker != main_thread for _, worker in calls)


@pytest.mark.parametrize("kind,answer", [("multi_choice", "A,C"), ("single_choice", "B")])
def test_apkg_choices_child_decks_and_durable_reimport(tmp_path, kind, answer):
    from deeptutor.services.practice.exporter import build_apkg_bytes, load_export_rows
    from deeptutor.services.practice.importing import preview
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    rows = [
        _row(
            i,
            question_type=kind,
            question=r"Find \(x<3\)",
            options={"A": "$1$", "B": "$3$", "C": "a & b\n第二行"},
            correct_answer=answer,
            explanation="First\n\nSecond <term>",
            citation="Ch.1",
            source="immersive_reading",
            deck_path=["理工", subject, "数学", "代数"],
        )
        for i, subject in enumerate(["甲", "乙"], 1)
    ]
    archive = build_apkg_bytes(rows)
    store = PracticeStore(SQLiteSessionStore(tmp_path / "cards.db").db_path)
    with store.connect() as conn:
        initialize_practice(conn)
    for attempt in range(2):
        report = preview(archive, "cards.apkg", existing_match=store.import_matcher())
        assert report["errors"] == report["warnings"] == []
        questions = report["questions"]
        for original, imported in zip(rows, questions, strict=True):
            for field in (
                "question",
                "question_type",
                "options",
                "correct_answer",
                "citation",
                "source",
                "explanation",
                "deck_path",
            ):
                assert imported[field] == original[field]
        for field in ("question_id", "lucern_sync_key", "anki_guid"):
            assert len({q[field] for q in questions}) == 2
        result = store.commit_import(store.stage_import("cards.apkg", "bank", questions))
        assert result["created"] == (0 if attempt else 2)
        assert result["duplicates"] == (2 if attempt else 0)
    restored = load_export_rows(store.db_path, scope="all")
    assert {tuple(q["deck_path"]) for q in restored} == {tuple(q["deck_path"]) for q in rows}
    assert all(q["options"] == rows[0]["options"] for q in restored)
    roundtrip = preview(build_apkg_bytes(restored), "again.apkg")["questions"]
    for field in ("question_id", "deck_name", "lucern_sync_key", "citation", "source"):
        assert {q[field] for q in roundtrip} == {q[field] for q in questions}
    assert store.commit_import(store.stage_import("again.apkg", "bank", roundtrip))["created"] == 0
    legacy = _rewrite_notes(
        archive,
        lambda db: db.execute(
            "UPDATE notes SET flds='Front' || char(31) || 'Back', tags='', guid=''"
        ),
    )
    simplified = preview(legacy, "legacy.apkg")
    assert "simplified" in simplified["warnings"][0]
    assert len({q["question_id"] for q in simplified["questions"]}) == 2
    assert {q["deck_name"] for q in simplified["questions"]} == {
        "理工::甲::数学::代数",
        "理工::乙::数学::代数",
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", True),
        ("options", {"A": []}),
        ("question", "x" * 20001),
        ("deck_path", [None]),
        ("deck_path", "root::flattened"),
        ("question_type", "invalid-kind"),
        ("question_type", "single_choice"),
    ],
)
def test_apkg_rejects_malformed_metadata_without_using_its_content(field, value):
    from deeptutor.services.practice.exporter import build_apkg_bytes
    from deeptutor.services.practice.importing import preview

    def corrupt(conn):
        fields = conn.execute("SELECT flds FROM notes").fetchone()[0].split("\x1f")
        meta = json.loads(fields[-1])
        meta["question"] = "invalid hidden text"
        meta[field] = value
        fields[-1] = json.dumps(meta)
        conn.execute("UPDATE notes SET flds=?", ("\x1f".join(fields),))

    archive = _rewrite_notes(build_apkg_bytes([_row()]), corrupt)
    result = preview(archive, "bad.apkg")
    assert "simplified" in result["warnings"][0]
    assert "Solve" in result["questions"][0]["question"]


def test_path_preflight_and_growth_race_never_read_past_limit_plus_one(tmp_path, monkeypatch):
    from deeptutor.utils.document_extractor import DocumentTooLargeError, extract_text_from_path

    path = tmp_path / "document.pdf"
    path.write_bytes(b"%PDF-" + b"x" * 16)
    reads = []

    class GrowingFile(io.BytesIO):
        def read(self, size=-1):
            reads.append(size)
            return super().read(size)

    real_open = Path.open

    def fake_open(self, *args, **kwargs):
        if self == path and args == ("rb",):
            return GrowingFile(b"%PDF-" + b"x" * 100)
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fake_open)
    with pytest.raises(DocumentTooLargeError):
        extract_text_from_path(path, max_bytes=20)
    assert not reads
    with pytest.raises(DocumentTooLargeError):
        extract_text_from_path(path, max_bytes=21)
    assert reads == [22]


def test_real_pdf_blank_pages_and_image_only_page():
    from deeptutor.utils.document_extractor import EmptyDocumentError, extract_text_from_bytes
    from tests._pdf_fixtures import PdfFixture
    from tests.utils.test_document_images import _png_bytes

    with PdfFixture() as doc:
        doc.add_page()
        doc.add_page()
        blank = doc.to_bytes()
    with pytest.raises(EmptyDocumentError):
        extract_text_from_bytes("blank.pdf", blank)
    with PdfFixture() as doc:
        doc.add_page()
        doc.add_page().image((70, 70, 300, 220), stream=_png_bytes((300, 200)))
        scan = doc.to_bytes()
    text = extract_text_from_bytes("scan.pdf", scan)
    assert "--- Page 1 ---" not in text
    assert "--- Page 2 ---" in text and "[图片 1:" in text


def test_pdf_bad_page_number_partial_and_total_failure_and_early_stop(monkeypatch):
    from contextlib import nullcontext

    from deeptutor.services import pdf_backend
    from deeptutor.utils.document_extractor import CorruptDocumentError, extract_text_from_bytes

    reads = []

    class Pages(list):
        def image_refs(self, index):
            return ()

        def __getitem__(self, index):
            reads.append(index)
            value = super().__getitem__(index)
            if value is None:
                raise RuntimeError("broken page")
            return SimpleNamespace(extract_text=lambda: value)

    pages = Pages([" \u200b", None, "retained text"])
    monkeypatch.setattr(pdf_backend, "open_pdf_bytes", lambda _: nullcontext(pages))
    text = extract_text_from_bytes("mixed.pdf", b"%PDF-")
    assert "partial" in text and "Page 2" in text and "retained text" in text
    assert "Page 1" not in text and "--- Page 3 ---" in text
    pages[:] = ["", None]
    with pytest.raises(CorruptDocumentError, match="PDF failed.*Page 2"):
        extract_text_from_bytes("broken.pdf", b"%PDF-")
    pages[:] = ["x" * 100] * 1000
    reads.clear()
    text = extract_text_from_bytes("long.pdf", b"%PDF-", max_chars=300)
    assert len(text) <= 300 and "truncated" in text
    assert reads == [0, 1, 2]


def test_pdf_skips_out_of_budget_images_and_retains_images_on_text_error(monkeypatch):
    from contextlib import nullcontext

    from deeptutor.services import pdf_backend
    from deeptutor.utils.document_extractor import extract_text_from_bytes
    from deeptutor.utils.document_images import ImageBudget
    from tests.utils.test_document_images import _png_bytes

    decoded = []

    class Pages(list):
        def image_refs(self, index):
            return [SimpleNamespace(xref=i, width=300, height=200) for i in (10, 20)]

        def extract_image(self, ref):
            decoded.append(ref.xref)
            return SimpleNamespace(ext=".png", data=_png_bytes((300, 200)))

    def broken_text():
        raise RuntimeError("bad text layer")

    pages = Pages([SimpleNamespace(extract_text=broken_text)])
    monkeypatch.setattr(pdf_backend, "open_pdf_bytes", lambda _: nullcontext(pages))
    text = extract_text_from_bytes("scan.pdf", b"%PDF-", _pdf_budget=ImageBudget(max_images=1))
    assert "partial" in text and "Page 1" in text and "[图片 1:" in text
    assert decoded == [10]
    pages[0] = SimpleNamespace(extract_text=lambda: "A" * 1000)
    assert len(extract_text_from_bytes("scan.pdf", b"%PDF-", max_chars=100)) <= 100
    assert decoded == [10]


@pytest.mark.asyncio
async def test_short_storage_key_and_original_display_for_download_and_preview(
    tmp_path, monkeypatch
):
    from urllib.parse import quote, unquote, urlsplit

    from deeptutor.api.routers import attachments, file_preview
    from deeptutor.services import storage

    legacy = tmp_path / "old"
    root = tmp_path / "new"
    store = storage.LocalDiskAttachmentStore(root, legacy_root=legacy)
    monkeypatch.setattr(attachments, "get_attachment_store", lambda: store)
    monkeypatch.setattr(storage, "get_attachment_store", lambda: store)
    name = "讲义😀" * 115 + " #100%.docx"
    args = dict(session_id="session", attachment_id="f" * 32, filename=name)
    url = await store.put(**args, data=b"original")
    target = store.resolve_path(**args)
    assert target.suffix == ".docx" and len(target.name) <= 48 and target.name.isascii()
    assert target.read_bytes() == b"original" and not list(target.parent.glob("*.tmp"))
    assert "%23" in url and "%25" in url
    assert file_preview._resolve_authorized_file(unquote(urlsplit(url).path), {}) == (target, name)
    response = attachments.get_attachment(**args)
    assert quote(name, safe="") in response.headers["content-disposition"]
    assert store.resolve_path(**{**args, "filename": "other.docx"}) is None
    await store.put(**args, data=b"changed")
    assert target.read_bytes() == b"changed"
    await store.delete_attachment("session", args["attachment_id"])
    assert not target.exists()
    for base in (legacy, root):
        folder = base / "session"
        folder.mkdir(parents=True, exist_ok=True)
        old = folder / "id_old #1.pdf"
        old.write_bytes(b"old")
        assert (
            store.resolve_path(session_id="session", attachment_id="id", filename="old #1.pdf")
            == old
        )
        old.unlink()


@pytest.mark.asyncio
async def test_office_cache_rebuilds_once_even_on_concurrent_hits_and_equal_length_damage(
    tmp_path, monkeypatch
):
    from deeptutor.services import office_preview as office

    conversions = []
    monkeypatch.setattr(office.shutil, "which", lambda _: "soffice")

    def convert(args, **kwargs):
        conversions.append(args)
        output = Path(args[args.index("--outdir") + 1])
        (output / "source.pdf").write_bytes(b"%PDF-1.7\npreview")
        return SimpleNamespace(returncode=0, communicate=lambda **kw: (b"", b""))

    monkeypatch.setattr(office.subprocess, "Popen", convert)
    cache = tmp_path / "cache"

    async def render(data=b"original"):
        return await office.render_office_pdf(data, "x.docx", cache)

    pdf = await render()
    (cached,) = cache.glob("*.pdf")
    for count, broken in enumerate((b"%PDF-", pdf[:-1] + b"!"), 2):
        cached.write_bytes(broken)
        assert await asyncio.gather(render(), render()) == [pdf, pdf]
        assert len(conversions) == count and cached.read_bytes() == pdf
    assert await render(b"changed") == pdf
    assert len(conversions) == 4 and len(list(cache.glob("*.pdf"))) == 2


@pytest.mark.asyncio
async def test_engine_leases_ignore_early_stale_and_duplicate_release():
    from deeptutor.runtime.heavy_engine_mutex import LocalHeavyEngineMutex

    mutex = LocalHeavyEngineMutex()
    first = await mutex.acquire("asr", 10, lambda: None, active=True)
    second = await mutex.acquire("asr", 20, lambda: None, active=True)
    assert first != second
    await mutex.release(first)
    await mutex.release(first)
    assert mutex.current_owner() == "asr" and mutex.current_est_ram_mb() == 20
    waiter = asyncio.create_task(mutex.acquire("ocr", 30, lambda: None))
    await asyncio.sleep(0)
    assert not waiter.done()
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    await mutex.release(second)
    assert mutex.current_owner() is None
    new = await mutex.acquire("asr", 50, lambda: None)
    await mutex.release(second)
    assert mutex.current_owner() == "asr"
    await mutex.release(new)


@pytest.mark.asyncio
@pytest.mark.parametrize("failed", [False, True])
async def test_engine_two_event_loops_share_one_eviction_and_result(failed):
    from deeptutor.runtime.heavy_engine_mutex import LocalHeavyEngineMutex

    mutex = LocalHeavyEngineMutex()
    entered = threading.Event()
    joined = threading.Event()
    finish = threading.Event()
    calls = []

    async def evict():
        calls.append(threading.get_ident())
        entered.set()
        assert await asyncio.to_thread(finish.wait, 5)
        if failed:
            raise RuntimeError("not unloaded")

    old = await mutex.acquire("tts", 1, evict)

    async def contender():
        task = asyncio.create_task(mutex.acquire("ocr", 2, lambda: None))
        await asyncio.sleep(0)
        joined.set()
        return await task

    with ThreadPoolExecutor(max_workers=1) as pool:
        first = asyncio.create_task(mutex.acquire("ocr", 2, lambda: None))
        assert await asyncio.to_thread(entered.wait, 3)
        second = pool.submit(asyncio.run, contender())
        assert await asyncio.to_thread(joined.wait, 3)
        finish.set()
        results = await asyncio.wait_for(
            asyncio.gather(
                first,
                asyncio.wrap_future(second),
                return_exceptions=True,
            ),
            4,
        )
    assert len(calls) == 1
    if failed:
        assert all(isinstance(exc, RuntimeError) and str(exc) == "not unloaded" for exc in results)
        assert mutex.current_owner() == "tts"
        await mutex.release(old)
    else:
        assert all(lease.engine_id == "ocr" for lease in results)
        await mutex.release(old)
        await mutex.release(results[0])
        assert mutex.current_owner() == "ocr"
        await mutex.release(results[1])
    assert mutex.current_owner() is None


@pytest.mark.asyncio
async def test_cancelled_switch_initiator_leaves_eviction_for_other_waiters():
    from deeptutor.runtime.heavy_engine_mutex import LocalHeavyEngineMutex

    mutex = LocalHeavyEngineMutex()
    started, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def evict():
        calls.append(mutex.current_owner())
        started.set()
        await finish.wait()

    await mutex.acquire("old", 1, evict)
    first = asyncio.create_task(mutex.acquire("next", 2, lambda: None))
    await asyncio.wait_for(started.wait(), 2)
    other = asyncio.create_task(mutex.acquire("next", 2, lambda: None))
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert not other.done() and mutex.current_owner() == "old"
    finish.set()
    lease = await asyncio.wait_for(other, 2)
    assert calls == ["old"] and mutex.current_owner() == "next"
    await mutex.release(lease)


@pytest.mark.asyncio
async def test_cancelled_engine_waiter_does_not_unpin_live_worker_or_foreground():
    from deeptutor.runtime.heavy_engine_mutex import LocalHeavyEngineMutex
    from deeptutor.services.llm.local_concurrency import local_foreground_scope

    mutex = LocalHeavyEngineMutex()
    started, finish, stopped = threading.Event(), threading.Event(), threading.Event()
    evictions = []

    def worker():
        started.set()
        assert finish.wait(5)
        stopped.set()

    running = asyncio.create_task(
        mutex.run_in_thread(
            "ocr",
            1,
            lambda: evictions.append(stopped.is_set()),
            worker,
        )
    )
    assert await asyncio.to_thread(started.wait, 3)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    with ThreadPoolExecutor(max_workers=1) as pool:
        async with local_foreground_scope(force_local=True):
            foreign = pool.submit(asyncio.run, mutex.acquire("llm", 2, lambda: None))
            await asyncio.sleep(0.01)
            finish.set()
            assert await asyncio.to_thread(stopped.wait, 3)
            await asyncio.sleep(0.01)
            assert not foreign.done() and not evictions
        lease = await asyncio.wait_for(asyncio.wrap_future(foreign), 3)
    assert evictions == [True]
    await mutex.release(lease)


def _episode(tmp_path, names=("one",)):
    from deeptutor.capabilities.audio_overview.synthesizer import SynthSegmentInput

    return dict(
        workspace_output_dir=tmp_path,
        episode_id="example",
        language="en",
        pedagogy_mode="dialogue",
        segments=[SynthSegmentInput(i, "host", name, name) for i, name in enumerate(names)],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["timeout", "cancel", "event"])
async def test_episode_failure_or_direct_cancellation_retires_the_lease(tmp_path, how):
    from deeptutor.capabilities.audio_overview.checkpoint import (
        EpisodeCheckpointStore,
        list_interrupted_episode_checkpoints,
    )
    from deeptutor.capabilities.audio_overview.synthesizer import synthesize_episode_segments

    entered = asyncio.Event()
    cancel = asyncio.Event()
    retired = []

    async def speech(*args, **kwargs):
        entered.set()
        try:
            if how == "timeout":
                raise TimeoutError("speech deadline")
            await asyncio.Future()
        finally:
            retired.append(True)

    job = asyncio.create_task(
        synthesize_episode_segments(
            **_episode(tmp_path),
            speech_func=speech,
            cancel_event=cancel,
        )
    )
    await asyncio.wait_for(entered.wait(), 3)
    if how != "timeout":
        assert list_interrupted_episode_checkpoints([tmp_path]) == []
        if how == "event":
            cancel.set()
        else:
            job.cancel()
    with pytest.raises(TimeoutError if how == "timeout" else asyncio.CancelledError):
        await asyncio.wait_for(job, 3)
    store = EpisodeCheckpointStore(tmp_path, "example")
    terminal = store.read_state()
    assert retired == [True] and terminal["state"] == (
        "failed" if how == "timeout" else "cancelled"
    )
    store.write_state(
        state="running",
        completed_indices=[0],
        total_segments=1,
        script_hash="late",
        engine_id="old",
    )
    assert store.read_state() == terminal


@pytest.mark.asyncio
async def test_episode_first_error_drains_siblings_and_reuses_only_verified_segments(
    tmp_path, monkeypatch
):
    from deeptutor.capabilities.audio_overview import synthesizer as synth
    from deeptutor.capabilities.audio_overview.checkpoint import EpisodeCheckpointStore
    from deeptutor.services import voice
    from deeptutor.services.config import provider_runtime

    recorded = asyncio.Event()
    drained = []
    calls = []
    fail = True
    config = synth.TTSConfig(model="unit", provider_name="cloud")
    store = EpisodeCheckpointStore(tmp_path, "example")

    async def cloud(_adapter, text, _config):
        calls.append(text)
        if fail:
            if text == "two":
                await recorded.wait()
                raise synth.VoiceProviderHTTPError("failed", status_code=403)
            if text == "three":
                try:
                    await asyncio.Future()
                finally:
                    await asyncio.sleep(0)
                    drained.append(store.read_state()["state"])
        return b"\x01\x00" * 2400, "audio/pcm;rate=24000"

    monkeypatch.setattr(voice, "get_tts_adapter", lambda _: object())
    monkeypatch.setattr(provider_runtime, "_resolve_offline_fallback_tts_config", lambda _: None)
    monkeypatch.setattr(synth, "synthesize_with_timeout", cloud)
    params = _episode(tmp_path, ("one", "two", "three"))
    with pytest.raises(synth.VoiceProviderError):
        await asyncio.wait_for(
            synth.synthesize_episode_segments(
                **params,
                tts_config=config,
                on_progress=lambda _: recorded.set(),
            ),
            5,
        )
    assert drained == ["running"]
    assert store.read_state()["state"] == "failed"
    assert store.read_state()["completed_indices"] == [0]
    fail = False
    calls.clear()
    result = await synth.synthesize_episode_segments(**params, tts_config=config)
    assert result.resumed_count == 1 and sorted(calls) == ["three", "two"]
    assert store.read_state()["state"] == "completed"
    segment = store._seg_pcm_path(1)
    data = segment.read_bytes()
    segment.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    calls.clear()
    result = await synth.synthesize_episode_segments(**params, tts_config=config)
    assert result.resumed_count == 2 and calls == ["two"]

    # On a new attempt only segment zero needs work. A failure there cannot
    # hide verified later segments from the recovery scan.
    store._seg_pcm_path(0).unlink()

    async def fail_first(*args, **kwargs):
        raise synth.VoiceProviderHTTPError("gone", status_code=403)

    monkeypatch.setattr(synth, "synthesize_with_timeout", fail_first)
    with pytest.raises(synth.VoiceProviderError):
        await synth.synthesize_episode_segments(**params, tts_config=config)
    assert store.read_state()["completed_indices"] == [1, 2]


def test_crashed_process_loses_its_episode_lease(tmp_path):
    import subprocess

    from deeptutor.capabilities.audio_overview.checkpoint import (
        list_interrupted_episode_checkpoints,
    )

    child = """
import os,sys
from pathlib import Path
from deeptutor.capabilities.audio_overview.checkpoint import EpisodeCheckpointStore
store = EpisodeCheckpointStore(Path(sys.argv[1]), 'crashed')
with store.synthesis_lease():
    store.write_state(state='running',completed_indices=[1],total_segments=3,script_hash='a',engine_id='tts')
    os._exit(13)
"""
    result = subprocess.run([sys.executable, "-B", "-c", child, str(tmp_path)], timeout=20)
    assert result.returncode == 13
    (checkpoint,) = list_interrupted_episode_checkpoints([tmp_path])
    assert checkpoint["state"] == "interrupted"
    assert checkpoint["episode_id"] == "crashed" and checkpoint["completed_indices"] == [1]


def test_orphan_running_projection_requires_an_unheld_episode_lease(tmp_path):
    from deeptutor.capabilities.audio_overview.checkpoint import (
        EpisodeCheckpointStore,
        list_interrupted_episode_checkpoints,
    )

    store = EpisodeCheckpointStore(tmp_path, "example")
    with store.synthesis_lease():
        store.write_state(
            state="running",
            completed_indices=[0],
            total_segments=2,
            script_hash="script",
            engine_id="engine",
        )
        assert list_interrupted_episode_checkpoints([tmp_path]) == []
        with pytest.raises(RuntimeError, match="already running"):
            with EpisodeCheckpointStore(tmp_path, "example").synthesis_lease():
                pytest.fail("a concurrent writer was admitted")
    (checkpoint,) = list_interrupted_episode_checkpoints([tmp_path])
    assert checkpoint["state"] == "interrupted" and checkpoint["completed_indices"] == [0]
    assert checkpoint["episode_id"] == "example" and checkpoint["pause_reason_code"] == "owner_lost"


@pytest.fixture
def publication_services(tmp_path, monkeypatch):
    from deeptutor.services.creations import drafts
    from deeptutor.services.persona.service import PersonaService
    from deeptutor.services.skill.service import SkillService

    services = {
        "skill": SkillService(root=tmp_path / "skills", builtin_root=None),
        "persona": PersonaService(root=tmp_path / "personas"),
    }
    monkeypatch.setattr(
        drafts, "get_current_path_service", lambda: SimpleNamespace(get_user_root=lambda: tmp_path)
    )
    for key, service in services.items():
        monkeypatch.setattr(f"deeptutor.services.{key}.get_{key}_service", lambda s=service: s)
    monkeypatch.setattr(
        "deeptutor.multi_user.paths.get_admin_path_service",
        lambda: SimpleNamespace(get_workspace_dir=lambda: tmp_path / "admin"),
    )
    return services


@pytest.mark.parametrize("kind", ["persona", "skill"])
def test_failed_rename_restores_original_tree(publication_services, monkeypatch, kind):
    service = publication_services[kind]
    service.create("old", "first", "original body")
    old = service.root / "old"
    new = service.root / "new"
    primary = old / f"{kind.upper()}.md"
    original = primary.read_bytes()
    (old / "companion.txt").write_bytes(b"retained")
    replace = os.replace
    attempts = []

    def fail_swap(src, dst):
        if Path(dst) == new / primary.name:
            assert not old.exists()
            assert Path(dst).read_bytes() == original
            assert "new body" in Path(src).read_text(encoding="utf8")
            attempts.append(Path(src))
            raise OSError("cannot replace after rename")
        return replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_swap)
    with pytest.raises(ValueError):
        service.update("old", rename_to="new", content="broken\x00body")
    assert primary.read_bytes() == original and not new.exists()
    with pytest.raises(OSError, match="after rename"):
        service.update("old", rename_to="new", content="new body")
    assert len(attempts) == 1 and not attempts[0].exists()
    assert primary.read_bytes() == original and not new.exists()
    assert (old / "companion.txt").read_bytes() == b"retained"
    monkeypatch.setattr(os, "replace", replace)
    service.update("old", rename_to="new", content="new body")
    assert not old.exists() and "new body" in service.get_detail("new").content
    assert (new / "companion.txt").read_bytes() == b"retained"


def _proposal(store, kind, session="first"):
    return store.create(
        kind=kind,
        session_id=session,
        name="my--draft",
        description="Original",
        content="Review before publishing",
        references=[{"path": "references/note.md", "content": "appendix"}]
        if kind == "skill"
        else [],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["persona", "skill"])
@pytest.mark.parametrize("tamper", [False, True])
async def test_failed_creation_confirmation_checks_owner_and_digest(
    publication_services, monkeypatch, kind, tamper
):
    from fastapi import HTTPException

    from deeptutor.api.routers import creations as api
    from deeptutor.services.creations import CreationDraftStore, get_creation_kind

    store = CreationDraftStore()
    draft = _proposal(store, kind)
    edit = api.ApproveCreationRequest(content="Approved after editing")
    adapter = get_creation_kind(kind)
    publish = adapter.publish

    def checked_publish(candidate, *, replace):
        persisted = CreationDraftStore().get(candidate.draft_id)
        assert persisted.publication["draft_id"] == candidate.draft_id
        assert len(persisted.publication["digest"]) == 64
        assert persisted.content == edit.content
        return publish(candidate, replace=replace)

    def fail_confirmation(self, candidate, **kwargs):
        assert store.owns_target(store.get(candidate.draft_id))
        raise OSError("confirmation unavailable")

    with monkeypatch.context() as first:
        first.setattr(adapter, "publish", checked_publish)
        first.setattr(CreationDraftStore, "mark_created", fail_confirmation)
        with pytest.raises(OSError, match="confirmation unavailable"):
            await api.approve_creation_draft(draft.draft_id, edit)

    pending = CreationDraftStore().get(draft.draft_id)
    assert pending.status == "pending" and "publication" not in pending.to_dict()
    assert api.get_creation_draft(draft.draft_id)["approval"] == "update"
    primary = store.target(pending)
    assert primary.parent.name == draft.name
    original = primary.read_bytes()
    assert edit.content.encode() in original
    monkeypatch.setattr(adapter, "publish", lambda *a, **kw: pytest.fail("republished"))
    competitor = _proposal(store, kind, "other")
    for other in (competitor, _proposal(store, kind, "first")):
        with pytest.raises(HTTPException) as conflict:
            await api.approve_creation_draft(other.draft_id, edit)
        assert conflict.value.status_code == 409

    if tamper:
        if kind == "persona":
            # An identically worded replacement is a different publication.
            other = primary.with_suffix(".other")
            other.write_bytes(original)
            os.replace(other, primary)
        else:
            (primary.parent / "references/note.md").write_text("someone else's note")
        with pytest.raises(HTTPException) as conflict:
            await api.approve_creation_draft(draft.draft_id, edit)
        assert conflict.value.status_code == 409
        assert store.get(draft.draft_id).status == "pending"
    else:
        result = await api.approve_creation_draft(draft.draft_id, api.ApproveCreationRequest())
        assert result["already_created"] and not result["replaced"]
        assert store.get(draft.draft_id).status == "created"
    assert primary.read_bytes() == original


@pytest.mark.asyncio
async def test_two_drafts_racing_for_the_same_skill_publish_once(publication_services):
    from fastapi import HTTPException

    from deeptutor.api.routers import creations as api
    from deeptutor.services.creations import CreationDraftStore

    store = CreationDraftStore()
    drafts = [_proposal(store, "skill", sid) for sid in ("a", "b")]
    results = await asyncio.gather(
        *(
            api.approve_creation_draft(d.draft_id, api.ApproveCreationRequest(content=d.session_id))
            for d in drafts
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(r, dict) for r in results) == 1
    assert sum(isinstance(r, HTTPException) and r.status_code == 409 for r in results) == 1
    (winner,) = [store.get(d.draft_id) for d in drafts if store.get(d.draft_id).status == "created"]
    assert store.owns_target(winner)


@pytest.mark.asyncio
async def test_legacy_session_cannot_overwrite_an_unconfirmed_revision(
    publication_services, monkeypatch
):
    from fastapi import HTTPException

    from deeptutor.api.routers import creations as api
    from deeptutor.services.creations import CreationDraftStore

    store = CreationDraftStore()
    original = _proposal(store, "skill")
    publication_services["skill"].create(original.name, "Old", "legacy")
    store.mark_created(original, created_name=original.name, replaced=False)
    revision = _proposal(store, "skill")
    payload = api.ApproveCreationRequest(content="New revision")
    with monkeypatch.context() as first:

        def fail_mark(*args, **kwargs):
            raise OSError("interrupted")

        first.setattr(CreationDraftStore, "mark_created", fail_mark)
        with pytest.raises(OSError, match="interrupted"):
            await api.approve_creation_draft(revision.draft_id, payload)
    competitor = _proposal(store, "skill")
    with pytest.raises(HTTPException) as conflict:
        await api.approve_creation_draft(competitor.draft_id, api.ApproveCreationRequest())
    assert conflict.value.status_code == 409
    result = await api.approve_creation_draft(revision.draft_id, payload)
    assert result["already_created"] and result["replaced"]
    assert "New revision" in publication_services["skill"].get_detail(original.name).content
    assert store.owns_target(store.get(revision.draft_id))
