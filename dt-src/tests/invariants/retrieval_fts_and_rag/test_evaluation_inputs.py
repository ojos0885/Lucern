from __future__ import annotations

import json
from pathlib import Path
import sys

from deeptutor.utils.document_extractor import extract_text_from_bytes


def test_r5_med03_real_eval_matches_lucern_eval_corpus_aliases() -> None:
    """R5-MED-03: RealEval built-in cases must match D:\\Lucern-Eval-Corpus canonical filenames and legacy aliases."""
    from deeptutor.eval.real_eval import (
        DEFAULT_REAL_TEXTBOOK_CASES,
        NATURAL_CONVERSATIONAL_CASES,
        _book_matches_case,
    )

    canonical_files = (
        "A3_PKU_Calculus_Ch1_3_Limits_49p.pdf",
        "D1_CPA_2025_Accounting_582p.pdf",
        "A1_MIT_Calculus_Strang_Type1_706p.pdf",
    )
    for case in (*DEFAULT_REAL_TEXTBOOK_CASES, *NATURAL_CONVERSATIONAL_CASES):
        assert any(_book_matches_case(case.book_substring, fname) for fname in canonical_files), (
            f"Case {case.case_id} did not match any D:\\Lucern-Eval-Corpus file"
        )


def test_codex_h03_empty_holdout_dir_flagged_incomplete(tmp_path: Path):
    import importlib.util

    script_path = Path(__file__).resolve().parents[3] / "scripts" / "run_real_eval.py"
    spec = importlib.util.spec_from_file_location("run_real_eval_mod", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    res = mod._run_holdout_gap_audit(tmp_path, {}, main_dir=None)
    assert res["incomplete_holdout"] is True
    assert set(res["missing_subsystems"]) == {
        f"{category} ({missing})"
        for category in ("security_and_decoding", "abstention_adjacent_traps")
        for missing in ("holdout missing", "main denominator missing")
    }


def test_r18_11_ipynb_long_output_full_unbounded_and_disclosed_head_tail():
    lines = [f"step={i:04d} loss={1.0 / (i + 1):.6f}\n" for i in range(1, 500)]
    lines.append("FINAL_EXPERIMENT_SUMMARY: accuracy=0.9876 converged=True\n")
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {"kernelspec": {"language": "python"}},
        "cells": [
            {
                "cell_type": "code",
                "source": ["print('run')"],
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": lines},
                    {"output_type": "display_data", "data": {"text/plain": lines}},
                ],
            }
        ],
    }
    raw = json.dumps(nb).encode("utf-8")

    # Unbounded (`max_chars=None`, as used by ReadingStore): ZERO loss, final line intact
    full_txt = extract_text_from_bytes("exp.ipynb", raw, max_chars=None)
    assert "FINAL_EXPERIMENT_SUMMARY: accuracy=0.9876 converged=True" in full_txt
    assert len(full_txt) > 15000

    # Bounded (`max_chars=6000`): explicit truncation disclosure AND tail summary preserved
    bounded_txt = extract_text_from_bytes("exp.ipynb", raw, max_chars=6000)
    assert "truncated" in bounded_txt.lower()
    assert "FINAL_EXPERIMENT_SUMMARY: accuracy=0.9876 converged=True" in bounded_txt


def test_r18_12_holdout_missing_abstention_sources_triggers_incomplete_gate(tmp_path: Path):
    scripts_dir = str(Path(__file__).resolve().parents[3] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import run_real_eval  # type: ignore

    holdout_dir = tmp_path / "holdout_missing_sources"
    (holdout_dir / "Benchmarks_Prompts").mkdir(parents=True)
    # Provide prompts referencing non-existent target files
    prompts = [
        {
            "id": f"HO_{65 + i}",
            "prompt": f"What does missing_file_{i}.pdf say about quantum bounds?",
            "target_files": [f"missing_file_{i}.pdf"],
        }
        for i in range(4)
    ]
    (holdout_dir / "Benchmarks_Prompts" / "holdout_eval_80_scorable.json").write_text(
        json.dumps({"prompts": prompts}), encoding="utf-8"
    )
    main_payload = {"abstention": {"overall_abstention_accuracy": 1.0}}
    res = run_real_eval._run_holdout_gap_audit(holdout_dir, main_payload, main_dir=None)
    assert res["incomplete_holdout"] is True
    abs_sub = next(s for s in res["subsystems"] if s["subsystem"] == "abstention_adjacent_traps")
    assert abs_sub["status"] == "INCOMPLETE"
    assert abs_sub["holdout_pct"] == 0.0
    assert abs_sub["questions_zero_source"] == 4
