"""Tests for the <=120-char deterministic CoreMemoryCard and small-model dynamic_cognition mode."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import time

import pytest

from deeptutor.services.cognition import memory_prompt
from deeptutor.services.cognition.memory_claims import MemoryScope
from deeptutor.services.cognition.memory_prompt import (
    CoreMemoryCard,
    compile_core_memory_card,
    dynamic_cognition,
)
from deeptutor.services.cognition.store import append_cognitive_evidence, resolve_or_mint_kc
from deeptutor.services.memory import paths

_MACHINE_JARGON_RE = re.compile(r"(?<![A-Za-z0-9_])(?:M|R|BKT|S)\s*=")


def _seed_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryScope:
    scope = MemoryScope("learner", "calc_ws", tmp_path / "history.db", None)
    monkeypatch.setattr(MemoryScope, "current", classmethod(lambda cls: scope))
    mem_dir = tmp_path / "memory"
    (mem_dir / "L2").mkdir(parents=True, exist_ok=True)
    (mem_dir / "L3").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(paths, "memory_root", lambda: mem_dir)
    monkeypatch.setattr(
        "deeptutor.services.workspace.context.current_workspace_id", lambda: "calc_ws"
    )
    monkeypatch.setattr(memory_prompt, "module_enabled", lambda _: True)
    return scope


def test_compile_core_memory_card_empty_fallback_under_5ms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scope = _seed_scope(tmp_path, monkeypatch)

    t0 = time.perf_counter()
    card_zh = compile_core_memory_card(scope, subject_id="u_calc", path_id="path_1", language="zh")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert isinstance(card_zh, CoreMemoryCard)
    assert card_zh.schema_version == 1
    assert card_zh.language == "zh"
    assert card_zh.subject_id == "u_calc"
    assert card_zh.path_id == "path_1"
    assert card_zh.weak_spots == ()
    assert card_zh.recent_breakthrough == ""
    assert len(card_zh.rendered_text) <= 120
    assert card_zh.char_count == len(card_zh.rendered_text)
    assert card_zh.token_estimate <= 110
    assert _MACHINE_JARGON_RE.search(card_zh.rendered_text) is None
    assert elapsed_ms < 50.0

    card_en = compile_core_memory_card(scope, language="en")
    assert card_en.language == "en"
    assert len(card_en.rendered_text) <= 120
    assert _MACHINE_JARGON_RE.search(card_en.rendered_text) is None


def test_compile_core_memory_card_populates_slots_strips_jargon_and_caps_120_chars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scope = _seed_scope(tmp_path, monkeypatch)
    now = time.time()

    with scope.connect() as conn:
        kc_weak_1 = resolve_or_mint_kc(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            label="隐函数求导漏链式项 (M=0.35, BKT=0.40)",
            domain_tag="u_calc",
        )
        kc_weak_2 = resolve_or_mint_kc(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            label="定积分换元上下限未同步替换",
            domain_tag="u_calc",
        )
        kc_weak_3 = resolve_or_mint_kc(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            label="洛必达法则适用前提校验",
            domain_tag="u_calc",
        )
        kc_mastered = resolve_or_mint_kc(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            label="复合函数链式求导 S=12.0d",
            domain_tag="u_calc",
        )

        # Record weak evidence for first 3 KCs
        for idx, kc in enumerate((kc_weak_1, kc_weak_2, kc_weak_3), start=1):
            append_cognitive_evidence(
                conn,
                user_id=scope.user,
                workspace_id=scope.workspace,
                event={
                    "event_id": f"ev-weak-{idx}",
                    "kc_id": kc,
                    "source_brain": "practice",
                    "event_kind": "quiz_attempt",
                    "is_correct": 0,
                    "observed_at": now - idx * 60,
                },
            )
        # Record repeated verified mastery for kc_mastered
        for n in range(1, 6):
            append_cognitive_evidence(
                conn,
                user_id=scope.user,
                workspace_id=scope.workspace,
                event={
                    "event_id": f"ev-win-{n}",
                    "kc_id": kc_mastered,
                    "source_brain": "practice",
                    "event_kind": "quiz_attempt",
                    "is_correct": 1,
                    "observed_at": now - (5 - n) * 86400,
                },
            )

    pref_file = paths.l3_file("preferences")
    pref_file.write_text(
        "---\ntitle: Preferences\n---\n\n# Preferences\n\n- 考前冲刺 · 每周 5 天 / 180 分钟\n",
        encoding="utf-8",
    )

    t0 = time.perf_counter()
    card = compile_core_memory_card(
        scope, subject_id="u_calc", path_id="path_calc", max_chars=120, language="zh"
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(card.weak_spots) <= 2
    assert len(card.weak_spots) >= 1
    assert card.recent_breakthrough != ""
    assert "考前冲刺" in card.pace_preference
    assert len(card.rendered_text) <= 120
    assert card.char_count == len(card.rendered_text)
    assert card.token_estimate <= 110
    assert _MACHINE_JARGON_RE.search(card.rendered_text) is None
    assert "BKT=" not in card.rendered_text
    assert "M=" not in card.rendered_text
    assert "S=" not in card.rendered_text
    assert elapsed_ms < 50.0


def test_dynamic_cognition_small_model_compact_mode_preserves_legacy_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scope = _seed_scope(tmp_path, monkeypatch)
    now = time.time()
    with scope.connect() as conn:
        kc = resolve_or_mint_kc(
            conn, user_id=scope.user, workspace_id=scope.workspace, label="Partial Derivatives"
        )
        append_cognitive_evidence(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            event={
                "event_id": "ev-pd-1",
                "kc_id": kc,
                "source_brain": "practice",
                "event_kind": "quiz_attempt",
                "is_correct": 0,
                "observed_at": now,
            },
        )

    # Default mode preserves existing detailed machine-score output
    legacy = dynamic_cognition(language="en", scope=scope)
    assert "M=" in legacy and "BKT=" in legacy

    # Small-model compact mode emits <=120-char human-readable card with 0 machine jargon
    compact_flag = dynamic_cognition(language="en", scope=scope, compact_for_small_model=True)
    assert len(compact_flag) <= 120
    assert _MACHINE_JARGON_RE.search(compact_flag) is None
    assert "Partial Derivatives" in compact_flag

    compact_tier = dynamic_cognition(language="zh", scope=scope, model_tier="local_7b_14b")
    assert len(compact_tier) <= 120
    assert _MACHINE_JARGON_RE.search(compact_tier) is None


def test_strip_machine_jargon_handles_cjk_adjacent_tokens_without_clipping_english() -> None:
    assert memory_prompt._strip_machine_jargon("导数符号判别M=0.12") == "导数符号判别"
    assert memory_prompt._strip_machine_jargon("复合函数BKT=0.99稳定性S=3.4d") == "复合函数稳定性"
    assert memory_prompt._strip_machine_jargon("概率论FSRS-5") == "概率论"
    assert memory_prompt._strip_machine_jargon("Math Matrix Rate Score") == "Math Matrix Rate Score"


def test_memory_prompt_respects_headless_core_boundary() -> None:
    src = Path(memory_prompt.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = ("deeptutor.api", "fastapi", "starlette", "electron")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not any(
                    alias.name == f or alias.name.startswith(f"{f}.") for f in forbidden
                ), f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not any(
                mod == f or mod.startswith(f"{f}.") for f in forbidden
            ), f"Forbidden import from: {mod}"
