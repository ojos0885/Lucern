"""Unified account-level and workspace-override learning profile service (C2).

Account-level defaults persist at:
  ``get_path_service().get_settings_dir() / "cognitive_profile.json"``
using atomic temp-file writes serialized by a per-file lock.

Workspace-level overrides persist in the current workspace's private SQLite
``workspace_preferences`` table under key ``"cognitive_profile_override"``.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any, Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator

from deeptutor.services.path_service import get_path_service
from deeptutor.services.settings.interface_settings import _settings_lock

CognitiveBand = Literal["foundational", "undergrad_exam", "research_pro"]
CognitiveSubBand = Literal["junior_high", "senior_high", "default"]
UiSurfacePreset = Literal["focused_study", "exam_prep", "research_studio"]
WorldviewPreset = Literal[
    "none",
    "cafe_ops",
    "game_systems",
    "clinical_triage",
    "logistics_supply",
    "software_architecture",
    "custom",
]
FeynmanRhythm = Literal["off", "gentle", "strict"]
OneBiteRhythm = Literal["off", "auto", "always"]

DEFAULT_COGNITIVE_BAND: CognitiveBand = "undergrad_exam"
COGNITIVE_PROFILE_FILENAME = "cognitive_profile.json"
WORKSPACE_OVERRIDE_KEY = "cognitive_profile_override"

_BAND_TO_DEFAULT_SURFACE: dict[CognitiveBand, UiSurfacePreset] = {
    "foundational": "focused_study",
    "undergrad_exam": "exam_prep",
    "research_pro": "research_studio",
}


class LearningWorldviewPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    preset: WorldviewPreset = "none"
    custom_domain: str = Field(default="", max_length=60)

    @field_validator("custom_domain")
    @classmethod
    def _validate_custom_domain(cls, value: str) -> str:
        if any(unicodedata.category(ch).startswith("C") or ch in "<>" for ch in value):
            raise ValueError("custom_domain must not contain control characters or angle brackets")
        return value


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
        return UnifiedLearningProfile.model_validate(raw)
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
                    current_raw = loaded
            except Exception:
                current_raw = {}
        merged = {**current_raw, **dict(patch)}
        if "learning_worldview" in current_raw and "learning_worldview" in patch:
            cur_wv = current_raw["learning_worldview"]
            new_wv = patch["learning_worldview"]
            if isinstance(cur_wv, Mapping) and isinstance(new_wv, Mapping):
                merged["learning_worldview"] = {**cur_wv, **new_wv}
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
    "COGNITIVE_PROFILE_FILENAME",
    "CognitiveBand",
    "CognitiveSubBand",
    "DEFAULT_COGNITIVE_BAND",
    "EffectiveLearningProfile",
    "FeynmanRhythm",
    "LearningWorldviewPrefs",
    "OneBiteRhythm",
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
    "resolve_effective_learning_profile",
    "save_account_learning_profile",
    "save_workspace_learning_override",
    "update_account_learning_profile",
]
