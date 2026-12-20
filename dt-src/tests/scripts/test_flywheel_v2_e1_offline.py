"""Zero-CCU offline dry-run tests for ALL Wave E1 GPU scripts (E1.1 through E1.5)."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
from zipfile import ZipFile

import pytest

HERE = Path(__file__).resolve().parent
DT_SRC = HERE.parents[1]
COLAB_DIR = DT_SRC / "scripts" / "colab_gpu"
for _p in (str(DT_SRC), str(COLAB_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import code_bundler  # noqa: E402
import flywheel_calib_fit  # noqa: E402
import flywheel_calib_prepare  # noqa: E402
import flywheel_calib_worker  # noqa: E402
import flywheel_forge_a2_synth_prepare  # noqa: E402
import flywheel_forge_a2_synth_worker  # noqa: E402
import flywheel_onnx_bid_worker  # noqa: E402
import flywheel_pareto_prepare  # noqa: E402
import flywheel_pareto_report  # noqa: E402
import flywheel_pareto_worker  # noqa: E402
import job  # noqa: E402

from deeptutor.services.rag.abstention_calibrator import (  # noqa: E402
    FEATURE_NAMES_22D,
    FEATURE_NAMES_28D,
    clear_calibrator_cache,
    load_calibrator,
    predict_abstention,
    score_shallow_gbdt,
)


def _make_mini_forge_a2(tmp_path: Path) -> Path:
    forge_root = tmp_path / "Lucern-Dev-Forge-V2"
    a2 = forge_root / "forge_a2"
    (a2 / "raw_sources").mkdir(parents=True)
    (a2 / "ivf_background_500k").mkdir(parents=True)

    pages = [
        # Front-matter copyright page on page 1 -> MUST be filtered out!
        {
            "source_id": "FA2_MATH_01",
            "book_group_id": "FA2_MATH_01",
            "discipline": "mathematics",
            "domain": "mathematics",
            "doc_lang": "en",
            "split": "train",
            "cv_fold": 0,
            "title": "Linear Algebra Done Open",
            "page": 1,
            "text": "Copyright © 2026 Open Press. All rights reserved. ISBN 978-0-0000-0000-0. Table of Contents .... 1 .... 2 .... 3 .... 4",
        },
        {
            "source_id": "FA2_MATH_01",
            "book_group_id": "FA2_MATH_01",
            "discipline": "mathematics",
            "domain": "mathematics",
            "doc_lang": "en",
            "split": "train",
            "cv_fold": 0,
            "title": "Linear Algebra Done Open",
            "page": 7,
            "text": (
                "Chapter 2 Spectral Theorem\n"
                "Every real symmetric matrix A admits an orthogonal diagonalization A = Q Lambda Q^T "
                "with real eigenvalues and mutually orthogonal eigenvectors. This foundational result "
                "underpins principal component analysis, quadratic forms, and Rayleigh quotients."
            ),
        },
        {
            "source_id": "FA2_ZH_CS_01",
            "book_group_id": "FA2_ZH_CS_01",
            "discipline": "computer_science",
            "domain": "computer_science",
            "doc_lang": "zh",
            "split": "calib",
            "cv_fold": None,
            "title": "算法导论中文开源讲义",
            "page": 12,
            "text": (
                "第3章 红黑树与平衡查找\n"
                "红黑树是一种自平衡二叉查找树，满足根为黑色、红色节点的子节点必为黑色、且任意节点到叶子的黑高相同。"
                "因此包含 n 个内部节点的红黑树高度不超过 2 log2(n + 1)，保证插入与删除的最坏时间复杂度均为 O(log n)。"
            ),
        },
        {
            "source_id": "FA2_LAW_01",
            "book_group_id": "FA2_LAW_01",
            "discipline": "law",
            "domain": "law",
            "doc_lang": "en",
            "split": "dev_val_ood",
            "cv_fold": None,
            "title": "Principles of Contract Remedies",
            "page": 15,
            "text": (
                "Section 4.1 Expectation Damages\n"
                "Expectation damages aim to place the injured promisee in the same economic position "
                "as if the breaching party had fully performed the contract, subject to foreseeability "
                "under Hadley v. Baxendale and the duty to mitigate avoidable losses."
            ),
        },
        {
            "source_id": "FA2_BIO_01",
            "book_group_id": "FA2_BIO_01",
            "discipline": "biology",
            "domain": "biology",
            "doc_lang": "zh",
            "split": "dev_val_ood",
            "cv_fold": None,
            "title": "分子细胞生物学基础",
            "page": 20,
            "text": (
                "第5节 线粒体氧化磷酸化\n"
                "线粒体内膜上的电子传递链通过复合体 I 至 IV 泵出质子建立跨膜电化学梯度，"
                "驱动 ATP 合酶利用质子动力势将 ADP 与无机磷酸合成 ATP，这一机制被称为化学渗透假说。"
            ),
        },
    ]
    (a2 / "corpus_pages.jsonl").write_text(
        "\n".join(json.dumps(p, ensure_ascii=False) for p in pages) + "\n",
        encoding="utf-8",
    )
    (a2 / "fetch_summary.json").write_text(json.dumps({"schema_version": "lucern.forge_a2_summary.v2"}), encoding="utf-8")
    (a2 / "ivf_background_500k" / "chunks.jsonl").write_text(
        "\n".join(
            json.dumps({"chunk_id": f"IVF2_{i:06d}", "source_id": "WIKI_EN", "page": 1, "text": f"Background encyclopedic snippet {i} about science."})
            for i in range(40)
        )
        + "\n",
        encoding="utf-8",
    )
    seed_queries = [
        {
            "query_id": "FA2_Q_00001",
            "split": "train",
            "cv_fold": 0,
            "book_group_id": "FA2_MATH_01",
            "source_id": "FA2_MATH_01",
            "discipline": "mathematics",
            "domain": "mathematics",
            "query_lang": "en",
            "doc_lang": "en",
            "label": 1,
            "must_abstain": False,
            "query_type": "answerable_direct",
            "query_text": "What diagonalization property holds for every real symmetric matrix?",
            "gold_pages": [7],
        },
        {
            "query_id": "FA2_Q_00002",
            "split": "calib",
            "cv_fold": None,
            "book_group_id": "FA2_ZH_CS_01",
            "source_id": "FA2_ZH_CS_01",
            "discipline": "computer_science",
            "domain": "computer_science",
            "query_lang": "zh",
            "doc_lang": "zh",
            "label": 1,
            "must_abstain": False,
            "query_type": "answerable_source_frame",
            "query_text": "在《算法导论中文开源讲义》中，红黑树高度的上界是多少？",
            "gold_pages": [12],
        },
        {
            "query_id": "FA2_Q_00003",
            "split": "dev_val_ood",
            "cv_fold": None,
            "book_group_id": "FA2_LAW_01",
            "source_id": "FA2_LAW_01",
            "discipline": "law",
            "domain": "law",
            "query_lang": "en",
            "doc_lang": "en",
            "label": 0,
            "must_abstain": True,
            "query_type": "same_book_entity_graft",
            "query_text": "How does the Zermelo-Krakow Admiralty Statute cap damages in Principles of Contract Remedies?",
            "gold_pages": [],
        },
        {
            "query_id": "FA2_Q_00004",
            "split": "dev_val_ood",
            "cv_fold": None,
            "book_group_id": "FA2_BIO_01",
            "source_id": "FA2_BIO_01",
            "discipline": "biology",
            "domain": "biology",
            "query_lang": "zh",
            "doc_lang": "zh",
            "label": 1,
            "must_abstain": False,
            "query_type": "answerable_direct",
            "query_text": "线粒体电子传递链如何通过质子梯度驱动 ATP 合酶合成 ATP？",
            "gold_pages": [20],
        },
    ]
    (a2 / "queries_v2.jsonl").write_text(
        "\n".join(json.dumps(q, ensure_ascii=False) for q in seed_queries) + "\n",
        encoding="utf-8",
    )
    return forge_root


def test_e1_1_and_e1_2_forge_a2_synth_verify_and_fts5_neg_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # These bundled workers own and immediately remove their scratch databases.
    monkeypatch.setenv("LUCERN_SQLITE_POOL", "0")
    forge_root = _make_mini_forge_a2(tmp_path)

    # 1. Verify front-matter page 1 was filtered out and deterministic 2-shard split covers all 4 clean pages
    z0 = tmp_path / "synth_s0.zip"
    z1 = tmp_path / "synth_s1.zip"
    s0 = flywheel_forge_a2_synth_prepare.prepare_forge_a2_synth_archive(
        stage="synth", forge_root=forge_root, out_zip=z0, shard_idx=0, num_shards=2
    )
    s1 = flywheel_forge_a2_synth_prepare.prepare_forge_a2_synth_archive(
        stage="synth", forge_root=forge_root, out_zip=z1, shard_idx=1, num_shards=2
    )
    assert s0["isolation_audit_passed"] is True
    assert s1["isolation_audit_passed"] is True
    assert s0["items_count"] + s1["items_count"] == 4

    # Holdout path must be hard-blocked by isolation firewall
    evil_forge = tmp_path / "Lucern-Eval-Corpus-V4-Holdout"
    (evil_forge / "forge_a2").mkdir(parents=True)
    (evil_forge / "forge_a2" / "corpus_pages.jsonl").write_text(
        (forge_root / "forge_a2" / "corpus_pages.jsonl").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    with pytest.raises(code_bundler.SecurityError):
        flywheel_forge_a2_synth_prepare.prepare_forge_a2_synth_archive(
            stage="synth", forge_root=evil_forge, out_zip=tmp_path / "blocked.zip", shard_idx=0, num_shards=1
        )

    # 2. Dry-run synth worker on shard 0 & shard 1 + test idempotent checkpoint resume
    all_synth_cands: list[dict] = []
    for idx, zpath in enumerate((z0, z1)):
        unpack_dir = tmp_path / f"unpack_synth_{idx}"
        with ZipFile(zpath) as zf:
            zf.extractall(unpack_dir)
        shard_in = json.loads((unpack_dir / "shard_input.json").read_text(encoding="utf-8"))
        ckpt_p = tmp_path / f"synth_ckpt_{idx}.jsonl"
        res = flywheel_forge_a2_synth_worker.run_synth_stage(shard_in, checkpoint_path=ckpt_p, dry_run_mock=True)
        assert res["candidates_count"] == shard_in["target_per_page"] * len(shard_in["pages"])
        assert 0.35 <= res["source_frame_ratio_among_answerable"] <= 0.65
        # Re-running with existing checkpoint and crashing llm_batch_fn proves 100% cache hit
        res_resume = flywheel_forge_a2_synth_worker.run_synth_stage(
            shard_in,
            checkpoint_path=ckpt_p,
            llm_batch_fn=lambda _p: (_ for _ in ()).throw(AssertionError("should resume from checkpoint")),
        )
        assert res_resume["candidates_count"] == res["candidates_count"]
        all_synth_cands.extend(res["candidates"])

    # Verify all 6 hard-negative families are represented across pages
    seen_neg_types = {c["query_type"] for c in all_synth_cands if c["must_abstain"]}
    assert seen_neg_types.issuperset(set(flywheel_forge_a2_synth_prepare.HARD_NEGATIVE_FAMILIES))

    # Inject a contaminated negative whose grafted term ACTUALLY appears in FA2_MATH_01 ("Rayleigh quotients")
    # so we verify the FTS5 0-hit negative gate drops it!
    contaminated_neg = {
        **all_synth_cands[0],
        "candidate_id": "CONTAM_NEG_1",
        "source_id": "FA2_MATH_01",
        "book_group_id": "FA2_MATH_01",
        "query_type": "same_book_entity_graft",
        "must_abstain": True,
        "query_text": "What does the book say about Rayleigh quotients?",
        "grafted_entity_terms": ["Rayleigh quotients"],
    }
    synth_dump = forge_root / "forge_a2" / "synth_all_candidates.jsonl"
    synth_dump.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in [*all_synth_cands, contaminated_neg]) + "\n",
        encoding="utf-8",
    )

    # 3. Prepare verify archive & dry-run verify stage
    vz = tmp_path / "verify_s0.zip"
    v_prep = flywheel_forge_a2_synth_prepare.prepare_forge_a2_synth_archive(
        stage="verify",
        forge_root=forge_root,
        out_zip=vz,
        shard_idx=0,
        num_shards=1,
        synth_inputs=[synth_dump],
    )
    assert v_prep["isolation_audit_passed"] is True
    v_unpack = tmp_path / "unpack_verify"
    with ZipFile(vz) as zf:
        zf.extractall(v_unpack)
    v_in = json.loads((v_unpack / "shard_input.json").read_text(encoding="utf-8"))
    v_res = flywheel_forge_a2_synth_worker.run_verify_stage(
        v_in,
        checkpoint_path=tmp_path / "verify_ckpt.jsonl",
        dry_run_mock=True,
    )
    # Contaminated negative must be caught by FTS5 0-hit gate!
    assert v_res["fts5_rejected_count"] >= 1
    assert all(r["candidate_id"] != "CONTAM_NEG_1" for r in v_res["verified_rows"])
    assert v_res["discard_rate_alert"] is False

    # Verify high-discard alarm (> 25%) fires when verifier disagrees with everything
    v_alarm = flywheel_forge_a2_synth_worker.run_verify_stage(
        v_in,
        checkpoint_path=tmp_path / "verify_alarm_ckpt.jsonl",
        llm_batch_fn=lambda prompts: ['<think>bad</think>{"verdict": "WRONG_LABEL"}' for _ in prompts],
    )
    assert v_alarm["discard_rate"] == 1.0
    assert v_alarm["discard_rate_alert"] is True

    # 4. Merge verified shard into queries_v2.jsonl + splits_v2/
    v_res_path = tmp_path / "verify_result_s0.json"
    v_res_path.write_text(json.dumps(v_res, ensure_ascii=False), encoding="utf-8")
    out_q_v2 = tmp_path / "queries_v2_out.jsonl"
    splits_v2 = tmp_path / "splits_v2"
    merged = flywheel_forge_a2_synth_prepare.merge_verified_shards_to_queries_v2(
        shard_result_paths=[v_res_path],
        corpus_pages_path=forge_root / "forge_a2" / "corpus_pages.jsonl",
        out_jsonl=out_q_v2,
        splits_dir=splits_v2,
    )
    assert merged["accepted_count"] == v_res["verified_count"]
    assert merged["discard_rate_alert"] is False
    emitted = [json.loads(ln) for ln in out_q_v2.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert emitted and all(r["consensus_72b_qwq_agree"] is True for r in emitted)
    assert (splits_v2 / "dev_val_ood.jsonl").is_file()


def test_e1_3_retrieval_pareto_v2_nine_apache_mit_models_and_three_policies(tmp_path: Path) -> None:
    # Enforce strict 9 pure Apache-2.0/MIT embedders + 4 reranker slots + ZERO jina-embeddings-v3
    assert len(flywheel_pareto_worker.MODEL_SPECS) == 9
    assert len(flywheel_pareto_worker.RERANK_SLOTS) == 4
    assert flywheel_pareto_worker.RERANK_SLOTS[0] is None
    for spec in flywheel_pareto_worker.MODEL_SPECS:
        assert spec["license"] in {"Apache-2.0", "MIT"}
        assert "jina" not in spec["model"].lower()
    for mname in flywheel_pareto_prepare.PINNED_PARETO_MODELS:
        assert "jina" not in mname.lower()

    forge_root = _make_mini_forge_a2(tmp_path)
    out_zip = tmp_path / "pareto_v2.zip"
    labels_out = tmp_path / "pareto_v2.labels.json"
    prep = flywheel_pareto_prepare.prepare_pareto_archive(
        forge_root=forge_root,
        out_zip=out_zip,
        labels_out=labels_out,
        chunk_policies=("paragraph-v1-1600", "cjk-aware-450-80", "structure-aware"),
        ivf_scales=("300k", "500k"),
    )
    assert prep["isolation_audit_passed"] is True
    assert prep["is_v2_forge_a2"] is True
    assert prep["cjk_chunks"] >= 4
    assert prep["para1600_chunks"] >= 4
    assert prep["structure_chunks"] >= 4
    assert prep["ivf_bg_chunks"] == 40
    with ZipFile(out_zip) as zf:
        names = set(zf.namelist())
        assert "chunks_structure_aware.jsonl" in names
        assert "chunks_cjk_aware.jsonl" in names
        assert "chunks_para1600.jsonl" in names

    unpack = tmp_path / "pareto_unpack"
    with ZipFile(out_zip) as zf:
        zf.extractall(unpack)

    # Dry-run across 2 model shards & merge in report scorer
    shard_paths: list[Path] = []
    for s_idx in (0, 1):
        specs = flywheel_pareto_worker.select_model_specs(shard_idx=s_idx, num_shards=2)
        rep = flywheel_pareto_worker.run_pareto_dry_mock(unpack, selected_specs=specs)
        sp = tmp_path / f"pareto_res_s{s_idx}.json"
        sp.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
        shard_paths.append(sp)

    merged_rep = flywheel_pareto_report.build_pareto_report_multi(
        shard_paths, labels_out, tmp_path / "pareto_merged_report.json"
    )
    assert len(merged_rep["embeddings"]) == 9
    assert "bge-m3" in merged_rep["embeddings"]
    assert "structure_aware_fp16_hybrid" in merged_rep["embeddings"]["bge-m3"]["tracks"]
    assert "bge-m3__qwen3-reranker-0.6b" in merged_rep["reranked"]
    assert merged_rep["ivf_gate_summary"]["bge-m3"]["ivf_gate_passed"] is True
    assert "recommended_chunk_policy" in merged_rep["chunk_policy_summary"]


def test_e1_4_calib_features_28d_and_monotone_shallow_gbdt_v2_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # These bundled workers own and immediately remove their scratch databases.
    monkeypatch.setenv("LUCERN_SQLITE_POOL", "0")
    forge_root = _make_mini_forge_a2(tmp_path)
    out_zip = tmp_path / "calib_v2.zip"
    labels_out = tmp_path / "calib_v2.labels.json"
    prep = flywheel_calib_prepare.prepare_calib_archive(
        forge_root=forge_root,
        out_zip=out_zip,
        labels_out=labels_out,
        chunk_policy="cjk-aware-450-80",
    )
    assert prep["isolation_audit_passed"] is True
    assert prep["is_v2_forge_a2"] is True

    # Offline dry-run worker validates production DocumentFtsIndex + extract_abstention_features_28d
    unpack = tmp_path / "calib_unpack"
    with ZipFile(out_zip) as zf:
        zf.extractall(unpack)
    worker_res = flywheel_calib_worker.run_calib_dry_mock(unpack, checkpoint_path=tmp_path / "calib_ckpt.jsonl")
    assert worker_res["queries_count"] == 4
    for row in worker_res["rows"]:
        assert set(row["features_28d"].keys()) == set(FEATURE_NAMES_28D)
        assert isinstance(row["ce_top5_logits"], list) and len(row["ce_top5_logits"]) >= 1
        assert "lex_bm25_top1" in row

    # Fit V2 monotone shallow GBDT (<50 KB JSON) on synthetic 28d Forge-A2 splits
    rng = random.Random(20261128)
    feat_rows = []
    label_rows = {}
    qid_num = 0
    for split, count, n_folds in (("train", 150, 5), ("calib", 60, None), ("dev_val_ood", 60, None)):
        for i in range(count):
            qid_num += 1
            qid = f"FA2_Q_{qid_num:05d}"
            abstain = bool(i % 2 == 1)
            ce_z = rng.gauss(-1.9 if abstain else 1.9, 0.55)
            cov = min(1.0, max(0.0, rng.gauss(0.14 if abstain else 0.86, 0.14)))
            dense_z = rng.gauss(-1.4 if abstain else 1.4, 0.45)
            oov = min(1.0, max(0.0, rng.gauss(0.75 if abstain else 0.05, 0.12)))
            f28 = {k: 0.0 for k in FEATURE_NAMES_28D}
            f28.update(
                {
                    "ce_top1_logit_z": ce_z,
                    "ce_logit_margin_1_2": rng.gauss(0.1 if abstain else 2.2, 0.4),
                    "ce_logit_margin_1_5": rng.gauss(0.4 if abstain else 4.0, 0.5),
                    "ce_top3_logit_mean_z": ce_z * 0.9,
                    "ce_prob_entropy_top5": 0.9 if abstain else 0.2,
                    "dense_top1_z": dense_z,
                    "dense_top3_mean_z": dense_z * 0.9,
                    "dense_rr_top1_cosine_z": dense_z,
                    "rrf_top1_norm": 0.25 if abstain else 0.88,
                    "dense_lex_jaccard_top5": 0.1 if abstain else 0.75,
                    "lex_bm25_top1_norm": 0.15 if abstain else 0.8,
                    "union_top3_idf_coverage": cov,
                    "max_single_chunk_idf_coverage": cov * 0.85,
                    "union_top5_idf_coverage": min(1.0, cov + 0.05),
                    "oov_query_term_ratio": oov,
                    "max_missing_term_idf_norm": oov,
                    "distinctive_stem_union_ratio": cov,
                    "cjk_trigram_union_ratio": cov,
                    "target_clause_after_frame_idf_cov": cov,
                    "quoted_literal_hit_ratio": 0.0 if abstain else 1.0,
                    "num_symbol_preservation_ratio": 0.1 if abstain else 0.95,
                }
            )
            feat_rows.append(
                {
                    "query_id": qid,
                    "features": f28,
                    "features_28d": f28,
                    "ce_top5_logits": [ce_z * 4.0],
                    "dense_top5_scores": [0.59 + dense_z * 0.05],
                    "wave_p0_abstain": False,
                }
            )
            label_rows[qid] = {
                "split": split,
                "cv_fold": (i % n_folds) if n_folds else None,
                "book_group_id": f"BG_{split}_{i % 5}",
                "source_id": f"SRC_{i % 5}",
                "discipline": "law" if split == "dev_val_ood" else "mathematics",
                "label": 0 if abstain else 1,
                "must_abstain": abstain,
            }

    f_path = tmp_path / "features_v2.json"
    l_path = tmp_path / "labels_v2.json"
    out_art = tmp_path / "abstention_calibrator_v2.json"
    f_path.write_text(json.dumps({"evaluation_id": "v2-test", "rows": feat_rows}), encoding="utf-8")
    l_path.write_text(json.dumps({"forge_manifest_sha256": "deadbeef", "rows": label_rows}), encoding="utf-8")

    summary = flywheel_calib_fit.fit_calibrator_artifact(
        features_path=f_path,
        labels_path=l_path,
        out_artifact=out_art,
        model_version="v2",
    )
    assert summary["schema_version"] == "lucern.calibrator.envelope.v1"
    envelope = json.loads(out_art.read_text(encoding="utf-8"))
    assert envelope["feature_schema_version"] == "abstention.v2"
    assert envelope["model_generation"] == "v2_gbdt"
    assert summary["artifact_bytes"] < 50 * 1024
    assert summary["rerank_28d"]["dev_val_ood_metrics"]["f1"] >= 0.90
    assert summary["hybrid_22d"]["dev_val_ood_metrics"]["f1"] >= 0.90
    assert summary["rerank_28d"]["overfit_sentinel_alert"] is False

    clear_calibrator_cache()
    loaded = load_calibrator(out_art)
    assert loaded is not None
    r_spec = loaded["models"]["rerank_28d"]
    h_spec = loaded["models"]["hybrid_22d"]
    assert len(r_spec["feature_names"]) == len(FEATURE_NAMES_28D)
    assert len(h_spec["feature_names"]) == len(FEATURE_NAMES_22D)
    assert len(r_spec["trees"]) <= 48 and r_spec["max_depth"] <= 3

    # Verify monotonicity: stronger support NEVER increases P(abstain); higher OOV NEVER decreases P(abstain)
    weak = dict(feat_rows[1]["features_28d"])
    strong = {**weak, "ce_top1_logit_z": 3.0, "union_top3_idf_coverage": 1.0, "dense_top1_z": 2.5}
    assert score_shallow_gbdt(strong, r_spec) <= score_shallow_gbdt(weak, r_spec) + 1e-9
    high_oov = {**strong, "oov_query_term_ratio": 1.0, "max_missing_term_idf_norm": 1.0}
    assert score_shallow_gbdt(high_oov, r_spec) >= score_shallow_gbdt(strong, r_spec) - 1e-9

    # Production predict_abstention roundtrip across v2 keys & v1 alias
    for mode_name in ("rerank_28d", "hybrid_22d", "rerank_18d"):
        verdict = predict_abstention(
            "What is the Spectral Theorem for symmetric matrices?",
            [{"text": "Unrelated bananas recipe.", "score": 0.02, "raw_logit": -5.0}],
            mode=mode_name,
            calibrator_path=out_art,
            dense_scores=[0.25],
        )
        assert verdict is not None
        assert isinstance(verdict[0], bool) and 0.0 <= verdict[1] <= 1.0


def test_e1_5_abstention_onnx_bid_kill_gates_and_dry_run(tmp_path: Path) -> None:
    # 1. All 4 gates pass -> PROMOTE_OPT_IN
    ok = flywheel_onnx_bid_worker.evaluate_onnx_bid_verdict(
        player_a_ood_f1=0.86,
        player_b_ood_f1=0.92,
        player_b_ood_ece=0.031,
        cpu_p95_ms=11.4,
        onnx_bytes=12 * 1024 * 1024,
    )
    assert ok["verdict"] == "PROMOTE_OPT_IN"
    assert ok["kill_reasons"] == []

    # 2. Each individual gate breach -> KILL
    kill_f1 = flywheel_onnx_bid_worker.evaluate_onnx_bid_verdict(
        player_a_ood_f1=0.86, player_b_ood_f1=0.90, player_b_ood_ece=0.02, cpu_p95_ms=10.0, onnx_bytes=10 * 1024 * 1024
    )
    assert kill_f1["verdict"] == "KILL" and not kill_f1["gate_checks"]["delta_ood_f1_ge_0_05"]

    kill_ece = flywheel_onnx_bid_worker.evaluate_onnx_bid_verdict(
        player_a_ood_f1=0.80, player_b_ood_f1=0.90, player_b_ood_ece=0.045, cpu_p95_ms=10.0, onnx_bytes=10 * 1024 * 1024
    )
    assert kill_ece["verdict"] == "KILL" and not kill_ece["gate_checks"]["ood_ece_le_0_04"]

    kill_lat = flywheel_onnx_bid_worker.evaluate_onnx_bid_verdict(
        player_a_ood_f1=0.80, player_b_ood_f1=0.90, player_b_ood_ece=0.02, cpu_p95_ms=18.2, onnx_bytes=10 * 1024 * 1024
    )
    assert kill_lat["verdict"] == "KILL" and not kill_lat["gate_checks"]["cpu_p95_ms_le_15"]

    kill_sz = flywheel_onnx_bid_worker.evaluate_onnx_bid_verdict(
        player_a_ood_f1=0.80, player_b_ood_f1=0.90, player_b_ood_ece=0.02, cpu_p95_ms=10.0, onnx_bytes=16 * 1024 * 1024
    )
    assert kill_sz["verdict"] == "KILL" and not kill_sz["gate_checks"]["onnx_bytes_le_15mb"]

    # 3. Host prepare isolation + dry-run mock end-to-end
    forge_root = _make_mini_forge_a2(tmp_path)
    ds_path = forge_root / "forge_a2" / "onnx_bid_pairs.jsonl"
    rows = [
        {"query_id": "T1", "split": "train", "query_text": "symmetric matrix orthogonal", "top_passage": "symmetric matrix orthogonal diagonalization", "must_abstain": False},
        {"query_id": "T2", "split": "train", "query_text": "admiralty statute quantum tax", "top_passage": "symmetric matrix orthogonal diagonalization", "must_abstain": True},
        {"query_id": "C1", "split": "calib", "query_text": "red black tree height", "top_passage": "red black tree height bound", "must_abstain": False},
        {"query_id": "C2", "split": "calib", "query_text": "martian volcano treaty", "top_passage": "red black tree height bound", "must_abstain": True},
        {"query_id": "O1", "split": "dev_val_ood", "query_text": "expectation damages foreseeability", "top_passage": "expectation damages foreseeability contract", "must_abstain": False},
        {"query_id": "O2", "split": "dev_val_ood", "query_text": "lunar mining tariff", "top_passage": "expectation damages foreseeability contract", "must_abstain": True},
    ]
    ds_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    pa_rep = forge_root / "forge_a2" / "player_a_report.json"
    pa_rep.write_text(json.dumps({"rerank_28d": {"dev_val_ood_metrics": {"f1": 0.98}}}), encoding="utf-8")

    out_zip = tmp_path / "onnx_bid.zip"
    prep = flywheel_onnx_bid_worker.prepare_onnx_bid_archive(
        forge_root=forge_root,
        dataset_jsonl=ds_path,
        player_a_report=pa_rep,
        out_zip=out_zip,
    )
    assert prep["isolation_audit_passed"] is True
    unpack = tmp_path / "onnx_unpack"
    with ZipFile(out_zip) as zf:
        zf.extractall(unpack)
    res = flywheel_onnx_bid_worker._run_dry_mock_bid(json.loads((unpack / "bid_dataset.json").read_text(encoding="utf-8")))
    assert res["verdict"] == "KILL"  # 0.98 Player A cannot be beaten by +0.05


def test_colab_requirements_zero_pymupdf_and_task_registration() -> None:
    for req_name in ("b1_requirements.txt", "b3_requirements.txt", "b4_requirements.txt"):
        text = (
            (Path(flywheel_calib_fit.__file__).parent / req_name)
            .read_text(encoding="utf-8")
            .lower()
        )
        assert "pymupdf" not in text, f"{req_name} still references pymupdf!"
        assert "pypdfium2" in text, f"{req_name} missing pypdfium2!"
    for task_name in ("forge-a2-synth", "forge-a2-verify", "retrieval-pareto", "calib-features", "abstention-onnx-bid"):
        assert task_name in job.TASKS
        assert task_name in job.FLYWHEEL_TASKS
