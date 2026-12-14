from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.services.cognition.pedagogy_policy import compile_snapshot_base
from deeptutor.services.settings.cognitive_profile import (
    get_account_learning_profile,
    resolve_effective_learning_profile,
    update_account_learning_profile,
)


def test_account_learning_profile_persists_learner_identity_and_rejects_angle_brackets(
    tmp_path: Path,
) -> None:
    saved = update_account_learning_profile(
        {
            "preferred_name": " 阿明 ",
            "use_name_in_tutor": True,
            "study_goal": " 概率论期末 ",
            "local_avatar": "watercolor:lantern",
        },
        settings_dir=tmp_path,
    )
    assert saved.preferred_name == "阿明"
    assert saved.use_name_in_tutor is True
    assert saved.study_goal == "概率论期末"
    assert saved.local_avatar == "watercolor:lantern"

    reloaded = get_account_learning_profile(settings_dir=tmp_path)
    assert reloaded.preferred_name == "阿明"
    assert reloaded.study_goal == "概率论期末"
    assert reloaded.local_avatar == "watercolor:lantern"

    effective = resolve_effective_learning_profile(account=reloaded)
    assert effective.preferred_name == "阿明"
    assert effective.use_name_in_tutor is True
    assert effective.study_goal == "概率论期末"
    assert effective.local_avatar == "watercolor:lantern"

    with pytest.raises(ValueError):
        update_account_learning_profile(
            {"preferred_name": "<script>alert(1)</script>"},
            settings_dir=tmp_path,
        )


def test_compile_snapshot_base_injects_restrained_learner_identity_and_respects_toggle() -> None:
    with_name = compile_snapshot_base(
        "undergrad_exam",
        language="zh",
        preferred_name="阿明",
        use_name_in_tutor=True,
        study_goal="纯兴趣自学概率论",
    )
    assert '<learner_identity untrusted_data="true">' in with_name
    assert '"preferred_name":"阿明"' in with_name
    assert '"addressing_rule":"use_naturally_at_opening_breakthrough_or_wrapup_only_never_repeat_every_turn"' in with_name
    assert '"study_goal":"纯兴趣自学概率论"' in with_name

    without_name = compile_snapshot_base(
        "undergrad_exam",
        language="zh",
        preferred_name="阿明",
        use_name_in_tutor=False,
        study_goal="",
    )
    assert "<learner_identity" not in without_name
    assert "阿明" not in without_name
