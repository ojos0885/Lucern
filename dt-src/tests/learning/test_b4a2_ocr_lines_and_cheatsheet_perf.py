"""Track 2 regression tests: MinerU middle.json line-level OCR + LRU cache & Exam Cheatsheet < 50ms."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading_general_ext_routes as ext_routes
from deeptutor.api.routers.practice import closed_loop_routes
from deeptutor.learning import storage as learning_storage
from deeptutor.learning.atlas import loader as atlas_loader
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.reading import ReadingStore
from deeptutor.services.parsing import cache as parse_cache
from deeptutor.services.practice.closed_loop_engine import rubric_and_staging as rs_mod
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _make_fake_reading_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from pypdf import PdfWriter

    rstore = ReadingStore(tmp_path / "reading_store")
    pdf_path = tmp_path / "sample.pdf"
    pdf_doc = PdfWriter()
    pdf_doc.add_blank_page(600, 800)
    pdf_doc.add_blank_page(600, 800)
    pdf_doc.write(str(pdf_path))
    pdf_doc.close()
    mat = rstore.ingest(pdf_path)

    class _FakeReadingMod:
        @staticmethod
        def assert_learning_material(_mid: str) -> None:
            return None

        @staticmethod
        def _store():
            return rstore

        @staticmethod
        def _http_error(exc: Exception):
            raise exc

    monkeypatch.setattr(ext_routes, "_reading", lambda: _FakeReadingMod)
    app = FastAPI()
    app.include_router(ext_routes.router, prefix="/api/reading")
    return TestClient(app), mat, rstore


def test_mineru_middle_json_line_coords_lru_cache_and_content_list_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ext_routes.clear_ocr_blocks_cache()
    client, mat, _ = _make_fake_reading_app(tmp_path, monkeypatch)

    workdir = tmp_path / "parse_workdir"
    auto_dir = workdir / "auto"
    auto_dir.mkdir(parents=True)
    middle_path = auto_dir / "book_middle.json"

    middle_payload = {
        "pdf_info": [
            {
                "page_idx": 0,
                "page_size": [600, 800],
                "para_blocks": [
                    {
                        "type": "text",
                        "lines": [
                            {
                                "bbox": [60, 80, 300, 100],
                                "spans": [{"content": "Theorem "}, {"content": "1.1"}],
                            },
                            {
                                "bbox": [60, 110, 420, 130],
                                "spans": [{"content": "Cauchy convergence"}],
                            },
                        ],
                    },
                    {
                        "type": "list",
                        "blocks": [
                            {
                                "type": "text",
                                "lines": [
                                    {
                                        "bbox": [90, 200, 450, 220],
                                        "spans": [{"content": "Nested item A"}],
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "type": "discarded",
                        "lines": [
                            {
                                "bbox": [0, 0, 600, 40],
                                "spans": [{"content": "RUNNING HEADER DISCARDED"}],
                            }
                        ],
                    },
                ],
                "discarded_blocks": [
                    {
                        "type": "header",
                        "lines": [
                            {
                                "bbox": [0, 760, 600, 800],
                                "spans": [{"content": "PAGE FOOTER 99"}],
                            }
                        ],
                    }
                ],
            },
            {
                "page_idx": 1,
                "page_size": [1000, 1000],
                "para_blocks": [
                    {
                        "type": "text",
                        "lines": [
                            {
                                "bbox": [100, 150, 500, 175],
                                "spans": [{"content": "Page two line"}],
                            }
                        ],
                    }
                ],
            },
        ]
    }
    middle_path.write_text(json.dumps(middle_payload), encoding="utf-8")

    monkeypatch.setattr(parse_cache, "lookup_best_ready", lambda _digest: workdir)

    parse_calls = 0
    orig_parse_middle = ext_routes._parse_middle_json_pages

    def _spy_parse_middle(path: Path):
        nonlocal parse_calls
        parse_calls += 1
        return orig_parse_middle(path)

    monkeypatch.setattr(ext_routes, "_parse_middle_json_pages", _spy_parse_middle)

    # First page hit parses middle.json once and normalizes [x0/W*1000, y0/H*1000, ...]
    r1 = client.get(f"/api/reading/materials/{mat.material_id}/pages/1/ocr-blocks")
    assert r1.status_code == 200, r1.text
    blocks1 = r1.json()["blocks"]
    assert parse_calls == 1
    assert [b["text"] for b in blocks1] == [
        "Theorem 1.1",
        "Cauchy convergence",
        "Nested item A",
    ]
    assert blocks1[0]["bbox"] == [100.0, 100.0, 500.0, 125.0]
    assert blocks1[2]["bbox"] == [150.0, 250.0, 750.0, 275.0]

    # Second page turn hits LRU cache (0 extra parses)
    t0 = time.perf_counter()
    r2 = client.get(f"/api/reading/materials/{mat.material_id}/pages/2/ocr-blocks")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert r2.status_code == 200
    assert parse_calls == 1
    assert [b["text"] for b in r2.json()["blocks"]] == ["Page two line"]
    assert elapsed_ms < 50.0

    # Updating file mtime_ns invalidates cache cleanly
    middle_payload["pdf_info"][1]["para_blocks"][0]["lines"][0]["spans"][0]["content"] = "Updated line"
    middle_path.write_text(json.dumps(middle_payload), encoding="utf-8")
    stat_now = middle_path.stat()
    os.utime(middle_path, ns=(stat_now.st_atime_ns, stat_now.st_mtime_ns + 5_000_000))
    r2_new = client.get(f"/api/reading/materials/{mat.material_id}/pages/2/ocr-blocks")
    assert r2_new.status_code == 200
    assert parse_calls == 2
    assert [b["text"] for b in r2_new.json()["blocks"]] == ["Updated line"]

    # Fallback to _content_list.json with caching when *_middle.json is absent
    middle_path.unlink()
    cl_path = auto_dir / "book_content_list.json"
    cl_path.write_text(
        json.dumps(
            [
                {"page_idx": 0, "text": "Fallback block p1", "bbox": [50, 100, 400, 140]},
                {"page_idx": 1, "text": "Fallback block p2", "bbox": [60, 120, 450, 160]},
            ]
        ),
        encoding="utf-8",
    )
    cl_calls = 0
    orig_parse_cl = ext_routes._parse_content_list_json_pages

    def _spy_parse_cl(path: Path):
        nonlocal cl_calls
        cl_calls += 1
        return orig_parse_cl(path)

    monkeypatch.setattr(ext_routes, "_parse_content_list_json_pages", _spy_parse_cl)

    rc1 = client.get(f"/api/reading/materials/{mat.material_id}/pages/1/ocr-blocks")
    rc2 = client.get(f"/api/reading/materials/{mat.material_id}/pages/2/ocr-blocks")
    assert rc1.status_code == 200 and rc2.status_code == 200
    assert cl_calls == 1
    assert rc1.json()["blocks"][0]["text"] == "Fallback block p1"
    assert rc2.json()["blocks"][0]["text"] == "Fallback block p2"

    # Verify LRU eviction honors maxsize=4
    ext_routes.clear_ocr_blocks_cache()
    for idx in range(6):
        p = tmp_path / f"extra_{idx}_content_list.json"
        p.write_text(json.dumps([{"page_idx": 0, "text": f"doc {idx}", "bbox": [10, 10, 90, 30]}]), encoding="utf-8")
        ext_routes._get_cached_ocr_pages(p, ext_routes._parse_content_list_json_pages)
    assert len(ext_routes._OCR_PAGES_CACHE) == 4


@pytest.mark.asyncio
async def test_exam_cheatsheet_no_full_atlas_load_direct_path_and_sub_50ms_ttl_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rs_mod.invalidate_exam_cheatsheet_cache()
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None)

    lstore = learning_storage.LearningStore(root=tmp_path / "learn")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda *a, **k: lstore)

    lstore.save(
        LearningProgress(
            book_id="path_calc_1",
            name="微积分精选路径",
            atlas_subject_id="u_calc",
            modules=[
                LearningModule(
                    id="u_calc.u01",
                    name="极限与连续",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="u_calc.u01.t01.s1",
                            name="重要极限",
                            type=KnowledgeType.CONCEPT,
                            module_id="u_calc.u01",
                        )
                    ],
                )
            ],
        )
    )
    lstore.save(
        LearningProgress(
            book_id="path_other_2",
            name="线性代数",
            atlas_subject_id="u_linalg",
            modules=[],
        )
    )

    db_path = tmp_path / "cheatsheet_perf.sqlite3"
    sstore = SQLiteSessionStore(db_path=db_path)
    await sstore.ensure_notebook_session("sess_cs", "Calculus")
    await sstore.upsert_notebook_entries(
        "sess_cs",
        [
            {
                "question_id": "cs_q1",
                "question": "Compute limit of sin(x)/x as x -> 0",
                "question_type": "short_answer",
                "correct_answer": "1",
                "is_correct": False,
                "subject_id": "u_calc",
                "section_title": "第一章 极限与连续（自由文本标题）",
                "knowledge_point_id": "自由文本知识点名称",
            }
        ],
    )

    # Fresh registry so lazy-loading invariants are tested cleanly from cold state
    fresh_reg = atlas_loader.AtlasRegistry()
    ensure_all_calls = 0
    orig_ensure_all = fresh_reg._ensure_all_subjects_loaded

    def _spy_ensure_all():
        nonlocal ensure_all_calls
        ensure_all_calls += 1
        return orig_ensure_all()

    monkeypatch.setattr(fresh_reg, "_ensure_all_subjects_loaded", _spy_ensure_all)
    monkeypatch.setattr(atlas_loader, "get_atlas_registry", lambda: fresh_reg)

    list_all_calls = 0
    orig_list_all = lstore.list_all

    def _spy_list_all():
        nonlocal list_all_calls
        list_all_calls += 1
        return orig_list_all()

    monkeypatch.setattr(lstore, "list_all", _spy_list_all)

    ledger_calls = 0
    orig_ledger = rs_mod.get_cognitive_habit_ledger

    def _spy_ledger(*args, **kwargs):
        nonlocal ledger_calls
        ledger_calls += 1
        return orig_ledger(*args, **kwargs)

    monkeypatch.setattr(rs_mod, "get_cognitive_habit_ledger", _spy_ledger)

    to_thread_calls = 0
    orig_to_thread = asyncio.to_thread

    async def _spy_to_thread(fn, /, *args, **kwargs):
        nonlocal to_thread_calls
        to_thread_calls += 1
        return await orig_to_thread(fn, *args, **kwargs)

    monkeypatch.setattr(rs_mod.asyncio, "to_thread", _spy_to_thread)

    # Cold call via route with path_id="path_calc_1"
    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr("deeptutor.reading.ReadingStore", lambda: ReadingStore(tmp_path / "reading"))

    app = FastAPI()
    app.include_router(closed_loop_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    r_cold = client.post(
        "/api/question-notebook/practice/exam-cheatsheet",
        json={"path_id": "path_calc_1", "course_filter": "u_calc", "language": "zh"},
    )
    assert r_cold.status_code == 200, r_cold.text
    assert ensure_all_calls == 0, "Free-text section_title must never trigger _ensure_all_subjects_loaded()"
    assert list_all_calls == 0, "Explicit path_id must skip lstore.list_all()[:12]"
    assert to_thread_calls >= 1
    assert ledger_calls == 1

    # Hot call within 15s TTL must be < 50ms and hit cache (0 extra ledger reads)
    t0 = time.perf_counter()
    r_hot = client.post(
        "/api/question-notebook/practice/exam-cheatsheet",
        json={"path_id": "path_calc_1", "course_filter": "u_calc", "language": "zh"},
    )
    hot_ms = (time.perf_counter() - t0) * 1000.0
    assert r_hot.status_code == 200
    assert hot_ms < 50.0, f"Hot cheatsheet call took {hot_ms:.2f}ms (expected < 50ms)"
    assert ledger_calls == 1
    assert r_hot.json()["markdown"] == r_cold.json()["markdown"]

    # Pinned-notes fingerprint invalidates cache immediately
    sheet_pinned = await rs_mod.generate_exam_cheatsheet(
        db_path,
        course_filter="u_calc",
        language="zh",
        path_id="path_calc_1",
        pinned_notes=[{"title": "新重点", "body": "泰勒展开余项"}],
    )
    assert ledger_calls == 2
    assert "新重点" in sheet_pinned["markdown"]

    # Direct DB write updates WAL/DB signature and invalidates cache
    await sstore.upsert_notebook_entries(
        "sess_cs",
        [
            {
                "question_id": "cs_q2",
                "question": "Find derivative of ln(x)",
                "question_type": "short_answer",
                "correct_answer": "1/x",
                "is_correct": False,
                "subject_id": "u_calc",
            }
        ],
    )
    await rs_mod.generate_exam_cheatsheet(
        db_path,
        course_filter="u_calc",
        language="zh",
        path_id="path_calc_1",
    )
    assert ledger_calls == 3
