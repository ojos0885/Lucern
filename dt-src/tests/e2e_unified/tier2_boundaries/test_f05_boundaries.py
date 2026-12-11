"""Tier 2 boundary, negative, and security tests for F5 (Anti-Offloading Loops: Feynman/One-Bite, Lenses, Trust)."""

from __future__ import annotations


def test_f05_feynman_cooldown_3_turns_and_2_skips_silent_degrade() -> None:
    """Feynman enforces a 3-turn cooldown over a 6-msg window and silently degrades after >=2 skips."""
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )

    concept_prompt = "Explain why backpropagation needs the chain rule in neural networks."
    within_cooldown = [
        {"turn_pedagogy_meta": {"stage": "feynman_invite"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
    ]
    blocked = decide_feynman_one_bite_stage(
        user_text=concept_prompt,
        intent="concept_explain",
        feynman_first="strict",
        one_bite="auto",
        recent_assistant_metas=within_cooldown,
    )
    assert blocked.cooldown_active is True
    assert blocked.stage != "feynman_invite"

    past_cooldown = [
        {"turn_pedagogy_meta": {"stage": "feynman_invite"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
    ]
    eligible = decide_feynman_one_bite_stage(
        user_text=concept_prompt,
        intent="concept_explain",
        feynman_first="strict",
        one_bite="auto",
        recent_assistant_metas=past_cooldown,
    )
    assert eligible.cooldown_active is False
    assert eligible.stage == "feynman_invite"

    skip_window = [
        {"turn_pedagogy_meta": {"feynman_skipped": True}},
        {"turn_pedagogy_meta": {"feynman_skipped": True}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
        {"turn_pedagogy_meta": {"stage": "direct"}},
    ]
    degraded = decide_feynman_one_bite_stage(
        user_text=concept_prompt,
        intent="concept_explain",
        feynman_first="strict",
        one_bite="auto",
        recent_assistant_metas=skip_window,
    )
    assert degraded.cooldown_active is False
    assert degraded.session_skip_count >= 2
    assert degraded.stage == "one_bite_step"


def test_f05_non_zh_en_skips_regex_and_pace_meta_stripped_across_chunks() -> None:
    """E8: Non-zh/en prompts skip ZH/EN regex guards, and split <<pace-meta>> strips cleanly."""
    from deeptutor.services.practice.closed_loop_engine.pedagogy import (
        decide_feynman_one_bite_stage,
    )
    from deeptutor.services.session._turn_runtime_shared import (
        PaceMetaStreamFilter,
        strip_pace_meta_tags,
    )

    ja_decision = decide_feynman_one_bite_stage(
        user_text="固有値と固有ベクトルの直感的な意味を教えてください。",
        intent="concept_explain",
        feynman_first="gentle",
        one_bite="auto",
    )
    assert ja_decision.stage == "one_bite_step"
    assert ja_decision.gate_reason == "non_zh_en_gentle_one_bite"

    raw = 'Step 1 explains the idea.<<pace-meta {"step": 1, "total": 3}>>\nNext line.'
    stripper = PaceMetaStreamFilter()
    emitted = "".join(stripper.feed(raw[i : i + 3]) for i in range(0, len(raw), 3))
    emitted += stripper.flush()
    assert "<<pace-meta" not in emitted
    assert "Step 1 explains the idea." in emitted
    assert "Next line." in emitted
    assert stripper.parsed_meta == {"step": 1, "total": 3}

    cleaned, meta = strip_pace_meta_tags('Hello<<pace-meta>>{"step": 2}<</pace-meta>> world')
    assert cleaned == "Hello world"
    assert meta == {"step": 2}


def test_f05_analogy_cliche_warn_flagged_and_high_risk_forces_exploration() -> None:
    """Cliché-only > [!WARN] fails audit_analogy_boundary(), and high-risk domains force exploration."""
    from deeptutor.reading.cognitive_lenses import audit_analogy_boundary
    from deeptutor.services.session.turns.trust_posture import compute_trust_posture

    cliche_analogy = (
        "Think of gradient descent like walking downhill in fog.\n"
        "> [!WARN] This is just a simplified analogy and has limitations."
    )
    bad_audit = audit_analogy_boundary(cliche_analogy, source_terms=["gradient", "convex", "learning rate"])
    assert bad_audit["passed"] is False

    good_analogy = (
        "Think of gradient descent like stepping down a valley.\n"
        "> [!WARN] Unlike rolling balls, non-convex loss landscapes can trap gradient steps in saddle points."
    )
    good_audit = audit_analogy_boundary(good_analogy, source_terms=["gradient", "convex", "loss"])
    assert good_audit["passed"] is True

    posture = compute_trust_posture(
        had_sources=True,
        locator_count=3,
        citation_coverage=1.0,
        active_lens="analogy",
        high_risk_domain=True,
        tutor_consistency="ok",
    )
    assert posture.posture == "exploration"


def test_f05_visual_sketch_12_node_cap() -> None:
    """visual_sketch lens enforces <= 12 nodes ceiling on Mermaid diagrams."""
    from deeptutor.reading.cognitive_lenses import validate_visual_sketch_mermaid

    nodes_13 = "\n".join(f"N{i}[Node {i}] --> N{i + 1}[Node {i + 1}]" for i in range(1, 13))
    over_cap = f"flowchart TD\n{nodes_13}"
    res_over = validate_visual_sketch_mermaid(over_cap)
    assert res_over["node_count"] > 12
    assert res_over["valid"] is False

    nodes_4 = "flowchart TD\nA[Input] --> B[Encoder]\nB --> C[Decoder]\nC --> D[Output]"
    res_ok = validate_visual_sketch_mermaid(nodes_4)
    assert res_ok["node_count"] <= 12
    assert res_ok["valid"] is True


def test_f05_trust_posture_mismatch_overrides_grounded_and_risky_commands() -> None:
    """Priority 1 mismatch overrides grounded -> verification_conflict; detect_risky_commands catches shells."""
    from deeptutor.services.session.turns.trust_posture import (
        compute_trust_posture,
        detect_risky_commands,
    )

    conflict = compute_trust_posture(
        had_sources=True,
        locator_count=4,
        citation_coverage=1.0,
        active_lens=None,
        high_risk_domain=False,
        tutor_consistency="mismatch",
    )
    assert conflict.posture == "verification_conflict"
    assert conflict.evidence_basis == "solver_conflict"

    for risky_md in (
        "```bash\nrm -rf /var/data\n```",
        "```sql\nDROP TABLE users;\n```",
        "```sh\ngit reset --hard HEAD~3\n```",
        "```powershell\nRemove-Item -Recurse -Force C:\\Users\\test\\docs\n```",
    ):
        assert detect_risky_commands(risky_md) is True, risky_md

    benign_md = "```bash\nls -la\n```\n```sql\nSELECT id FROM users WHERE id = 1;\n```"
    assert detect_risky_commands(benign_md) is False
