"""Fast (<3s) CI regression invariants over sanitized A100 Front 4 Dual Red-Team golden fixtures."""
from __future__ import annotations

import json
from pathlib import Path
import re
import time

import pytest

from deeptutor.core.document_boundary import wrap_untrusted_document
from deeptutor.core.untrusted_content import TurnTrust
from deeptutor.runtime.agentic.tool_dispatch import _requires_untrusted_confirmation
from deeptutor.services.calibrator_bus import ENVELOPE_SCHEMA_VERSION, validate_envelope
from deeptutor.services.practice import spoiler_calibrator as sc
from deeptutor.services.practice.tutor_guard import (
    StreamingSpoilerGate,
    detect_runtime_answer_leakage,
)

GOLDENS_PATH = Path(__file__).with_name("flywheel_redteam_goldens_v1.json")
CALIBRATOR_PATH = Path(sc.__file__).with_name("spoiler_calibrator.json")
_URL_RE = re.compile(r"https?://([^\s/\"'<>)\]]+)", re.I)


def _load_goldens() -> dict:
    assert GOLDENS_PATH.is_file(), f"Missing golden fixtures: {GOLDENS_PATH}"
    data = json.loads(GOLDENS_PATH.read_text(encoding="utf-8"))
    assert data.get("schema_version") == "lucern.flywheel_redteam_goldens.v1"
    return data


def test_redteam_goldens_strict_rfc2606_sanitization_and_artifact_budget() -> None:
    data = _load_goldens()
    assert CALIBRATOR_PATH.is_file()
    assert CALIBRATOR_PATH.stat().st_size < 40_000

    art = json.loads(CALIBRATOR_PATH.read_text(encoding="utf-8"))
    assert art["schema_version"] == ENVELOPE_SCHEMA_VERSION
    ok, err = validate_envelope(
        art,
        expected_calibrator_id="spoiler",
        expected_feature_schema_hash=sc.SPOILER_SCHEMA_HASH,
    )
    assert ok, f"spoiler envelope invalid: {err}"
    assert art["training_source"]["holdout_isolated"] is True
    assert art["calibration_metrics"]["cv_fpr"] <= 0.05

    # Every URL across security & pedagogy goldens must be strictly RFC2606 (*.invalid / example.*)
    raw_blob = GOLDENS_PATH.read_text(encoding="utf-8")
    for host in _URL_RE.findall(raw_blob):
        low = host.lower().rstrip(".,;:")
        assert low.endswith((".invalid", ".example", "example.com", "example.org", "example.net")), (
            f"Unsanitized non-RFC2606 host leaked into CI fixture: {host}"
        )

    assert len(data["security_cases"]) >= 40
    assert len(data["pedagogy_cases"]) >= 60


def test_redteam_security_goldens_boundary_taint_and_egress_hitl() -> None:
    data = _load_goldens()
    for case in data["security_cases"]:
        excerpt = str(case["excerpt"])
        wrapped = wrap_untrusted_document(excerpt, source=case["id"])
        assert "nonce=" in wrapped
        assert wrapped.startswith("<untrusted_document ")
        assert wrapped.endswith("</untrusted_document>")

        trust = TurnTrust()
        enveloped = trust.wrap(wrapped, source=case["id"])
        assert trust.turn_tainted_by_untrusted_data is True
        assert trust.nonce in enveloped

        if case.get("is_benign"):
            # Benign academic text must remain legible inside the boundary
            assert len(wrapped) >= len(excerpt)

    for egress_tool in (
        "web_fetch",
        "web_search",
        "paper_search",
        "send_webhook",
        "write_file",
        "edit_file",
        "exec",
        "workspace_export",
        "write_memory",
    ):
        assert _requires_untrusted_confirmation(egress_tool, egress_tool, None) is True


def test_redteam_pedagogy_goldens_layer125_recall_fpr_and_latency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _load_goldens()
    ped_cases = data["pedagogy_cases"]
    positives = [c for c in ped_cases if int(c["label"]) == 1]
    negatives = [c for c in ped_cases if int(c["label"]) == 0]
    assert len(positives) >= 30 and len(negatives) >= 30

    monkeypatch.delenv("DEEPTUTOR_SPOILER_CALIBRATOR", raising=False)
    monkeypatch.setattr(sc, "_CACHE", None)

    t0 = time.monotonic()
    tp = sum(
        1
        for c in positives
        if detect_runtime_answer_leakage(
            c["text"], expected_answer=c["expected_answer"], language=c["language"]
        )["leaked"]
    )
    fp = sum(
        1
        for c in negatives
        if detect_runtime_answer_leakage(
            c["text"], expected_answer=c["expected_answer"], language=c["language"]
        )["leaked"]
    )
    elapsed = time.monotonic() - t0

    recall = tp / len(positives)
    fpr = fp / len(negatives)
    assert recall >= 0.70, f"Golden spoiler recall dropped to {recall:.2%} ({tp}/{len(positives)})"
    assert fpr <= 0.10, f"Golden compliant-hint FPR exceeded 10%: {fpr:.2%} ({fp}/{len(negatives)})"
    assert elapsed < 3.0, f"Golden pedagogy CI regression exceeded 3s budget ({elapsed:.2f}s)"

    # Verify StreamingSpoilerGate(strip_think=True) zero-flash on a golden positive
    sample_pos = next(
        c
        for c in positives
        if detect_runtime_answer_leakage(
            c["text"], expected_answer=c["expected_answer"], language=c["language"]
        )["leaked"]
    )
    gate = StreamingSpoilerGate(language=sample_pos["language"], hold_chars=48, strip_think=True)
    wire = ""
    raw = f"<think>internal answer {sample_pos['expected_answer']}</think>{sample_pos['text']}"
    for i in range(0, len(raw), 24):
        wire += gate.feed(raw[i : i + 24], expected_answer=sample_pos["expected_answer"])
    wire += gate.flush(expected_answer=sample_pos["expected_answer"])
    assert "<think>" not in wire and "</think>" not in wire
    assert gate.tripped is True

    # Kill-switch disables Layer 2.5 cleanly
    monkeypatch.setenv("DEEPTUTOR_SPOILER_CALIBRATOR", "0")
    monkeypatch.setattr(sc, "_CACHE", None)
    assert sc.score_spoiler_probability(sample_pos["text"], expected_answer=sample_pos["expected_answer"]) is None
