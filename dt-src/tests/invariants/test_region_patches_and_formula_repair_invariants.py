"""Offline invariants for physical-page ownership, publication and bounded text edits."""

import asyncio
from contextlib import closing, nullcontext
import json
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from deeptutor.reading import ReadingStore, formula_repair, page_index, page_snapshots, vision_ocr
from deeptutor.reading import region_patches as regions
from deeptutor.reading.extract import Extraction
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.page_repair import PageRepairService
from deeptutor.services.ocr import formula_onnx
from tests._pdf_fixtures import PdfFixture

BASE = "First paragraph.\n\nold formula\n\nOther statement.\n\nSecond formula\n\nEnd.\n"
BOX = [0.1, 0.1, 0.45, 0.25]
FIX = "$$x + y = 1$$"


def _book(tmp_path, text=BASE, *, rotation=0):
    pdf = tmp_path / "sample.pdf"
    with PdfFixture() as doc:
        first = doc.add_page()
        first.text((60, 90), "old formula")
        if rotation:
            first.crop = (12, 24, 570, 790)
            first.rotation = rotation
        doc.add_page().text((60, 90), "Different physical page")
        doc.save(pdf)
    store = ReadingStore(tmp_path / "reading")
    ext = Extraction(
        units=(text, "Other page"),
        unit="page",
        render_mode="pdf",
        extractor="pdfbackend",
        has_raw_view=True,
    )
    return store, store.ingest(pdf, extraction=ext).material_id


@pytest.fixture
def book(tmp_path):
    return _book(tmp_path)


def _edit(store, mid, page, text, **options):
    return page_snapshots.apply_page_text(
        store,
        mid,
        locator=page,
        text=text,
        expected_revision=store.manifest(mid).revision,
        repair_id=uuid4().hex,
        **options,
    )


def _seed(store, mid, key="first", original="old formula", *, bbox=BOX, anchors=(), kind="formula"):
    patches = regions.RegionPatchStore(store)
    regions.ensure_overlay_base(store, patches, mid, 1)
    patch = patches.create_custom_patch(
        patch_id=key,
        material_id=mid,
        source_sha256=store.manifest(mid).source_hash,
        locator=1,
        region_kind=kind,
        bbox=bbox,
        anchors=anchors,
        anchor_block_hashes=[regions._block_hash(original)],
        original_excerpt=original,
        anomaly_score_before=0.0,
    )
    patches.set_patch_pending_review(
        mid,
        key,
        expected=patch,
        repaired_markdown=FIX,
        model_used="fixture",
        anomaly_score_after=0.0,
    )
    return patches


def _decide(store, mid, action="confirm", *, key="first", revision=None, **kwargs):
    return regions.decide_region_patch(
        store,
        mid,
        1,
        key,
        action=action,
        expected_revision=revision or store.manifest(mid).revision,
        **kwargs,
    )


@pytest.mark.parametrize(
    "bad", ["page", "source", "crop", "stored_crop", "stale", "confirmed", "dismissed"]
)
def test_invalid_region_never_renders_or_requests_vision(book, monkeypatch, bad):
    store, mid = book
    patches = _seed(store, mid)
    if bad in {"source", "stored_crop"}:
        with closing(sqlite3.connect(patches.db_path)) as conn, conn:
            if bad == "source":
                conn.execute("UPDATE pdf_region_patches SET source_sha256='another document'")
            else:
                conn.execute("UPDATE pdf_region_patches SET bbox_json='[0.1,0.1,5,0.6]'")
    elif bad == "stale":
        patches.mark_unconfirmed_stale(mid, 1)
    elif bad in {"confirmed", "dismissed"}:
        _decide(store, mid, "confirm" if bad == "confirmed" else "dismiss")
    render = Mock(side_effect=AssertionError("must reject before rendering"))
    monkeypatch.setattr(regions, "render_pdf_page_png", render)
    vision = AsyncMock()
    with pytest.raises(ReadingError):
        asyncio.run(
            regions.refine_region_patch(
                store,
                mid,
                2 if bad == "page" else 1,
                patch_id="first",
                bbox=[0.2, 0.3, 0.4, 0.6] if bad == "crop" else None,
                vision_caller=vision,
            )
        )
    render.assert_not_called()
    vision.assert_not_awaited()


@pytest.mark.parametrize("change", ["stale", "dismiss", "confirm", "page", "same_text", "newer"])
def test_late_refinement_cannot_revive_or_replace_a_decision(book, monkeypatch, change):
    store, mid = book
    patches = _seed(store, mid)
    cache = Mock()
    monkeypatch.setattr(regions, "_cache_for_store", lambda _: cache)
    monkeypatch.setattr(regions, "render_pdf_page_png", lambda *a, **k: b"fixture")

    async def slow(*_):
        if change == "stale":
            patches.mark_unconfirmed_stale(mid, 1)
        elif change in ("confirm", "dismiss"):
            _decide(store, mid, change)
        elif change == "newer":
            patches.set_patch_pending_review(
                mid, "first", repaired_markdown="newer", anomaly_score_after=0, model_used="fresh"
            )
        else:
            _edit(store, mid, 1, BASE if change == "same_text" else "User correction")
        return "$$late = 1$$", "late"

    result = asyncio.run(
        regions.refine_region_patch(
            store,
            mid,
            1,
            patch_id="first",
            force=True,
            vision_caller=slow,
        )
    )
    assert result["stale"] and not result["ok"] and not result["applied"]
    assert result["markdown"] == "$$late = 1$$"
    cache.put.assert_not_called()
    saved = patches.get_patch(mid, "first")
    assert saved["status"] == {
        "dismiss": "dismissed",
        "confirm": "confirmed",
        "newer": "pending_review",
    }.get(change, "stale")
    assert saved["repaired_markdown"] == ("newer" if change == "newer" else FIX)


def test_conditional_write_detects_same_status_aba(book):
    store, mid = book
    patches = _seed(store, mid)
    first = patches.get_patch(mid, "first")
    args = dict(repaired_markdown=FIX, anomaly_score_after=0, model_used="fixture")
    patches.set_patch_pending_review(mid, "first", expected=first, **args)
    with pytest.raises(ReadingUpgradeConflict):
        patches.set_patch_pending_review(mid, "first", expected=first, **args)


@pytest.mark.parametrize("action", ["confirm", "revert", "dismiss"])
@pytest.mark.parametrize("failure", ["before_intent", "conflict", "after_manifest", "before_sync"])
def test_decision_crash_recovery_and_request_replay(book, monkeypatch, action, failure):
    store, mid = book
    patches = _seed(store, mid)
    if action != "confirm":
        _decide(store, mid)
    old = patches.get_patch(mid, "first")
    revision = store.manifest(mid).revision
    before = store.unit_text(mid, 1)
    published = failure in ("after_manifest", "before_sync")

    def crash(*_, **kwargs):
        if failure == "conflict":
            assert patches.get_patch(mid, "first") == old
            assert store.unit_text(mid, 1) == before
            raise ReadingUpgradeConflict("injected CAS failure")
        raise OSError("injected crash")

    with monkeypatch.context() as fault:
        target, name = {
            "before_intent": (regions.RegionPatchStore, "_prepare"),
            "conflict": (regions, "apply_page_text"),
            "after_manifest": (page_snapshots, "_publish_document_page"),
            "before_sync": (regions, "_sync_downstream_after_commit"),
        }[failure]
        fault.setattr(target, name, crash)
        with pytest.raises((ReadingUpgradeConflict, OSError), match="injected"):
            _decide(store, mid, action, revision=revision)
    with closing(sqlite3.connect(patches.db_path)) as db:
        assert not db.execute(
            "SELECT 1 FROM pdf_region_patches WHERE status='confirmed' AND applied_revision=0"
        ).fetchall()
        row = db.execute("SELECT status, applied_revision FROM pdf_region_patches").fetchone()
        if failure != "before_sync":
            assert row == (old["status"], old["applied_revision"])

    restarted = ReadingStore(store.root)
    recovered = regions.RegionPatchStore(restarted)
    visible = recovered.get_patch(mid, "first")
    assert restarted.manifest(mid).revision == revision + int(published)
    target_status = {"confirm": "confirmed", "revert": "reverted", "dismiss": "dismissed"}[action]
    target_text = BASE.replace("old formula", FIX) if action == "confirm" else BASE
    assert visible["status"] == (target_status if published else old["status"])
    assert restarted.unit_text(mid, 1) == (target_text if published else before)
    result = _decide(restarted, mid, action, revision=revision)
    assert _decide(restarted, mid, action, revision=revision) == result
    assert result["revision"] == restarted.manifest(mid).revision == revision + 1
    assert restarted.unit_text(mid, 1) == target_text
    assert result["patch"]["status"] == target_status
    assert result["patch"]["applied_revision"] == (revision + 1 if action == "confirm" else 0)
    assert recovered.get_overlay_base(mid, 1)["last_patch_revision"] == revision + 1
    with closing(sqlite3.connect(patches.db_path)) as db:
        assert db.execute(
            "SELECT operation_id, phase FROM pdf_region_operations WHERE revision=?",
            (revision + 1,),
        ).fetchall() == [(restarted.manifest(mid).page_repair_id, "done")]


def test_unpublished_orphan_snapshot_is_not_a_commit(book, monkeypatch):
    store, mid = book
    patches = _seed(store, mid)
    write = page_snapshots.atomic_write_json

    def fail_manifest(path, data):
        if path == store._dir(mid) / "manifest.json":
            raise OSError("disk full")
        write(path, data)

    with monkeypatch.context() as fault:
        fault.setattr(page_snapshots, "atomic_write_json", fail_manifest)
        with pytest.raises(OSError, match="disk full"):
            _decide(store, mid)
    assert patches.get_patch(mid, "first")["status"] == "pending_review"
    assert store.manifest(mid).revision == 1
    assert regions.compose_page_from_overlay(store, patches, mid, 1)[0] == BASE
    assert _decide(store, mid)["revision"] == 2


def test_fresh_interpreter_recovers_after_later_publication(book, monkeypatch):
    store, mid = book
    _seed(store, mid)
    with monkeypatch.context() as fault:
        fault.setattr(regions.RegionPatchStore, "_finish", Mock(side_effect=OSError("crash")))
        with pytest.raises(OSError, match="crash"):
            _decide(store, mid)
    _edit(store, mid, 2, "Other page moved")
    script = """
import sys
from pathlib import Path
from deeptutor.reading.region_patches import RegionPatchStore
p = RegionPatchStore(Path(sys.argv[1]))
row = p.get_patch(sys.argv[2], "first")
assert row["status"] == "confirmed" and row["applied_revision"] == 2
"""
    subprocess.run(
        [sys.executable, "-B", "-c", script, str(store.root), mid], check=True, timeout=60
    )
    assert _decide(store, mid, revision=1)["revision"] == 2
    assert store.manifest(mid).revision == 3
    assert _decide(store, mid, "revert")["revision"] == 4
    assert store.unit_text(mid, 1) == BASE


def test_unpublished_decisions_cannot_leak_into_composition(book):
    store, mid = book
    patches = _seed(store, mid)
    with pytest.raises(ReadingUpgradeConflict):
        patches.set_patch_decision(mid, "first", status="confirmed", applied_revision=0)
    with closing(sqlite3.connect(patches.db_path)) as db, db:
        db.execute("UPDATE pdf_region_patches SET status='confirmed', applied_revision=0")
    assert regions.compose_page_from_overlay(store, patches, mid, 1)[0] == BASE


def test_other_page_changes_do_not_consume_baseline_or_pending_candidate(book):
    store, mid = book
    patches = _seed(store, mid)
    _seed(store, mid, "second", "Second formula", bbox=[0.2, 0.5, 0.6, 0.65])
    _decide(store, mid)
    pending = patches.get_patch(mid, "second")
    _edit(store, mid, 2, "Other page replacement")
    listing = regions.detect_and_list_page_patches(store, mid, 1)
    assert listing["revision"] == 3 and listing["base_revision"] == 1
    assert patches.get_patch(mid, "second") == pending
    _decide(store, mid, key="second", revision=2, edited_markdown="second replacement")
    _edit(store, mid, 2, "Another page edit", view={"rotation": 90})
    _decide(store, mid, "revert", revision=4)
    assert store.unit_text(mid, 1) == BASE.replace("Second formula", "second replacement")
    _decide(store, mid, "revert", key="second")
    assert store.unit_text(mid, 1) == BASE
    assert store.unit_text(mid, 2) == "Another page edit"
    assert patches.get_overlay_base(mid, 1)["base_revision"] == 1


@pytest.mark.parametrize("same_text", [False, True])
def test_target_page_external_edit_conflicts_without_swallowing_patch(book, same_text):
    store, mid = book
    patches = _seed(store, mid)
    _decide(store, mid)
    text = store.unit_text(mid, 1) if same_text else "Externally reviewed"
    _edit(store, mid, 1, text, view={"rotation": 270})
    with pytest.raises(ReadingUpgradeConflict):
        _decide(store, mid, "revert")
    assert store.unit_text(mid, 1) == text
    assert patches.get_overlay_base(mid, 1)["base_revision"] == 1


def _block(text, y, x=10):
    return SimpleNamespace(text=text, bbox=SimpleNamespace(x0=x, x1=x + 29, y0=y, y1=y + 5))


def _crop(monkeypatch, blocks):
    rect = SimpleNamespace(width=100, height=100)
    page = SimpleNamespace(rect=rect, text_blocks=lambda: blocks)
    monkeypatch.setattr("deeptutor.services.pdf_backend.open_pdf", lambda _: nullcontext([page]))


@pytest.mark.parametrize(
    "text",
    [
        "B\nC",
        "A\nC",
        "A\nB",
        "A\nintervening prose\nB\nC",
        "C\nB\nA",
        "A\nB\nC\nB",
        "A\nB\nC\n\nA\nB\nC",
    ],
)
def test_crop_rejects_partial_reordered_noncontiguous_or_ambiguous_blocks(
    tmp_path, monkeypatch, text
):
    pdf = tmp_path / "sample.pdf"
    pdf.touch()
    _crop(monkeypatch, [_block(value, y) for value, y in zip("ABC", (10, 20, 30))])
    original = "Header.\n\n" + text + "\n\nTrailing spaces.  \n\n\n"
    assert (
        formula_repair._splice_crop_into_page_text(
            pdf,
            1,
            (0, 0, 1, 1),
            original,
            FIX,
        )
        == original
    )


def test_crop_never_rescans_inserted_formula_or_changes_outer_whitespace(tmp_path, monkeypatch):
    pdf = tmp_path / "sample.pdf"
    pdf.touch()
    _crop(monkeypatch, [_block("A  + 1", 10), _block("B", 20), _block("C", 30)])
    before, after = "  Header \n\n\n", "\n\nFooter   \n"
    original = before + "A\t+ 1\n\nB\nC" + after
    replacement = "$$A+B+C=B$$"
    assert (
        formula_repair._splice_crop_into_page_text(
            pdf,
            1,
            (0, 0, 1, 1),
            original,
            replacement,
        )
        == before + replacement + after
    )


@pytest.mark.parametrize("columns", [False, True])
def test_unverified_crop_returns_review_without_publishing(tmp_path, monkeypatch, columns):
    store, mid = _book(tmp_path, "First\nSecond\n" if columns else "Second\n")
    _crop(
        monkeypatch,
        [_block("First", 10), _block("Second", 10, 60) if columns else _block("Second", 20)],
    )
    monkeypatch.setattr(formula_repair, "render_pdf_page_png", lambda *a, **kw: b"crop")
    monkeypatch.setattr(formula_onnx, "is_local_formula_ocr_available", lambda: False)
    before = store.unit_text(mid, 1)
    result = asyncio.run(
        formula_repair.heal_page_formulas(
            store,
            mid,
            1,
            force=True,
            bbox=(0, 0, 1, 1),
            vision_caller=AsyncMock(return_value=(FIX, "fixture")),
        )
    )
    assert result["pending_review"] and not result["applied"] and not result["healed"]
    assert result["markdown"] == FIX
    assert store.unit_text(mid, 1) == before
    assert store.manifest(mid).revision == 1


@pytest.mark.parametrize(
    ("kind", "repeated"), [("formula", "x = x"), ("table_multicolumn", "Name Score")]
)
def test_occurrence_geometry_and_context_identify_only_second_block(tmp_path, kind, repeated):
    rows = ["Before", repeated, "After", "Right", repeated, "Tail"]
    first = repeated.replace(" ", "   ")
    text = "\n\n".join([rows[0], first, *rows[2:]]) + "\n"
    store, mid = _book(tmp_path, text)
    blocks = [_block(value, 10 + (i % 3) * 20, 10 if i < 3 else 60) for i, value in enumerate(rows)]
    bbox = [0.58, 0.28, 0.93, 0.37]
    anchors = regions._ordered_anchors(blocks, 100, 100, bbox)
    patches = _seed(store, mid, original=repeated, bbox=bbox, anchors=anchors, kind=kind)
    saved = patches.get_patch(mid, "first")["anchors"]
    assert len(saved) == 1 and saved[0]["occurrence"] == 1
    assert saved[0]["previous"] == "Right" and saved[0]["next"] == "Tail"
    assert saved[0]["bbox"][0] == 0.6
    _decide(store, mid)
    assert store.unit_text(mid, 1) == text.replace("Right\n\n" + repeated, "Right\n\n" + FIX)
    _decide(store, mid, "revert")
    assert store.unit_text(mid, 1) == text


@pytest.mark.parametrize(
    "reason", ["legacy", "same_context", "lost_copy", "moved_context", "wrong_box"]
)
def test_ambiguous_duplicate_without_proof_stays_pending(tmp_path, reason):
    rows = ["Start", "Same  block", "End", "Start", "Same block", "End"]
    blocks = [_block(value, 10 + i * 10) for i, value in enumerate(rows)]
    if reason == "lost_copy":
        rows[1] = "No longer present"
    if reason == "moved_context":
        rows[3] = "Edited"
    text = "\n\n".join(rows)
    store, mid = _book(tmp_path, text)
    bbox = [0.08, 0.49, 0.45, 0.56]
    anchors = [] if reason == "legacy" else regions._ordered_anchors(blocks, 100, 100, bbox)
    if reason == "wrong_box":
        anchors[0]["bbox"] = [0.6, 0.1, 0.7, 0.2]
    patches = _seed(store, mid, original="Same block", bbox=bbox, anchors=anchors)
    with pytest.raises(ReadingUpgradeConflict):
        _decide(store, mid)
    assert patches.get_patch(mid, "first")["status"] == "pending_review"
    assert store.manifest(mid).revision == 1 and store.unit_text(mid, 1) == text


def test_detected_region_persists_anchors_and_hides_internal_fields(tmp_path):
    from tests.reading.test_region_patches import _make_multi_formula_pdf

    store = ReadingStore(tmp_path / "reading")
    mid = store.ingest(_make_multi_formula_pdf(tmp_path / "two.pdf")).material_id
    listed = regions.detect_and_list_page_patches(store, mid, 1)
    patch = listed["patches"][0]
    assert "anchors" not in patch and "candidate_version" not in patch
    saved = regions.RegionPatchStore(store).get_patch(mid, patch["patch_id"])
    assert [a["hash"] for a in saved["anchors"]] == patch["anchor_block_hashes"]
    assert saved["anchors"][0]["previous"] and saved["anchors"][0]["next"]
    _decide(store, mid, key=patch["patch_id"], edited_markdown=FIX)
    assert store.unit_text(mid, 1).count(FIX) == 1


def test_multiple_edits_use_original_offsets_and_refuse_overlap(book):
    store, mid = book
    _seed(store, mid)
    _seed(store, mid, "second", "Second formula")
    _decide(store, mid, edited_markdown="Second formula")
    _decide(store, mid, key="second", edited_markdown="New value")
    assert store.unit_text(mid, 1) == BASE.replace("Second formula", "New value").replace(
        "old formula", "Second formula"
    )
    _seed(store, mid, "overlap")
    with pytest.raises(ReadingUpgradeConflict):
        _decide(store, mid, key="overlap")
    assert store.manifest(mid).revision == 3


@pytest.mark.parametrize("rotation", [90, 270])
def test_saved_crop_and_rotation_survive_ocr_region_and_manual_text_only_writes(
    tmp_path, monkeypatch, rotation
):
    store, mid = _book(tmp_path, rotation=rotation)
    original = store.raw_path(mid).read_bytes()
    view = {"rotation": rotation, "crop": [0.11, 0.13, 0.86, 0.91]}
    _edit(store, mid, 1, BASE, view=view)
    _edit(store, mid, 2, "Other page", view={"rotation": 180})
    text = "Recovered full page in reading order.\n\nold formula\n\nEnd of page."
    result = asyncio.run(
        vision_ocr.ocr_pdf_page(
            store,
            mid,
            1,
            force=True,
            mode="vlm",
            vision_caller=AsyncMock(return_value=(text, "fixture")),
        )
    )
    assert result["applied"] and store.unit_text(mid, 1) == text
    assert page_snapshots.page_view(store, mid, 1) == view
    with regions.open_pdf(store.raw_path(mid)) as document:
        page = document[0]
        x0, y0, x1, y1 = regions._norm_box(
            page.text_blocks()[0].bbox, page.rect.width, page.rect.height
        )
    bbox = [
        round(v, 4)
        for v in [max(0, x0 - 0.02), max(0, y0 - 0.02), min(1, x1 + 0.02), min(1, y1 + 0.02)]
    ]
    candidate = asyncio.run(
        regions.refine_region_patch(
            store,
            mid,
            1,
            bbox=bbox,
            force=True,
            vision_caller=AsyncMock(return_value=(FIX, "test")),
        )
    )
    assert candidate["patch"]["bbox"] == bbox
    key = candidate["patch"]["patch_id"]
    _decide(store, mid, key=key)
    assert store.unit_text(mid, 1) == text.replace("old formula", FIX)
    assert page_snapshots.page_view(store, mid, 1) == view
    _decide(store, mid, "dismiss", key=key)
    assert store.unit_text(mid, 1) == text and page_snapshots.page_view(store, mid, 1) == view
    monkeypatch.setattr(page_index, "linked_kb", lambda *_: None)
    service = PageRepairService(store)
    for options in ({}, {"view": {}}):
        revision = store.manifest(mid).revision
        task = service.create(
            mid, locator=1, engine="manual", text=text, base_revision=revision, **options
        )
        service.run(mid, task["id"])
        service.apply(mid, task["id"])
        assert store.manifest(mid).revision == revision + 1
        expected = {"rotation": 0, "crop": [0, 0, 1, 1]} if options else view
        assert page_snapshots.page_view(store, mid, 1) == expected
    previous = store._dir(mid) / "revisions" / f"{revision:06d}"
    assert json.loads((previous / "page-views.json").read_bytes())["1"] == view
    _edit(store, mid, 1, text, view={})
    assert page_snapshots.page_view(store, mid, 1) == {}
    assert page_snapshots.page_view(store, mid, 2) == {"rotation": 180}
    assert store.raw_path(mid).read_bytes() == original


def test_crop_will_not_claim_the_only_surviving_copy_from_another_column(tmp_path, monkeypatch):
    pdf = tmp_path / "two_columns.pdf"
    pdf.touch()
    _crop(monkeypatch, [_block("x + 1", 10), _block("x  +  1", 10, 60)])
    original = "Edited left column\n\nx + 1\n"
    assert (
        formula_repair._splice_crop_into_page_text(pdf, 1, (0, 0, 0.45, 0.3), original, FIX)
        == original
    )


def test_v1_catalog_upgrade_quarantines_unpublished_rows_without_rebasing(book, monkeypatch):
    store, mid = book
    with monkeypatch.context() as legacy:
        legacy.setattr(regions.RegionPatchStore, "_ensure_journal", lambda self: None)
        old = regions.RegionPatchStore(store)
        with closing(sqlite3.connect(old.db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO pdf_page_overlay_bases VALUES (?,?,1,?,0,1)",
                (mid, 1, regions._sha256_text(BASE)),
            )
            conn.execute(
                """INSERT INTO pdf_region_patches VALUES (
                       'first', ?, ?, 1, 'formula', ?, ?, 'old formula', ?, 0, 0,
                       'formula_review', 0, 'confirmed', 'old', 0, 1, 1)""",
                (
                    mid,
                    store.manifest(mid).source_hash,
                    json.dumps(BOX),
                    json.dumps([regions._block_hash("old formula")]),
                    FIX,
                ),
            )
    _edit(store, mid, 2, "newer other page")
    patches = regions.RegionPatchStore(store)
    assert patches.get_patch(mid, "first")["status"] == "stale"
    assert patches.list_page_patches(mid, 1) == []
    assert regions.compose_page_from_overlay(store, patches, mid, 1)[0] == BASE
    assert patches.get_overlay_base(mid, 1)["base_revision"] == 1


def test_manifest_cas_rechecked_after_staging(book, monkeypatch):
    store, mid = book
    patches = _seed(store, mid)

    def interfere(*args, **kwargs):
        kwargs["before_commit"] = lambda: _edit(store, mid, 2, "Concurrent revision")
        return page_snapshots.apply_page_text(*args, **kwargs)

    monkeypatch.setattr(regions, "apply_page_text", interfere)
    with pytest.raises(ReadingUpgradeConflict):
        _decide(store, mid)
    assert patches.get_patch(mid, "first")["status"] == "pending_review"
    assert store.unit_text(mid, 1) == BASE
    assert store.unit_text(mid, 2) == "Concurrent revision"
    assert store.manifest(mid).revision == 2


def test_custom_crop_late_completion_and_other_page_change(book, monkeypatch):
    store, mid = book
    monkeypatch.setattr(regions, "render_pdf_page_png", lambda *args, **kwargs: b"crop")

    async def intervene(*_):
        _edit(store, mid, 2, "Elsewhere")
        return FIX, "test"

    result = asyncio.run(
        regions.refine_region_patch(
            store,
            mid,
            1,
            bbox=BOX,
            force=True,
            vision_caller=intervene,
        )
    )
    assert result["ok"] and result["patch"]["status"] == "pending_review"
    key = result["patch"]["patch_id"]

    async def late(*_):
        _decide(store, mid, key=key, action="dismiss")
        return "$$late$$", "test"

    late_result = asyncio.run(
        regions.refine_region_patch(
            store,
            mid,
            1,
            bbox=BOX,
            force=True,
            vision_caller=late,
        )
    )
    assert late_result["stale"] and late_result["patch"]["status"] == "dismissed"


def test_concurrent_retries_publish_one_normalized_revision(book):
    from concurrent.futures import ThreadPoolExecutor

    store, mid = book
    _seed(store, mid)

    def submit(_):
        return _decide(ReadingStore(store.root), mid, revision=1, edited_markdown="A\r\nB")

    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = list(pool.map(submit, [1, 2]))
    assert left == right
    assert store.manifest(mid).revision == 2
    assert store.unit_text(mid, 1) == BASE.replace("old formula", "A\nB")
