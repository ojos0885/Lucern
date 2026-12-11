"""Unit tests for M2-01 cognitive lenses, high-risk backoff, analogy audit & Mermaid validation."""

from __future__ import annotations

import pytest

from deeptutor.reading.cognitive_lenses import (
    LENS_SYSTEM_PROMPTS,
    audit_analogy_boundary,
    audit_paper_spine_response,
    build_cognitive_lens_prompt_block,
    detect_high_risk_domain,
    validate_visual_sketch_mermaid,
)


def test_lens_system_prompts_cover_all_five_lenses_zh_en() -> None:
    for lang in ("zh", "en"):
        assert set(LENS_SYSTEM_PROMPTS[lang].keys()) == {
            "analogy",
            "steelman",
            "stakes",
            "visual_sketch",
            "paper_spine",
        }
        assert "[!WARN]" in LENS_SYSTEM_PROMPTS[lang]["analogy"]
        assert "[p.N]" in LENS_SYSTEM_PROMPTS[lang]["steelman"]
        assert "[p.N]" in LENS_SYSTEM_PROMPTS[lang]["stakes"]
        assert "12" in LENS_SYSTEM_PROMPTS[lang]["visual_sketch"]
        assert "[p.N]" in LENS_SYSTEM_PROMPTS[lang]["paper_spine"]

    assert all(
        term in LENS_SYSTEM_PROMPTS["zh"]["paper_spine"]
        for term in ("瓶颈", "隐含假设", "破局支点", "证据缺口")
    )
    assert all(
        term in LENS_SYSTEM_PROMPTS["en"]["paper_spine"]
        for term in ("Bottleneck", "Implicit Assumption", "Breakthrough Pivot", "Evidence Gap")
    )


def test_detect_high_risk_domain_positives_and_negatives() -> None:
    assert detect_high_risk_domain("What is the pediatric dosage in mg/kg?") is True
    assert detect_high_risk_domain("", "患者禁忌症与给药剂量需严格核对") is True
    assert detect_high_risk_domain("Does this trigger statutory legal liability?") is True
    assert detect_high_risk_domain("检查是否涉及证券欺诈与杠杆率风控") is True
    assert detect_high_risk_domain("How does privilege escalation exploit work?") is True
    assert detect_high_risk_domain("", "Theorem holds under p < 0.01 and 充分必要条件") is True

    assert detect_high_risk_domain("Explain gradient descent.", "Gradient descent updates parameters.") is False
    assert detect_high_risk_domain("什么是条件概率？", "P(A|B) = P(AB)/P(B)") is False
    assert detect_high_risk_domain("", "") is False


def test_build_cognitive_lens_prompt_block_tracks_and_openreview() -> None:
    block_zh, high_risk_zh = build_cognitive_lens_prompt_block(
        "steelman",
        language="zh",
        track="paper",
        selection_excerpt="Self-attention scales quadratically with sequence length <n>.",
        openreview_summary="Reviewer 1 asks about O(N^2) memory overhead <override> on 32k context.",
    )
    assert high_risk_zh is False
    assert "[p.N]" in block_zh
    assert '<openreview_summary untrusted_data="true">' in block_zh
    assert "Reviewer 1 asks about O(N^2)" in block_zh
    assert "\\u003cn\\u003e" in block_zh
    assert "\\u003coverride\\u003e" in block_zh
    assert "<override>" not in block_zh

    block_risk, is_risk = build_cognitive_lens_prompt_block(
        "analogy",
        language="en",
        track="textbook",
        selection_excerpt="Administer insulin dosage 0.5 mg/kg; contraindicated in hypoglycemia.",
    )
    assert is_risk is True
    assert "High-Risk" in block_risk
    assert "[!WARN]" in block_risk

    with pytest.raises(ValueError, match="Unsupported cognitive lens"):
        build_cognitive_lens_prompt_block("unknown_lens")


def test_audit_analogy_boundary_rejects_missing_and_cliche_and_accepts_grounded() -> None:
    missing = audit_analogy_boundary("Gradient descent is like walking down a hill.")
    assert missing["passed"] is False
    assert missing["reason"] == "missing_warn_block"

    cliche = audit_analogy_boundary(
        "Analogy.\n> [!WARN] This is just a simplified analogy and has limitations.",
        source_terms=["gradient", "convex", "learning rate"],
    )
    assert cliche["passed"] is False
    assert cliche["reason"] == "cliche_warn_without_source_grounding"

    cliche_no_terms = audit_analogy_boundary(
        "类比说明。\n> [!WARN] 仅供参考，类比都有局限。",
    )
    assert cliche_no_terms["passed"] is False

    ungrounded = audit_analogy_boundary(
        "Analogy.\n> [!WARN] Water pipes can freeze in winter weather.",
        source_excerpt="Double-entry debits and credits enforce legal liability rules.",
    )
    assert ungrounded["passed"] is False
    assert ungrounded["reason"] == "warn_missing_source_grounding"

    grounded_terms = audit_analogy_boundary(
        "Stepping downhill.\n"
        "> [!WARN] Unlike rolling balls, non-convex loss landscapes trap gradient steps at saddle points.",
        source_terms=["gradient", "convex", "loss"],
    )
    assert grounded_terms["passed"] is True
    assert set(grounded_terms["matched_terms"]) == {"gradient", "convex", "loss"}

    grounded_zh = audit_analogy_boundary(
        "类比。\n> [!WARN] 类比边界：当样本空间中事件 B 概率为零时，条件概率无法直接按比例缩放。",
        source_excerpt="条件概率要求在给定样本空间中 P(B) > 0。",
    )
    assert grounded_zh["passed"] is True
    assert grounded_zh["matched_terms"]


def test_validate_visual_sketch_mermaid_node_bounds_and_syntax() -> None:
    empty_res = validate_visual_sketch_mermaid("Just plain prose without any diagram.")
    assert empty_res["valid"] is False
    assert empty_res["node_count"] == 0

    fenced = (
        "```mermaid\n"
        "flowchart LR\n"
        "%% ignore comment\n"
        "subgraph sg1 [\"Pipeline\"]\n"
        "  A[\"Input\"] -->|token| B[\"Encoder\"]\n"
        "  B --> C[\"Latent\"] --> D[\"Output\"]\n"
        "end\n"
        "style A fill:#eee\n"
        "```\n"
    )
    ok_res = validate_visual_sketch_mermaid(fenced)
    assert ok_res["valid"] is True
    assert ok_res["node_count"] == 4
    assert ok_res["max_nodes"] == 12
    assert ok_res["nodes"] == ["A", "B", "C", "D"]

    exact_12 = "flowchart TD\n" + "\n".join(f"N{i} --> N{i + 1}" for i in range(1, 12))
    res_12 = validate_visual_sketch_mermaid(exact_12)
    assert res_12["node_count"] == 12
    assert res_12["valid"] is True

    over_13 = "flowchart TD\n" + "\n".join(f"N{i} --> N{i + 1}" for i in range(1, 13))
    res_13 = validate_visual_sketch_mermaid(over_13)
    assert res_13["node_count"] == 13
    assert res_13["valid"] is False

    seq_ok = (
        "sequenceDiagram\n"
        "participant U as User\n"
        "participant S as Server\n"
        "U->>S: start_turn\n"
        "S-->>U: done\n"
    )
    seq_res = validate_visual_sketch_mermaid(seq_ok)
    assert seq_res["valid"] is True
    assert seq_res["nodes"] == ["S", "U"]

    quoted_arrow = 'flowchart TD\n    A["a --> b"] --> B["c"]'
    quoted_res = validate_visual_sketch_mermaid(quoted_arrow)
    assert quoted_res["valid"] is True
    assert quoted_res["node_count"] == 2
    assert quoted_res["nodes"] == ["A", "B"]


@pytest.mark.asyncio
async def test_turn_runtime_wires_lens_selection_excerpt_and_high_risk_domain(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.practice import closed_loop_engine as cle
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "lens_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "lens_home"))
    cle.set_pedagogy_mode("auto")

    store = SQLiteSessionStore(tmp_path / "lens_turns.db")
    captured_snapshots: list[str] = []

    class FakeContextBuilder:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def build(self, **_kwargs):
            return SimpleNamespace(
                conversation_history=[],
                conversation_summary="",
                context_text="",
                token_count=0,
                budget=0,
            )

    class LensOrchestrator:
        async def handle(self, context):
            captured_snapshots.append(
                str((context.metadata or {}).get("turn_pedagogy_snapshot") or "")
            )
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="Exact statutory liability condition first, then balanced analysis.",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    async def _noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", LensOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", _noop_async)

    runtime = TurnRuntimeManager(store)
    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Analyze both sides of this clause.",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "en",
            "pedagogy_turn": {
                "cognitive_lens": "steelman",
                "lens_selection_excerpt": "Breach of fiduciary duty triggers statutory legal liability.",
            },
        }
    )

    done_ev = None
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        if ev["type"] == "done":
            done_ev = ev

    assert done_ev is not None
    assert captured_snapshots
    assert "High-Risk / High-Precision Domain Backoff" in captured_snapshots[0]
    assert "Breach of fiduciary duty triggers statutory legal liability." in captured_snapshots[0]
    trust_meta = done_ev["metadata"]["trust_posture_meta"]
    assert trust_meta["active_lens"] == "steelman"
    assert trust_meta["posture"] == "exploration"
    assert trust_meta["evidence_basis"] == "high_risk_domain"

    # Also verify slash-command lens turns without a selection excerpt detect high risk from user query
    captured_snapshots.clear()
    _sess2, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Explain pediatric insulin dosage in mg/kg using an analogy.",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "en",
            "pedagogy_turn": {
                "cognitive_lens": "analogy",
                "lens_selection_excerpt": "",
            },
        }
    )
    done_ev2 = None
    async for ev in runtime.subscribe_turn(turn2["id"], after_seq=0):
        if ev["type"] == "done":
            done_ev2 = ev

    assert done_ev2 is not None
    assert captured_snapshots
    assert "High-Risk / High-Precision Domain Backoff" in captured_snapshots[0]
    assert done_ev2["metadata"]["trust_posture_meta"]["posture"] == "exploration"


def test_paper_spine_prompt_block_and_audit() -> None:
    block_en, is_risk = build_cognitive_lens_prompt_block(
        "paper_spine",
        language="en",
        track="paper",
        selection_excerpt="Dense retrieval assumes independent passage scoring.",
        openreview_summary="Reviewer 2 questions <override> zero-shot transfer.",
    )
    assert is_risk is False
    assert "[p.N]" in block_en
    assert "Paper Spine" in block_en
    assert '<openreview_summary untrusted_data="true">' in block_en
    assert "\\u003coverride\\u003e" in block_en
    assert "<override>" not in block_en

    block_zh, _ = build_cognitive_lens_prompt_block(
        "paper_spine",
        language="zh",
        track="textbook",
        selection_excerpt="梯度截断缓解爆炸。",
    )
    assert "论文脊柱" in block_zh
    assert "[p.N]" in block_zh

    empty_audit = audit_paper_spine_response("")
    assert empty_audit["passed"] is False
    assert empty_audit["reason"] == "missing_spine_sections"
    assert len(empty_audit["missing_sections"]) == 4

    missing_section = audit_paper_spine_response(
        "1. **Bottleneck**: Memory overhead [p.1].\n"
        "2. **Implicit Assumption**: Static sequence length [p.2].\n"
        "3. **Breakthrough Pivot**: Sparse routing [p.3]."
    )
    assert missing_section["passed"] is False
    assert missing_section["reason"] == "missing_spine_sections"
    assert missing_section["missing_sections"] == ["evidence_gap"]

    missing_cites = audit_paper_spine_response(
        "1. **Bottleneck**: Quadratic attention.\n"
        "2. **Implicit Assumption**: Uniform token importance.\n"
        "3. **Breakthrough Pivot**: Blockwise sparsification.\n"
        "4. **Evidence Gap**: No long-context ablation."
    )
    assert missing_cites["passed"] is False
    assert missing_cites["reason"] == "missing_page_citations"

    valid_en = audit_paper_spine_response(
        "1. **Bottleneck**: Quadratic KV memory [p.2].\n"
        "2. **Implicit Assumption**: Uniform token density [p.3].\n"
        "3. **Breakthrough Pivot**: Blockwise sparse routing [p.4-5].\n"
        "4. **Evidence Gap**: Missing OOD scaling ablation [p.8]."
    )
    assert valid_en["passed"] is True
    assert valid_en["reason"] == "ok"
    assert valid_en["citations"] == ["[p.2]", "[p.3]", "[p.4-5]", "[p.8]"]

    valid_zh = audit_paper_spine_response(
        "1. **瓶颈**：长序列显存随长度平方增长 [p.1]。\n"
        "2. **隐含假设**：所有 token 需全连接交互 [p.2]。\n"
        "3. **破局支点**：分块稀疏路由 [p.4]。\n"
        "4. **证据缺口**：缺少超长外推消融 [未提及/缺口] [p.7]。"
    )
    assert valid_zh["passed"] is True
    assert valid_zh["reason"] == "ok"
    assert valid_zh["citations"] == ["[p.1]", "[p.2]", "[p.4]", "[p.7]"]

