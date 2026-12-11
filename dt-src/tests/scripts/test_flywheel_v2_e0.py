"""Zero-CCU unit tests for Flywheel V2 Wave E0 fixes (B0–B5, B12–B17)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import types
import zipfile

import pytest

DT_SRC = Path(__file__).resolve().parents[2]
COLAB_SCRIPTS = DT_SRC / "scripts" / "colab_gpu"
if str(COLAB_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(COLAB_SCRIPTS))


def test_code_bundler_includes_calibrator_jsons_and_prompt_yamls() -> None:
    import code_bundler

    files = code_bundler._discover_code_files(DT_SRC)
    rels = {str(f).replace("\\", "/") for f in files}

    assert "deeptutor/services/rag/abstention_calibrator.json" in rels
    assert "deeptutor/reading/ocr_bucket_calibrator.json" in rels
    assert "deeptutor/services/practice/spoiler_calibrator.json" in rels
    assert "deeptutor/agents/chat/prompts/zh/agentic_chat.yaml" in rels
    assert "deeptutor/agents/chat/prompts/en/agentic_chat.yaml" in rels
    assert not any(r.startswith("tests/") or "/__pycache__/" in r for r in rels)


def test_job_v2_tasks_and_isolation_guard_and_bootstrap_zip(tmp_path: Path) -> None:
    import job

    from scripts.dev_forge.isolation_guard import FORGE_ONLY_FLYWHEEL_TASKS

    v2_tasks = {
        "ocr-ref",
        "forge-a2-synth",
        "forge-a2-verify",
        "abstention-onnx-bid",
        "ocr-vlm-consensus",
        "vlm-ladder-l4",
        "vlm-ladder-a100",
        "av-forge-c2",
        "handwriting-vlm",
    }
    for task in v2_tasks:
        assert task in job.TASKS, f"Missing {task} in job.TASKS"
        assert task in FORGE_ONLY_FLYWHEEL_TASKS, f"Missing {task} in FORGE_ONLY_FLYWHEEL_TASKS"

    src_zip = tmp_path / "src.zip"
    with zipfile.ZipFile(src_zip, "w") as zf:
        zf.writestr("deeptutor/services/rag/abstention_calibrator.json", "{}")
        zf.writestr("deeptutor/agents/chat/prompts/zh/agentic_chat.yaml", "a: 1\n")
        zf.writestr("corpus/secret.pdf", b"not-for-boot")
        zf.writestr("entry.py", "print('ok')\n")
    boot_zip = tmp_path / "boot.zip"
    selected = job.build_bootstrap_zip(src_zip, boot_zip, "entry.py")
    assert "deeptutor/services/rag/abstention_calibrator.json" in selected
    assert "deeptutor/agents/chat/prompts/zh/agentic_chat.yaml" in selected
    assert "corpus/secret.pdf" not in selected


def test_abstention_28d_oov_idf_bridge_and_shallow_gbdt(tmp_path: Path) -> None:
    from deeptutor.services.rag.abstention_calibrator import (
        FEATURE_NAMES_28D,
        compute_smoothed_idf,
        extract_abstention_features_28d,
        predict_abstention,
        raw_token_to_fts_term,
        score_shallow_gbdt,
    )
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex

    assert raw_token_to_fts_term("word:Cauchy") == "w_cauchy"
    assert raw_token_to_fts_term("c3:微积分") == "c3_微积分"
    assert compute_smoothed_idf(0, 1000) > compute_smoothed_idf(5, 1000)

    # Zero-drift FTS5 ChunkSearch IDF lookup
    idx = DocumentFtsIndex(tmp_path / "fts.sqlite3")
    idx.replace_chunks(
        kb_id="kb_test",
        doc_id="doc_a",
        revision="rev1",
        chunks=[
            ("c1", 1, "Cauchy sequence converges in complete metric space."),
            ("c2", 2, "Banach fixed point theorem guarantees unique fixed point."),
        ],
    )
    idf_map = idx.idf_weights_for_terms(["word:cauchy", "word:nonexistententity999"])
    assert int(idf_map["__total_docs__"]) == 2
    assert idf_map["word:nonexistententity999"] == pytest.approx(compute_smoothed_idf(0, 2))
    assert idf_map["word:cauchy"] == pytest.approx(compute_smoothed_idf(1, 2))
    assert idf_map["word:nonexistententity999"] > idf_map["word:cauchy"]

    # 28d feature extraction with OOV term, numeric mismatch, and document_key
    node1 = types.SimpleNamespace(
        text="In the metric space, N=3 points form a Cauchy sequence.",
        metadata={"document_key": "book_1", "chunk_id": "c1"},
        score=0.45,
    )
    node2 = types.SimpleNamespace(
        text="A different paragraph discussing N=3 convergence.",
        metadata={"document_key": "book_1", "chunk_id": "c2"},
        score=0.22,
    )
    feats = extract_abstention_features_28d(
        "Does N=5 hold for NonExistentEntity999 in a Cauchy sequence?",
        [node1, node2],
        embedder_model="BAAI/bge-m3",
        ce_logits=[-1.2, -2.8],
        dense_scores=[0.42, 0.35],
        idf_weights=idf_map,
        lex_bm25_top1=3.5,
    )
    assert set(feats.keys()) == set(FEATURE_NAMES_28D)
    assert feats["top1_doc_concentration"] == pytest.approx(1.0)
    assert feats["oov_query_term_ratio"] > 0.0
    assert feats["num_symbol_preservation_ratio"] < 1.0
    assert feats["ce_logit_margin_1_2"] == pytest.approx(1.6)

    # Compact shallow GBDT scoring (Platt + Isotonic)
    gbdt_spec = {
        "model_type": "shallow_gbdt_platt",
        "feature_names": list(FEATURE_NAMES_28D),
        "base_score": 0.0,
        "learning_rate": 1.0,
        "trees": [
            {
                "f": [18, -1, -1],  # index 18 = oov_query_term_ratio
                "t": [0.1, 0.0, 0.0],
                "l": [1, -1, -1],
                "r": [2, -1, -1],
                "v": [0.0, -2.5, 2.5],
            }
        ],
        "calibration": {"method": "platt", "platt_a": 1.0, "platt_b": 0.0},
        "threshold": 0.5,
    }
    p_oov = score_shallow_gbdt(feats, gbdt_spec)
    assert p_oov > 0.85

    iso_spec = dict(gbdt_spec)
    iso_spec["calibration"] = {
        "method": "isotonic",
        "isotonic_x": [-3.0, 0.0, 3.0],
        "isotonic_y": [0.05, 0.5, 0.95],
    }
    p_iso = score_shallow_gbdt(feats, iso_spec)
    assert 0.85 <= p_iso <= 0.95

    art_path = tmp_path / "cal_v2.json"
    art_path.write_text(
        json.dumps(
            {
                "schema_version": "lucern.abstention_calibrator.v2",
                "models": {"rerank_28d": gbdt_spec},
            }
        ),
        encoding="utf-8",
    )
    abstain, prob = predict_abstention(
        "Does N=5 hold for NonExistentEntity999?",
        [node1, node2],
        mode="rerank",
        ce_logits=[-1.2, -2.8],
        dense_scores=[0.42, 0.35],
        idf_weights=idf_map,
        artifact_path=art_path,
    )
    assert abstain is True
    assert prob > 0.85


def test_cross_encoder_hit_preserves_raw_logit() -> None:
    from deeptutor.services.rag.chunk_types import TextNode

    from deeptutor.services.rag.abstention_calibrator import (
        _ce_logits_from_inputs,
        _node_text_and_meta,
    )
    from deeptutor.services.rag.pipelines.native.rerank import _CrossEncoderHit

    hit = _CrossEncoderHit(node=TextNode(text="t"), score=0.98, raw_logit=4.25)
    assert _ce_logits_from_inputs([_node_text_and_meta(hit)], None, None) == [4.25]


def test_e03_model_hub_protocol_ivf_and_chunk_policy_dual_read() -> None:
    from deeptutor.services.doc_hub.models import (
        ACTIVE_CHUNK_POLICY,
        LEGACY_CHUNK_POLICIES,
        readable_chunk_policies,
    )
    from deeptutor.services.embedding.local_retrieval_protocol import (
        accepted_instruction_ids,
        query_instruction_id_for_model,
    )
    from deeptutor.services.embedding.retrieval_profiles import profiles
    from deeptutor.services.hardware.probe import GIB
    from deeptutor.services.rag.vector_slab import IVF_LIMIT

    h2 = [p for p in profiles() if p["tier"] == "H2"]
    assert h2[0]["profile_id"] == "h2-bge-m3-bge"
    qwen_h2 = next(p for p in h2 if p["profile_id"] == "h2-qwen-bge")
    assert qwen_h2["resource_estimates"]["additional_vram_bytes"] >= int(9.0 * GIB)

    assert query_instruction_id_for_model("BAAI/bge-m3") != query_instruction_id_for_model("Qwen/Qwen3-Embedding-0.6B")
    assert query_instruction_id_for_model("Snowflake/snowflake-arctic-embed-m-v2.0")
    assert query_instruction_id_for_model("BAAI/bge-m3") in accepted_instruction_ids("BAAI/bge-m3")

    assert IVF_LIMIT == 50_000
    policies = readable_chunk_policies()
    assert policies[0] == ACTIVE_CHUNK_POLICY
    for legacy in LEGACY_CHUNK_POLICIES:
        assert legacy in policies


def test_decontaminate_layer5_sympy_parses_latex() -> None:
    from scripts.dev_forge.decontaminate import _try_parse_sympy_expr

    expr1 = _try_parse_sympy_expr(r"y = \frac{x^2 - 1}{x - 1}")
    expr2 = _try_parse_sympy_expr(r"x^2 + 2x + 1")
    assert expr1 is not None
    assert expr2 is not None


def test_b12_sanitize_summary_and_b14_runtime_probe_tiers() -> None:
    from deeptutor.services.local_runtime_probe import infer_model_capability_profile
    from deeptutor.services.session.context_builder import sanitize_summary

    assert sanitize_summary("drafting internally...</think>Real summary here.") == "Real summary here."
    assert sanitize_summary("<thought>secret chain</thought>\nClean summary.") == "Clean summary."
    assert sanitize_summary("<reasoning>step 1</reasoning>Kept body.") == "Kept body."
    assert sanitize_summary("draft...</reasoning>Kept body.") == "Kept body."

    assert infer_model_capability_profile("deepseek-r1:14b")["tier_profile"] == "reasoning_14b"
    assert infer_model_capability_profile("gpt-4o")["tier_profile"] == "cloud_frontier"
    assert infer_model_capability_profile("claude-sonnet-4-20250514")["tier_profile"] == "cloud_frontier"
    assert infer_model_capability_profile("o3-mini")["tier_profile"] == "cloud_reasoning"
    assert infer_model_capability_profile("deepseek-reasoner")["tier_profile"] == "cloud_reasoning"
