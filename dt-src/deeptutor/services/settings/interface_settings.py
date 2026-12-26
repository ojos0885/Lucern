"""
Interface (UI) settings reader.

This is the canonical backend source for user-selected UI language/theme stored in:
  data/user/settings/interface.json
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Literal, get_args

from pydantic import ConfigDict  # noqa: F401

from deeptutor.core.errors import AccessError
from deeptutor.response_languages import SUPPORTED_RESPONSE_LANGUAGES
from deeptutor.services.file_io import _atomic_replace, file_write_lock
from deeptutor.services.path_service import get_path_service
from deeptutor.tools.builtin import USER_TOGGLEABLE_TOOL_NAMES

UiLanguage = Literal["en", "zh"]

DisplayPalette = Literal["light", "dark"]
ProseFont = Literal["sans", "serif"]
GuidancePolicyMode = Literal["direct_walkthrough", "guided_flexible", "strict_lock"]

_GUIDANCE_MODES: tuple[GuidancePolicyMode, ...] = (
    "direct_walkthrough",
    "guided_flexible",
    "strict_lock",
)
_PIN_RE = re.compile(r"^\d{4}$")
_PIN_PBKDF2_ITERATIONS = 100_000
_PIN_COOLDOWN_SECONDS = 60.0
_PIN_MAX_FAILED_ATTEMPTS = 5


class GuidancePolicyPinException(PermissionError):
    """Domain error raised for GuidancePolicy PIN validation / cooldown failures."""

    def __init__(
        self,
        status_code: int,
        error_code: Literal[
            "GUIDANCE_PIN_REQUIRED",
            "GUIDANCE_PIN_INVALID",
            "GUIDANCE_PIN_INVALID_FORMAT",
            "GUIDANCE_PIN_LOCKED_COOLDOWN",
        ],
        retry_after_seconds: int,
        message_zh: str,
    ) -> None:
        super().__init__(message_zh)
        self.status_code = int(status_code)
        self.error_code = error_code
        self.retry_after_seconds = int(retry_after_seconds)
        self.message_zh = message_zh


DEFAULT_UI_SETTINGS: dict[str, Any] = {
    # Fresh installs start in warm paper light mode and Simplified Chinese.
    "theme": "light",
    "language": "zh",
    "response_language": "zh",
    "system_light_theme": "light",
    "system_dark_theme": "dark",
    "prose_font": "sans",
    "content_font_scale": 100,
    "content_line_spacing": "normal",
    # When true, TTS verbalizes LaTeX (fractions, powers, Greek). Dollar
    # delimiters are stripped either way so the voice never says "dollar".
    "voice_math_speak": True,
    # L2: the workspace's default textbook (a knowledge base name). Empty means
    # "no default", which keeps every new conversation on the L0 guard. Read by
    # ``deeptutor.knowledge.default_textbook`` at turn assembly; set from the
    # settings page, so it lives with the other learning-behaviour settings
    # instead of inventing a second settings file.
    "default_knowledge_base": "",
    "guidance_policy": {
        "chat_default_mode": "direct_walkthrough",
        "practice_default_mode": "guided_flexible",
        "strict_lock_enabled": False,
        "pin_hash": "",
        "pin_salt": "",
        "pin_failed_attempts": 0,
        "pin_locked_until": 0.0,
        "updated_at": 0.0,
    },
}


_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.Lock] = {}

_RESPONSE_LANGUAGE_ALIASES: dict[str, str] = {
    "english": "en",
    "chinese": "zh",
    "simplified chinese": "zh",
    "traditional chinese": "zh",
    "zh-cn": "zh",
    "zh-tw": "zh",
    "zh-hk": "zh",
    "cn": "zh",
}


def _settings_lock(path: Path) -> threading.Lock:
    """One lock per settings file, so a write only serialises its own file.

    Keyed by resolved path rather than a single global lock because in a
    multi-user deployment each account has its own ``interface.json``; making
    them contend would serialise unrelated users' preference writes.
    """
    # Resolve the directory only: resolving the file can open it on Windows
    # before its lock is acquired, preventing another writer from replacing it.
    key = os.path.normcase(str(path.parent.resolve() / path.name))
    # Windows may return an extended path while a directory is being created.
    # Both spellings must identify the same lock.
    if os.name == "nt":
        if key.startswith("\\\\?\\unc\\"):
            key = "\\\\" + key[8:]
        elif key.startswith("\\\\?\\"):
            key = key[4:]
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


def _interface_settings_file():
    # Resolved on every call so a per-user PathService (set after auth)
    # routes reads to the caller's own ``settings/interface.json`` instead
    # of the admin scope frozen at import time.
    return get_path_service().get_settings_file("interface")


_DEFAULT_GET_PATH_SERVICE = get_path_service


def _guardian_pin_settings_file() -> Path:
    if get_path_service is not _DEFAULT_GET_PATH_SERVICE:
        return _interface_settings_file()
    try:
        from deeptutor.multi_user.paths import get_admin_path_service

        return get_admin_path_service().get_settings_file("interface")
    except Exception:
        return _interface_settings_file()


def _guidance_policy_settings_file() -> Path:
    if get_path_service is not _DEFAULT_GET_PATH_SERVICE:
        return _interface_settings_file()
    try:
        from deeptutor.services import auth as auth_service

        if not bool(getattr(auth_service, "AUTH_ENABLED", False)):
            from deeptutor.multi_user.paths import get_admin_path_service

            return get_admin_path_service().get_settings_file("interface")
    except Exception:
        pass
    return _interface_settings_file()


def _normalize_language(language: Any, default: str = "en") -> str:
    """
    Normalize interface language codes (strictly converged to en / zh):
    - en/english -> en
    - zh/chinese/cn -> zh

    Any unknown or retired locale code falls back safely to ``default``.
    """
    if language is None or language == "":
        language = default

    if isinstance(language, str):
        s = language.lower().strip().replace("_", "-")
        base = s.split("-", 1)[0]
        if s == "english" or base == "en":
            return "en"
        if s in {"chinese", "simplified chinese", "traditional chinese"} or base in {"zh", "cn"}:
            return "zh"

    # Fall back to default
    if isinstance(default, str) and default != language:
        return _normalize_language(default, "en")
    return "en"


def _normalize_response_language(language: Any, default: str = "en") -> str:
    """Normalize only the wider model-output-language domain.

    Interface language remains en/zh. This function accepts the labels a user
    may have copied from an issue or another deployment, then maps region
    variants to their supported prompt-language base.
    """
    fallback = default if isinstance(default, str) and default.strip() else "en"
    fallback = _normalize_response_language(fallback, "en") if fallback != "en" else "en"

    if language is None or str(language).strip() == "":
        language = fallback

    if not isinstance(language, str):
        return fallback

    code = language.strip().lower().replace("_", "-")
    code = _RESPONSE_LANGUAGE_ALIASES.get(code, code)
    if code in SUPPORTED_RESPONSE_LANGUAGES:
        return code
    base = code.split("-", 1)[0]
    if base in SUPPORTED_RESPONSE_LANGUAGES:
        return base
    return fallback


def resolve_languages(saved: Mapping[str, Any]) -> dict[str, str]:
    """Normalize the two language fields out of a raw ``interface.json`` dict.

    ``response_language`` was split out of ``language`` after the two had been
    a single setting, so a file written before the split carries only
    ``language`` and must inherit it. That inheritance *is* the migration, and
    it lives here because this module owns the file's shape — both readers of
    ``interface.json`` (this module and the settings router, which layers its
    own superset of defaults on top) go through this one function so they can
    never disagree about what a legacy file means.

    ``_normalize_language`` already falls back to its ``default`` for a value
    that is missing, blank or unrecognized, so absence, ``null`` and junk all
    land on the interface language without a separate key-presence check.
    """
    # Empty profiles start with the desktop default. An explicit legacy
    # locale follows the same migration fallback as web/i18n/languages.ts.
    raw = saved.get("language")
    fallback = "en" if isinstance(raw, str) and raw.strip() else DEFAULT_UI_SETTINGS["language"]
    language = _normalize_language(raw, fallback)
    return {
        "language": language,
        "response_language": _normalize_response_language(saved.get("response_language"), language),
    }


def resolve_display_settings(saved: Mapping[str, Any]) -> dict[str, Any]:
    """Read account display choices, falling back per field for older or malformed data."""
    scale = saved.get("content_font_scale")
    spacing = saved.get("content_line_spacing")

    def preference(key: str, allowed: tuple[str, ...]) -> str:
        value = (
            normalize_palette_choice(saved.get(key)) if key.endswith("_theme") else saved.get(key)
        )
        return value if isinstance(value, str) and value in allowed else DEFAULT_UI_SETTINGS[key]

    palettes = get_args(DisplayPalette)
    return {
        "system_light_theme": preference("system_light_theme", palettes),
        "system_dark_theme": preference("system_dark_theme", palettes),
        "prose_font": preference("prose_font", get_args(ProseFont)),
        "content_font_scale": scale
        if type(scale) is int and scale in (90, 100, 110, 125, 150)
        else 100,
        "content_line_spacing": spacing
        if isinstance(spacing, str) and spacing in ("compact", "normal", "relaxed")
        else "normal",
    }


def normalize_palette_choice(value: Any) -> Any:
    return "light" if value in ("glass", "glacier", "snow", "study", "gemini") else value


def migrate_ui_theme(settings: dict[str, Any]) -> dict[str, Any]:
    """Read old identifiers without changing unrelated preferences."""
    return {
        key: normalize_palette_choice(value)
        if key in ("theme", "system_light_theme", "system_dark_theme")
        else value
        for key, value in settings.items()
    }


def _raw_guidance_policy(saved: Mapping[str, Any]) -> dict[str, Any]:
    defaults = dict(DEFAULT_UI_SETTINGS["guidance_policy"])
    raw = saved.get("guidance_policy")
    if isinstance(raw, Mapping):
        defaults.update(raw)
    if defaults.get("chat_default_mode") not in _GUIDANCE_MODES:
        defaults["chat_default_mode"] = "direct_walkthrough"
    if defaults.get("practice_default_mode") not in _GUIDANCE_MODES:
        defaults["practice_default_mode"] = "guided_flexible"
    defaults["strict_lock_enabled"] = bool(defaults.get("strict_lock_enabled", False))
    defaults["pin_hash"] = str(defaults.get("pin_hash") or "")
    defaults["pin_salt"] = str(defaults.get("pin_salt") or "")
    try:
        defaults["pin_failed_attempts"] = max(0, int(defaults.get("pin_failed_attempts") or 0))
    except (TypeError, ValueError):
        defaults["pin_failed_attempts"] = 0
    try:
        defaults["pin_locked_until"] = float(defaults.get("pin_locked_until") or 0.0)
    except (TypeError, ValueError):
        defaults["pin_locked_until"] = 0.0
    try:
        defaults["updated_at"] = float(defaults.get("updated_at") or 0.0)
    except (TypeError, ValueError):
        defaults["updated_at"] = 0.0
    return defaults


def redact_guidance_policy(raw_policy: Mapping[str, Any] | None, *, now: float | None = None) -> dict[str, Any]:
    """Return the public GuidancePolicySettings view with pin_hash/pin_salt stripped."""
    moment = time.time() if now is None else float(now)
    gp = _raw_guidance_policy({"guidance_policy": raw_policy or {}})
    locked_until = float(gp.get("pin_locked_until") or 0.0)
    return {
        "chat_default_mode": gp["chat_default_mode"],
        "practice_default_mode": gp["practice_default_mode"],
        "strict_lock_enabled": bool(gp["strict_lock_enabled"]),
        "strict_lock_has_pin": bool(gp["pin_hash"] and gp["pin_salt"]),
        "pin_locked_until": locked_until if locked_until > moment else None,
        "updated_at": float(gp["updated_at"]),
    }


def _read_raw_ui_settings(settings_file: Path | None = None) -> dict[str, Any]:
    target = settings_file if settings_file is not None else _interface_settings_file()
    if target.exists():
        try:
            with open(target, encoding="utf-8") as f:
                loaded = json.load(f) or {}
            if isinstance(loaded, dict):
                return migrate_ui_theme(loaded)
        except Exception:
            pass
    return {}


def get_guidance_policy(now: float | None = None) -> dict[str, Any]:
    """Read the redacted public GuidancePolicySettings view."""
    saved = _read_raw_ui_settings(_guidance_policy_settings_file())
    return redact_guidance_policy(saved.get("guidance_policy"), now=now)


def resolve_effective_guidance_mode(
    surface: Literal["chat", "practice"],
    requested_mode: str | None = None,
) -> GuidancePolicyMode:
    """Resolve the effective GuidancePolicyMode for a turn or practice session."""
    policy = get_guidance_policy()
    if policy["strict_lock_enabled"]:
        return "strict_lock"
    if requested_mode in _GUIDANCE_MODES:
        return requested_mode  # type: ignore[return-value]
    return policy["chat_default_mode"] if surface == "chat" else policy["practice_default_mode"]


def _hash_pin(pin: str, salt_bytes: bytes) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt_bytes,
        _PIN_PBKDF2_ITERATIONS,
    ).hex()


def _verify_pin_on_gp(
    gp: dict[str, Any],
    pin: Any,
    moment: float,
) -> GuidancePolicyPinException | None:
    """Validate *pin* against *gp* in place, enforcing 5-attempt 60s cooldown."""
    locked_until = float(gp.get("pin_locked_until") or 0.0)
    if moment < locked_until:
        retry_after = max(1, math.ceil(locked_until - moment))
        return GuidancePolicyPinException(
            403,
            "GUIDANCE_PIN_LOCKED_COOLDOWN",
            retry_after,
            f"PIN 连续输错次数过多，请 {retry_after} 秒后再试。",
        )

    if not isinstance(pin, str) or not pin:
        return GuidancePolicyPinException(
            403,
            "GUIDANCE_PIN_REQUIRED",
            0,
            "请输入当前 4 位安全锁 PIN 码。",
        )

    try:
        salt_bytes = bytes.fromhex(gp["pin_salt"])
        candidate_hash = _hash_pin(pin, salt_bytes)
    except (ValueError, TypeError):
        candidate_hash = ""
    if not candidate_hash or not hmac.compare_digest(candidate_hash, gp["pin_hash"]):
        failed = int(gp.get("pin_failed_attempts") or 0) + 1
        if failed >= _PIN_MAX_FAILED_ATTEMPTS:
            gp["pin_failed_attempts"] = 0
            gp["pin_locked_until"] = moment + _PIN_COOLDOWN_SECONDS
            return GuidancePolicyPinException(
                403,
                "GUIDANCE_PIN_LOCKED_COOLDOWN",
                int(_PIN_COOLDOWN_SECONDS),
                "PIN 连续输错 5 次，已锁定 60 秒，请稍后再试。",
            )
        gp["pin_failed_attempts"] = failed
        return GuidancePolicyPinException(
            403,
            "GUIDANCE_PIN_INVALID",
            0,
            f"PIN 码错误（剩余 {_PIN_MAX_FAILED_ATTEMPTS - failed} 次尝试机会）。",
        )

    gp["pin_failed_attempts"] = 0
    gp["pin_locked_until"] = 0.0
    return None


def has_guardian_pin() -> bool:
    """Return True when the shared 4-digit guardian PIN is configured on admin settings."""
    saved = _read_raw_ui_settings(_guardian_pin_settings_file())
    gp = _raw_guidance_policy(saved)
    return bool(gp["pin_hash"] and gp["pin_salt"])


def verify_guardian_pin(pin: str, *, now: float | None = None) -> None:
    """Verify the shared 4-digit guardian PIN on admin ``interface.json`` with cooldown."""
    moment = time.time() if now is None else float(now)
    error_to_raise: GuidancePolicyPinException | None = None

    def _mutate(stored: dict[str, Any]) -> dict[str, Any]:
        nonlocal error_to_raise
        gp = _raw_guidance_policy(stored)
        locked_until = float(gp.get("pin_locked_until") or 0.0)
        if moment < locked_until:
            retry_after = max(1, math.ceil(locked_until - moment))
            error_to_raise = GuidancePolicyPinException(
                403,
                "GUIDANCE_PIN_LOCKED_COOLDOWN",
                retry_after,
                f"PIN 连续输错次数过多，请 {retry_after} 秒后再试。",
            )
            return stored
        if not (gp["pin_hash"] and gp["pin_salt"]):
            return stored
        err = _verify_pin_on_gp(gp, pin, moment)
        if err is not None:
            error_to_raise = err
            if err.error_code in {"GUIDANCE_PIN_INVALID", "GUIDANCE_PIN_LOCKED_COOLDOWN"}:
                stored["guidance_policy"] = gp
            return stored
        stored["guidance_policy"] = gp
        return stored

    atomic_update(_guardian_pin_settings_file(), _mutate)
    if error_to_raise is not None:
        raise error_to_raise


def update_guidance_policy(
    payload: Mapping[str, Any],
    now: float | None = None,
) -> dict[str, Any]:
    """Atomically update GuidancePolicy settings with PBKDF2 PIN & 5-attempt cooldown."""
    moment = time.time() if now is None else float(now)
    error_to_raise: GuidancePolicyPinException | None = None
    updated_public: dict[str, Any] = {}

    def _mutate(stored: dict[str, Any]) -> dict[str, Any]:
        nonlocal error_to_raise, updated_public
        gp = _raw_guidance_policy(stored)
        locked_until = float(gp.get("pin_locked_until") or 0.0)
        if moment < locked_until:
            retry_after = max(1, math.ceil(locked_until - moment))
            error_to_raise = GuidancePolicyPinException(
                403,
                "GUIDANCE_PIN_LOCKED_COOLDOWN",
                retry_after,
                f"PIN 连续输错次数过多，请 {retry_after} 秒后再试。",
            )
            return stored

        has_pin = bool(gp["pin_hash"] and gp["pin_salt"])
        current_strict = bool(gp["strict_lock_enabled"])
        req_chat = payload.get("chat_default_mode")
        req_practice = payload.get("practice_default_mode")
        req_strict = payload.get("strict_lock_enabled")
        current_pin = payload.get("current_pin")
        new_pin = payload.get("new_pin")
        clear_pin = bool(payload.get("clear_pin", False))

        raising_freedom = current_strict and (
            (req_chat is not None and req_chat != gp["chat_default_mode"] and req_chat != "strict_lock")
            or (
                req_practice is not None
                and req_practice != gp["practice_default_mode"]
                and req_practice != "strict_lock"
            )
        )
        needs_pin = has_pin and (
            (req_strict is False and current_strict)
            or raising_freedom
            or (new_pin is not None)
            or clear_pin
        )

        if needs_pin:
            err = _verify_pin_on_gp(gp, current_pin, moment)
            if err is not None:
                error_to_raise = err
                if err.error_code in {"GUIDANCE_PIN_INVALID", "GUIDANCE_PIN_LOCKED_COOLDOWN"}:
                    stored["guidance_policy"] = gp
                return stored

        if new_pin is not None:
            if not isinstance(new_pin, str) or not _PIN_RE.fullmatch(new_pin):
                error_to_raise = GuidancePolicyPinException(
                    400,
                    "GUIDANCE_PIN_INVALID_FORMAT",
                    0,
                    "PIN 码必须为 4 位数字。",
                )
                return stored
            salt_bytes = os.urandom(16)
            gp["pin_salt"] = salt_bytes.hex()
            gp["pin_hash"] = _hash_pin(new_pin, salt_bytes)
            gp["pin_failed_attempts"] = 0
            gp["pin_locked_until"] = 0.0
        elif clear_pin:
            gp["pin_salt"] = ""
            gp["pin_hash"] = ""
            gp["pin_failed_attempts"] = 0
            gp["pin_locked_until"] = 0.0

        if req_chat in _GUIDANCE_MODES:
            gp["chat_default_mode"] = req_chat
        if req_practice in _GUIDANCE_MODES:
            gp["practice_default_mode"] = req_practice
        if req_strict is not None:
            gp["strict_lock_enabled"] = bool(req_strict)

        gp["updated_at"] = moment
        stored["guidance_policy"] = gp
        updated_public = redact_guidance_policy(gp, now=moment)
        return stored

    atomic_update(_guidance_policy_settings_file(), _mutate)
    if error_to_raise is not None:
        raise error_to_raise

    strict_on = bool(updated_public["strict_lock_enabled"])
    effective_practice = "strict_lock" if strict_on else updated_public["practice_default_mode"]
    return {
        "policy": updated_public,
        "updated_at": datetime.fromtimestamp(moment, tz=timezone.utc).isoformat(),
        "active_guardrails": {
            "spoiler_firewall_v2": strict_on or effective_practice != "direct_walkthrough",
            "anti_offloading_v2": strict_on or effective_practice != "direct_walkthrough",
            "worked_example_button_visible": not strict_on,
        },
    }


def get_ui_settings() -> dict[str, Any]:
    """
    Read UI settings from interface.json with defaults.

    Returns:
        dict containing at least: {"theme": "...", "language": "...",
        "response_language": "..."}
    """
    settings_file = _interface_settings_file()
    policy_file = _guidance_policy_settings_file()
    anchored_policy = policy_file != settings_file
    if settings_file.exists():
        try:
            with open(settings_file, encoding="utf-8") as f:
                saved = migrate_ui_theme(json.load(f) or {})
            merged = {
                **DEFAULT_UI_SETTINGS,
                **saved,
                **resolve_languages(saved),
                **resolve_display_settings(saved),
            }
            merged["guidance_policy"] = (
                get_guidance_policy()
                if anchored_policy
                else redact_guidance_policy(merged.get("guidance_policy"))
            )
            return merged
        except Exception:
            # On any parse error, fall back to defaults (safe)
            fallback = DEFAULT_UI_SETTINGS.copy()
            fallback["guidance_policy"] = (
                get_guidance_policy() if anchored_policy else redact_guidance_policy(None)
            )
            return fallback

    defaults = DEFAULT_UI_SETTINGS.copy()
    defaults["guidance_policy"] = (
        get_guidance_policy() if anchored_policy else redact_guidance_policy(None)
    )
    return defaults


def _active_toggleable_tool_names() -> list[str]:
    from deeptutor.modules.catalog import contribution_enabled

    return [
        name for name in USER_TOGGLEABLE_TOOL_NAMES if contribution_enabled("tools", name)
    ]


def sanitize_enabled_tools(value: Any) -> list[str]:
    """Normalize saved optional-tool names against the runtime catalog."""

    active = _active_toggleable_tool_names()
    if not isinstance(value, list):
        return active
    allowed = set(active)
    seen: set[str] = set()
    result: list[str] = []
    for name in value:
        if isinstance(name, str) and name in allowed and name not in seen:
            seen.add(name)
            result.append(name)
    return result


def get_enabled_optional_tools() -> list[str]:
    """Read the current user's enabled tools and apply the admin grant."""

    from deeptutor.multi_user.tool_access import allowed_optional_tools

    enabled = sanitize_enabled_tools(get_ui_settings().get("enabled_optional_tools"))
    allowed = allowed_optional_tools()
    if allowed is not None:
        enabled = [name for name in enabled if name in allowed]
    return enabled


@contextmanager
def _preferences_write_lock(path: Path) -> Iterator[None]:
    try:
        with _settings_lock(path), file_write_lock(path):
            yield
    except OSError as exc:
        # A read-only directory can deny access to the sibling lock itself.
        raise AccessError(503, "Cannot save preferences. Check access and retry.") from exc


def atomic_update(
    settings_file: Path, mutate: Callable[[dict[str, Any]], Mapping[str, Any]]
) -> dict[str, Any]:
    """Read, mutate and replace a settings file as one indivisible step.

    Takes the path rather than resolving it, so every writer of a given file
    shares one lock even though they resolve the path themselves — the settings
    router and the setup capability both write ``interface.json`` and a lock
    only one of them takes is not a lock. Measured with each module writing
    directly: six router writes racing six capability writes lost every one of
    the router's.

    ``mutate`` receives the raw stored mapping — never the defaults-merged view,
    since writing that back would freeze today's defaults as the user's explicit
    choices — and returns what should be on disk. The write is a temp-file
    rename, so a crash or a full disk leaves the previous file rather than a
    truncated one; a half-written ``interface.json`` is what would drop a user
    back to English and the default theme.
    """
    with _preferences_write_lock(settings_file):
        try:
            with open(settings_file, encoding="utf-8") as f:
                stored = json.load(f)
            if not isinstance(stored, dict):
                raise ValueError("Expected a settings object")
        except FileNotFoundError:
            stored = {}
        except ValueError as exc:
            raise AccessError(
                503, "Invalid preferences. Restore the settings file and retry."
            ) from exc
        payload = migrate_ui_theme(dict(mutate(stored)))
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{settings_file.name}.", suffix=".tmp", dir=settings_file.parent
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            # A Windows reader can briefly deny the rename. Retry only this
            # same fsynced file, under the writer lock, without replaying mutate.
            _atomic_replace(temp_path, settings_file)
        finally:
            temp_path.unlink(missing_ok=True)
        if settings_file.name == "interface.json":
            try:
                from deeptutor.services import auth as auth_service

                if not bool(getattr(auth_service, "AUTH_ENABLED", False)):
                    active_file = get_path_service().get_settings_file("interface")
                    if settings_file.resolve() == active_file.resolve():
                        from deeptutor.multi_user.context import get_current_user
                        from deeptutor.multi_user.family_profiles import (
                            write_active_profile_ui_pointer,
                        )

                        write_active_profile_ui_pointer(
                            theme=payload.get("theme"),
                            language=payload.get("language"),
                            profile_id=get_current_user().id,
                        )
            except Exception:
                pass
        return payload


def update_ui_settings(patch: Mapping[str, Any]) -> dict[str, Any]:
    """Merge ``patch`` into the stored settings, leaving every other field intact.

    Merged into the *raw* stored mapping rather than into
    :func:`get_ui_settings`, whose return value is defaults-merged. Writing that
    merged view back would materialise every current default as an explicit
    stored value, so a user who once changed their theme would silently stop
    following later changes to any other default — the file would already
    contain a frozen copy of the defaults as they were that day.

    Returns the mapping now on disk.
    """
    updates = dict(patch)

    def _mutate(stored: dict[str, Any]) -> dict[str, Any]:
        stored.update(updates)
        return stored

    return atomic_update(_interface_settings_file(), _mutate)


def replace_ui_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    """Replace the stored settings wholesale (reset, and full-document saves)."""
    payload = dict(settings)
    return atomic_update(_interface_settings_file(), lambda _stored: payload)


def set_ui_setting(key: str, value: Any) -> dict[str, Any]:
    """Persist one field, leaving every other field intact."""
    return update_ui_settings({key: value})


def get_ui_language(default: str = "en") -> str:
    """
    Get current UI language.

    Priority:
    1) interface.json
    2) provided default
    3) 'en'
    """
    settings = get_ui_settings()
    return _normalize_language(settings.get("language"), default)


def get_response_language(default: str = "en") -> str:
    """Get the preferred reader-facing model output language."""
    settings = get_ui_settings()
    return _normalize_response_language(settings.get("response_language"), default)
