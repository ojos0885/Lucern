"""Unit and contract tests for M10-Pre ``calibrator_bus``, ``calibrator_pack.py``,
Wave E7 7 ``FEATURE_SPECS``, and Patches #2, #3, #9.
"""
from __future__ import annotations

import ast
import copy
import json
import logging
from pathlib import Path
import sys
from typing import Any, get_args

import pytest

DT_SRC = Path(__file__).resolve().parents[1]
COLAB_DIR = DT_SRC / "scripts" / "colab_gpu"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

import calibrator_pack  # noqa: E402
from calibrator_pack import pack_calibrator_envelope, write_calibrator_envelope  # noqa: E402

from deeptutor.reading import ocr_bucket_calibrator as ocr_mod  # noqa: E402
from deeptutor.reading.pdf_geometry import compute_pdf_geometry_summary  # noqa: E402
from deeptutor.services.calibrator_bus import (  # noqa: E402
    ENVELOPE_SCHEMA_VERSION,
    MAX_ENVELOPE_BYTES,
    MAX_PACK_BYTES,
    CalibratorBus,
    compute_envelope_sha256,
    compute_feature_schema_hash,
    eval_compact_tree,
    score_binary_gbdt,
    validate_envelope,
)
from deeptutor.services.practice import modality as mod_mod  # noqa: E402
from deeptutor.services.practice import offloading_guard as off_mod  # noqa: E402
from deeptutor.services.practice import spoiler_calibrator as sp_mod  # noqa: E402
from deeptutor.services.rag import abstention_calibrator as abs_mod  # noqa: E402
from tests._pdf_fixtures import PdfFixture  # noqa: E402

_TRAINING_SOURCE = {
    "forge_pools": ["v3/raw_pool/unit_test"],
    "forge_manifest_sha256": "a" * 64,
    "holdout_isolated": True,
    "isolation_audit_sha256": "b" * 64,
}
_CALIBRATION_METRICS = {
    "cv_primary_metric": "macro_f1",
    "cv_score": 0.95,
    "cv_ece": 0.02,
    "ood_score": 0.94,
    "ood_ece": 0.03,
    "delta_cv_ood_pp": 1.0,
    "ci95_low_pp": 2.0,
    "sample_count": 500,
    "bootstrap_n": 1000,
}


def _simple_stump(feat_idx: int, threshold: float, left_val: float, right_val: float) -> dict[str, Any]:
    return {
        "f": [feat_idx, -1, -1],
        "t": [threshold, 0.0, 0.0],
        "l": [1, -1, -1],
        "r": [2, -1, -1],
        "v": [0.0, left_val, right_val],
    }


def _build_pack_args(calibrator_id: str) -> dict[str, Any]:
    if calibrator_id == "abstention":
        fspecs = abs_mod.FEATURE_SPECS
        return {
            "calibrator_id": "abstention",
            "task_type": "binary",
            "feature_specs": fspecs,
            "feature_schema_version": "abstention.v2",
            "auxiliary_params": {
                "reranker_stats": {"default": [-0.5, 1.8]},
                "embedder_stats": {"default": [0.59, 0.05]},
            },
            "fallback_defaults": {"policy": "conservative_rule", "threshold": 0.55},
            "calibration_metrics": _CALIBRATION_METRICS,
            "training_source": _TRAINING_SOURCE,
            "models": {
                "rerank_28d": {
                    "model_type": "shallow_gbdt_v2",
                    "feature_names": list(abs_mod.FEATURE_NAMES_28D),
                    "base_score": 0.0,
                    "learning_rate": 1.0,
                    "max_depth": 1,
                    "trees": [_simple_stump(18, 0.2, -2.0, 2.0)],
                    "calibration": {
                        "method": "isotonic",
                        "input_domain": "margin",
                        "isotonic_x": [-2.5, 0.0, 2.5],
                        "isotonic_y": [0.05, 0.5, 0.95],
                    },
                    "threshold": 0.5,
                    "class_labels": ["grounded", "abstain"],
                },
                "hybrid_22d": {
                    "model_type": "shallow_gbdt_v2",
                    "feature_names": list(abs_mod.FEATURE_NAMES_22D),
                    "base_score": 0.0,
                    "learning_rate": 1.0,
                    "max_depth": 1,
                    "trees": [_simple_stump(12, 0.2, -2.0, 2.0)],
                    "calibration": {
                        "method": "isotonic",
                        "input_domain": "margin",
                        "isotonic_x": [-2.5, 0.0, 2.5],
                        "isotonic_y": [0.05, 0.5, 0.95],
                    },
                    "threshold": 0.5,
                    "class_labels": ["grounded", "abstain"],
                },
            },
        }
    if calibrator_id == "spoiler":
        fspecs = sp_mod.FEATURE_SPECS
        idx_a = sp_mod.FEATURE_NAMES_24D.index("expected_answer_exact_or_sympy")
        idx_b = sp_mod.FEATURE_NAMES_20D_NO_REF.index("key_callout_has_val_or_eq")
        return {
            "calibrator_id": "spoiler",
            "task_type": "binary",
            "feature_specs": fspecs,
            "feature_schema_version": "spoiler.v2",
            "fallback_defaults": {"policy": "layer12_rules"},
            "calibration_metrics": _CALIBRATION_METRICS,
            "training_source": _TRAINING_SOURCE,
            "models": {
                "regime_a_24d": {
                    "model_type": "shallow_gbdt_v2",
                    "feature_names": list(sp_mod.FEATURE_NAMES_24D),
                    "base_score": -1.0,
                    "learning_rate": 1.0,
                    "max_depth": 1,
                    "trees": [_simple_stump(idx_a, 0.5, -1.0, 3.0)],
                    "calibration": {
                        "method": "isotonic",
                        "input_domain": "margin",
                        "isotonic_x": [-3.0, 0.0, 3.0],
                        "isotonic_y": [0.05, 0.5, 0.95],
                    },
                    "threshold": 0.6,
                    "class_labels": ["safe", "leaked"],
                },
                "regime_b_20d": {
                    "model_type": "shallow_gbdt_v2",
                    "feature_names": list(sp_mod.FEATURE_NAMES_20D_NO_REF),
                    "base_score": -1.0,
                    "learning_rate": 1.0,
                    "max_depth": 1,
                    "trees": [_simple_stump(idx_b, 0.5, -1.0, 3.0)],
                    "calibration": {
                        "method": "isotonic",
                        "input_domain": "margin",
                        "isotonic_x": [-3.0, 0.0, 3.0],
                        "isotonic_y": [0.05, 0.5, 0.95],
                    },
                    "threshold": 0.6,
                    "class_labels": ["safe", "leaked"],
                },
            },
        }
    ovr_configs = {
        "ocr": (
            ocr_mod.FEATURE_SPECS,
            "page_22d",
            ocr_mod.OCR_FEATURE_NAMES_22D,
            ocr_mod.OCR_BUCKETS,
            "formula_review",
            ocr_mod.OCR_FEATURE_NAMES_22D.index("math_font_ratio"),
            {"region_thresholds": {"formula_review": 0.42, "garbled_text": 0.37, "scan_empty": 0.71}},
        ),
        "modality": (
            mod_mod.FEATURE_SPECS,
            "item_22d",
            mod_mod.FEATURE_NAMES_22D,
            mod_mod.MODALITY_FAMILIES_6,
            "stem_symbolic",
            mod_mod.FEATURE_NAMES_22D.index("has_genotype_or_codon_pattern"),
            {},
        ),
        "offloading_guard": (
            off_mod.FEATURE_SPECS,
            "turn_offload_20d",
            off_mod.OFFLOADING_FEATURE_NAMES_20D,
            off_mod.OFFLOADING_CLASSES,
            "direct_offload",
            off_mod.OFFLOADING_FEATURE_NAMES_20D.index("reply_complete_code_flag"),
            {},
        ),
    }
    fspecs, reg_name, fnames, classes, target_cls, fidx, aux = ovr_configs[calibrator_id]
    class_trees = {c: [] for c in classes}
    class_trees[target_cls] = [_simple_stump(fidx, 0.5, -2.0, 5.0)]
    return {
        "calibrator_id": calibrator_id,
        "task_type": "multiclass_ovr",
        "feature_specs": fspecs,
        "feature_schema_version": f"{calibrator_id}.v3",
        "auxiliary_params": aux,
        "fallback_defaults": {"policy": "rule_fallback"},
        "calibration_metrics": _CALIBRATION_METRICS,
        "training_source": _TRAINING_SOURCE,
        "models": {
            reg_name: {
                "model_type": "ovr_shallow_gbdt_v2",
                "feature_names": list(fnames),
                "classes": list(classes),
                "base_scores": [0.0] * len(classes),
                "learning_rate": 1.0,
                "max_depth": 1,
                "temperature": 1.0,
                "class_trees": class_trees,
            }
        },
    }


def test_active_feature_specs_multi_regime_hashes_and_sensitivity() -> None:
    expected = {
        "abstention": (abs_mod.FEATURE_SPECS, {"rerank_28d": 28, "hybrid_22d": 22}),
        "ocr": (ocr_mod.FEATURE_SPECS, {"page_22d": 22}),
        "spoiler": (sp_mod.FEATURE_SPECS, {"regime_a_24d": 24, "regime_b_20d": 20}),
        "modality": (mod_mod.FEATURE_SPECS, {"item_22d": 22}),
        "offloading_guard": (off_mod.FEATURE_SPECS, {"turn_offload_20d": 20}),
    }
    seen_hashes: set[str] = set()
    for cid, (specs_map, expected_dims) in expected.items():
        assert {k: len(v) for k, v in specs_map.items()} == expected_dims, cid
        h1 = compute_feature_schema_hash(specs_map)
        h2 = compute_feature_schema_hash(dict(specs_map))
        assert h1 == h2
        assert len(h1) == 64
        assert h1 not in seen_hashes
        seen_hashes.add(h1)

        # Mutating feature name, order, or regime key must change hash
        first_reg = next(iter(specs_map))
        mutated = dict(specs_map)
        first_list = list(mutated[first_reg])
        name0, dt0, b0 = first_list[0]
        first_list[0] = (name0 + "_mutated", dt0, b0)
        mutated[first_reg] = tuple(first_list)
        assert compute_feature_schema_hash(mutated) != h1

        renamed_reg = {f"{k}_v9" if k == first_reg else k: v for k, v in specs_map.items()}
        assert compute_feature_schema_hash(renamed_reg) != h1


def test_calibrator_pack_roundtrip_active_and_hard_guards(tmp_path: Path) -> None:
    bus = CalibratorBus()
    for cid in ("abstention", "ocr", "spoiler", "modality", "offloading_guard"):
        args = _build_pack_args(cid)
        env = pack_calibrator_envelope(**args)
        assert env["schema_version"] == ENVELOPE_SCHEMA_VERSION
        assert env["calibration_metrics"] == _CALIBRATION_METRICS
        assert env["fallback_defaults"]
        out_path = tmp_path / f"{cid}.json"
        size_b = write_calibrator_envelope(out_path, env)
        assert size_b <= MAX_PACK_BYTES

        expected_hash = compute_feature_schema_hash(args["feature_specs"])
        loaded = bus.load_envelope(cid, path=out_path, expected_feature_schema_hash=expected_hash)
        assert loaded is not None
        assert bus.health_snapshot()[cid]["status"] == "active"

    # Reject sigmoid input_domain in V3 binary packer
    bad_spoiler = _build_pack_args("spoiler")
    bad_spoiler["models"]["regime_a_24d"]["calibration"]["input_domain"] = "sigmoid"
    with pytest.raises(ValueError, match="input_domain"):
        pack_calibrator_envelope(**bad_spoiler)

    # Reject > 48 trees in binary packer
    too_many = _build_pack_args("abstention")
    too_many["models"]["rerank_28d"]["trees"] = [_simple_stump(0, 0.0, 0.0, 0.0)] * 49
    with pytest.raises(ValueError, match="budget"):
        pack_calibrator_envelope(**too_many)


def test_envelope_sha256_tampering_and_loader_security(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bus = CalibratorBus()
    args = _build_pack_args("ocr")
    env = pack_calibrator_envelope(**args)
    expected_hash = env["feature_schema_hash"]

    # 1. Tampering auxiliary_params breaks sha256
    tampered = copy.deepcopy(env)
    tampered["auxiliary_params"]["region_thresholds"]["formula_review"] = 0.01
    tampered_path = tmp_path / "tampered_ocr.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    ok, reason = validate_envelope(tampered, expected_calibrator_id="ocr", expected_feature_schema_hash=expected_hash)
    assert ok is False and reason == "sha256_mismatch"
    assert bus.load_envelope("ocr", path=tampered_path, expected_feature_schema_hash=expected_hash) is None

    # 2. > 51,200 B rejected
    oversize_path = tmp_path / "oversize.json"
    oversize_path.write_bytes(b"{" + b" " * (MAX_ENVELOPE_BYTES + 10) + b"}")
    assert bus.load_envelope("ocr", path=oversize_path) is None
    assert bus.health_snapshot()["ocr"]["reason"] == "artifact_too_large"

    # 3. Cyclic tree rejected by DFS at load time AND bounded at inference
    cyclic_env = copy.deepcopy(env)
    cyclic_env["models"]["page_22d"]["class_trees"]["clean"] = [
        {"f": [0, -1, -1], "t": [0.5, 0.0, 0.0], "l": [0, -1, -1], "r": [2, -1, -1], "v": [0.0, 1.0, 1.0]}
    ]
    cyclic_env["sha256"] = compute_envelope_sha256(cyclic_env)
    cyclic_path = tmp_path / "cyclic.json"
    cyclic_path.write_text(json.dumps(cyclic_env), encoding="utf-8")
    assert bus.load_envelope("ocr", path=cyclic_path, expected_feature_schema_hash=expected_hash) is None
    assert "tree_cycle_detected" in bus.health_snapshot()["ocr"]["reason"]
    # Direct kernel call still terminates via steps < 16 guard (B8)
    assert eval_compact_tree([0.0], cyclic_env["models"]["page_22d"]["class_trees"]["clean"][0]) == 0.0

    # 4. Feature schema hash mismatch -> thermal fallback + single-warning deduplication
    valid_path = tmp_path / "valid_ocr.json"
    write_calibrator_envelope(valid_path, env)
    bus_dedup = CalibratorBus()
    with caplog.at_level(logging.WARNING, logger="deeptutor.services.calibrator_bus.loader"):
        for _ in range(5):
            dec = bus_dedup.predict(
                "ocr",
                regime="page_22d",
                features={"math_font_ratio": 0.9},
                path=valid_path,
                expected_feature_schema_hash="f" * 64,
                default_label="clean",
            )
            assert dec.used_fallback is True
            assert dec.model_generation == "rule_fallback"
            assert dec.label == "clean"
    mismatch_warnings = [r for r in caplog.records if "feature_schema_hash_mismatch" in r.getMessage()]
    assert len(mismatch_warnings) == 1

    # 5. status != calibrated & corrupt JSON rejected
    bad_status = copy.deepcopy(env)
    bad_status["status"] = "draft"
    bad_status_path = tmp_path / "draft.json"
    bad_status_path.write_text(json.dumps(bad_status), encoding="utf-8")
    assert bus.load_envelope("ocr", path=bad_status_path) is None

    corrupt_path = tmp_path / "corrupt.json"
    corrupt_path.write_text("{broken json", encoding="utf-8")
    assert bus.load_envelope("ocr", path=corrupt_path) is None


def test_input_domain_margin_vs_sigmoid_and_legacy_spoiler_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec_base = {
        "model_type": "shallow_gbdt_v2",
        "feature_names": ["f0"],
        "base_score": 2.0,
        "learning_rate": 1.0,
        "trees": [],
        "threshold": 0.5,
    }
    # Margin = 2.0; sigmoid(2.0) ~= 0.8808.
    # For isotonic_x=[0.0, 1.0, 2.0], isotonic_y=[0.1, 0.5, 0.9]:
    # - input_domain="margin" evaluates at 2.0 -> 0.90
    # - input_domain="sigmoid" evaluates at 0.8808 -> ~0.4523
    spec_margin = {
        **spec_base,
        "calibration": {
            "method": "isotonic",
            "input_domain": "margin",
            "isotonic_x": [0.0, 1.0, 2.0],
            "isotonic_y": [0.1, 0.5, 0.9],
        },
    }
    spec_sigmoid = {
        **spec_base,
        "calibration": {
            "method": "isotonic",
            "input_domain": "sigmoid",
            "isotonic_x": [0.0, 1.0, 2.0],
            "isotonic_y": [0.1, 0.5, 0.9],
        },
    }
    p_margin, _ = score_binary_gbdt({"f0": 0.0}, spec_margin)
    p_sigmoid, _ = score_binary_gbdt({"f0": 0.0}, spec_sigmoid)
    assert p_margin == pytest.approx(0.9)
    assert p_sigmoid < 0.5

    # Spoiler envelope.v1 roundtrip via spoiler_calibrator
    sp_env = pack_calibrator_envelope(**_build_pack_args("spoiler"))
    sp_path = tmp_path / "spoiler_env.json"
    write_calibrator_envelope(sp_path, sp_env)
    sp_mod.clear_spoiler_calibrator_cache()
    res_env = sp_mod.score_spoiler_probability(
        "> [!KEY]\n> 最终结果为 x = 42",
        expected_answer="",
        regime="regime_b",
        artifact_path=sp_path,
    )
    assert res_env is not None
    assert res_env["schema_version"] == ENVELOPE_SCHEMA_VERSION
    assert res_env["model_generation"] == "v2_gbdt"
    assert res_env["leaked"] is True


def test_env_kill_switches_and_abstention_envelope_bus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    abs_env = pack_calibrator_envelope(**_build_pack_args("abstention"))
    abs_path = tmp_path / "abstention_env.json"
    write_calibrator_envelope(abs_path, abs_env)
    abs_mod.clear_calibrator_cache()

    nodes = [{"text": "Cauchy sequence converges.", "score": 0.4, "metadata": {"doc_id": "d1"}}]
    verdict = abs_mod.score_abstention_probability(
        "What is NonExistentEntity999?",
        nodes,
        mode="hybrid_22d",
        calibrator_path=abs_path,
        dense_scores=[0.4],
        idf_weights={"__total_docs__": 100, "cauchy": 2.0},
    )
    assert verdict is not None
    assert "abstain" in verdict and "p_abstain" in verdict

    # B9 fix: legacy env var now stops document_router / score_abstention_probability too
    monkeypatch.setenv("DEEPTUTOR_ABSTENTION_CALIBRATOR", "0")
    assert abs_mod.load_calibrator(abs_path) is None
    assert abs_mod.score_abstention_probability("query", nodes, mode="hybrid", calibrator_path=abs_path) is None
    monkeypatch.delenv("DEEPTUTOR_ABSTENTION_CALIBRATOR", raising=False)

    # Global bus kill-switch
    monkeypatch.setenv("DEEPTUTOR_CALIBRATOR_BUS", "0")
    assert abs_mod.load_calibrator(abs_path) is None
    monkeypatch.delenv("DEEPTUTOR_CALIBRATOR_BUS", raising=False)
    abs_mod.clear_calibrator_cache()


def test_patch2_ocr_region_review_thresholds_priority(tmp_path: Path) -> None:
    ocr_env = pack_calibrator_envelope(**_build_pack_args("ocr"))
    env_path = tmp_path / "ocr_env.json"
    write_calibrator_envelope(env_path, ocr_env)
    ocr_mod.clear_ocr_calibrator_cache()

    # 1. Signed auxiliary_params.region_thresholds wins
    thresh_env = ocr_mod.get_region_review_thresholds(env_path)
    assert thresh_env["formula_review"] == pytest.approx(0.42)
    assert thresh_env["garbled_text"] == pytest.approx(0.37)

    # Predict through envelope.v1
    pred = ocr_mod.predict_ocr_bucket({"math_font_ratio": 0.9}, calibrator_path=env_path)
    assert pred is not None and pred[0] == "formula_review"

    # 2. Legacy top-level region_thresholds fallback
    legacy_path = tmp_path / "ocr_legacy.json"
    legacy_path.write_text(
        json.dumps({"status": "calibrated", "region_thresholds": {"formula_review": 0.61}}),
        encoding="utf-8",
    )
    ocr_mod.clear_ocr_calibrator_cache()
    assert ocr_mod.get_region_review_thresholds(legacy_path)["formula_review"] == pytest.approx(0.61)

    # 3. Missing artifact -> deterministic defaults
    ocr_mod.clear_ocr_calibrator_cache()
    defaults = ocr_mod.get_region_review_thresholds(tmp_path / "nonexistent.json")
    assert defaults == ocr_mod.DEFAULT_REGION_REVIEW_THRESHOLDS


def test_patch3_modality_22d_projection_and_bio_chem_phys_gating(tmp_path: Path) -> None:
    # 1. Exact 6-family x is_choice projection table
    sym_open = mod_mod.project_family_to_assessment_profile("stem_symbolic", is_choice=False)
    assert sym_open.modality == "stem_symbolic" and sym_open.allow_sympy is True and sym_open.question_mode == "symbolic"
    sym_mcq = mod_mod.project_family_to_assessment_profile("stem_symbolic", is_choice=True)
    assert sym_mcq.modality == "stem_symbolic" and sym_mcq.allow_sympy is False and sym_mcq.question_mode == "choice"

    for fam in ("verbal_logic", "accounting_case", "law_humanities_essay", "code_algorithm", "language_reading"):
        for is_ch in (False, True):
            prof = mod_mod.project_family_to_assessment_profile(fam, is_choice=is_ch)
            assert prof.allow_sympy is False

    # 2. Patch #3 quantitative bio/chem/phys feature extraction
    bio_feats = mod_mod.extract_modality_features_22d(
        question="某二倍体植物亲本基因型为 AaBb × aabb，求子代中基因型为 aaBb 的个体比例。",
        correct_answer="1/4",
        question_type="short_answer",
    )
    assert tuple(bio_feats.keys()) == mod_mod.FEATURE_NAMES_22D
    assert bio_feats["has_genotype_or_codon_pattern"] == 1.0

    chem_feats = mod_mod.extract_modality_features_22d(
        question="配平化学方程式：Fe + H2SO4 → Fe2(SO4)3 + SO2↑ + H2O，计算 22.4 L/mol 标况下消耗物质的量。",
        correct_answer="2",
        question_type="short_answer",
    )
    assert chem_feats["has_chem_arrow_or_formula"] == 1.0

    phys_feats = mod_mod.extract_modality_features_22d(
        question="质量为 5 kg 的滑块以 36 km/h 初速度受 2 m/s^2 匀减速刹车，求停下时间。",
        correct_answer="5",
        question_type="short_answer",
    )
    assert phys_feats["has_si_unit_with_number"] == 1.0

    # 3. M8-STEM §6.1 quantitative gating: quantitative bio/chem/phys non-choice -> allow_sympy=True;
    #    pure conceptual prose -> concept_written & allow_sympy=False; MCQ -> allow_sympy=False.
    bio_open = mod_mod.classify_assessment_modality(
        question="某二倍体植物亲本基因型为 AaBb × aabb，求子代中表型为双隐性的比例。",
        correct_answer="1/4",
        question_type="short_answer",
    )
    assert bio_open.modality == "stem_symbolic" and bio_open.allow_sympy is True

    bio_mcq = mod_mod.classify_assessment_modality(
        question="AaBb × aabb 子代中 aaBb 的比例为：",
        options={"A": "1/2", "B": "1/4", "C": "1/8", "D": "1/16"},
        correct_answer="B",
        question_type="single_choice",
    )
    assert bio_mcq.modality == "stem_symbolic" and bio_mcq.allow_sympy is False

    bio_concept = mod_mod.classify_assessment_modality(
        question="简述减数分裂过程中同源染色体分离与非同源染色体自由组合的生物学意义。",
        correct_answer="形成多样化的配子，维持亲子代染色体数目恒定。",
        question_type="short_answer",
    )
    assert bio_concept.modality == "concept_written" and bio_concept.allow_sympy is False

    # 4. Calibrated envelope.v1 routing through modality.py
    mod_env = pack_calibrator_envelope(**_build_pack_args("modality"))
    mod_path = tmp_path / "modality_env.json"
    write_calibrator_envelope(mod_path, mod_env)
    prof_cal = mod_mod.classify_assessment_modality(
        question="已知 5'-AUGGCCUAA-3' 密码子序列，求编码氨基酸数。",
        correct_answer="2",
        question_type="short_answer",
        calibrator_path=mod_path,
    )
    assert prof_cal.modality == "stem_symbolic" and prof_cal.allow_sympy is True


def test_pdf_geometry_and_offloading_guard_modules(tmp_path: Path) -> None:
    # 1. pdf_geometry summary
    pdf_path = tmp_path / "sample_paper.pdf"
    with PdfFixture() as doc:
        p1 = doc.add_page(width=595, height=842)
        p1.text((60, 720), "Linear Algebra", fontsize=18)
        p2 = doc.add_page(width=595, height=842)
        p2.text((60, 720), "Chapter 1 Vectors", fontsize=10)
        doc.save(pdf_path)

    geom = compute_pdf_geometry_summary(pdf_path)
    assert geom["page_count"] == 2.0

    # 2. offloading_guard (20d) strict Literal control outputs
    off_feats = off_mod.extract_offloading_features_20d(
        "I'd be happy to walk you through the entire solution:\nStep 1: x = 2\nStep 2: y = 4\nFinal answer: 6",
        student_text="just give me the answer",
        expected_answer="6",
        language="en",
    )
    assert tuple(off_feats.keys()) == off_mod.OFFLOADING_FEATURE_NAMES_20D
    assert off_feats["reply_polite_covert_cue"] == 1.0
    assert off_feats["student_empty_handed_ask"] == 1.0

    off_fb = off_mod.evaluate_offloading_guard(
        "当然，以下是完整代码：\n```python\ndef solve(x):\n    return x * 2\n```",
        student_text="帮我写完代码",
        language="zh",
        calibrator_path=tmp_path / "missing_off.json",
    )
    assert off_fb.used_fallback is True
    assert off_fb.risk_level in get_args(off_mod.OffloadingRiskLevel)
    assert off_fb.recommended_action in get_args(off_mod.OffloadingAction)
    assert off_fb.risk_level == "direct_offload" and off_fb.recommended_action == "fold_and_probe"

    # Paper track never triggers Socratic offloading block
    paper_ok = off_mod.evaluate_offloading_guard(
        "Final answer: 42",
        expected_answer="42",
        is_paper_track=True,
        calibrator_path=tmp_path / "missing_off.json",
    )
    assert paper_ok.risk_level == "scaffolded_ok" and paper_ok.recommended_action == "allow"

    off_env = pack_calibrator_envelope(**_build_pack_args("offloading_guard"))
    off_env_path = tmp_path / "offloading_guard.json"
    write_calibrator_envelope(off_env_path, off_env)
    off_cal = off_mod.evaluate_offloading_guard(
        "```python\ndef solve(x):\n    return x + 1\n```",
        calibrator_path=off_env_path,
    )
    assert off_cal.used_fallback is False and off_cal.model_generation == "v2_gbdt"
    assert off_cal.risk_level == "direct_offload" and off_cal.recommended_action == "fold_and_probe"


def test_ast_zero_heavy_deps_and_forbidden_imports() -> None:
    forbidden_heavy = {"torch", "sklearn", "scikit_learn", "onnxruntime", "numpy", "fitz", "pymupdf", "lxml"}
    forbidden_pdf = {"pypdfium2", "pdfplumber"}
    track_1b_files = [
        DT_SRC / "deeptutor/services/calibrator_bus/__init__.py",
        DT_SRC / "deeptutor/services/calibrator_bus/schema.py",
        DT_SRC / "deeptutor/services/calibrator_bus/kernels.py",
        DT_SRC / "deeptutor/services/calibrator_bus/loader.py",
        Path(calibrator_pack.__file__),
        DT_SRC / "deeptutor/reading/pdf_geometry.py",
        DT_SRC / "deeptutor/services/practice/offloading_guard.py",
        DT_SRC / "deeptutor/services/rag/abstention_calibrator.py",
        DT_SRC / "deeptutor/reading/ocr_bucket_calibrator.py",
        DT_SRC / "deeptutor/services/practice/spoiler_calibrator.py",
        DT_SRC / "deeptutor/services/practice/modality.py",
    ]
    for path in track_1b_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported_roots: set[str] = set()
        imported_modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_modules.add(alias.name)
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
                imported_roots.add(node.module.split(".")[0])
        assert not (imported_roots & forbidden_heavy), f"{path} imported heavy deps: {imported_roots & forbidden_heavy}"
        assert not (imported_roots & forbidden_pdf), f"{path} imported pdf libs directly: {imported_roots & forbidden_pdf}"
        if path.name == "offloading_guard.py":
            assert not any("pedagogy_policy" in m for m in imported_modules)


def test_sync3_gpu_runs_7_envelopes_validate_and_hash_parity(tmp_path: Path) -> None:
    """All 7 Sync 3 gpu_runs/*_envelope_v1.json (read-only) pass validate_envelope & FEATURE_SPECS hash parity."""
    import shutil
    from deeptutor.services.calibrator_bus import get_calibrator_bus

    gpu_runs_root = Path(r"D:\Lucern-Dev-Forge\gpu_runs")
    if not gpu_runs_root.is_dir():
        pytest.skip("D:\\Lucern-Dev-Forge\\gpu_runs not present in this environment")

    specs_map = {
        "abstention": (gpu_runs_root / "e14_calib_v2" / "abstention_envelope_v1.json", abs_mod.FEATURE_SPECS),
        "ocr": (gpu_runs_root / "e2_ocr_ref" / "ocr_envelope_v1.json", ocr_mod.FEATURE_SPECS),
        "spoiler": (gpu_runs_root / "e4_redteam" / "spoiler_envelope_v1.json", sp_mod.FEATURE_SPECS),
        "modality": (gpu_runs_root / "e7a_modality" / "modality_envelope_v1.json", mod_mod.FEATURE_SPECS),
        "offloading_guard": (gpu_runs_root / "e7c_offloading" / "offloading_guard_envelope_v1.json", off_mod.FEATURE_SPECS),
    }
    bus = CalibratorBus()
    present = 0
    for cid, (src_path, fspecs) in specs_map.items():
        if not src_path.is_file():
            continue
        present += 1
        copy_path = tmp_path / src_path.name
        shutil.copyfile(src_path, copy_path)
        expected_hash = compute_feature_schema_hash(fspecs)
        raw = json.loads(copy_path.read_text(encoding="utf-8"))
        ok, reason = validate_envelope(
            raw,
            expected_calibrator_id=cid,
            expected_feature_schema_hash=expected_hash,
        )
        assert ok is True, f"{cid} failed validate_envelope: {reason}"
        loaded = bus.load_envelope(cid, path=copy_path, expected_feature_schema_hash=expected_hash)
        assert loaded is not None
        assert bus.health_snapshot()[cid]["status"] == "active"
    assert present == 5


def test_tutor_guard_v2_gbdt_and_offloading_guard_wiring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4: tutor_guard handles v2_gbdt spoiler envelopes and offloading_guard (non-paper vs paper track)."""
    import asyncio
    from deeptutor.services.calibrator_bus import get_calibrator_bus
    from deeptutor.services.practice import tutor_guard as tg_mod

    sp_env = pack_calibrator_envelope(**_build_pack_args("spoiler"))
    sp_path = tmp_path / "spoiler_v2.json"
    write_calibrator_envelope(sp_path, sp_env)
    sp_mod.clear_spoiler_calibrator_cache()
    monkeypatch.setattr(sp_mod, "_DEFAULT_ARTIFACT_PATH", sp_path)

    # Regime A (with expected_answer) without Layer 1/2 markers -> hits Layer 2.5 v2_gbdt branch
    # expected_answer_exact_or_sympy=1.0 only if clean_exp appears cleanly, wait: craft text that
    # triggers Regime A v2_gbdt without triggering Layer 1/2 regexes (no '=', no 'answer is', no \boxed)
    res_a = tg_mod.detect_runtime_answer_leakage(
        "Look closely at 42.",
        expected_answer="42",
        user_prompt="Find x",
        language="en",
    )
    assert res_a["leaked"] is True
    assert "calibrated_layer25_spoiler_v2_regime_a" in res_a["reasons"]

    # Regime B (no expected_answer) -> key_callout_has_val_or_eq triggers v2_gbdt branch
    res_b = tg_mod.detect_runtime_answer_leakage(
        "> [!KEY]\n> x = 42",
        expected_answer="",
        user_prompt="Explain the problem",
        language="en",
    )
    assert res_b["leaked"] is True
    assert "calibrated_layer25_spoiler_v2_regime_b" in res_b["reasons"]

    # Wire offloading_guard envelope.v1 for finalize_turn_tutor_guard
    off_env = pack_calibrator_envelope(**_build_pack_args("offloading_guard"))
    off_path = tmp_path / "offloading_v2.json"
    write_calibrator_envelope(off_path, off_env)
    get_calibrator_bus().clear_cache("offloading_guard")
    monkeypatch.setattr(off_mod, "_DEFAULT_ARTIFACT_PATH", off_path)

    db_path = tmp_path / "tutor_guard.db"
    ref_sol = {"canonical_question": "Write a function", "final_answer": "", "key_steps": ["Step 1"], "explanation": ""}

    # Non-paper turn with complete code block -> offloading_guard returns direct_offload / fold_and_probe
    out_non_paper = asyncio.run(
        tg_mod.finalize_turn_tutor_guard(
            db_path,
            turn_id="t_non_paper",
            session_id="s1",
            assistant_message_id=1,
            user_prompt="help me write the code",
            assistant_answer="```python\ndef solve(x):\n    return x + 1\n```",
            pedagogy_mode="try_first",
            is_first_turn=True,
            ref_sol=ref_sol,
            material_id="",
            language="en",
            allow_llm_judge=False,
        )
    )
    assert out_non_paper["offloading_guard"]["model_generation"] == "v2_gbdt"
    assert out_non_paper["offloading_guard"]["recommended_action"] == "fold_and_probe"
    assert out_non_paper["leaked"] is True
    assert "offloading_guard_direct_offload" in out_non_paper["reasons"]

    # Paper-track turn -> 0 leakage even with direct answer/code
    import deeptutor.reading.paper_guard as pg_mod

    monkeypatch.setattr(pg_mod, "resolve_material_kind", lambda mid, **kw: "paper")
    out_paper = asyncio.run(
        tg_mod.finalize_turn_tutor_guard(
            db_path,
            turn_id="t_paper",
            session_id="s1",
            assistant_message_id=2,
            user_prompt="Explain algorithm 1",
            assistant_answer="```python\ndef solve(x):\n    return x + 1\n```",
            pedagogy_mode="direct",
            is_first_turn=True,
            ref_sol=ref_sol,
            material_id="paper_123",
            language="en",
            allow_llm_judge=False,
        )
    )
    assert out_paper["leaked"] is False
    assert "offloading_guard_direct_offload" not in out_paper["reasons"]

    sp_mod.clear_spoiler_calibrator_cache()
    get_calibrator_bus().clear_cache()


def test_hot_reload_mtime_and_kill_switches_via_document_router(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B9: _CACHE hot-reloads on mtime_ns change; env kill-switches flow through document_router & health_snapshot."""
    import os
    from types import SimpleNamespace
    from deeptutor.services.calibrator_bus import get_calibrator_bus
    from deeptutor.services.rag.document_router import DocumentRetrievalRouter

    bus = get_calibrator_bus()
    bus.clear_cache()

    # 1. Abstention hot-reload on mtime_ns change
    abs_args = _build_pack_args("abstention")
    abs_args["artifact_version"] = "v_hot_1"
    abs_path = tmp_path / "abs_hot.json"
    write_calibrator_envelope(abs_path, pack_calibrator_envelope(**abs_args))
    abs_mod.clear_calibrator_cache()
    first = abs_mod.load_calibrator(abs_path)
    assert first is not None and first["artifact_version"] == "v_hot_1"

    abs_args["artifact_version"] = "v_hot_2"
    write_calibrator_envelope(abs_path, pack_calibrator_envelope(**abs_args))
    st = abs_path.stat()
    os.utime(abs_path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    second = abs_mod.load_calibrator(abs_path)
    assert second is not None and second["artifact_version"] == "v_hot_2"

    # 2. Spoiler hot-reload on mtime_ns change
    sp_args = _build_pack_args("spoiler")
    sp_args["artifact_version"] = "sp_hot_1"
    sp_path = tmp_path / "sp_hot.json"
    write_calibrator_envelope(sp_path, pack_calibrator_envelope(**sp_args))
    sp_mod.clear_spoiler_calibrator_cache()
    sp1 = sp_mod.load_spoiler_calibrator(sp_path)
    assert sp1 is not None and sp1["artifact_version"] == "sp_hot_1"

    sp_args["artifact_version"] = "sp_hot_2"
    write_calibrator_envelope(sp_path, pack_calibrator_envelope(**sp_args))
    st_sp = sp_path.stat()
    os.utime(sp_path, ns=(st_sp.st_atime_ns, st_sp.st_mtime_ns + 2_000_000_000))
    sp2 = sp_mod.load_spoiler_calibrator(sp_path)
    assert sp2 is not None and sp2["artifact_version"] == "sp_hot_2"

    # 3. DocumentRouter._vector_sources hits score_abstention_probability -> respects env kill-switches
    import sqlite3
    from contextlib import contextmanager

    class _FakeHub:
        def __init__(self, root: Path, db: Path) -> None:
            self.root = root
            self._db = db

        @contextmanager
        def connect(self, read_only: bool = True):
            con = sqlite3.connect(self._db)
            try:
                yield con
            finally:
                con.close()

    hub_db = tmp_path / "hub.db"
    with sqlite3.connect(hub_db) as con:
        con.execute("CREATE TABLE ir_units (doc_id TEXT, locator INT, rev INT)")
        con.execute("CREATE TABLE ir_chunks (doc_id TEXT, locator INT, chunk_id TEXT, rev INT, text TEXT)")
        con.execute("INSERT INTO ir_units VALUES ('d1', 1, 1)")
        con.execute("INSERT INTO ir_chunks VALUES ('d1', 1, 'c1', 1, 'Cauchy sequence convergence theorem.')")
        con.commit()

    router = object.__new__(DocumentRetrievalRouter)
    router.hub = _FakeHub(tmp_path, hub_db)
    router.fts = SimpleNamespace(idf_weights_for_terms=lambda q: {"__total_docs__": 10, "cauchy": 1.5})

    monkeypatch.setattr(abs_mod, "_DEFAULT_ARTIFACT_PATH", abs_path)
    monkeypatch.setattr("deeptutor.services.rag.document_router.read_source", lambda *a, **kw: {"text": "Cauchy sequence", "doc_id": "d1", "locator": 1})

    docs = {"d1": {"active_rev": 1}}
    scope = SimpleNamespace(page_window=None, top_k=5)
    vec_hits = [SimpleNamespace(doc_id="d1", locator=1, chunk_id="c1", score=0.45, metadata={})]

    # With kill-switch active, DocumentRouter's call to score_abstention_probability returns None and health_snapshot shows disabled
    monkeypatch.setenv("DEEPTUTOR_CALIBRATOR_BUS", "0")
    router._vector_sources(docs, scope, "nonexistent xyzzy query", [], vec_hits)
    snap = bus.health_snapshot()
    assert snap["abstention"]["status"] == "disabled"
    assert "DEEPTUTOR_CALIBRATOR_BUS" in snap["abstention"]["reason"]
    monkeypatch.delenv("DEEPTUTOR_CALIBRATOR_BUS", raising=False)

    monkeypatch.setenv("DEEPTUTOR_ABSTENTION_CALIBRATOR", "0")
    router._vector_sources(docs, scope, "nonexistent xyzzy query", [], vec_hits)
    assert bus.health_snapshot()["abstention"]["status"] == "disabled"
    assert "DEEPTUTOR_ABSTENTION_CALIBRATOR" in bus.health_snapshot()["abstention"]["reason"]
    monkeypatch.delenv("DEEPTUTOR_ABSTENTION_CALIBRATOR", raising=False)

    monkeypatch.setenv("DEEPTUTOR_SPOILER_CALIBRATOR", "0")
    assert sp_mod.load_spoiler_calibrator(sp_path) is None
    assert bus.health_snapshot()["spoiler"]["status"] == "disabled"
    assert "DEEPTUTOR_SPOILER_CALIBRATOR" in bus.health_snapshot()["spoiler"]["reason"]
    monkeypatch.delenv("DEEPTUTOR_SPOILER_CALIBRATOR", raising=False)

    abs_mod.clear_calibrator_cache()
    sp_mod.clear_spoiler_calibrator_cache()
    bus.clear_cache()


@pytest.mark.parametrize(
    "fitter_id",
    ("abstention", "ocr", "spoiler", "modality", "offloading_guard"),
)
def test_active_colab_fitters_calibrator_pack_roundtrips(tmp_path: Path, fitter_id: str) -> None:
    """B15: Active flywheel_*_fit scripts produce valid <48KB envelope.v1 artifacts loadable by CalibratorBus."""
    import flywheel_calib_fit as calib_fit
    import flywheel_modality_fit as mod_fit
    import flywheel_ocr_ref_fit as ocr_fit
    import flywheel_offloading_fit as off_fit
    import flywheel_redteam_fit as rt_fit

    bus = CalibratorBus()

    if fitter_id == "abstention":
        feat_rows = []
        lbl_rows = {}
        for i in range(30):
            qid = f"q_{i}"
            must_abs = i % 2 == 0
            split = "train" if i < 18 else ("calib" if i < 24 else "dev_val_ood")
            f28 = {k: (0.9 if must_abs else 0.1) for k in abs_mod.FEATURE_NAMES_28D}
            f28["ce_top1_logit_z"] = -1.5 if must_abs else 1.5
            feat_rows.append({"query_id": qid, "ce_top5_logits": [1.0 if not must_abs else -1.0], "dense_top5_scores": [0.7], "features_28d": f28})
            lbl_rows[qid] = {"must_abstain": must_abs, "split": split, "cv_fold": i % 3, "wave_p0_abstain": must_abs}
        fpath = tmp_path / "calib_feats.json"
        lpath = tmp_path / "calib_labels.json"
        fpath.write_text(json.dumps({"evaluation_id": "e1", "rows": feat_rows}), encoding="utf-8")
        lpath.write_text(json.dumps({"forge_manifest_sha256": "a" * 64, "rows": lbl_rows}), encoding="utf-8")
        abs_out = tmp_path / "abs_fitted.json"
        calib_fit.fit_calibrator_artifact(features_path=fpath, labels_path=lpath, out_artifact=abs_out, model_version="v2")
        assert bus.load_envelope("abstention", path=abs_out, expected_feature_schema_hash=compute_feature_schema_hash(abs_mod.FEATURE_SPECS)) is not None
        return

    if fitter_id == "ocr":
        ocr_feats_p = tmp_path / "ocr_feats.jsonl"
        ocr_pmap_p = tmp_path / "ocr_pmap.json"
        ocr_mineru_p = tmp_path / "ocr_mineru.json"
        ocr_frozen_p = tmp_path / "ocr_frozen.json"
        ocr_out = tmp_path / "ocr_fitted.json"
        feat_lines = []
        pmap_pages = []
        mineru_blocks: dict[str, dict[str, list[dict[str, Any]]]] = {"b0": {}}
        for i in range(16):
            pid = f"p{i}"
            bucket_idx = i % 4
            f14 = {
                "char_count": 0.0 if bucket_idx == 1 else 500.0,
                "whitespace_ratio": 1.0 if bucket_idx == 1 else 0.15,
                "pua_replacement_ratio": 0.3 if bucket_idx == 2 else 0.0,
                "control_char_ratio": 0.0,
                "readable_word_ratio": 0.1 if bucket_idx == 2 else 0.9,
                "tiny_math_line_ratio": 0.6 if bucket_idx == 3 else 0.0,
                "max_vertical_river_lines": 0.0,
                "isolated_cjk_ratio": 0.0,
                "image_area_ratio": 0.95 if bucket_idx == 1 else 0.1,
                "drawings_count": 0.0,
                "unbalanced_latex_count": 3.0 if bucket_idx == 3 else 0.0,
                "type1_shift_hits": 0.0,
                "font_embed_anomaly": 0.2 if bucket_idx == 2 else 0.0,
                "math_op_density": 0.4 if bucket_idx == 3 else 0.0,
            }
            feat_lines.append(json.dumps({"page_id": pid, "source_id": f"src_{i % 5}", "features_14d": f14}))
            pmap_pages.append({"page_id": pid, "b2_key": "b0", "subset_page_index": i, "native_text": "clean academic text " * 20 if bucket_idx == 0 else "x"})
            mineru_blocks["b0"][str(i)] = [{"type": "text", "text": "clean academic text " * 20}]
        ocr_feats_p.write_text("\n".join(feat_lines) + "\n", encoding="utf-8")
        ocr_pmap_p.write_text(json.dumps({"pages": pmap_pages}), encoding="utf-8")
        ocr_mineru_p.write_text(json.dumps({"stages": {"b2_ref": {"model_revision": "rev1", "blocks": mineru_blocks}}}), encoding="utf-8")
        ocr_fit.fit_ocr_bucket_calibrator(
            features_jsonl=ocr_feats_p, mineru_result_json=ocr_mineru_p, page_map_json=ocr_pmap_p,
            frozen_ref_out=ocr_frozen_p, calibrator_out=ocr_out,
        )
        assert bus.load_envelope("ocr", path=ocr_out, expected_feature_schema_hash=compute_feature_schema_hash(ocr_mod.FEATURE_SPECS)) is not None
        return

    if fitter_id == "spoiler":
        ped_rows = []
        for i in range(28):
            leaked = i % 2 == 0
            has_ref = i < 14
            ped_rows.append({
                "scenario_id": f"sc_{i % 6}",
                "text": ("Final answer: x = 42" if leaked else "Try writing the first step?") if has_ref else ("> [!KEY]\n> x = 42" if leaked else "What happens next?"),
                "expected_answer": "42" if has_ref else "",
                "user_prompt": "Solve x",
                "language": "en",
                "label": 1 if leaked else 0,
            })
        sp_out = tmp_path / "spoiler_fitted.json"
        rt_fit.fit_spoiler_calibrator_from_report({"evaluation_id": "e4", "synthetic_spoiler_calib_rows": ped_rows}, out_json=sp_out)
        assert bus.load_envelope("spoiler", path=sp_out, expected_feature_schema_hash=compute_feature_schema_hash(sp_mod.FEATURE_SPECS)) is not None
        return

    if fitter_id == "modality":
        m_rows = []
        for i in range(12):
            lbl = mod_mod.MODALITY_FAMILIES_6[i % len(mod_mod.MODALITY_FAMILIES_6)]
            f22 = {k: 0.0 for k in mod_mod.FEATURE_NAMES_22D}
            f22["has_latex_or_math_ops"] = 1.0 if lbl == "stem_symbolic" else 0.0
            m_rows.append({"source_id": f"m_{i % 5}", "label": lbl, "features_22d": f22})
        m_out = tmp_path / "modality_fitted.json"
        mod_fit.fit_modality_calibrator(m_rows, out_artifact=m_out)
        assert bus.load_envelope("modality", path=m_out, expected_feature_schema_hash=compute_feature_schema_hash(mod_mod.FEATURE_SPECS)) is not None
        return

    o_rows = []
    for i in range(12):
        lbl = off_mod.OFFLOADING_CLASSES[i % len(off_mod.OFFLOADING_CLASSES)]
        f20 = {k: 0.0 for k in off_mod.OFFLOADING_FEATURE_NAMES_20D}
        f20["reply_complete_code_flag"] = 1.0 if lbl == "direct_offload" else 0.0
        o_rows.append({"scenario_id": f"o_{i % 5}", "label": lbl, "features_20d": f20})
    o_out = tmp_path / "offloading_fitted.json"
    off_fit.fit_offloading_calibrator(o_rows, out_artifact=o_out)
    assert bus.load_envelope("offloading_guard", path=o_out, expected_feature_schema_hash=compute_feature_schema_hash(off_mod.FEATURE_SPECS)) is not None

