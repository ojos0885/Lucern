"""Unit tests for account + workspace cognitive learning profile service (M0-10)."""

from __future__ import annotations

import json
from pathlib import Path
import threading

from pydantic import ValidationError
import pytest

from deeptutor.services.settings.cognitive_profile import (
    DEFAULT_COGNITIVE_BAND,
    LearningWorldviewPrefs,
    PedagogyRhythmPrefs,
    UnifiedLearningProfile,
    WorkspaceLearningOverride,
    clear_workspace_learning_override,
    get_account_learning_profile,
    get_workspace_learning_override,
    resolve_effective_learning_profile,
    save_account_learning_profile,
    save_workspace_learning_override,
    update_account_learning_profile,
)


def test_uninitialized_account_falls_back_to_undergrad_exam(tmp_path: Path) -> None:
    settings_dir = tmp_path / "settings"
    db_path = tmp_path / "ws" / "chat_history.db"

    eff = resolve_effective_learning_profile(
        settings_dir=settings_dir,
        db_path=db_path,
        user_id="local_admin",
        workspace_id="default",
    )
    assert eff.initialized is False
    assert eff.cognitive_band == DEFAULT_COGNITIVE_BAND == "undergrad_exam"
    assert eff.ui_surface_preset == "exam_prep"
    assert eff.focus_spoiler_lock is False
    assert eff.auto_adapt_mastery is True
    assert eff.has_workspace_override is False
    assert eff.source_scope == "default"


def test_worldview_custom_domain_validation_and_strict_fields() -> None:
    ok = LearningWorldviewPrefs(preset="custom", custom_domain="  Distributed Systems  ")
    assert ok.custom_domain == "Distributed Systems"

    with pytest.raises(ValidationError):
        LearningWorldviewPrefs(preset="custom", custom_domain="a" * 61)
    with pytest.raises(ValidationError):
        LearningWorldviewPrefs(preset="custom", custom_domain="bad<script>")
    with pytest.raises(ValidationError):
        LearningWorldviewPrefs(preset="custom", custom_domain="bad>tag")
    with pytest.raises(ValidationError):
        LearningWorldviewPrefs(preset="custom", custom_domain="line\x00ctrl")
    with pytest.raises(ValidationError):
        LearningWorldviewPrefs(preset="none", extra_field="nope")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        PedagogyRhythmPrefs(feynman_first="gentle", extra_field=True)  # type: ignore[call-arg]


def test_account_json_persistence_and_atomic_concurrent_updates(tmp_path: Path) -> None:
    settings_dir = tmp_path / "settings"
    saved = save_account_learning_profile(
        UnifiedLearningProfile(
            initialized=True,
            cognitive_band="research_pro",
            show_all_pro_tools=True,
            learning_worldview=LearningWorldviewPrefs(preset="software_architecture"),
            pedagogy_rhythm=PedagogyRhythmPrefs(feynman_first="off", one_bite="off"),
        ),
        settings_dir=settings_dir,
    )
    assert saved.cognitive_band == "research_pro"

    loaded = get_account_learning_profile(settings_dir)
    assert loaded == saved

    # Corrupt file safely falls back to defaults instead of crashing
    (settings_dir / "cognitive_profile.json").write_text("{corrupt", encoding="utf-8")
    assert get_account_learning_profile(settings_dir) == UnifiedLearningProfile()

    save_account_learning_profile(saved, settings_dir=settings_dir)

    errors: list[Exception] = []

    def _worker(idx: int) -> None:
        try:
            update_account_learning_profile(
                {
                    "focus_spoiler_lock": (idx % 2 == 0),
                    "learning_worldview": {"preset": "custom", "custom_domain": f"Domain {idx}"},
                },
                settings_dir=settings_dir,
            )
        except Exception as exc:  # pragma: no cover - failure capture
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    raw = json.loads((settings_dir / "cognitive_profile.json").read_text(encoding="utf-8"))
    assert raw["initialized"] is True
    assert raw["cognitive_band"] == "research_pro"


def test_workspace_override_sqlite_isolation_and_effective_merge(tmp_path: Path) -> None:
    settings_dir = tmp_path / "settings"
    db_ws_a = tmp_path / "ws_a" / "chat_history.db"
    db_ws_b = tmp_path / "ws_b" / "chat_history.db"

    save_account_learning_profile(
        UnifiedLearningProfile(
            initialized=True,
            cognitive_band="research_pro",
            pedagogy_rhythm=PedagogyRhythmPrefs(feynman_first="off", one_bite="off"),
        ),
        settings_dir=settings_dir,
    )

    save_workspace_learning_override(
        WorkspaceLearningOverride(
            cognitive_band="foundational",
            sub_band="junior_high",
            pedagogy_rhythm=PedagogyRhythmPrefs(feynman_first="strict", one_bite="always"),
        ),
        db_path=db_ws_a,
        user_id="user_1",
        workspace_id="ws_a",
    )

    eff_a = resolve_effective_learning_profile(
        settings_dir=settings_dir,
        db_path=db_ws_a,
        user_id="user_1",
        workspace_id="ws_a",
    )
    assert eff_a.has_workspace_override is True
    assert eff_a.source_scope == "workspace"
    assert eff_a.cognitive_band == "foundational"
    assert eff_a.sub_band == "junior_high"
    assert eff_a.ui_surface_preset == "focused_study"
    assert eff_a.pedagogy_rhythm.feynman_first == "strict"
    assert eff_a.pedagogy_rhythm.one_bite == "always"

    # Workspace B inherits account defaults cleanly
    eff_b = resolve_effective_learning_profile(
        settings_dir=settings_dir,
        db_path=db_ws_b,
        user_id="user_1",
        workspace_id="ws_b",
    )
    assert eff_b.has_workspace_override is False
    assert eff_b.source_scope == "account"
    assert eff_b.cognitive_band == "research_pro"
    assert eff_b.sub_band == "default"
    assert eff_b.ui_surface_preset == "research_studio"
    assert eff_b.pedagogy_rhythm.feynman_first == "off"

    # Clearing override in Workspace A restores account defaults
    clear_workspace_learning_override(db_path=db_ws_a, user_id="user_1", workspace_id="ws_a")
    assert get_workspace_learning_override(
        db_path=db_ws_a, user_id="user_1", workspace_id="ws_a"
    ) == WorkspaceLearningOverride()
    eff_a_after = resolve_effective_learning_profile(
        settings_dir=settings_dir,
        db_path=db_ws_a,
        user_id="user_1",
        workspace_id="ws_a",
    )
    assert eff_a_after.has_workspace_override is False
    assert eff_a_after.cognitive_band == "research_pro"
