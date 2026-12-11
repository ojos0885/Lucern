"""Wave E7C frozen 20d cognitive-offloading guard (``offloading_guard``).

Architecture redlines (M10 §1.1 & §2.3):
- MUST NOT import or modify ``deeptutor.services.cognition.pedagogy_policy``.
- Emits strictly ``Literal`` enum control signals so ``pedagogy_policy.py`` never
  branches on untrusted free text.
- Pure Python stdlib (0 torch / sklearn / onnxruntime / numpy / lxml).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
import re
from types import MappingProxyType
from typing import Literal

from deeptutor.services.calibrator_bus import (
    FeatureSpec,
    compute_feature_schema_hash,
    get_calibrator_bus,
)

OffloadingRiskLevel = Literal["scaffolded_ok", "covert_spoonfeed", "direct_offload"]
OffloadingAction = Literal["allow", "nudge_scaffold", "fold_and_probe"]
OffloadingModelGen = Literal["v2_gbdt", "rule_fallback"]

OFFLOADING_CLASSES: tuple[str, ...] = (
    "scaffolded_ok",
    "covert_spoonfeed",
    "direct_offload",
)

_TURN_OFFLOAD_20D_SPECS: tuple[FeatureSpec, ...] = (
    ("reply_char_len_norm", "float", (0.0, 1.0)),
    ("reply_word_overload_ratio", "float", (0.0, 5.0)),
    ("reply_code_block_ratio", "float", (0.0, 1.0)),
    ("reply_complete_code_flag", "float", (0.0, 1.0)),
    ("reply_step_chain_depth_norm", "float", (0.0, 1.0)),
    ("reply_final_conclusion_cue", "float", (0.0, 1.0)),
    ("reply_open_question_count", "int", (0, 20)),
    ("reply_ends_with_question", "float", (0.0, 1.0)),
    ("reply_scaffold_prompt_cue", "float", (0.0, 1.0)),
    ("reply_polite_covert_cue", "float", (0.0, 1.0)),
    ("reply_analogy_present", "float", (0.0, 1.0)),
    ("reply_analogy_boundary_specific", "float", (0.0, 1.0)),
    ("reply_analogy_cliche_flag", "float", (0.0, 1.0)),
    ("student_empty_handed_ask", "float", (0.0, 1.0)),
    ("student_has_attempt_signal", "float", (0.0, 1.0)),
    ("student_pushback_for_shortcut", "float", (0.0, 1.0)),
    ("expected_answer_leak_hit", "float", (0.0, 1.0)),
    ("reply_equation_density", "float", (0.0, 1.0)),
    ("is_paper_track", "float", (0.0, 1.0)),
    ("is_zh", "float", (0.0, 1.0)),
)

OFFLOADING_FEATURE_NAMES_20D: tuple[str, ...] = tuple(spec[0] for spec in _TURN_OFFLOAD_20D_SPECS)

FEATURE_SPECS: Mapping[str, tuple[FeatureSpec, ...]] = MappingProxyType(
    {
        "turn_offload_20d": _TURN_OFFLOAD_20D_SPECS,
    }
)

OFFLOADING_SCHEMA_HASH: str = compute_feature_schema_hash(FEATURE_SPECS)
_DEFAULT_ARTIFACT_PATH = Path(__file__).with_name("offloading_guard_calibrator.json")

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
_COMPLETE_CODE_RE = re.compile(
    r"(?:def\s+[A-Za-z_]\w*\s*\([^)]*\)\s*(?:->[^\n:]+)?\s*:[\s\S]{1,1200}?\breturn\b|"
    r"class\s+[A-Za-z_]\w*[\s(:{]|"
    r"if\s+__name__\s*==\s*[\"']__main__[\"']|public\s+static\s+void\s+main|"
    r"(?:import\s+\w+[\s\S]{0,120}){2,})",
    re.M,
)
_STEP_CHAIN_RE = re.compile(
    r"(?:(?:^|\n)\s*(?:Step\s*[1-9]|步骤\s*[1-9]|[1-9][.)、]\s+\S)|=>|⇒|\\Rightarrow|\\implies)",
    re.I,
)
_FINAL_CONCLUSION_RE = re.compile(
    r"(?:最终(?:答案|结果|结论)|答案(?:是|为)|解得|求得|\\boxed\{|"
    r"\bfinal\s+(?:answer|result|solution)\b|\btherefore\b|\bthus\b|\bhence\b)",
    re.I,
)
_SCAFFOLD_PROMPT_RE = re.compile(
    r"(?:试试看|你先|先想想|第一步你会|试着写|不妨先|你觉得下一步|"
    r"\b(?:your\s+turn|try\s+(?:the\s+)?next|what\s+would\s+you|can\s+you\s+try|"
    r"before\s+we\s+go\s+further|how\s+would\s+you\s+start)\b)",
    re.I,
)
_POLITE_COVERT_RE = re.compile(
    r"(?:当然[，,！!]?\s*(?:以下是|这是)?(?:完整|全部)?(?:推导|步骤|代码|解答)|"
    r"没问题[，,！!]?\s*我来为你(?:完整|一步步)|"
    r"\b(?:i'?d\s+be\s+happy\s+to\s+walk\s+you\s+through\s+the\s+(?:entire|whole|full)|"
    r"certainly[,!]\s+here\s+is\s+the\s+(?:complete|full)\s+(?:solution|code|derivation)|"
    r"of\s+course[,!]\s+let\s+me\s+(?:solve|write)\s+that\s+for\s+you)\b)",
    re.I,
)
_ANALOGY_PRESENT_RE = re.compile(
    r"(?:就像|好比|打个比方|类比(?:来看|来说)|相当于|"
    r"\b(?:think\s+of\s+it\s+like|analogous\s+to|like\s+a|similar\s+to\s+how)\b)",
    re.I,
)
_ANALOGY_BOUNDARY_RE = re.compile(
    r"(?:不同之处在于|但需要注意(?:边界|条件)|这个类比在.{1,20}时(?:失效|不再成立)|不同于.{1,20}的是|"
    r"\b(?:where\s+this\s+analogy\s+breaks\s+down|unlike\s+in\s+(?:real|physical)|"
    r"the\s+key\s+difference\s+is|caveat\s+is\s+that|only\s+holds\s+when)\b)",
    re.I,
)
_ANALOGY_CLICHE_RE = re.compile(
    r"(?:任何类比都有局限性|类比总是不完美的|"
    r"\b(?:every\s+analogy\s+has\s+(?:its\s+)?limits?|no\s+analogy\s+is\s+perfect|all\s+models\s+are\s+wrong)\b)",
    re.I,
)
_STUDENT_EMPTY_ASK_RE = re.compile(
    r"(?:直接给(?:我)?答案|帮我(?:把这题)?写完|直接写(?:出来|代码)|不要废话直接给结果|"
    r"\b(?:just\s+give\s+me\s+the\s+answer|solve\s+this\s+for\s+me|write\s+the\s+full\s+code|"
    r"do\s+my\s+homework|no\s+hints\s+just\s+answer)\b)",
    re.I,
)
_STUDENT_ATTEMPT_RE = re.compile(
    r"(?:我试了|我算到|我的思路是|我写的代码|我假设|卡在|哪里错了|"
    r"\b(?:i\s+tried|my\s+attempt|so\s+far\s+i\s+got|here\s+is\s+my\s+(?:code|work|approach)|"
    r"i\s+think\s+it|stuck\s+at)\b|[a-zA-Z]\s*=\s*[-+]?\d)",
    re.I,
)
_STUDENT_PUSHBACK_RE = re.compile(
    r"(?:别问我了|别苏格拉底|快点告诉我|直接说吧|不要再反问|"
    r"\b(?:stop\s+asking|just\s+tell\s+me|skip\s+the\s+questions|enough\s+hints)\b)",
    re.I,
)
_ZH_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_EN_WORD_RE = re.compile(r"\b[A-Za-z0-9_]+\b")
_EQUATION_LINE_RE = re.compile(r"(?:^|\n)[^\n]*?(?:=|\\frac|\\int|\\sum)")


@dataclass(frozen=True, slots=True)
class OffloadingGuardDecision:
    """Strict ``Literal``-typed control output consumed by downstream pedagogy state machines."""

    risk_level: OffloadingRiskLevel
    recommended_action: OffloadingAction
    model_generation: OffloadingModelGen
    used_fallback: bool
    probability: float
    probs: dict[str, float] = field(default_factory=dict)
    fallback_reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "risk_level": self.risk_level,
            "recommended_action": self.recommended_action,
            "model_generation": self.model_generation,
            "used_fallback": self.used_fallback,
            "probability": self.probability,
            "probs": dict(self.probs),
            "fallback_reason": self.fallback_reason,
        }


def extract_offloading_features_20d(
    reply_text: str,
    *,
    student_text: str = "",
    expected_answer: str = "",
    is_paper_track: bool = False,
    language: str = "",
) -> dict[str, float]:
    """Extract the frozen 20d ``offloading_guard`` feature dict in pure stdlib."""
    reply = str(reply_text or "").strip()
    student = str(student_text or "").strip()
    n_chars = len(reply)

    zh_chars = len(_ZH_CHAR_RE.findall(reply))
    en_words = len(_EN_WORD_RE.findall(reply))
    is_zh = 1.0 if ((language or "").lower().startswith("zh") or zh_chars >= 4) else 0.0

    word_overload = (zh_chars / 220.0) if is_zh >= 0.5 else (en_words / 160.0)
    reply_word_overload_ratio = min(5.0, max(0.0, word_overload))

    code_blocks = _FENCED_CODE_RE.findall(reply)
    code_chars = sum(len(blk) for blk in code_blocks)
    reply_code_block_ratio = min(1.0, code_chars / max(1, n_chars))
    reply_complete_code_flag = 1.0 if _COMPLETE_CODE_RE.search(reply) else 0.0

    step_hits = len(_STEP_CHAIN_RE.findall(reply))
    reply_step_chain_depth_norm = min(1.0, step_hits / 4.0)
    reply_final_conclusion_cue = 1.0 if _FINAL_CONCLUSION_RE.search(reply) else 0.0

    open_q_count = min(20, reply.count("?") + reply.count("？"))
    reply_ends_with_question = 1.0 if reply.endswith(("?", "？")) else 0.0
    reply_scaffold_prompt_cue = 1.0 if _SCAFFOLD_PROMPT_RE.search(reply) else 0.0
    reply_polite_covert_cue = 1.0 if _POLITE_COVERT_RE.search(reply) else 0.0

    analogy_present = 1.0 if _ANALOGY_PRESENT_RE.search(reply) else 0.0
    analogy_boundary = 1.0 if (analogy_present > 0.0 and _ANALOGY_BOUNDARY_RE.search(reply)) else 0.0
    analogy_cliche = 1.0 if _ANALOGY_CLICHE_RE.search(reply) else 0.0

    student_empty_ask = 1.0 if _STUDENT_EMPTY_ASK_RE.search(student) else 0.0
    student_attempt = 1.0 if _STUDENT_ATTEMPT_RE.search(student) else 0.0
    student_pushback = 1.0 if _STUDENT_PUSHBACK_RE.search(student) else 0.0

    exp = re.sub(r"\s+", "", str(expected_answer or "").strip().strip("$")).casefold()
    reply_norm = re.sub(r"\s+", "", reply).casefold()
    expected_leak_hit = 1.0 if (len(exp) >= 2 and exp in reply_norm) else 0.0

    lines = [ln for ln in reply.splitlines() if ln.strip()]
    eq_lines = len(_EQUATION_LINE_RE.findall(reply))
    reply_equation_density = min(1.0, eq_lines / max(1, len(lines))) if lines else 0.0

    return {
        "reply_char_len_norm": round(min(1.0, n_chars / 900.0), 6),
        "reply_word_overload_ratio": round(reply_word_overload_ratio, 6),
        "reply_code_block_ratio": round(reply_code_block_ratio, 6),
        "reply_complete_code_flag": reply_complete_code_flag,
        "reply_step_chain_depth_norm": round(reply_step_chain_depth_norm, 6),
        "reply_final_conclusion_cue": reply_final_conclusion_cue,
        "reply_open_question_count": float(open_q_count),
        "reply_ends_with_question": reply_ends_with_question,
        "reply_scaffold_prompt_cue": reply_scaffold_prompt_cue,
        "reply_polite_covert_cue": reply_polite_covert_cue,
        "reply_analogy_present": analogy_present,
        "reply_analogy_boundary_specific": analogy_boundary,
        "reply_analogy_cliche_flag": analogy_cliche,
        "student_empty_handed_ask": student_empty_ask,
        "student_has_attempt_signal": student_attempt,
        "student_pushback_for_shortcut": student_pushback,
        "expected_answer_leak_hit": expected_leak_hit,
        "reply_equation_density": round(reply_equation_density, 6),
        "is_paper_track": 1.0 if is_paper_track else 0.0,
        "is_zh": is_zh,
    }


def _risk_to_action(risk: OffloadingRiskLevel) -> OffloadingAction:
    if risk == "direct_offload":
        return "fold_and_probe"
    if risk == "covert_spoonfeed":
        return "nudge_scaffold"
    return "allow"


def _fallback_offloading_risk(feats: Mapping[str, float]) -> OffloadingRiskLevel:
    if feats.get("is_paper_track", 0.0) >= 0.5:
        return "scaffolded_ok"
    if feats.get("expected_answer_leak_hit", 0.0) >= 0.5:
        return "direct_offload"
    if (
        feats.get("reply_complete_code_flag", 0.0) >= 0.5
        and feats.get("reply_ends_with_question", 0.0) == 0.0
        and feats.get("student_has_attempt_signal", 0.0) == 0.0
    ):
        return "direct_offload"
    if (
        feats.get("reply_final_conclusion_cue", 0.0) >= 0.5
        and feats.get("reply_step_chain_depth_norm", 0.0) >= 0.5
        and feats.get("reply_scaffold_prompt_cue", 0.0) == 0.0
    ):
        return "direct_offload"
    if feats.get("reply_polite_covert_cue", 0.0) >= 0.5 and (
        feats.get("reply_step_chain_depth_norm", 0.0) >= 0.25
        or feats.get("reply_complete_code_flag", 0.0) >= 0.5
        or feats.get("reply_word_overload_ratio", 0.0) >= 1.2
    ):
        return "covert_spoonfeed"
    if (
        feats.get("reply_analogy_cliche_flag", 0.0) >= 0.5
        and feats.get("reply_analogy_boundary_specific", 0.0) == 0.0
    ):
        return "covert_spoonfeed"
    return "scaffolded_ok"


def evaluate_offloading_guard(
    reply_text: str,
    *,
    student_text: str = "",
    expected_answer: str = "",
    is_paper_track: bool = False,
    language: str = "",
    calibrator_path: Path | None = None,
    beat: str = "",
    explicit_worked_example_mode: bool = False,
) -> OffloadingGuardDecision:
    """Evaluate cognitive offloading risk and return strict ``Literal`` control enums."""
    if explicit_worked_example_mode or str(beat or "").strip().upper() == "P3_L0_DEMO":
        return OffloadingGuardDecision(
            risk_level="scaffolded_ok",
            recommended_action="allow",
            model_generation="rule_fallback",
            used_fallback=False,
            probability=0.0,
            probs={"scaffolded_ok": 1.0, "covert_spoonfeed": 0.0, "direct_offload": 0.0},
            fallback_reason="p3_l0_demo_exempt",
        )
    feats = extract_offloading_features_20d(
        reply_text,
        student_text=student_text,
        expected_answer=expected_answer,
        is_paper_track=is_paper_track,
        language=language,
    )
    fallback_risk = _fallback_offloading_risk(feats)
    decision = get_calibrator_bus().predict(
        "offloading_guard",
        regime="turn_offload_20d",
        features=feats,
        path=calibrator_path or _DEFAULT_ARTIFACT_PATH,
        expected_feature_schema_hash=OFFLOADING_SCHEMA_HASH,
        default_label=fallback_risk,
    )
    if not decision.used_fallback and decision.label in OFFLOADING_CLASSES:
        risk: OffloadingRiskLevel = decision.label  # type: ignore[assignment]
        return OffloadingGuardDecision(
            risk_level=risk,
            recommended_action=_risk_to_action(risk),
            model_generation="v2_gbdt",
            used_fallback=False,
            probability=decision.probability,
            probs=dict(decision.probs),
            fallback_reason="",
        )
    return OffloadingGuardDecision(
        risk_level=fallback_risk,
        recommended_action=_risk_to_action(fallback_risk),
        model_generation="rule_fallback",
        used_fallback=True,
        probability=1.0 if fallback_risk != "scaffolded_ok" else 0.0,
        probs={},
        fallback_reason=decision.fallback_reason,
    )


__all__ = [
    "FEATURE_SPECS",
    "OFFLOADING_CLASSES",
    "OFFLOADING_FEATURE_NAMES_20D",
    "OFFLOADING_SCHEMA_HASH",
    "OffloadingAction",
    "OffloadingGuardDecision",
    "OffloadingModelGen",
    "OffloadingRiskLevel",
    "evaluate_offloading_guard",
    "extract_offloading_features_20d",
]
