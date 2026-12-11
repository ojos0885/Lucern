"""TARN Core — Decoupled Learning-Science Kernel Boundary.

All proprietary TARN learning-science capabilities (FSRS-5 DSR memory scheduling,
forgetting-aware BKT/KC modeling, streaming anti-spoiler pedagogy guardrails,
6-layer deterministic verification, and grounded PDF/video harvesting) are
exposed through this package to stay cleanly isolated from upstream
``HKUDS/DeepTutor`` infrastructure and ``deeptutor.api`` adapters.
"""

from importlib import import_module

from . import cognition
from .cognition import LearnerCognitionSnapshot, build_learner_cognition_snapshot
from .manifest import TARN_CORE_DOMAINS, TARN_CORE_MODULES, CoreDomainSpec

__all__ = [
    "CoreDomainSpec",
    "LearnerCognitionSnapshot",
    "TARN_CORE_DOMAINS",
    "TARN_CORE_MODULES",
    "build_learner_cognition_snapshot",
    "cognition",
    "harvest",
    "memory",
    "pedagogy",
    "verification",
]


def __getattr__(name: str):
    if name in {"harvest", "memory", "pedagogy", "verification"}:
        return import_module(f".{name}", __name__)
    raise AttributeError(name)
