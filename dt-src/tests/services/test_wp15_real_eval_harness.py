"""WP-15 RealEval harness & real-world Type1 math font-shift sniffer tests."""

from __future__ import annotations

from pathlib import Path

from deeptutor.eval.real_eval import (
    RealEvalCase,
    format_real_eval_markdown,
    run_real_eval,
)
from deeptutor.reading.formula_repair import sniff_formula_anomalies
from tests._pdf_fixtures import PdfFixture


def test_type1_computer_modern_font_shift_is_detected_by_sniffer() -> None:
    """Real MIT Strang Calculus PDF encoding shift (`f .t/ D 3 - 2t for t ¤ 2 and t ¥ 2`)."""
    real_excerpt = (
        "22 Redraw Figure 2.1 when f .t/ D 3 - 2t for t ¤ 2 and f .t/ D 1 for t ¥ 2: "
        "Include df =dt: 23 Redraw Figure 2.3 for the function y.x/ D 1 - .1=x/:"
    )
    report = sniff_formula_anomalies(real_excerpt)
    assert report.corrupted is True
    assert "type1_math_font_shift" in report.reasons


def test_real_eval_harness_runs_end_to_end_and_renders_markdown(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample_calculus.pdf"
    doc = PdfFixture()
    p1 = doc.add_page()
    p1.text(
        (50, 72),
        "Chapter 3 The Mean Value Theorem connects local slope to average rate of change.",
    )
    p2 = doc.add_page()
    p2.text(
        (50, 72),
        "Exercise 22: f .t/ D 3 - 2t for t ¤ 2 and f .t/ D 1 for t ¥ 2; y.x/ D 1.",
    )
    doc.save(pdf_path)
    doc.close()

    custom_cases = (
        RealEvalCase(
            case_id="smoke-1",
            book_substring="sample_calculus",
            query="Mean Value Theorem local slope",
            expected_terms=("Mean Value Theorem",),
            expected_page_range=(1, 1),
            language="en",
        ),
    )

    report = run_real_eval([pdf_path], cases=custom_cases, live_llm=False)
    assert report.corpus_summary["book_count"] == 1
    assert report.corpus_summary["total_pages"] == 2
    assert report.corpus_summary["formula_anomalous_pages"] == 1
    assert report.corpus_summary["tier0_healed_pages"] == 1
    assert report.retrieval["recall_at_5"] == 1.0
    assert report.abstention["scoring_mode"] == "real_lexical_tfidf_hybrid"
    assert report.abstention["overall_abstention_accuracy"] >= 0.90
    assert report.pedagogy_and_grading["spoiler_zero_leak_rate"] == 1.0
    assert report.pedagogy_and_grading["sympy_zero_llm_cases"] == 5
    assert report.pedagogy_and_grading["sympy_zero_llm_verified_rate"] == 4 / 5
    assert report.pedagogy_and_grading["sympy_deferred_questions"] == [
        "求解微分方程 dy/dx = 3y, y(0) = 2"
    ]
    assert report.pedagogy_and_grading["deterministic_judge_accuracy"] == 1.0
    assert report.fsrs_optimizer["data_source"] == "synthetic_benchmark_fallback"
    assert report.fsrs_optimizer["weight_count"] == 21
    assert report.fsrs_optimizer["optimized_holdout_logloss"] < report.fsrs_optimizer["baseline_holdout_logloss"]
    assert report.live_llm["status"] == "skipped_offline_mode"

    md = format_real_eval_markdown(report)
    assert "RealEval" in md
    assert "type1_math_font_shift" in md
    assert "real_lexical_tfidf" in md
    assert "synthetic_benchmark_fallback" in md
    assert "skipped_offline_mode" in md
