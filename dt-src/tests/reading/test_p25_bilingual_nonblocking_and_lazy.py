"""Tests for P2.5 Track T3:
- Async event-loop responsiveness via asyncio.to_thread in translate_reading_page_bilingual
- Fast (<50ms) ReadingError on unconfigured/auth-failed LLM with Settings / 零元免费层 guidance
- Bounded single-paragraph fallback retries (<= 3 per page) under asyncio.Semaphore(2)
- DEEPTUTOR_DESKTOP_SHELL=1 lazy-import probe keeping setup_shortcode and heavy SDKs out of sys.modules
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import pytest
from reportlab.pdfgen.canvas import Canvas

from deeptutor.reading import ReadingStore
from deeptutor.reading import bilingual_translate as bt
from deeptutor.reading.models import ReadingError
from deeptutor.services.llm.exceptions import LLMAuthenticationError, LLMConfigError
from deeptutor.services.path_service import PathService
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


def _make_sample_pdf(pdf_path: Path, paragraphs: list[str]) -> None:
    c = Canvas(str(pdf_path), pagesize=(600, 800))
    c.setFont("Helvetica", 11)
    y = 740
    for para in paragraphs:
        c.drawString(50, y, para)
        y -= 48
    c.showPage()
    c.save()


@pytest.mark.asyncio
async def test_bilingual_translate_offloads_blocking_io_and_keeps_event_loop_responsive(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        pdf_path = tmp_path / "slow_io.pdf"
        _make_sample_pdf(
            pdf_path,
            [
                "First paragraph introducing attention mechanisms and linear projections.",
                "Second paragraph proving convergence of stochastic gradient descent.",
            ],
        )
        store = ReadingStore(root=tmp_path / "data" / "reading")
        manifest = store.ingest(pdf_path)

        orig_manifest = store.manifest
        orig_extract = bt._extract_reading_order_paragraphs
        orig_cache_cls = bt._BilingualPageCache

        def slow_manifest(mid: str) -> Any:
            time.sleep(0.06)
            return orig_manifest(mid)

        def slow_extract(s: ReadingStore, mid: str, loc: int) -> list[str]:
            time.sleep(0.06)
            return orig_extract(s, mid, loc)

        class SlowCache(orig_cache_cls):
            def __init__(self) -> None:
                time.sleep(0.06)
                super().__init__(db_path=tmp_path / "data" / "reading" / "ai_artifact_cache.sqlite3")

            def get_bilingual(
                self, material_id: str, locator: int, page_hash: str, target_lang: str
            ) -> dict[str, Any] | None:
                time.sleep(0.06)
                return super().get_bilingual(material_id, locator, page_hash, target_lang)

            def get_bilingual_any(
                self, material_id: str, locator: int, target_lang: str
            ) -> dict[str, Any] | None:
                time.sleep(0.06)
                return super().get_bilingual_any(material_id, locator, target_lang)

            def put_bilingual(
                self,
                material_id: str,
                locator: int,
                page_hash: str,
                target_lang: str,
                payload: dict[str, Any],
            ) -> None:
                time.sleep(0.06)
                super().put_bilingual(material_id, locator, page_hash, target_lang, payload)

        monkeypatch.setattr(store, "manifest", slow_manifest)
        monkeypatch.setattr(bt, "_extract_reading_order_paragraphs", slow_extract)
        monkeypatch.setattr(bt, "_BilingualPageCache", SlowCache)

        async def mock_llm(*, prompt: str, system_prompt: str) -> str:
            del prompt, system_prompt
            return json.dumps({"translations": {"0": "第一段", "1": "第二段"}}, ensure_ascii=False)

        ticks = 0
        stop = False

        async def heartbeat() -> None:
            nonlocal ticks
            while not stop:
                await asyncio.sleep(0.01)
                ticks += 1

        hb = asyncio.create_task(heartbeat())
        try:
            # 1. cache_only=True path (manifest + cache init + get_bilingual_any)
            miss_res = await bt.translate_reading_page_bilingual(
                store,
                manifest.material_id,
                1,
                target_lang="zh",
                cache_only=True,
                llm_complete=mock_llm,
            )
            assert miss_res["cache_miss"] is True
            assert ticks >= 5

            ticks_before_full = ticks
            # 2. Full translation path (manifest + cache init + extract + get + put)
            res = await bt.translate_reading_page_bilingual(
                store,
                manifest.material_id,
                1,
                target_lang="zh",
                llm_complete=mock_llm,
            )
            assert res["cached"] is False
            assert [p["translation"] for p in res["pairs"]] == ["第一段", "第二段"]
            assert (ticks - ticks_before_full) >= 8
        finally:
            stop = True
            await hb
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_bilingual_translate_unconfigured_llm_fails_fast_under_50ms(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        pdf_path = tmp_path / "no_llm.pdf"
        _make_sample_pdf(
            pdf_path,
            ["A concise paragraph explaining spectral decomposition of symmetric matrices."],
        )
        store = ReadingStore(root=tmp_path / "data" / "reading")
        manifest = store.ingest(pdf_path)
        cache = bt._BilingualPageCache(
            db_path=tmp_path / "data" / "reading" / "ai_artifact_cache.sqlite3"
        )

        # Warm SQLite/PDF store once before timing config failure check
        assert store.manifest(manifest.material_id).unit_count == 1

        async def fail_if_network_called(**_kwargs: Any) -> str:
            raise AssertionError("default_complete must not be called when config is missing")

        monkeypatch.setattr("deeptutor.services.llm.complete", fail_if_network_called)

        def raise_no_cfg() -> Any:
            raise LLMConfigError("No active LLM model is configured.")

        monkeypatch.setattr("deeptutor.services.llm.get_llm_config", raise_no_cfg)

        t0 = time.perf_counter()
        with pytest.raises(ReadingError) as exc_info:
            await bt.translate_reading_page_bilingual(
                store,
                manifest.material_id,
                1,
                target_lang="zh",
                cache=cache,
                llm_complete=None,
            )
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.05, f"Expected <50ms fast fail, got {elapsed*1000:.1f}ms"
        msg = str(exc_info.value)
        assert "零元免费层" in msg
        assert "Settings" in msg

        # PermissionError from multi-user model assignment also maps cleanly to ReadingError
        def raise_perm_err() -> Any:
            raise PermissionError("No model is assigned to your account.")

        monkeypatch.setattr("deeptutor.services.llm.get_llm_config", raise_perm_err)
        with pytest.raises(ReadingError) as perm_exc:
            await bt.translate_reading_page_bilingual(
                store,
                manifest.material_id,
                1,
                target_lang="zh",
                cache=cache,
                llm_complete=None,
            )
        assert "零元免费层" in str(perm_exc.value)

        # LLMAuthenticationError from caller(...) is wrapped into ReadingError (HTTP 400, not 500)
        async def auth_fail_caller(*, prompt: str, system_prompt: str) -> str:
            del prompt, system_prompt
            raise LLMAuthenticationError("Invalid API key", provider="openai")

        with pytest.raises(ReadingError) as auth_exc:
            await bt.translate_reading_page_bilingual(
                store,
                manifest.material_id,
                1,
                target_lang="zh",
                cache=cache,
                llm_complete=auth_fail_caller,
            )
        assert "零元免费层" in str(auth_exc.value)
        assert "Settings" in str(auth_exc.value)
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


@pytest.mark.asyncio
async def test_bilingual_translate_single_retry_capped_at_3_and_semaphore_2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    try:
        paragraphs = [
            f"Paragraph {i} proves theorem {i} with expression $x_{i} = y_{i} + 1$."
            for i in range(6)
        ]
        pdf_path = tmp_path / "retry_cap.pdf"
        _make_sample_pdf(pdf_path, paragraphs)
        store = ReadingStore(root=tmp_path / "data" / "reading")
        manifest = store.ingest(pdf_path)
        cache = bt._BilingualPageCache(
            db_path=tmp_path / "data" / "reading" / "ai_artifact_cache.sqlite3"
        )

        monkeypatch.setattr(
            bt,
            "_extract_reading_order_paragraphs",
            lambda _s, _m, _l: paragraphs,
        )

        batch_calls = 0
        retry_calls = 0
        in_flight = 0
        peak_in_flight = 0

        async def mock_llm(*, prompt: str, system_prompt: str) -> str:
            nonlocal batch_calls, retry_calls, in_flight, peak_in_flight
            del system_prompt
            if "[1]" in prompt:
                batch_calls += 1
                # Omit all 6 translations or drop math tokens on all 6 -> all 6 qualify for retry
                return json.dumps(
                    {"translations": {str(i): f"第{i}段缺公式译文" for i in range(6)}},
                    ensure_ascii=False,
                )
            retry_calls += 1
            in_flight += 1
            peak_in_flight = max(peak_in_flight, in_flight)
            try:
                await asyncio.sleep(0.02)
                return json.dumps(
                    {"translations": {"0": "单段补译保留 [[MATH_0]]"}},
                    ensure_ascii=False,
                )
            finally:
                in_flight -= 1

        res = await bt.translate_reading_page_bilingual(
            store,
            manifest.material_id,
            1,
            target_lang="zh",
            cache=cache,
            llm_complete=mock_llm,
        )

        assert batch_calls == 1
        assert retry_calls == 3, f"Expected bounded <=3 single-paragraph retries, got {retry_calls}"
        assert peak_in_flight <= 2, f"Expected Semaphore(2) bound, saw {peak_in_flight}"
        assert len(res["pairs"]) == 6
        for i, pair in enumerate(res["pairs"]):
            assert f"$x_{i} = y_{i} + 1$" in pair["translation"]
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_desktop_shell_lazy_imports_exclude_setup_shortcode_and_heavy_sdks() -> None:
    dt_src_root = Path(__file__).resolve().parents[2]
    probe = (
        "import json, sys; "
        "import deeptutor.api.main; "
        "targets = ["
        "'jsonschema', "
        "'litellm', "
        "'openai', "
        "'deeptutor.services.llm.oauth_openrouter', "
        "'deeptutor.services.setup_shortcode', "
        "'deeptutor.services.family_proxy_server'"
        "]; "
        "loaded = [m for m in targets if m in sys.modules]; "
        "print(json.dumps({'loaded': loaded}))"
    )
    env = dict(os.environ)
    env["DEEPTUTOR_DESKTOP_SHELL"] = "1"
    env["PYTHONPATH"] = str(dt_src_root)
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(dt_src_root),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["loaded"] == [], f"Unexpected eagerly loaded modules: {data['loaded']}"
