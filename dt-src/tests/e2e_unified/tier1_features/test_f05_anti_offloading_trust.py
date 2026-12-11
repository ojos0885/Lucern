"""Tier 1 Feature Tests — F5: Anti-Offloading Loops (Feynman/One-Bite, Lenses, Trust Posture)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from tests.e2e_unified.helpers import ws_turn


def _install_openai_stream_stub(
    monkeypatch: Any,
    *,
    chunks: list[str],
) -> None:
    from openai.resources.chat.completions import AsyncCompletions

    async def fake_create(self: Any, **kwargs: Any) -> Any:
        if kwargs.get("stream"):

            async def _gen():
                for idx, chunk in enumerate(chunks):
                    is_last = idx == len(chunks) - 1
                    yield SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                index=0,
                                delta=SimpleNamespace(
                                    content=chunk,
                                    role="assistant" if idx == 0 else None,
                                    tool_calls=None,
                                ),
                                finish_reason="stop" if is_last else None,
                            )
                        ],
                        usage=(
                            SimpleNamespace(prompt_tokens=12, completion_tokens=8, total_tokens=20)
                            if is_last
                            else None
                        ),
                    )

            return _gen()

        joined = "".join(chunks)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    index=0,
                    message=SimpleNamespace(content=joined, role="assistant", tool_calls=None),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=8, total_tokens=20),
        )

    monkeypatch.setattr(AsyncCompletions, "create", fake_create)


def test_feynman_invite_skip_direct_and_diagnose_ws_loop(e2e_client, monkeypatch) -> None:
    client, _env = e2e_client
    _install_openai_stream_stub(
        monkeypatch,
        chunks=["What is your intuitive picture before we unpack the formal proof?"],
    )

    invite_res = ws_turn(
        client,
        "请直观解释一下为什么傅里叶变换可以把时域卷积变成频域乘积？",
        pedagogy_turn={"feynman_action": "auto"},
    )
    invite_done = invite_res["done"]
    assert invite_done is not None and invite_done["type"] == "done"
    invite_meta = invite_done["metadata"]["turn_pedagogy_meta"]
    assert invite_meta["stage"] == "feynman_invite"
    assert invite_meta["feynman_skippable"] is True

    sid = invite_done["session_id"]
    skip_res = ws_turn(
        client,
        "直接讲吧",
        session_id=sid,
        pedagogy_turn={"feynman_action": "skip_direct"},
    )
    skip_done = skip_res["done"]
    assert skip_done is not None and skip_done["type"] == "done"
    skip_meta = skip_done["metadata"]["turn_pedagogy_meta"]
    assert skip_meta["stage"] == "direct"
    assert skip_meta["feynman_skipped"] is True

    diag_res = ws_turn(
        client,
        "我觉得卷积把一个信号翻转平移叠加，换到频域就是逐点相乘。",
        pedagogy_turn={"feynman_action": "submit_intuition"},
    )
    diag_done = diag_res["done"]
    assert diag_done is not None and diag_done["type"] == "done"
    diag_meta = diag_done["metadata"]["turn_pedagogy_meta"]
    assert diag_meta["stage"] == "feynman_diagnose"


def test_one_bite_step_continue_expand_all_and_pace_meta_strip(e2e_client, monkeypatch) -> None:
    client, _env = e2e_client
    _install_openai_stream_stub(
        monkeypatch,
        chunks=[
            "方差衡量随机变量相对均值的偏离程度。",
            '<<pace-meta {"has_more": true, "estimated_to',
            'tal": 3, "next_label": "下一步：看几何意义"}>>',
        ],
    )

    step1 = ws_turn(
        client,
        "什么是方差",
        pedagogy_turn={"one_bite_action": "auto"},
    )
    d1 = step1["done"]
    assert d1 is not None and d1["type"] == "done"
    assert "<<pace-meta" not in step1["content_text"]
    assert "方差衡量随机变量相对均值的偏离程度" in step1["content_text"]
    tpm1 = d1["metadata"]["turn_pedagogy_meta"]
    assert tpm1["stage"] == "one_bite_step"
    assert tpm1["one_bite_step_index"] == 1
    assert tpm1["one_bite_has_more"] is True
    assert tpm1["one_bite_estimated_total"] == 3
    assert tpm1["next_bite_label"] == "下一步：看几何意义"

    sid = d1["session_id"]
    _install_openai_stream_stub(
        monkeypatch,
        chunks=["从几何上看，方差对应投影向量长度的平方。"],
    )
    step2 = ws_turn(
        client,
        "继续下一步",
        session_id=sid,
        pedagogy_turn={"one_bite_action": "continue", "one_bite_step_index": 1},
    )
    d2 = step2["done"]
    assert d2 is not None and d2["type"] == "done"
    tpm2 = d2["metadata"]["turn_pedagogy_meta"]
    assert tpm2["stage"] == "one_bite_step"
    assert tpm2["one_bite_step_index"] == 2

    expand = ws_turn(
        client,
        "展开全部",
        session_id=sid,
        pedagogy_turn={"one_bite_action": "expand_all"},
    )
    d_exp = expand["done"]
    assert d_exp is not None and d_exp["type"] == "done"
    assert d_exp["metadata"]["turn_pedagogy_meta"]["stage"] == "direct"


def test_cognitive_lenses_analogy_steelman_stakes_visual_sketch(e2e_client, monkeypatch) -> None:
    client, _env = e2e_client
    _install_openai_stream_stub(
        monkeypatch,
        chunks=["Lens analysis.\n\n> [!WARN] Analogy breaks down when gradients vanish."],
    )

    for lens in ("analogy", "steelman", "stakes", "visual_sketch"):
        res = ws_turn(
            client,
            f"Apply {lens} lens to this concept.",
            pedagogy_turn={
                "cognitive_lens": lens,
                "lens_selection_excerpt": "Gradient descent updates parameters along negative gradient.",
            },
        )
        done = res["done"]
        assert done is not None and done["type"] == "done"
        meta = done["metadata"]
        assert meta["turn_pedagogy_meta"]["stage"] == "direct"
        assert meta["trust_posture_meta"]["active_lens"] == lens
        if lens in {"analogy", "stakes", "visual_sketch"}:
            assert meta["trust_posture_meta"]["posture"] == "exploration"


def test_trust_posture_meta_grounded_exploration_and_general_pedagogy(
    e2e_client, isolated_workspace, monkeypatch
) -> None:
    client, _env = e2e_client
    _install_openai_stream_stub(
        monkeypatch,
        chunks=["Explanation grounded on your material [p.1]."],
    )

    gen_res = ws_turn(client, "Explain Bayes theorem.")
    gen_done = gen_res["done"]
    assert gen_done is not None
    assert gen_done["metadata"]["trust_posture_meta"]["posture"] == "general_pedagogy"

    exp_res = ws_turn(
        client,
        "Explain Bayes theorem with an analogy.",
        pedagogy_turn={"cognitive_lens": "analogy"},
    )
    exp_done = exp_res["done"]
    assert exp_done is not None
    assert exp_done["metadata"]["trust_posture_meta"]["posture"] == "exploration"

    mat = isolated_workspace["seed_material"](
        title="Probability Textbook",
        pages_text=["Page 1: Bayes theorem states P(A|B) = P(B|A)P(A)/P(B)."],
        material_kind="textbook",
    )
    grd_res = ws_turn(
        client,
        "第1页贝叶斯公式是什么？",
        reading_material_id=mat["material_id"],
        reading_workspace_id=mat["reading_workspace_id"],
        headers=isolated_workspace["headers"],
    )
    grd_done = grd_res["done"]
    assert grd_done is not None
    assert grd_done["metadata"]["trust_posture_meta"]["posture"] == "grounded"


def test_detect_risky_commands_unit_and_ws_post_scan_sets_command_safety_applied(
    e2e_client, monkeypatch
) -> None:
    from deeptutor.services.session.turns.trust_posture import detect_risky_commands

    risky_md = "Run cleanup:\n```bash\nrm -rf /var/tmp/cache\n```\n"
    safe_md = "List files:\n```bash\nls -la\n```\n"
    assert detect_risky_commands(risky_md) is True
    assert detect_risky_commands(safe_md) is False

    client, _env = e2e_client
    _install_openai_stream_stub(
        monkeypatch,
        chunks=[
            "> [!WARN] Destructive command.\n",
            "```bash\nrm -rf ./build\n```\n",
        ],
    )
    res = ws_turn(client, "How do I clean the build folder via shell?")
    done = res["done"]
    assert done is not None and done["type"] == "done"
    assert done["metadata"]["trust_posture_meta"]["command_safety_applied"] is True


def test_compute_trust_posture_priority_tree() -> None:
    from deeptutor.services.session.turns.trust_posture import compute_trust_posture

    conflict = compute_trust_posture(
        had_sources=True,
        locator_count=3,
        tutor_consistency="mismatch",
    )
    assert conflict.posture == "verification_conflict"
    assert conflict.consistency_status == "mismatch"

    grounded = compute_trust_posture(
        had_sources=True,
        locator_count=2,
        tutor_consistency="ok",
    )
    assert grounded.posture == "grounded"
    assert grounded.locator_count == 2

    exploration = compute_trust_posture(
        had_sources=True,
        active_lens="analogy",
    )
    assert exploration.posture == "exploration"

    general = compute_trust_posture(had_sources=False)
    assert general.posture == "general_pedagogy"
