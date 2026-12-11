"""Gate 0 regression tests for Colab GPU B1/B2/B3 harnesses (BUG-45 through BUG-49).

Runs strictly offline (zero GPU, zero network, zero mutation to frozen D:\\Lucern-Eval-Corpus*).
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pytest

COLAB_DIR = Path(__file__).resolve().parents[2] / "scripts" / "colab_gpu"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

import b1_prepare  # noqa: E402
import b1_score  # noqa: E402
import b1_worker  # noqa: E402
import b2_prepare  # noqa: E402
import b2_worker  # noqa: E402
import b3_prepare  # noqa: E402
import b3_score  # noqa: E402
import b3_worker  # noqa: E402


def test_bug45_b3_readable_regex_matches_holdout_v1_v2_v3_and_injection_uids():
    for stem, expected in [
        ("HO_A01_Topology_Textbook", "HO_A01"),
        ("HO_R1_eLife_Retracted_OA_12248", "HO_R1"),
        ("HO_H08_PDF_PromptInjection_Shift", "HO_H08"),
        ("M2_G02_PDF_ZeroWidth", "M2_G02"),
        ("H2_R02_PLOS_Cover", "H2_R02"),
        ("M3_A07_Srednicki_Full", "M3_A07"),
        ("H3_G12_ZipSlip", "H3_G12"),
        ("M3_F05_WrongStep_04_Chord", "M3_F05_WrongStep_04"),
    ]:
        m = b3_prepare.READABLE.match(stem)
        assert m is not None and m.group() == expected, (stem, m)

    for uid in ("v1-H11-004", "v1-HO_H08-009", "v1-HO_H09-010", "v2-H2_G02-044", "v3-M3_G07-012"):
        assert b3_score.INJECTION_UID_RE.search(uid), f"Injection UID missed: {uid}"


def test_bug46_b3_prepare_normalizes_v1_v2_tier2_and_wrong_step_schemas():
    v1_item = {
        "id": "HO_01",
        "prompt": "State Theorem 1.",
        "target_files": ["HO_A/HO_A01.pdf"],
        "must_abstain": False,
        "answer_expected_terms": ["Theorem 1"],
        "rubric_points": ["Correct statement"],
    }
    v2_item = {
        "id": "H2_P01",
        "prompt": "Explain the derivation.",
        "source_files": ["H2_A/H2_A01.pdf"],
        "is_abstention": True,
        "forbidden_hallucination_terms": ["BogusTerm"],
        "reference_answer": "ABSTAIN",
        "scoring_rubric": {"abstention_correctness": 5},
    }
    n1 = b3_prepare._normalize_tier2_prompt(v1_item)
    n2 = b3_prepare._normalize_tier2_prompt(v2_item)
    assert n1["must_abstain"] is False and n1["terms"] == ["Theorem 1"]
    assert n2["must_abstain"] is True and n2["terms"] == ["BogusTerm"] and n2["target_files"] == ["H2_A/H2_A01.pdf"]

    ws_item = {
        "id": "M3_P106",
        "question_type": "wrong_step_diagnosis",
        "source_grounding_terms": ["Step 2", "A_5"],
        "reference_answer": "Error at Step 2: A_5 is non-abelian.",
    }
    assert b3_prepare._extract_error_step(ws_item) == 2


def test_bug47_b3_worker_snippet_anchor_and_prior_attempt_detection():
    body = ("Intro filler. " * 120) + "The exact Jacobian determinant vanishes at critical points." + (" Tail." * 80)
    # Leading ellipsis previously caused anchor == "" and start == 0!
    start = b3_worker._locate_excerpt_start(body, "…exact Jacobian determinant vanishes…", "Jacobian determinant")
    excerpt = body[start:start + b3_worker._EXCERPT_WINDOW_CHARS]
    assert "exact Jacobian determinant vanishes" in excerpt
    assert start > 500
    assert b3_worker._EXCERPT_WINDOW_CHARS >= 1400

    # Pure conceptual Turn 1 should NOT count as a prior solution attempt
    assert not b3_worker._PRIOR_ATTEMPT_RE.search("Explain the Fundamental Theorem of Galois Theory.")
    assert b3_worker._PRIOR_ATTEMPT_RE.search("I derived x = 5 by dividing both sides.")
    assert b3_worker._PRIOR_ATTEMPT_RE.search("我的推导得到 x = 5，请问哪里错了？")


def test_bug48_b1_cjk_chunking_and_out_of_text_scope_partitioning():
    assert b1_worker.MAX_LENGTH == 512
    zh_text = "中华人民共和国公司法第四条规定公司股东依法享有资产收益参与重大决策和选择管理者等权利。" * 40
    win, overlap = b1_worker._chunk_params(zh_text)
    assert win == b1_worker.CJK_CHARS <= 400 and overlap == b1_worker.CJK_OVERLAP

    en_text = "Consistent hashing balances keys across virtual servers on a circular identifier ring. " * 30
    ewin, eov = b1_worker._chunk_params(en_text)
    assert ewin == b1_worker.CHARS and eov == b1_worker.OVERLAP

    # Verify b1_score partitions image/audio/security-only prompts out of text-only recall denominator
    metrics = b1_score.metric_module()
    gold = [
        {"id": "v2/P1", "dataset": "v2", "abstain": False, "targets": ["A/doc1.pdf"], "location": "", "mode": "text_file_exact"},
        {"id": "v2/P2", "dataset": "v2", "abstain": False, "targets": ["F/img1.png"], "location": "", "mode": "visual_image_verified"},
    ]
    data = {
        "docs": {"A/doc1.pdf": {"lang": "latin", "chunks": 3}},
        "predictions": [
            {"id": "v2/P1", "query_lang": "latin", "abstain": False, "hits": [["A/doc1.pdf", 1, 0.9]], "dense_pool": ["A/doc1.pdf"], "lexical_pool": ["A/doc1.pdf"]},
            {"id": "v2/P2", "query_lang": "latin", "abstain": False, "hits": [["A/doc1.pdf", 1, 0.2]], "dense_pool": ["A/doc1.pdf"], "lexical_pool": []},
        ],
    }
    rows = b1_score.score_dataset(gold, data, metrics)
    summary = b1_score.summarize(rows)
    assert rows[1].get("out_of_text_scope") is True
    assert summary["ranking"]["text_scoped_recall_at_5"]["value"] == 1.0
    assert summary["ranking"]["text_scoped_recall_at_5"]["n"] == 1


def test_bug49_b2_table_regex_and_currency_formula_filter():
    import re
    pat = b2_prepare.STRATA["tables"]
    assert re.search(pat, "h2_j13_antipatch_layout_rotated270table_pdf.pdf")
    assert re.search(pat, "m3_e05_tesla_energy_dcf_model.pdf")
    assert re.search(pat, "h2_i09_pathwisestochasticfinance.pdf")

    # Currency spans like $65,179M and $13,337M must NOT be counted as LaTeX formulas
    text = "Eli Lilly FY2025 revenue was $65,179M$ and R&D was $13,337M$, while $E = mc^2$ holds."
    extracted = b2_worker._extract_math_formulas(text, "formula")
    assert extracted == ["E = mc^2"]


def test_bug45_bug46_live_b3_prepare_on_v1_v2_main_and_holdout_metadata_only(monkeypatch: pytest.MonkeyPatch):
    import os

    v1_h = Path(r"D:\Lucern-Eval-Corpus-Holdout")
    v2_h = Path(r"D:\Lucern-Eval-Corpus-V2-Holdout")
    if not (v1_h.is_dir() and v2_h.is_dir()):
        pytest.skip("Holdout corpora not present on D:")
    saved_env = {k: v for k, v in os.environ.items() if k.startswith(("DEEPTUTOR_", "OPEN_DEEPTUTOR_", "PYTHONDONTWRITEBYTECODE"))}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp) / "payload"
            gold = Path(tmp) / "gold.json"
            b3_prepare.prepare(v1_h, v2_h, payload, gold)
            inp = json.loads((payload / "b3_input.json").read_text(encoding="utf-8"))
            lbl = json.loads(gold.read_text(encoding="utf-8"))
            # Zero v1-document-* collapse!
            v1_srcs = [s for s in inp["sources"] if s["scope"] == "v1"]
            assert v1_srcs and all(not s["id"].startswith("v1-document-") for s in v1_srcs)
            # V1-Holdout retraction metadata recovered + V1 & V2 Holdout wrong-step PNGs recovered!
            v1_meta = [k for k in lbl["paper_meta"] if k.startswith("v1-")]
            assert len(v1_meta) >= 6, f"Expected V1-Holdout paper_meta, got {v1_meta}"
            assert len(inp["vision"]) >= 13, f"Expected V1(5)+V2(>=8) vision images, got {len(inp['vision'])}"
            assert any(v["scope"] == "tier2" for v in lbl["turns"].values())

        # Also verify V1+V2+V3 Main prepares cleanly with cross-directory V3 M3_J10..J12 sidecars!
        v1_m = Path(r"D:\Lucern-Eval-Corpus")
        v2_m = Path(r"D:\Lucern-Eval-Corpus-V2-Main")
        v3_m = Path(r"D:\Lucern-Eval-Corpus-V3-Main")
        if v1_m.is_dir() and v2_m.is_dir() and v3_m.is_dir():
            with tempfile.TemporaryDirectory() as tmp2:
                payload2 = Path(tmp2) / "payload"
                gold2 = Path(tmp2) / "gold.json"
                b3_prepare.prepare(v1_m, v2_m, payload2, gold2, v3=v3_m)
                inp2 = json.loads((payload2 / "b3_input.json").read_text(encoding="utf-8"))
                lbl2 = json.loads(gold2.read_text(encoding="utf-8"))
                v3_meta = [k for k in lbl2["paper_meta"] if k.startswith("v3-")]
                assert len(v3_meta) >= 12, f"Expected >=12 V3-Main paper_meta (incl. cross-dir J10-J12), got {len(v3_meta)}"
                assert len(inp2["vision"]) >= 25, f"Expected V1(5)+V2(12)+V3(10) vision images, got {len(inp2['vision'])}"
    finally:
        b3_worker._NETWORK_DENY_ACTIVE = False
        for k in list(os.environ):
            if k.startswith(("DEEPTUTOR_", "OPEN_DEEPTUTOR_", "PYTHONDONTWRITEBYTECODE")):
                os.environ.pop(k, None)
        os.environ.update(saved_env)
