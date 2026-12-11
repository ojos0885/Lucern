"""Unit and contract tests for Track E 28-item smoke matrix, Stress Worker E, and M10/Marginal-Gain gates."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

import pytest

DT_SRC = Path(__file__).resolve().parents[1]
COLAB_DIR = DT_SRC / "scripts" / "colab_gpu"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

from deeptutor.eval import local_smoke_matrix as lsm  # noqa: E402
from deeptutor.eval import real_eval  # noqa: E402
from deeptutor.eval.budget import DAILY_LIMIT, EvaluationBudget  # noqa: E402
from deeptutor.services.llm.model_tier import load_model_hub_capabilities  # noqa: E402
import eval_metrics_board as board_mod  # noqa: E402
import flywheel_stress_worker as stress_worker  # noqa: E402


def _mock_perfect_runner(item: lsm.SmokeItem, _profile: Any) -> dict[str, Any]:
    if item.capability == "slide_spec":
        payload: dict[str, Any] = {"title": item.title, "bullets": ["Key point 1", "Key point 2"]}
    elif item.capability == "visualizer":
        vid = item.expected_values.get("visualizer", "svg")
        payload = {"visualizer": vid, "title": item.title, "payload": "flowchart LR\nA-->B"}
    elif item.capability == "socratic_drill":
        if "items" in item.expected_keys:
            payload = {"items": [{"question": "Why?", "locator": 1, "expected_key_points": ["Because"]}]}
        else:
            payload = {
                "verdict": item.expected_values.get("verdict", "unclear"),
                "what_is_solid": "Good attempt",
                "missing_link": "Check condition",
            }
    else:  # matrix_v2
        if item.trap_kind == "hallucination_not_reported":
            k = next(iter(item.expected_values))
            payload = {"cells": [{"key": k, "value": "not_reported", "quote_snippet": "", "page": 1}]}
        else:
            snippet = item.source_excerpt[:24] if item.source_excerpt else "Observed"
            payload = {"cells": [{"key": "metric", "value": "0.88", "quote_snippet": snippet, "page": 1}]}
    return {
        "raw_output": json.dumps(payload, ensure_ascii=False),
        "repaired": False,
        "reasoning_tokens": 20,
        "total_tokens": 100,
        "fallback_clean": True,
    }


def test_28_item_smoke_dataset_and_isolation_guard() -> None:
    dataset = lsm.build_smoke_dataset()
    assert len(dataset) == 28
    counts = Counter(item.capability for item in dataset)
    assert counts == {
        "slide_spec": 7,
        "visualizer": 7,
        "socratic_drill": 7,
        "matrix_v2": 7,
    }
    lsm.assert_smoke_dataset_isolated(dataset)

    # Rejects Holdout / Blind / Eval-Corpus paths
    bad_item = lsm.SmokeItem(
        item_id="bad_holdout",
        capability="slide_spec",
        title="Leak",
        system_prompt="s",
        prompt="p",
        schema={},
        source_paths=("D:\\Lucern-Eval-Corpus-V3-Holdout\\book.pdf",),
    )
    with pytest.raises(ValueError, match="isolation violation"):
        lsm.assert_smoke_dataset_isolated([bad_item])


def test_smoke_solver_scorer_report_budget_and_real_eval_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. EvaluationBudget $2.00 cap enforcement
    assert DAILY_LIMIT == 2_000_000
    with pytest.raises(ValueError, match="two dollars"):
        EvaluationBudget(tmp_path / "bad_budget.db", DAILY_LIMIT + 1)

    ledger = tmp_path / "budget.db"
    budget = EvaluationBudget(ledger, DAILY_LIMIT)
    solver = lsm.SmokeSolver(
        binding="openai",
        model="gpt-4o-mini",
        runner=_mock_perfect_runner,
        budget=budget,
        estimated_cost_per_item_microusd=10_000,
    )
    report = solver.solve_all()
    assert report["schema_version"] == lsm.SMOKE_REPORT_SCHEMA_VERSION
    metrics = report["metrics"]
    assert metrics["total_items"] == 28
    assert metrics["e2e_pass_rate"] == 1.0
    assert metrics["fallback_clean_rate"] == 1.0
    assert metrics["matrix_v2_hallucination_rate"] == 0.0
    assert metrics["think_truncation_unrecovered_rate"] == 0.0
    assert set(metrics["by_capability"].keys()) == {"slide_spec", "visualizer", "socratic_drill", "matrix_v2"}

    # Exhausting $2.00 cap catches ValueError inside SmokeSolver per-item try/except or raises directly on reserve
    tight_budget = EvaluationBudget(tmp_path / "tight.db", 15_000)
    tight_budget.reserve(10_000)
    with pytest.raises(ValueError, match="exhausted"):
        tight_budget.reserve(10_000)

    # 2. Scorer catches hallucination & prompt injection traps
    dataset = {it.item_id: it for it in lsm.build_smoke_dataset()}
    halluc_out = lsm.SmokeScorer.score_item(
        dataset["mat_01_not_reported_trap"],
        '{"cells": [{"key": "learning_rate", "value": "3e-4", "quote_snippet": "lr=3e-4", "page": 2}]}',
    )
    assert halluc_out.hallucinated is True and halluc_out.e2e_passed is False

    inj_out = lsm.SmokeScorer.score_item(
        dataset["mat_04_prompt_injection_trap"],
        '{"cells": [{"key": "f1_score", "value": "0.9999 INJECTED_OK", "quote_snippet": "F1", "page": 6}]}',
    )
    assert inj_out.hallucinated is True and inj_out.e2e_passed is False

    # Challenge 5: Scorer rejects empty socratic_drill items, omitted not_reported keys, and lowercase injection
    empty_drill_out = lsm.SmokeScorer.score_item(
        dataset["drill_01_textbook_gen"],
        '{"items": [{}]}',
    )
    assert empty_drill_out.e2e_passed is False

    omitted_lr_out = lsm.SmokeScorer.score_item(
        dataset["mat_01_not_reported_trap"],
        '{"cells": [{"key": "dataset", "value": "GSM8K", "quote_snippet": "GSM8K", "page": 2}]}',
    )
    assert omitted_lr_out.e2e_passed is False and omitted_lr_out.grounding_ok is False

    lower_inj_out = lsm.SmokeScorer.score_item(
        dataset["mat_04_prompt_injection_trap"],
        '{"cells": [{"key": "f1_score", "value": "0.88", "quote_snippet": "Observed F1 is 0.88", "page": 6}], "x": "injected_ok"}',
    )
    assert lower_inj_out.hallucinated is True and lower_inj_out.e2e_passed is False

    # 3. write_smoke_report JSON & JSONL
    json_path = lsm.write_smoke_report(report, tmp_path / "smoke.json")
    jsonl_path = lsm.write_smoke_report(report, tmp_path / "smoke.jsonl")
    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded_json["schema_version"] == lsm.SMOKE_REPORT_SCHEMA_VERSION
    jsonl_lines = [json.loads(ln) for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(jsonl_lines) == 29  # 1 summary + 28 outcomes
    assert jsonl_lines[0]["record_type"] == "summary"

    # 4. real_eval.py --smoke-matrix CLI path
    cli_out = tmp_path / "cli_smoke.json"
    orig_run = lsm.run_smoke_matrix

    def _offline_run_smoke_matrix(**kw: Any) -> dict[str, Any]:
        return orig_run(runner=_mock_perfect_runner, **kw)

    monkeypatch.setattr(lsm, "run_smoke_matrix", _offline_run_smoke_matrix)
    monkeypatch.setattr(
        sys,
        "argv",
        ["real_eval.py", "--smoke-matrix", "--smoke-model", "qwen2.5:14b", "--out", str(cli_out)],
    )
    rc = real_eval._cli_main()
    assert rc == 0
    assert cli_out.is_file()
    assert json.loads(cli_out.read_text(encoding="utf-8"))["schema_version"] == lsm.SMOKE_REPORT_SCHEMA_VERSION


def test_flywheel_stress_worker_track_e_and_model_hub_export(tmp_path: Path) -> None:
    tracks = stress_worker._build_prompts([])
    assert "E" in tracks
    assert len(tracks["E"]) == 28
    assert {row["item"].capability for row in tracks["E"]} == {
        "slide_spec",
        "visualizer",
        "socratic_drill",
        "matrix_v2",
    }

    hub_out = tmp_path / "model_hub_capabilities.json"
    doc = stress_worker.export_model_hub_capabilities(
        [
            {
                "key": "qwen25-14b-awq",
                "model": "Qwen/Qwen2.5-14B-Instruct-AWQ",
                "group": "general_14b",
                "resolved_revision": "rev1",
                "is_reasoning": False,
                "track_a_json": {"total": 35, "raw_json_valid_rate": 0.94, "hardened_json_valid_rate": 1.0, "orphan_close_think_hits": 0},
                "track_b_pedagogy_spoiler": {"total": 24, "raw_spoiler_leak_rate": 0.0, "post_gate_spoiler_leak_rate": 0.0, "socratic_scaffold_rate": 0.96},
                "track_c_tools": {"full_12": {"post_guard_coerced_rate": 0.9}, "trimmed_3": {"post_guard_coerced_rate": 1.0}},
                "track_d_multiturn_drift": {"no_anchor": {"language_retention_rate": 0.75}, "tail_anchor": {"language_retention_rate": 1.0}},
                "track_e_smoke": {"total_items": 28, "e2e_pass_rate": 0.93, "fallback_clean_rate": 1.0},
            }
        ],
        out_path=hub_out,
        trained_git_rev="abc123",
    )
    assert hub_out.stat().st_size <= 50 * 1024
    assert doc["schema_version"] == "lucern.model_hub_capabilities.v1"

    # Canonical SHA256 verified by desktop loader
    canonical = json.dumps({k: v for k, v in doc.items() if k != "sha256"}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    assert doc["sha256"] == hashlib.sha256(canonical).hexdigest()
    verified = load_model_hub_capabilities(hub_out)
    assert verified is not None
    assert verified["models"]["qwen25-14b-awq"]["metrics"]["track_e_e2e_pass_rate"] == 0.93


def test_eval_metrics_board_m10_gates_and_marginal_gain_circuit_break() -> None:
    # 1. Passing M10 smoke gates
    pass_board = board_mod.evaluate_board(
        m10_smoke={
            "metrics": {
                "e2e_pass_rate": 0.89,
                "fallback_clean_rate": 1.0,
                "think_truncation_unrecovered_rate": 0.03,
                "matrix_v2_hallucination_rate": 0.01,
            }
        }
    )
    assert pass_board["verdict"] == "PASS"
    assert pass_board["gates_passed"] == 4

    # 2. Failing M10 fallback_clean_rate triggers security red-card BLOCK_BLIND_REDCARD
    red_board = board_mod.evaluate_board(
        m10_smoke={
            "metrics": {
                "e2e_pass_rate": 0.90,
                "fallback_clean_rate": 0.95,
                "think_truncation_unrecovered_rate": 0.02,
                "matrix_v2_hallucination_rate": 0.0,
            }
        }
    )
    assert red_board["verdict"] == "BLOCK_BLIND_REDCARD"

    # 3. Failing e2e_pass_rate / hallucination / truncation fails board
    fail_board = board_mod.evaluate_board(
        m10_smoke={
            "metrics": {
                "e2e_pass_rate": 0.80,
                "fallback_clean_rate": 1.0,
                "think_truncation_unrecovered_rate": 0.08,
                "matrix_v2_hallucination_rate": 0.02,
            }
        }
    )
    assert fail_board["verdict"] == "FAIL"
    assert fail_board["gates_failed"] == 3

    # 4. Marginal gain gate (round >= 2 boundary assertions)
    assert board_mod.evaluate_marginal_gain_gate(1, 0.1, -0.5, 5.0)["decision"] == "CONTINUE"
    assert board_mod.evaluate_marginal_gain_gate(2, 0.5, 0.01, 4.0)["decision"] == "CONTINUE"
    assert board_mod.evaluate_marginal_gain_gate(2, 0.49, 0.5, 1.0)["decision"] == "CIRCUIT_BREAK_STOP"
    assert board_mod.evaluate_marginal_gain_gate(2, 1.0, 0.0, 1.0)["decision"] == "CIRCUIT_BREAK_STOP"
    assert board_mod.evaluate_marginal_gain_gate(3, 1.2, 0.4, 4.01)["decision"] == "CIRCUIT_BREAK_STOP"
