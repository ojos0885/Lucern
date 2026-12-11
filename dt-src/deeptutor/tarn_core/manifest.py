"""TARN Core architectural manifest & upstream-isolation boundary specification.

This registry explicitly declares every proprietary TARN learning-science module
that must remain decoupled from upstream ``HKUDS/DeepTutor`` infrastructure and
free of back-imports into ``deeptutor.api``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CoreDomainSpec:
    domain: str
    purpose: str
    modules: tuple[str, ...]


TARN_CORE_DOMAINS: tuple[CoreDomainSpec, ...] = (
    CoreDomainSpec(
        domain="memory",
        purpose="FSRS-6 21-weight DSR memory scheduling, zero-PyTorch personal optimizer, unified LearnerCognitionSnapshot, Anki V3 dual-pool daily sessions, and forgetting-aware BKT/KC modeling.",
        modules=(
            "deeptutor.services.practice.scheduler",
            "deeptutor.services.practice.fsrs_optimizer_local",
            "deeptutor.services.practice.daily_session",
            "deeptutor.services.practice.learner_model",
            "deeptutor.services.practice.retention_engine",
            "deeptutor.learning.scheduler",
            "deeptutor.tarn_core.cognition",
        ),
    ),
    CoreDomainSpec(
        domain="pedagogy",
        purpose="Streaming anti-spoiler guardrails, try-first episode boundaries, closed-loop micro-checks/remediation, and worked-example encoding ladders.",
        modules=(
            "deeptutor.services.practice.tutor_guard",
            "deeptutor.services.practice.closed_loop_engine",
            "deeptutor.services.practice.encoding_ladder",
            "deeptutor.services.practice.hints",
            "deeptutor.services.practice.feedback_engine",
        ),
    ),
    CoreDomainSpec(
        domain="verification",
        purpose="6-layer deterministic grading (Math-Verify/SymPy, ProcessBench step checks, Python sandbox), SAQUET card quality, misconceptions, and chapter boss checkpoints.",
        modules=(
            "deeptutor.services.practice.grading",
            "deeptutor.services.practice.math_verifier",
            "deeptutor.services.practice.step_verifier",
            "deeptutor.services.practice.code_sandbox",
            "deeptutor.services.practice.card_quality",
            "deeptutor.services.practice.misconceptions",
            "deeptutor.services.practice.chapter_checkpoint",
        ),
    ),
    CoreDomainSpec(
        domain="harvest",
        purpose="PDF TOC spine extraction, CJK FTS5 & epistemic margin-note recall, PDF formula distortion self-healing, lazy VLM OCR, windowed question harvesting, 3-tier vision bridge, reading concept maps, study packs, ecosystem sync, and Pocket companion.",
        modules=(
            "deeptutor.services.practice.question_harvester",
            "deeptutor.services.llm.vision_bridge",
            "deeptutor.reading.concept_map",
            "deeptutor.reading.fts_index",
            "deeptutor.reading.formula_repair",
            "deeptutor.reading.vision_ocr",
            "deeptutor.services.practice.study_packs",
            "deeptutor.services.practice.sample_packs",
            "deeptutor.services.practice.curated_packs",
            "deeptutor.services.practice.ecosystem_sync",
            "deeptutor.services.practice.exporter",
            "deeptutor.services.practice.importing",
            "deeptutor.services.practice.pocket_server",
            "deeptutor.services.practice.webdav_sync",
            "deeptutor.services.practice.due_reminders",
            "deeptutor.services.practice.background_scheduler",
            "deeptutor.video_learning.lecture_workbench",
        ),
    ),
)

TARN_CORE_MODULES: tuple[str, ...] = tuple(
    mod for spec in TARN_CORE_DOMAINS for mod in spec.modules
)

__all__ = ["CoreDomainSpec", "TARN_CORE_DOMAINS", "TARN_CORE_MODULES"]
