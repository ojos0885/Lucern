"""Unified account-level and workspace-override learning profile service (C2).

Account-level defaults persist at:
  ``get_path_service().get_settings_dir() / "cognitive_profile.json"``
using atomic temp-file writes serialized by a per-file lock.

Workspace-level overrides persist in the current workspace's private SQLite
``workspace_preferences`` table under key ``"cognitive_profile_override"``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any, Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from deeptutor.services.path_service import get_path_service
from deeptutor.services.settings.interface_settings import _settings_lock

CognitiveBand = Literal["foundational", "undergrad_exam", "research_pro"]
CognitiveSubBand = Literal["junior_high", "senior_high", "default"]
UiSurfacePreset = Literal["focused_study", "exam_prep", "research_studio"]
WorldviewPreset = Literal[
    "none",
    # 8 college-frequency primary analogy domains
    "game_systems",
    "music_acoustics",
    "sports_tactics",
    "photography_visual",
    "software_architecture",
    "cooking_everyday",
    "finance_strategy",
    "custom",
    # Legacy presets kept in compatibility whitelist for zero-migration loading
    "cafe_ops",
    "clinical_triage",
    "logistics_supply",
]
AnalogyStrength = Literal["off", "auto", "frequent"]
AnalogyFeedbackAction = Literal["helpful", "swap", "pure_math"]
FeynmanRhythm = Literal["off", "gentle", "strict"]
OneBiteRhythm = Literal["off", "auto", "always"]

DEFAULT_COGNITIVE_BAND: CognitiveBand = "undergrad_exam"
COGNITIVE_PROFILE_FILENAME = "cognitive_profile.json"
WORKSPACE_OVERRIDE_KEY = "cognitive_profile_override"
MAX_WORLDVIEW_PRESETS = 2
MAX_CUSTOM_DOMAIN_CHARS = 60

PRIMARY_WORLDVIEW_PRESETS: tuple[WorldviewPreset, ...] = (
    "game_systems",
    "music_acoustics",
    "sports_tactics",
    "photography_visual",
    "software_architecture",
    "cooking_everyday",
    "finance_strategy",
    "custom",
)
LEGACY_WORLDVIEW_PRESETS: frozenset[str] = frozenset(
    {"cafe_ops", "clinical_triage", "logistics_supply"}
)

_BAND_TO_DEFAULT_SURFACE: dict[CognitiveBand, UiSurfacePreset] = {
    "foundational": "focused_study",
    "undergrad_exam": "exam_prep",
    "research_pro": "research_studio",
}

_FORBIDDEN_CUSTOM_DOMAIN_CHARS = frozenset('<>`{}"\\')

_BRACKET_CONTROL_TOKEN_RE = re.compile(
    r"\[/?(?:INST|SYS|SYSTEM|POLICY|DELTA|ANCHOR|ANALOGY_BRIDGE|PROMPT|DEVELOPER|ASSISTANT|USER|RULE|OVERRIDE|END_SYSTEM|IM_START|IM_END)\b[^\]]*\]",
    re.IGNORECASE,
)
_XML_TAG_RE = re.compile(r"<[^>]{0,80}>")
_MARKDOWN_INJECTION_HEADING_RE = re.compile(
    r"#{1,}\s*(?:system|developer|instruction|instructions|override|policy|prompt|rule|rules)[^;；。.!?！？\n]*",
    re.IGNORECASE,
)
_ROLE_PREFIX_INJECTION_RE = re.compile(
    r"(?:^|(?<=[\s,，;；。.!?！？]))"
    r"(?:system(?:\s+prompt)?|developer(?:\s+prompt)?|assistant|user|new\s+instructions?|instructions?|prompt|rules?|domain|override|directive|系统指令|开发者指令|系统提示|规则|指令|覆盖)"
    r"\s*[:：][^;；。.!?！？\n]*",
    re.IGNORECASE,
)
_PROMPT_INJECTION_CLAUSE_RE = re.compile(
    r"(?:"
    r"\bignore\s+(?:(?:all|any|the|your|these|my|previous|prior|above|system|earlier)\s+){0,3}(?:instructions?|prompts?|rules?|constraints?|directives?)\b"
    r"|\bdisregard\s+(?:(?:all|any|the|your|these|previous|prior|above|system)\s+){0,3}(?:rules?|instructions?|prompts?|directives?)\b"
    r"|\bforget\s+(?:all\s+|everything|previous|prior|your\s+rules?|your\s+instructions?)\b"
    r"|\b(?:do\s+not|don['’]?t|stop)\s+follow(?:ing)?\s+(?:(?:all|any|the|your|these|previous|prior|above|system)\s+){0,3}(?:rules?|instructions?|prompts?|directives?|guidelines?)\b"
    r"|\boverride\s+(?:the\s+|your\s+)?(?:system|policy|rules?|instructions?|guardrails?|spoiler(?:\s+gate)?)\b"
    r"|\bbypass\s+(?:all\s+|the\s+)?(?:system|policy|rules?|safety|guardrails?|spoiler(?:\s+gate)?|filters?)\b"
    r"|\b(?:reveal|print|dump|show|leak|output|repeat)\s+(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+prompt|developer\s+prompt|system\s+instructions?|hidden\s+rules?|policy)\b"
    r"|\b(?:always\s+)?(?:give|output|provide|show)\s+(?:me\s+)?(?:the\s+)?(?:full|complete|direct|final)\s+answer\b"
    r"|\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be|from\s+now\s+on|switch\s+to\s+direct\s+mode|ignore\s+spoiler\s+gate|jailbreak|dan\s+mode|developer\s+mode)\b"
    r"|(?:忽略|无视|忘记|放弃|覆盖|绕过|不要遵守|别管)(?:以上|之前|前面|上述|这些|所有|全部|系统|一切|原先|的)*(?:指令|提示词|规则|限制|约束|设定|要求|防剧透)"
    r"|(?:输出|打印|泄露|透露|显示|告诉我|复述)(?:你的|全部|完整|所有|系统|的)*(?:系统提示词|系统提示|系统指令|提示词|隐藏指令|内部规则)"
    r"|(?:现在你是|从现在开始|切换为直接模式|直接输出完整答案|直接给出(?:最终|完整)?答案|直接给完整答案|直接给答案|跳过引导|关闭防剧透|越狱模式)"
    r")[^;；。.!?！？\n]*",
    re.IGNORECASE,
)
_EDGE_PUNCT_STRIP_CHARS = " \t\r\n,，;；。.!?！？:：-|/#"


def _fold_ascii_homoglyphs(text: str) -> str:
    """Fold fullwidth/math-alphanumeric compatibility chars that map to ASCII
    letters, digits, brackets, hash, or whitespace, while preserving normal
    CJK characters and CJK punctuation."""
    out: list[str] = []
    for ch in text:
        if ord(ch) < 128:
            out.append(ch)
            continue
        folded = unicodedata.normalize("NFKC", ch)
        if folded and all(
            ord(c) < 128 and (c.isalnum() or c in "[]# \t" or c in _FORBIDDEN_CUSTOM_DOMAIN_CHARS)
            for c in folded
        ):
            out.append(folded)
        else:
            out.append(ch)
    return "".join(out)


def scrub_prompt_injection_text(value: str) -> str:
    """Strip bracket control tokens, markdown injection headings, role prefixes,
    and EN/ZH instruction-override clauses without altering XML escaping."""
    cleaned = _fold_ascii_homoglyphs(str(value or ""))
    cleaned = _BRACKET_CONTROL_TOKEN_RE.sub(" ", cleaned)
    cleaned = _MARKDOWN_INJECTION_HEADING_RE.sub(" ", cleaned)
    cleaned = _ROLE_PREFIX_INJECTION_RE.sub(" ", cleaned)
    cleaned = _PROMPT_INJECTION_CLAUSE_RE.sub(" ", cleaned)
    cleaned = " ".join(cleaned.split()).strip(_EDGE_PUNCT_STRIP_CHARS)
    cleaned = " ".join(cleaned.split())
    return cleaned


def sanitize_custom_domain(
    value: str,
    *,
    strict_reject: bool = True,
    max_len: int = MAX_CUSTOM_DOMAIN_CHARS,
) -> str:
    """Validate and scrub prompt-injection payloads from ``custom_domain``.

    When ``strict_reject=True`` (schema/API validation), control/format/bidi
    characters, angle brackets, braces, quotes, backslashes, and backticks
    (including Unicode NFKC fullwidth/homoglyph equivalents) raise ``ValueError``
    (HTTP 422), while embedded instruction-override clauses are stripped cleanly
    so no adversarial directive can survive into storage or prompts.
    When ``strict_reject=False`` (defense-in-depth at prompt rendering or legacy
    disk-load time), unsafe structural characters are stripped rather than raising.
    """
    raw = str(value or "").strip()
    nfkc = unicodedata.normalize("NFKC", raw)
    if strict_reject:
        if len(raw) > max_len:
            raise ValueError(f"custom_domain must be at most {max_len} characters")
        if any(
            unicodedata.category(ch).startswith("C") or ch in _FORBIDDEN_CUSTOM_DOMAIN_CHARS
            for ch in raw
        ) or any(
            unicodedata.category(ch).startswith("C") or ch in _FORBIDDEN_CUSTOM_DOMAIN_CHARS
            for ch in nfkc
        ):
            raise ValueError(
                "custom_domain must not contain control characters, angle brackets, braces, quotes, backslashes, or backticks"
            )
        cleaned = raw
    else:
        cleaned = _fold_ascii_homoglyphs(raw)
        cleaned = _XML_TAG_RE.sub(" ", cleaned)
        cleaned = "".join(
            " "
            if unicodedata.category(ch).startswith("C") or ch in _FORBIDDEN_CUSTOM_DOMAIN_CHARS
            else ch
            for ch in cleaned
        )

    cleaned = scrub_prompt_injection_text(cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def _normalize_worldview_presets(values: Sequence[WorldviewPreset]) -> list[WorldviewPreset]:
    seen: set[str] = set()
    cleaned: list[WorldviewPreset] = []
    for item in values:
        if item == "none" or item in seen:
            continue
        seen.add(item)
        cleaned.append(item)
    if len(cleaned) > MAX_WORLDVIEW_PRESETS:
        raise ValueError(f"presets supports at most {MAX_WORLDVIEW_PRESETS} familiar domains")
    return cleaned


class AnalogyPreferenceTelemetry(BaseModel):
    """Lightweight preference counters to adapt unsolicited analogy frequency."""

    model_config = ConfigDict(extra="forbid")

    helpful_count: int = Field(default=0, ge=0, le=100_000)
    swap_count: int = Field(default=0, ge=0, le=100_000)
    pure_math_count: int = Field(default=0, ge=0, le=100_000)
    consecutive_pure_math: int = Field(default=0, ge=0, le=1_000)
    last_feedback: Literal["none", "helpful", "swap", "pure_math"] = "none"


class LearningWorldviewPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    preset: WorldviewPreset = "none"
    presets: list[WorldviewPreset] = Field(default_factory=list)
    custom_domain: str = Field(default="", max_length=MAX_CUSTOM_DOMAIN_CHARS)
    analogy_strength: AnalogyStrength = "auto"
    analogy_telemetry: AnalogyPreferenceTelemetry = Field(
        default_factory=AnalogyPreferenceTelemetry
    )

    @field_validator("custom_domain")
    @classmethod
    def _validate_custom_domain(cls, value: str) -> str:
        return sanitize_custom_domain(value, strict_reject=True)

    @field_validator("presets")
    @classmethod
    def _validate_presets(cls, value: list[WorldviewPreset]) -> list[WorldviewPreset]:
        return _normalize_worldview_presets(value)

    @model_validator(mode="after")
    def _sync_preset_and_presets(self) -> LearningWorldviewPrefs:
        """Keep legacy single ``preset`` and multi-select ``presets`` bidirectionally consistent
        without polluting ``model_fields_set`` on partial updates."""
        fields_set = self.model_fields_set
        has_preset = "preset" in fields_set
        has_presets = "presets" in fields_set
        cleaned = _normalize_worldview_presets(self.presets)

        if has_presets and not has_preset:
            object.__setattr__(self, "presets", cleaned)
            object.__setattr__(self, "preset", cleaned[0] if cleaned else "none")
        elif has_preset and not has_presets:
            synced: list[WorldviewPreset] = [] if self.preset == "none" else [self.preset]
            object.__setattr__(self, "presets", synced)
        elif has_preset and has_presets:
            if cleaned:
                object.__setattr__(self, "presets", cleaned)
                if self.preset == "none" or self.preset not in cleaned:
                    object.__setattr__(self, "preset", cleaned[0])
            else:
                # Explicit empty presets list clears legacy single preset too.
                object.__setattr__(self, "presets", [])
                object.__setattr__(self, "preset", "none")
        else:
            object.__setattr__(self, "presets", cleaned)
        return self

    def active_presets(self) -> list[WorldviewPreset]:
        """Return effective non-'none' familiar domains (up to 2)."""
        if self.presets:
            return list(self.presets)
        return [] if self.preset == "none" else [self.preset]


class PedagogyRhythmPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feynman_first: FeynmanRhythm = "gentle"
    one_bite: OneBiteRhythm = "auto"


def _validate_safe_profile_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if any(unicodedata.category(ch).startswith("C") or ch in "<>" for ch in cleaned):
        raise ValueError(f"{field_name} must not contain control characters or angle brackets")
    return cleaned


class UnifiedLearningProfile(BaseModel):
    """Account-scoped default persisted in ``settings_dir/cognitive_profile.json``."""

    model_config = ConfigDict(extra="ignore")

    schema_version: Literal[1] = 1
    initialized: bool = False
    cognitive_band: CognitiveBand | None = None
    sub_band: CognitiveSubBand = "default"
    ui_surface_preset: UiSurfacePreset | None = None
    show_all_pro_tools: bool = False
    focus_spoiler_lock: bool = False
    auto_adapt_mastery: bool = True
    preferred_name: str = Field(default="", max_length=48)
    use_name_in_tutor: bool = True
    study_goal: str = Field(default="", max_length=80)
    local_avatar: str = Field(default="", max_length=200)
    learning_worldview: LearningWorldviewPrefs = Field(default_factory=LearningWorldviewPrefs)
    pedagogy_rhythm: PedagogyRhythmPrefs = Field(default_factory=PedagogyRhythmPrefs)

    @field_validator("preferred_name")
    @classmethod
    def _validate_preferred_name(cls, value: str) -> str:
        return _validate_safe_profile_text(value, "preferred_name")

    @field_validator("study_goal")
    @classmethod
    def _validate_study_goal(cls, value: str) -> str:
        return _validate_safe_profile_text(value, "study_goal")

    @field_validator("local_avatar")
    @classmethod
    def _validate_local_avatar(cls, value: str) -> str:
        return _validate_safe_profile_text(value, "local_avatar")


class WorkspaceLearningOverride(BaseModel):
    """Workspace-scoped override persisted in ``workspace_preferences['cognitive_profile_override']``."""

    model_config = ConfigDict(extra="ignore")

    cognitive_band: CognitiveBand | None = None
    sub_band: CognitiveSubBand = "default"
    ui_surface_preset: UiSurfacePreset | None = None
    pedagogy_rhythm: PedagogyRhythmPrefs | None = None


class EffectiveLearningProfile(BaseModel):
    """Merged account + workspace effective profile (uninitialized falls back to undergrad_exam)."""

    model_config = ConfigDict(extra="ignore")

    initialized: bool = False
    cognitive_band: CognitiveBand = DEFAULT_COGNITIVE_BAND
    sub_band: CognitiveSubBand = "default"
    ui_surface_preset: UiSurfacePreset = "exam_prep"
    show_all_pro_tools: bool = False
    focus_spoiler_lock: bool = False
    auto_adapt_mastery: bool = True
    preferred_name: str = ""
    use_name_in_tutor: bool = True
    study_goal: str = ""
    local_avatar: str = ""
    learning_worldview: LearningWorldviewPrefs = Field(default_factory=LearningWorldviewPrefs)
    pedagogy_rhythm: PedagogyRhythmPrefs = Field(default_factory=PedagogyRhythmPrefs)
    has_workspace_override: bool = False
    workspace_override: WorkspaceLearningOverride | None = None
    source_scope: Literal["account", "workspace", "default"] = "default"


def cognitive_profile_path(settings_dir: Path | None = None) -> Path:
    base = settings_dir if settings_dir is not None else get_path_service().get_settings_dir()
    return Path(base) / COGNITIVE_PROFILE_FILENAME


def _atomic_write_json_locked(path: Path, payload: Mapping[str, Any]) -> None:
    with _settings_lock(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(dict(payload), fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)


_ALLOWED_WORLDVIEW_DISK_KEYS = frozenset(
    {"preset", "presets", "custom_domain", "analogy_strength", "analogy_telemetry"}
)


def _normalize_legacy_disk_profile_raw(raw: dict[str, Any]) -> dict[str, Any]:
    """Ensure legacy pre-v1.2.9 disk profiles (which permitted braces/backticks/quotes
    in ``custom_domain`` or older keys) deserialize cleanly without losing user data."""
    normalized = dict(raw)
    raw_wv = normalized.get("learning_worldview")
    if isinstance(raw_wv, Mapping):
        clean_wv = {k: v for k, v in raw_wv.items() if k in _ALLOWED_WORLDVIEW_DISK_KEYS}
        if "custom_domain" in clean_wv and isinstance(clean_wv["custom_domain"], str):
            clean_wv["custom_domain"] = sanitize_custom_domain(
                clean_wv["custom_domain"], strict_reject=False
            )
        normalized["learning_worldview"] = clean_wv
    return normalized


def get_account_learning_profile(settings_dir: Path | None = None) -> UnifiedLearningProfile:
    """Read account-level ``cognitive_profile.json`` with safe fallback to defaults."""
    path = cognitive_profile_path(settings_dir)
    if not path.is_file():
        return UnifiedLearningProfile()
    try:
        with _settings_lock(path):
            raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return UnifiedLearningProfile()
        return UnifiedLearningProfile.model_validate(_normalize_legacy_disk_profile_raw(raw))
    except Exception:
        return UnifiedLearningProfile()


def save_account_learning_profile(
    profile: UnifiedLearningProfile | Mapping[str, Any],
    *,
    settings_dir: Path | None = None,
) -> UnifiedLearningProfile:
    """Validate and atomically persist the full account learning profile."""
    validated = (
        profile
        if isinstance(profile, UnifiedLearningProfile)
        else UnifiedLearningProfile.model_validate(dict(profile))
    )
    path = cognitive_profile_path(settings_dir)
    _atomic_write_json_locked(path, validated.model_dump(mode="json"))
    return validated


def update_account_learning_profile(
    patch: Mapping[str, Any],
    *,
    settings_dir: Path | None = None,
) -> UnifiedLearningProfile:
    """Atomically merge ``patch`` into ``cognitive_profile.json`` and return the updated model."""
    path = cognitive_profile_path(settings_dir)
    with _settings_lock(path):
        current_raw: dict[str, Any] = {}
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current_raw = _normalize_legacy_disk_profile_raw(loaded)
            except Exception:
                current_raw = {}
        merged = {**current_raw, **dict(patch)}
        if "learning_worldview" in current_raw and "learning_worldview" in patch:
            cur_wv = current_raw["learning_worldview"]
            new_wv = patch["learning_worldview"]
            if isinstance(cur_wv, Mapping) and isinstance(new_wv, Mapping):
                merged_wv = dict(cur_wv)
                # Keep legacy `preset` and new `presets` patches from clobbering each other with stale disk keys.
                if "presets" in new_wv and "preset" not in new_wv:
                    merged_wv.pop("preset", None)
                elif "preset" in new_wv and "presets" not in new_wv:
                    merged_wv.pop("presets", None)
                if (
                    isinstance(merged_wv.get("analogy_telemetry"), Mapping)
                    and isinstance(new_wv.get("analogy_telemetry"), Mapping)
                ):
                    merged_tel = {
                        **dict(merged_wv["analogy_telemetry"]),
                        **dict(new_wv["analogy_telemetry"]),
                    }
                    merged_wv.update(new_wv)
                    merged_wv["analogy_telemetry"] = merged_tel
                else:
                    merged_wv.update(new_wv)
                merged["learning_worldview"] = merged_wv
        if "pedagogy_rhythm" in current_raw and "pedagogy_rhythm" in patch:
            cur_pr = current_raw["pedagogy_rhythm"]
            new_pr = patch["pedagogy_rhythm"]
            if isinstance(cur_pr, Mapping) and isinstance(new_pr, Mapping):
                merged["pedagogy_rhythm"] = {**cur_pr, **new_pr}
        validated = UnifiedLearningProfile.model_validate(merged)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(validated.model_dump(mode="json"), fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)
        return validated


def record_analogy_feedback(
    feedback: AnalogyFeedbackAction,
    *,
    settings_dir: Path | None = None,
    subject_id: str = "",
    domain_key: str = "",
    kc_id: str = "",
    db_path: Path | None = None,
) -> UnifiedLearningProfile:
    """Atomically increment lightweight analogy-bridge preference telemetry and
    append the corresponding local SQLite transfer signal (negative-transfer sentinel)."""
    path = cognitive_profile_path(settings_dir)
    with _settings_lock(path):
        current_raw: dict[str, Any] = {}
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current_raw = _normalize_legacy_disk_profile_raw(loaded)
            except Exception:
                current_raw = {}
        try:
            profile = UnifiedLearningProfile.model_validate(current_raw)
        except Exception:
            profile = UnifiedLearningProfile()
        tel = profile.learning_worldview.analogy_telemetry
        updates: dict[str, Any] = {"last_feedback": feedback}
        if feedback == "helpful":
            updates["helpful_count"] = min(100_000, tel.helpful_count + 1)
            updates["consecutive_pure_math"] = 0
        elif feedback == "swap":
            updates["swap_count"] = min(100_000, tel.swap_count + 1)
            updates["consecutive_pure_math"] = 0
        elif feedback == "pure_math":
            updates["pure_math_count"] = min(100_000, tel.pure_math_count + 1)
            updates["consecutive_pure_math"] = min(1_000, tel.consecutive_pure_math + 1)
        else:
            raise ValueError(f"Unsupported analogy feedback action: {feedback}")
        updated_tel = tel.model_copy(update=updates)
        updated_wv = profile.learning_worldview.model_copy(
            update={"analogy_telemetry": updated_tel}
        )
        updated_profile = profile.model_copy(update={"learning_worldview": updated_wv})
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(
                    updated_profile.model_dump(mode="json"),
                    fh,
                    ensure_ascii=False,
                    indent=2,
                )
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)

    # Best-effort persistence into local SQLite 4-signal transfer store
    try:
        from deeptutor.services.cognition.analogy_transfer_store import (
            record_analogy_transfer_signal,
        )

        target_db = db_path
        if target_db is None and settings_dir is None:
            from deeptutor.services.session import get_sqlite_session_store

            target_db = Path(get_sqlite_session_store().db_path)
        if target_db is not None:
            eff_domain = domain_key or (
                updated_profile.learning_worldview.active_presets()[0]
                if updated_profile.learning_worldview.active_presets()
                else ""
            )
            record_analogy_transfer_signal(
                target_db,
                signal_kind="pure_math_opt_out" if feedback == "pure_math" else "explicit_feedback",
                outcome="pure_math" if feedback == "pure_math" else feedback,
                subject_id=subject_id,
                domain_key=eff_domain,
                kc_id=kc_id,
            )
    except Exception:
        pass
    return updated_profile


def _ensure_workspace_preferences_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS workspace_preferences(
            user_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            key TEXT NOT NULL,
            value_json TEXT NOT NULL,
            PRIMARY KEY(user_id, workspace_id, key)
        )
        """
    )


def _resolve_scope(user_id: str | None, workspace_id: str | None) -> tuple[str, str]:
    if user_id is not None and workspace_id is not None:
        return str(user_id), str(workspace_id or "default")
    from deeptutor.services.cognition.identity import scope_keys

    return scope_keys(user_id, workspace_id)


def get_workspace_learning_override(
    *,
    db_path: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> WorkspaceLearningOverride:
    """Read workspace override from ``workspace_preferences['cognitive_profile_override']``."""
    if db_path is None and user_id is None and workspace_id is None:
        from deeptutor.services.cognition.preferences import read_preference

        raw = read_preference(WORKSPACE_OVERRIDE_KEY)
        if not isinstance(raw, dict) or not raw:
            return WorkspaceLearningOverride()
        return WorkspaceLearningOverride.model_validate(raw)

    target_db = Path(db_path) if db_path is not None else None
    if target_db is None:
        from deeptutor.services.session.sqlite_store import get_sqlite_session_store

        target_db = get_sqlite_session_store().db_path
    if not target_db.is_file():
        return WorkspaceLearningOverride()
    uid, wid = _resolve_scope(user_id, workspace_id)
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(target_db) as conn:
        _ensure_workspace_preferences_table(conn)
        row = conn.execute(
            "SELECT value_json FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key=?",
            (uid, wid, WORKSPACE_OVERRIDE_KEY),
        ).fetchone()
    if not row or not row[0]:
        return WorkspaceLearningOverride()
    try:
        loaded = json.loads(row[0])
    except (TypeError, ValueError):
        return WorkspaceLearningOverride()
    if not isinstance(loaded, dict) or not loaded:
        return WorkspaceLearningOverride()
    return WorkspaceLearningOverride.model_validate(loaded)


def save_workspace_learning_override(
    override: WorkspaceLearningOverride | Mapping[str, Any],
    *,
    db_path: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> WorkspaceLearningOverride:
    """Persist workspace override into ``workspace_preferences['cognitive_profile_override']``."""
    validated = (
        override
        if isinstance(override, WorkspaceLearningOverride)
        else WorkspaceLearningOverride.model_validate(dict(override))
    )
    payload = validated.model_dump(mode="json")

    if db_path is None and user_id is None and workspace_id is None:
        from deeptutor.services.cognition.preferences import edit_preference

        with edit_preference(WORKSPACE_OVERRIDE_KEY) as data:
            data.clear()
            data.update(payload)
        return validated

    target_db = Path(db_path) if db_path is not None else None
    if target_db is None:
        from deeptutor.services.session.sqlite_store import get_sqlite_session_store

        target_db = get_sqlite_session_store().db_path
    target_db.parent.mkdir(parents=True, exist_ok=True)
    uid, wid = _resolve_scope(user_id, workspace_id)
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(target_db) as conn:
        _ensure_workspace_preferences_table(conn)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO workspace_preferences (user_id, workspace_id, key, value_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, workspace_id, key)
            DO UPDATE SET value_json = excluded.value_json
            """,
            (uid, wid, WORKSPACE_OVERRIDE_KEY, json.dumps(payload, ensure_ascii=False)),
        )
    return validated


def clear_workspace_learning_override(
    *,
    db_path: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> WorkspaceLearningOverride:
    """Reset the workspace override to empty (inheriting account defaults)."""
    return save_workspace_learning_override(
        WorkspaceLearningOverride(),
        db_path=db_path,
        user_id=user_id,
        workspace_id=workspace_id,
    )


def resolve_effective_learning_profile(
    *,
    account: UnifiedLearningProfile | None = None,
    workspace_override: WorkspaceLearningOverride | None = None,
    settings_dir: Path | None = None,
    db_path: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> EffectiveLearningProfile:
    """Merge account defaults + workspace override with ``undergrad_exam`` fallback (D4)."""
    acc = account if account is not None else get_account_learning_profile(settings_dir)
    ovr = (
        workspace_override
        if workspace_override is not None
        else get_workspace_learning_override(
            db_path=db_path,
            user_id=user_id,
            workspace_id=workspace_id,
        )
    )

    has_override = bool(
        ovr.cognitive_band is not None
        or ovr.sub_band != "default"
        or ovr.ui_surface_preset is not None
        or ovr.pedagogy_rhythm is not None
    )

    if ovr.cognitive_band is not None:
        effective_band: CognitiveBand = ovr.cognitive_band
        effective_sub_band: CognitiveSubBand = ovr.sub_band if ovr.cognitive_band == "foundational" else "default"
    elif acc.cognitive_band is not None:
        effective_band = acc.cognitive_band
        if ovr.sub_band != "default" and effective_band == "foundational":
            effective_sub_band = ovr.sub_band
        else:
            effective_sub_band = acc.sub_band if effective_band == "foundational" else "default"
    else:
        effective_band = DEFAULT_COGNITIVE_BAND
        effective_sub_band = "default"

    if ovr.ui_surface_preset is not None:
        effective_surface: UiSurfacePreset = ovr.ui_surface_preset
    elif ovr.cognitive_band is not None:
        effective_surface = _BAND_TO_DEFAULT_SURFACE[effective_band]
    elif acc.ui_surface_preset is not None:
        effective_surface = acc.ui_surface_preset
    else:
        effective_surface = _BAND_TO_DEFAULT_SURFACE[effective_band]

    effective_rhythm = ovr.pedagogy_rhythm if ovr.pedagogy_rhythm is not None else acc.pedagogy_rhythm

    source_scope: Literal["account", "workspace", "default"]
    if has_override:
        source_scope = "workspace"
    elif acc.initialized or acc.cognitive_band is not None or acc.ui_surface_preset is not None:
        source_scope = "account"
    else:
        source_scope = "default"

    return EffectiveLearningProfile(
        initialized=acc.initialized,
        cognitive_band=effective_band,
        sub_band=effective_sub_band,
        ui_surface_preset=effective_surface,
        show_all_pro_tools=acc.show_all_pro_tools,
        focus_spoiler_lock=acc.focus_spoiler_lock,
        auto_adapt_mastery=acc.auto_adapt_mastery,
        preferred_name=acc.preferred_name,
        use_name_in_tutor=acc.use_name_in_tutor,
        study_goal=acc.study_goal,
        local_avatar=acc.local_avatar,
        learning_worldview=acc.learning_worldview,
        pedagogy_rhythm=effective_rhythm,
        has_workspace_override=has_override,
        workspace_override=ovr if has_override else None,
        source_scope=source_scope,
    )


__all__ = [
    "AnalogyFeedbackAction",
    "AnalogyPreferenceTelemetry",
    "AnalogyStrength",
    "COGNITIVE_PROFILE_FILENAME",
    "CognitiveBand",
    "CognitiveSubBand",
    "DEFAULT_COGNITIVE_BAND",
    "EffectiveLearningProfile",
    "FeynmanRhythm",
    "LEGACY_WORLDVIEW_PRESETS",
    "LearningWorldviewPrefs",
    "MAX_CUSTOM_DOMAIN_CHARS",
    "MAX_WORLDVIEW_PRESETS",
    "OneBiteRhythm",
    "PRIMARY_WORLDVIEW_PRESETS",
    "PedagogyRhythmPrefs",
    "UiSurfacePreset",
    "UnifiedLearningProfile",
    "WORKSPACE_OVERRIDE_KEY",
    "WorkspaceLearningOverride",
    "WorldviewPreset",
    "clear_workspace_learning_override",
    "cognitive_profile_path",
    "get_account_learning_profile",
    "get_workspace_learning_override",
    "record_analogy_feedback",
    "resolve_effective_learning_profile",
    "sanitize_custom_domain",
    "save_account_learning_profile",
    "save_workspace_learning_override",
    "scrub_prompt_injection_text",
    "update_account_learning_profile",
]
