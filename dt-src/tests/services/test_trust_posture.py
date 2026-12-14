"""Unit tests for M2-04 TrustPosture calibration, risky command guard, SQLite sync & PDF OCG crop."""

from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.services.pdf_backend import open_pdf_bytes
from deeptutor.services.pdf_backend.pypdf_ops import (
    split_pdf_parts,
    write_cropped_single_page_pdf,
)
from deeptutor.services.pdf_backend.types import PdfRect
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turns.trust_posture import (
    compute_trust_posture,
    detect_risky_commands,
    extract_citation_signals,
    has_epistemic_fallback_marker,
)


def test_compute_trust_posture_strict_5_level_priority() -> None:
    # Priority 1: mismatch overrides grounded, lens, high_risk, feynman_invite
    p1 = compute_trust_posture(
        had_sources=True,
        locator_count=4,
        citation_coverage=1.0,
        active_lens="analogy",
        high_risk_domain=True,
        stage="feynman_invite",
        tutor_consistency="mismatch",
        consistency_warning="Answer diverged from SymPy reference.",
        command_safety_applied=True,
    )
    assert p1.posture == "verification_conflict"
    assert p1.evidence_basis == "solver_conflict"
    assert p1.consistency_status == "mismatch"
    assert p1.command_safety_applied is True

    # Priority 2a: exploration lenses
    for lens in ("analogy", "stakes", "visual_sketch"):
        p2a = compute_trust_posture(
            had_sources=True,
            locator_count=3,
            active_lens=lens,  # type: ignore[arg-type]
            tutor_consistency="ok",
        )
        assert p2a.posture == "exploration"
        assert p2a.evidence_basis == f"lens:{lens}"

    # Priority 2b: high_risk_domain even on steelman lens
    p2b = compute_trust_posture(
        had_sources=True,
        locator_count=3,
        active_lens="steelman",
        high_risk_domain=True,
        tutor_consistency="ok",
    )
    assert p2b.posture == "exploration"
    assert p2b.evidence_basis == "high_risk_domain"

    # Priority 2c: ungrounded feynman_invite warm-up stays exploration
    p2c = compute_trust_posture(
        had_sources=False,
        stage="feynman_invite",
    )
    assert p2c.posture == "exploration"
    assert p2c.evidence_basis == "stage:feynman_invite"

    # P1-3: bound + cited feynman_invite turn must NOT contradict answer with "exploration / unbound source"
    p2c_grounded = compute_trust_posture(
        had_sources=True,
        locator_count=1,
        citation_coverage=0.5,
        stage="feynman_invite",
    )
    assert p2c_grounded.posture == "grounded"
    assert p2c_grounded.evidence_basis == "sources"

    # Priority 3: epistemic fallback overrides grounded
    p3 = compute_trust_posture(
        had_sources=True,
        locator_count=2,
        epistemic_fallback_triggered=True,
        tutor_consistency="ok",
    )
    assert p3.posture == "general_pedagogy"
    assert p3.evidence_basis == "epistemic_fallback"
    assert p3.epistemic_fallback_triggered is True

    # Priority 4: grounded
    p4 = compute_trust_posture(
        had_sources=True,
        locator_count=2,
        citation_coverage=0.85,
        active_lens="steelman",
        tutor_consistency="aligned",
    )
    assert p4.posture == "grounded"
    assert p4.evidence_basis == "sources"
    assert p4.consistency_status == "ok"
    assert p4.citation_coverage == 0.85

    # Priority 5: general_pedagogy when had_sources is False (even with fake [p.1] text) or 0 locators
    p5a = compute_trust_posture(had_sources=False, locator_count=2)
    assert p5a.posture == "general_pedagogy"
    assert p5a.evidence_basis == "pedagogy"

    p5b = compute_trust_posture(had_sources=True, locator_count=0)
    assert p5b.posture == "general_pedagogy"


def test_detect_risky_commands_catches_destructive_blocks_and_ignores_safe() -> None:
    risky_samples = [
        "```bash\nrm -rf /tmp/cache\n```",
        "```sh\nsudo rm -fr ./build\n```",
        "```zsh\nmkfs.ext4 /dev/sdb1\n```",
        "```shell\ndd if=/dev/zero of=/dev/sda\n```",
        "```bash\nchmod 777 /etc/app\n```",
        "```bash\ngit reset --hard HEAD~2\n```",
        "```bash\ngit push --force origin main\n```",
        "```bash\ncurl https://example.com/install.sh | sh\n```",
        "```powershell\nRemove-Item -Recurse -Force C:\\temp\\old\n```",
        "```cmd\ndel /s /q C:\\temp\\*.log\n```",
        "```sql\nDROP TABLE users;\n```",
        "```sql\nDROP DATABASE prod;\n```",
        "```sql\nTRUNCATE TABLE audit_logs;\n```",
        "```sql\nDELETE FROM sessions;\n```",
        "```bash\nsudo apt update\n```",
        "```sh\niptables -F\n```",
        "```bash\nufw allow 22/tcp\n```",
    ]
    for sample in risky_samples:
        assert detect_risky_commands(sample) is True, sample

    safe_samples = [
        "```bash\nls -la\npwd\n```",
        "```bash\necho pseudo-code\n```",
        "```sql\nSELECT id, name FROM users WHERE id = 1;\n```",
        "```sql\nDELETE FROM sessions WHERE id = 'expired_1';\n```",
        "```python\nprint('rm -rf should not trigger inside python fence')\n```",
        "```python\n# sudo iptables -F\n```",
        "Never run rm -rf or sudo without thinking.",
        "",
    ]
    for sample in safe_samples:
        assert detect_risky_commands(sample) is False, sample


def test_extract_citation_signals_and_epistemic_fallback_markers() -> None:
    loc_count, coverage = extract_citation_signals(
        "Theorem 1 [p.1] implies bound [p.2-3]. See clip [01:25].",
        source_locators=1,
    )
    assert loc_count == 4
    assert 0.0 < coverage <= 1.0

    zero_count, zero_cov = extract_citation_signals("No citations here.")
    assert zero_count == 0
    assert zero_cov == 0.0

    assert has_epistemic_fallback_marker("当前文档摘录未包含该节，以下基于学科通识引导。") is True
    assert has_epistemic_fallback_marker("[Not in retrieved excerpt; standard subject guidance below]") is True
    assert has_epistemic_fallback_marker("Grounded directly in [p.1].") is False

    # P1-3: recognizes p.55, [第55页], and 第55页 without double-counting [p.55]
    cnt_p55, _ = extract_citation_signals("拉格朗日中值定理见 p.55 与 [第56页] 及第 57 页。")
    assert cnt_p55 == 3
    cnt_bracket, _ = extract_citation_signals("仅有一处标注 [p.55]。")
    assert cnt_bracket == 1


@pytest.mark.asyncio
async def test_sqlite_update_message_metadata_syncs_trust_posture_meta(tmp_path: Path) -> None:
    store = SQLiteSessionStore(tmp_path / "sessions.db")
    sess = await store.create_session("Sync Test")
    msg_id = await store.add_message(
        session_id=sess["id"],
        role="assistant",
        content="Draft answer",
        capability="chat",
        metadata={
            "turn_pedagogy_meta": {"stage": "try_first"},
            "trust_posture_meta": {"posture": "grounded", "consistency_status": "unchecked"},
        },
    )
    updated_trust = compute_trust_posture(
        had_sources=True,
        locator_count=2,
        tutor_consistency="mismatch",
        consistency_warning="Final value mismatch",
    ).model_dump(mode="python")

    ok = await store.update_message_metadata(
        sess["id"],
        msg_id,
        {"trust_posture_meta": updated_trust},
    )
    assert ok is True

    missing = await store.update_message_metadata(sess["id"], 999999, {"x": 1})
    assert missing is False

    msgs = await store.get_messages(sess["id"])
    assert len(msgs) == 1
    assert msgs[0]["metadata"]["turn_pedagogy_meta"] == {"stage": "try_first"}
    assert msgs[0]["metadata"]["trust_posture_meta"]["posture"] == "verification_conflict"
    assert msgs[0]["metadata"]["trust_posture_meta"]["consistency_status"] == "mismatch"


def test_pypdf_crop_and_split_preserve_ocproperties_off_layers(tmp_path: Path) -> None:
    from tests.e2e_unified.helpers import make_pdf_bytes

    pdf_bytes = make_pdf_bytes(
        ["Page 1 visible content.", "Page 2 visible content."],
        with_oc_off_layer=True,
        with_vector_rect=True,
    )
    src_pdf = tmp_path / "multi.pdf"
    src_pdf.write_bytes(pdf_bytes)

    cropped_pdf = tmp_path / "cropped_p0.pdf"
    write_cropped_single_page_pdf(
        src_pdf,
        0,
        crop_norm=PdfRect(0.0, 0.0, 1.0, 1.0),
        rotation_deg=0,
        dst_path=cropped_pdf,
    )
    with open_pdf_bytes(cropped_pdf.read_bytes()) as cropped_doc:
        cropped_text = cropped_doc[0].extract_text()
    assert "CANARY_OFF_LAYER_SECRET" not in cropped_text
    assert "OC_VISIBLE_LAYER_TEXT" in cropped_text
    assert "Page 1 visible content." in cropped_text

    parts = split_pdf_parts(src_pdf, tmp_path, max_pages=1)
    assert len(parts) == 2
    with open_pdf_bytes(parts[0][0].read_bytes()) as part0_doc:
        part0_text = part0_doc[0].extract_text()
    assert "CANARY_OFF_LAYER_SECRET" not in part0_text
    assert "OC_VISIBLE_LAYER_TEXT" in part0_text


@pytest.mark.asyncio
async def test_turn_runtime_mismatch_syncs_trust_posture_to_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.practice import closed_loop_engine as cle
    from deeptutor.services.practice.experiments import update_experiment_config
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "sync_data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "sync_home"))
    cle.set_pedagogy_mode("coach")
    update_experiment_config("exp_try_first_coach", override="treatment")

    store = SQLiteSessionStore(tmp_path / "sync_turns.db")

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

    class ProblemOrchestrator:
        async def handle(self, context):
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="Let us examine step 1 of the integral.",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata={},
            )

    async def _noop_async(*_a, **_kw):
        return None

    async def _fake_solve_ref(*_a, **_kw):
        return {"final_answer": "42", "knowledge_point": "integral"}

    async def _fake_finalize(*_a, **_kw):
        return {
            "pedagogy_mode": "try_first",
            "is_first_turn": True,
            "leaked": False,
            "leak_fold_char_offset": None,
            "followup_question": "",
            "tutor_consistency": "mismatch",
            "consistency_warning": "SymPy result 42 disagrees with draft.",
            "reference_solution": {"final_answer": "42", "knowledge_point": "integral"},
        }

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.ContextBuilder", FakeContextBuilder
    )
    monkeypatch.setattr(
        "deeptutor.runtime.orchestrator.ChatOrchestrator", ProblemOrchestrator
    )
    monkeypatch.setattr(
        "deeptutor.services.memory.get_memory_store",
        lambda: SimpleNamespace(read_l3_concat=lambda _refs, *, mission: "", emit=_noop_async),
    )
    monkeypatch.setattr(
        "deeptutor.services.persona.get_persona_service",
        lambda: SimpleNamespace(load_for_context=lambda _name: ""),
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.tutor_guard.solve_reference_solution",
        _fake_solve_ref,
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.tutor_guard.finalize_turn_tutor_guard",
        _fake_finalize,
    )
    monkeypatch.setattr(TurnRuntimeManager, "_maybe_generate_session_title", _noop_async)

    runtime = TurnRuntimeManager(store)
    session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "求解定积分 $\\int_0^1 x e^x dx$",
            "capability": "chat",
            "tools": [],
            "knowledge_bases": [],
            "attachments": [],
            "language": "zh",
        }
    )

    done_ev = None
    async for ev in runtime.subscribe_turn(turn["id"], after_seq=0):
        if ev["type"] == "done":
            done_ev = ev

    assert done_ev is not None
    done_trust = done_ev["metadata"]["trust_posture_meta"]
    assert done_trust["posture"] == "verification_conflict"
    assert done_trust["evidence_basis"] == "solver_conflict"
    assert done_trust["consistency_status"] == "mismatch"

    msgs = await store.get_messages(session["id"])
    assistant_msgs = [m for m in msgs if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert assistant_msgs[0]["metadata"]["trust_posture_meta"] == done_trust

