"""Personal interface preferences and unapplied edits."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers.auth import require_admin
from deeptutor.services.config import redact_catalog_secrets
from deeptutor.services.config.runtime_settings import (
    CHAT_ATTACHMENT_CHARS_RANGE,
    CHAT_ATTACHMENT_MAX_FILE_MB_RANGE,
    CHAT_ATTACHMENT_MAX_TOTAL_MB_RANGE,
    compute_ws_max_size,
)
from deeptutor.services.config.settings_draft import (
    is_empty_draft,
    merge_draft_secrets,
    redact_draft,
)
from deeptutor.services.settings.cognitive_profile import (
    AnalogyFeedbackAction,
    CognitiveBand,
    CognitiveSubBand,
    LearningWorldviewPrefs,
    PedagogyRhythmPrefs,
    UiSurfacePreset,
)
from deeptutor.services.settings.interface_settings import (
    DisplayPalette,
    GuidancePolicyPinException,
    ProseFont,
    UiLanguage,
    atomic_update,
    get_guidance_policy,
    normalize_palette_choice,
    redact_guidance_policy,
    resolve_display_settings,
    sanitize_enabled_tools,
    update_guidance_policy,
)
from deeptutor.services.settings.interface_settings import (
    get_enabled_optional_tools as _get_enabled_optional_tools,
)
from deeptutor.services.settings.page_customization import (
    ChatPageCustomization,
    LearningPageCustomization,
    PageCustomization,
)
from deeptutor.services.settings.starter_settings import (
    TRACE_COUNT_RANGE as STARTER_TRACE_COUNT_RANGE,
)

from . import common
from .common import (
    DEFAULT_UI_SETTINGS,
)

router = APIRouter()
public_router = APIRouter()


ResponseLanguage = Literal["en", "zh"]


def get_enabled_optional_tools() -> list[str]:
    """Compatibility export; the source of truth lives in the service layer."""

    return _get_enabled_optional_tools()


CHAT_RESPONSE_TIMEOUT_MIN = 30


CHAT_RESPONSE_TIMEOUT_MAX = 1800


class SidebarNavOrder(BaseModel):
    start: List[str]
    learnResearch: List[str]


NormalizedDisplayPalette = Annotated[
    DisplayPalette,
    BeforeValidator(normalize_palette_choice),
]


class DisplaySettings(BaseModel):
    """Private account preferences for system palettes and learning prose."""

    system_light_theme: NormalizedDisplayPalette = "light"
    system_dark_theme: NormalizedDisplayPalette = "dark"
    prose_font: ProseFont = "sans"

    content_font_scale: Literal[90, 100, 110, 125, 150] = 100
    content_line_spacing: Literal["compact", "normal", "relaxed"] = "normal"

    @field_validator("content_font_scale", mode="before")
    @classmethod
    def validate_font_scale(cls, value: Any) -> Any:
        """Reject coerced strings, floats and booleans as preference values."""
        if type(value) is not int:
            raise ValueError("content_font_scale must be an integer percentage")
        return value


ThemePreference = Annotated[
    Literal["system", "light", "dark"],
    BeforeValidator(normalize_palette_choice),
]


class UISettings(DisplaySettings):
    theme: ThemePreference = "system"
    language: UiLanguage = "en"
    response_language: ResponseLanguage = "en"
    sidebar_description: Optional[str] = None
    sidebar_nav_order: Optional[SidebarNavOrder] = None
    code_block_theme: Optional[str] = None
    code_block_show_line_numbers: Optional[bool] = None
    code_block_wrap_long_lines: Optional[bool] = None


class UISettingsUpdate(DisplaySettings):
    """Partial UI settings for user-initiated PATCH/PUT updates via /api/settings/ui.

    `model_dump(exclude_unset=True)` excludes fields not provided in the
    frontend payload, while explicitly provided
    defaults (e.g., `theme: "snow"`) still update the backend. This separates
    the semantic contract: `/ui` endpoint only merges whatever explicitly arrives
    from the frontend.
    """

    # Same Literal domains as UISettings — a None default keeps them optional
    # for exclude_unset partial merges, but an explicit value is still validated
    # so PUT /ui cannot persist a theme/language the app can't render.
    theme: ThemePreference | None = None
    language: UiLanguage | None = None
    response_language: ResponseLanguage | None = None
    sidebar_description: str | None = None
    sidebar_nav_order: SidebarNavOrder | None = None
    code_block_theme: str | None = None
    code_block_show_line_numbers: bool | None = None
    code_block_wrap_long_lines: bool | None = None
    # Optional by omission, never nullable: null is not a saved preference.
    content_font_scale: Literal[90, 100, 110, 125, 150] = 100
    content_line_spacing: Literal["compact", "normal", "relaxed"] = "normal"


class VoiceAutoplayUpdate(BaseModel):
    voice_autoplay: bool


class VoiceMathSpeakUpdate(BaseModel):
    voice_math_speak: bool


class DefaultKnowledgeBaseUpdate(BaseModel):
    #: Empty string clears the default (new conversations fall back to L0).
    name: str = ""


class ChatResponseTimeoutUpdate(BaseModel):
    chat_response_timeout: int = Field(ge=CHAT_RESPONSE_TIMEOUT_MIN, le=CHAT_RESPONSE_TIMEOUT_MAX)


class ThemeUpdate(BaseModel):
    theme: ThemePreference


class LanguageUpdate(BaseModel):
    language: UiLanguage


class SidebarDescriptionUpdate(BaseModel):
    description: str


class SidebarNavOrderUpdate(BaseModel):
    nav_order: SidebarNavOrder


class EnabledToolsUpdate(BaseModel):
    enabled_tools: List[str]


class SettingsDraftPayload(BaseModel):
    """The unapplied settings envelope, as the settings UI holds it."""

    catalog: dict[str, Any] | None = None
    # Opaque per-page state, keyed by the string the page registers with.
    extensions: dict[str, Any] = Field(default_factory=dict)


class SettingsUpdate(BaseModel):
    pending: SettingsDraftPayload | None


class ChatAttachmentSettingsUpdate(BaseModel):
    """Chat attachment policy (size caps + extraction budgets).

    Bounds mirror the normalization clamps in
    ``runtime_settings.CHAT_ATTACHMENT_*_RANGE`` so the API rejects loudly
    what the file layer would silently clamp.
    """

    max_file_mb: int = Field(
        ge=CHAT_ATTACHMENT_MAX_FILE_MB_RANGE[0], le=CHAT_ATTACHMENT_MAX_FILE_MB_RANGE[1]
    )
    max_total_mb: int = Field(
        ge=CHAT_ATTACHMENT_MAX_TOTAL_MB_RANGE[0], le=CHAT_ATTACHMENT_MAX_TOTAL_MB_RANGE[1]
    )
    max_chars_per_doc: int = Field(
        ge=CHAT_ATTACHMENT_CHARS_RANGE[0], le=CHAT_ATTACHMENT_CHARS_RANGE[1]
    )
    max_chars_total: int = Field(
        ge=CHAT_ATTACHMENT_CHARS_RANGE[0], le=CHAT_ATTACHMENT_CHARS_RANGE[1]
    )


class ChatStarterSettingsUpdate(BaseModel):
    """How much recent activity shapes the home screen's starting points, and
    whether the chat composer offers a predicted next line.

    Bounds mirror ``starter_settings.TRACE_COUNT_RANGE`` so the API rejects
    loudly what the file layer would silently clamp. ``ask_hint_enabled`` left
    out (``None``) keeps the stored value, so a client that only knows
    ``trace_count`` cannot switch the hint back on by accident.
    """

    trace_count: int = Field(ge=STARTER_TRACE_COUNT_RANGE[0], le=STARTER_TRACE_COUNT_RANGE[1])
    ask_hint_enabled: Optional[bool] = None
    chat_followup_auto_enqueue_fsrs: Optional[bool] = None


def save_ui_settings(settings: dict[str, Any]) -> None:
    """Replace the whole stored UI settings document.

    Writes through ``atomic_update`` rather than opening the file here, so this
    module and the setup capability — which both write ``interface.json`` —
    share one lock and one atomic replace. A lock held by only one of two
    writers protects nothing: measured with the old direct write, six concurrent
    router saves alongside six capability writes lost every one of the router's.

    Prefer :func:`patch_ui_settings` for changing individual fields. This
    replaces the whole document, so a caller that builds it from
    ``load_ui_settings`` writes the merged defaults back as stored values and
    stops following later changes to any of them.
    """
    payload = dict(settings)
    atomic_update(common._settings_file(), lambda _stored: payload)


def patch_ui_settings(**fields: Any) -> None:
    """Change individual UI fields without rewriting the rest of the document."""
    atomic_update(common._settings_file(), lambda stored: {**stored, **fields})


def _provider_choices() -> dict[str, list[dict[str, Any]]]:
    """Build dropdown options for provider selection, keyed by service type."""
    from deeptutor.services.config.provider_runtime import (
        DEPRECATED_SEARCH_PROVIDERS,
        EMBEDDING_PROVIDERS,
        IMAGEGEN_PROVIDERS,
        SEARCH_PROVIDERS,
        STT_PROVIDERS,
        TTS_PROVIDERS,
        VIDEOGEN_PROVIDERS,
    )
    from deeptutor.services.provider_registry import PROVIDERS

    llm = sorted(
        [
            {
                "value": s.name,
                "label": (
                    "Custom (OpenAI API)"
                    if s.name == "custom"
                    else "Custom (Anthropic API)"
                    if s.name == "custom_anthropic"
                    else s.label
                ),
                "base_url": s.default_api_base,
                "auth_mode": s.auth_mode,
                "supports_wire_api_selection": s.supports_wire_api_selection,
                # Which protocols a profile on this vendor may pick, and the
                # vendor endpoint each one lives at when that differs.
                "api_formats": list(s.api_formats),
                "default_api_format": s.default_api_format,
                "base_urls": {
                    api_format: s.default_api_base_for(api_format)
                    for api_format in s.api_formats
                    if s.default_api_base_for(api_format)
                },
                # Legacy entries stay resolvable for stored catalogs but are
                # not offered for new profiles; the same thing is expressed
                # today as a provider plus an API format.
                "status": "legacy" if s.is_legacy else "supported",
            }
            for s in PROVIDERS
        ],
        key=lambda p: p["label"].lower(),
    )
    embedding = sorted(
        [
            {
                "value": name,
                "label": spec.label,
                "base_url": spec.default_api_base,
                "default_dim": str(spec.default_dim) if spec.default_dim else "",
            }
            for name, spec in EMBEDDING_PROVIDERS.items()
            if name != "custom_openai_sdk"
        ],
        key=lambda p: p["label"].lower(),
    )
    # Derived from SEARCH_PROVIDERS so the dropdown, the connection-field form
    # and the provider warnings the web app renders all follow the backend spec
    # table. No search provider ships a default base_url — only SearXNG takes
    # one, and it is the user's own instance.
    search = [
        {
            "value": name,
            "label": spec.label,
            "base_url": "",
            "requires_api_key": spec.requires_api_key,
            "requires_base_url": spec.requires_base_url,
            "soft_fallback": spec.soft_fallback,
            "status": "supported",
        }
        for name, spec in SEARCH_PROVIDERS.items()
    ]
    # Retired providers ride along marked rather than offered, so a stale
    # catalog can be told apart from a typo without a second name table in the
    # web app. The dropdown filters them out; only the warning text uses them.
    search += [
        {
            "value": name,
            "label": name,
            "base_url": "",
            "requires_api_key": False,
            "requires_base_url": False,
            "soft_fallback": True,
            "status": "deprecated",
        }
        for name in sorted(DEPRECATED_SEARCH_PROVIDERS)
    ]
    from deeptutor.services.voice.options import voice_options

    tts = sorted(
        [
            {
                "value": name,
                "label": spec.label,
                "base_url": spec.default_api_base,
                "default_model": spec.default_model,
                "default_voice": spec.default_voice,
                "voice_options": voice_options(name, "tts"),
            }
            for name, spec in TTS_PROVIDERS.items()
        ],
        key=lambda p: p["label"].lower(),
    )
    stt = sorted(
        [
            {
                "value": name,
                "label": spec.label,
                "base_url": spec.default_api_base,
                "default_model": spec.default_model,
                "voice_options": voice_options(name, "stt"),
            }
            for name, spec in STT_PROVIDERS.items()
        ],
        key=lambda p: p["label"].lower(),
    )
    imagegen = sorted(
        [
            {
                "value": name,
                "label": spec.label,
                "base_url": spec.default_api_base,
                "default_model": spec.default_model,
            }
            for name, spec in IMAGEGEN_PROVIDERS.items()
        ],
        key=lambda p: p["label"].lower(),
    )
    videogen = sorted(
        [
            {
                "value": name,
                "label": spec.label,
                "base_url": spec.default_api_base,
                "default_model": spec.default_model,
            }
            for name, spec in VIDEOGEN_PROVIDERS.items()
        ],
        key=lambda p: p["label"].lower(),
    )
    return {
        "llm": llm,
        # Same shape, same vendors: the task service stands in for the LLM.
        "task": llm,
        "embedding": embedding,
        "search": search,
        "tts": tts,
        "stt": stt,
        "imagegen": imagegen,
        "videogen": videogen,
    }


def _match_service_provider(
    provider: str,
    table: dict[str, Any],
) -> tuple[str, Any] | None:
    """Find *provider*'s entry in one service's provider table.

    Vendors are not named identically across tables — the LLM registry calls
    Alibaba's endpoint ``dashscope`` while the embedding table calls it
    ``aliyun`` — so an exact key miss falls back to the spec's own keywords
    rather than to a second hand-maintained name map.
    """
    if provider in table:
        return provider, table[provider]
    for name, spec in table.items():
        if provider in getattr(spec, "keywords", ()):
            return name, spec
    return None


def _connection_targets() -> list[dict[str, Any]]:
    """Which services one vendor credential can configure, and with what.

    The connection UI needs to answer "if I paste an OpenRouter key here, what
    does it get me?" — so this joins the six per-service provider tables on the
    vendor and reports, per service, the provider value and the prefills a
    profile created from that connection should start with. Derived rather than
    duplicated: adding a vendor to a service table is enough to make it
    connectable, and the web app never keeps a second copy of the tables.
    """
    from deeptutor.services.config.provider_runtime import (
        EMBEDDING_PROVIDERS,
        IMAGEGEN_PROVIDERS,
        STT_PROVIDERS,
        TTS_PROVIDERS,
        VIDEOGEN_PROVIDERS,
    )
    from deeptutor.services.provider_registry import PROVIDERS

    service_tables: dict[str, dict[str, Any]] = {
        "embedding": {k: v for k, v in EMBEDDING_PROVIDERS.items() if k != "custom_openai_sdk"},
        "tts": TTS_PROVIDERS,
        "stt": STT_PROVIDERS,
        "imagegen": IMAGEGEN_PROVIDERS,
        "videogen": VIDEOGEN_PROVIDERS,
    }

    targets: list[dict[str, Any]] = []
    for spec in PROVIDERS:
        # OAuth vendors sign in through their own flow; there is no key to
        # share, so offering them here would promise something untrue.
        if spec.is_oauth:
            continue
        services: dict[str, dict[str, Any]] = {
            "llm": {
                "provider": spec.name,
                "base_url": spec.default_api_base,
                "default_model": "",
            }
        }
        for service_name, table in service_tables.items():
            match = _match_service_provider(spec.name, table)
            if match is None:
                continue
            name, service_spec = match
            entry: dict[str, Any] = {
                "provider": name,
                "base_url": service_spec.default_api_base,
                "default_model": service_spec.default_model,
            }
            if service_name == "embedding":
                entry["default_dim"] = (
                    str(service_spec.default_dim) if service_spec.default_dim else ""
                )
            if service_name == "tts":
                entry["default_voice"] = service_spec.default_voice
            services[service_name] = entry
        targets.append(
            {
                "provider": spec.name,
                "label": (
                    "Custom (OpenAI API)"
                    if spec.name == "custom"
                    else "Custom (Anthropic API)"
                    if spec.name == "custom_anthropic"
                    else spec.label
                ),
                "default_base_url": spec.default_api_base,
                "services": services,
            }
        )
    return sorted(targets, key=lambda item: str(item["label"]).lower())


@router.get(
    "", dependencies=[Depends(common.private_draft_response)], response_model=settings_responses.GetSettingsResponse, response_model_exclude_unset=True
)
async def get_settings():
    from deeptutor.services.model_selection.tasks import task_kind_payload

    def _get_sync():
        user = common.get_current_user()
        parked = common.get_settings_draft_service().load()
        if not user.is_admin:
            parked.pop("catalog", None)
        pending = None if is_empty_draft(parked) else redact_draft(parked)
        ui_payload = dict(common.load_ui_settings())
        ui_payload["guidance_policy"] = redact_guidance_policy(ui_payload.get("guidance_policy"))
        if not user.is_admin:
            # Non-admins never see the catalog (provider URLs/keys); their model
            # choices come from /settings/llm-options (grant-filtered).
            return {"ui": ui_payload, "pending": pending}

        return {
            "ui": ui_payload,
            "pending": pending,
            "catalog": redact_catalog_secrets(common.get_model_catalog_service().load()),
            "providers": _provider_choices(),
            "connection_targets": _connection_targets(),
            # What actually runs on the background task model. The list comes from
            # the call sites themselves (one TaskKind each), so the task models page
            # cannot list a task DeepTutor no longer makes — or miss a new one.
            "task_kinds": task_kind_payload(),
        }

    return await asyncio.to_thread(_get_sync)


def _chat_attachments_payload() -> dict[str, Any]:
    service = common.get_runtime_settings_service()
    stored = service.load_system(include_process_overrides=False)
    effective = service.load_system(include_process_overrides=True)
    max_total_bytes = int(effective["chat_attachment_max_total_mb"]) * 1024 * 1024
    return {
        "settings": {
            "max_file_mb": stored["chat_attachment_max_file_mb"],
            "max_total_mb": stored["chat_attachment_max_total_mb"],
            "max_chars_per_doc": stored["chat_attachment_max_chars_per_doc"],
            "max_chars_total": stored["chat_attachment_max_chars_total"],
        },
        "effective": {
            "max_file_bytes": int(effective["chat_attachment_max_file_mb"]) * 1024 * 1024,
            "max_total_bytes": max_total_bytes,
            "max_chars_per_doc": effective["chat_attachment_max_chars_per_doc"],
            "max_chars_total": effective["chat_attachment_max_chars_total"],
            "ws_max_size": compute_ws_max_size(max_total_bytes),
        },
        "bounds": {
            "max_file_mb": list(CHAT_ATTACHMENT_MAX_FILE_MB_RANGE),
            "max_total_mb": list(CHAT_ATTACHMENT_MAX_TOTAL_MB_RANGE),
            "chars": list(CHAT_ATTACHMENT_CHARS_RANGE),
        },
        # Size caps and char budgets are re-read on every message, but the WS
        # frame ceiling is fixed at process start — uploads bigger than the
        # old ceiling need a backend restart to actually go through.
        "restart_required_for_larger_uploads": True,
    }


@router.get(
    "/chat-attachments",
    response_model=settings_responses.GetChatAttachmentSettingsResponse,
    response_model_exclude_unset=True,
)
async def get_chat_attachment_settings():
    """Chat attachment policy. Readable by any user — the composer needs the
    caps to gate file picks client-side; only the PUT is admin-gated."""
    return await asyncio.to_thread(_chat_attachments_payload)


@router.get(
    "/chat-starters",
    response_model=settings_responses.GetChatStarterSettingsResponse,
    response_model_exclude_unset=True,
)
async def get_chat_starter_settings():
    """How many recent activities shape the home screen's starting points, and
    whether the chat composer offers a predicted next line.

    Per user and not admin-gated, unlike the attachment caps next door: these
    change one prompt built from the caller's own memory, or skip one call, not
    any resource other people share.
    """
    from deeptutor.services.settings.starter_settings import (
        TRACE_COUNT_RANGE,
        get_starter_settings,
    )

    return await asyncio.to_thread(
        lambda: {"settings": get_starter_settings(), "bounds": {"trace_count": TRACE_COUNT_RANGE}}
    )


@router.put(
    "/chat-starters",
    response_model=settings_responses.UpdateChatStarterSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_chat_starter_settings(payload: ChatStarterSettingsUpdate):
    from deeptutor.services.settings.starter_settings import (
        TRACE_COUNT_RANGE,
        save_starter_settings,
    )

    saved = await asyncio.to_thread(save_starter_settings, payload.model_dump(exclude_none=True))
    return {"settings": saved, "bounds": {"trace_count": TRACE_COUNT_RANGE}}


@router.put(
    "/chat-attachments",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.UpdateChatAttachmentSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_chat_attachment_settings(payload: ChatAttachmentSettingsUpdate):
    def _update_sync():
        common._require_settings_admin()
        service = common.get_runtime_settings_service()
        current = service.load_system(include_process_overrides=False)
        service.save_system(
            {
                **current,
                "chat_attachment_max_file_mb": payload.max_file_mb,
                "chat_attachment_max_total_mb": payload.max_total_mb,
                "chat_attachment_max_chars_per_doc": payload.max_chars_per_doc,
                "chat_attachment_max_chars_total": payload.max_chars_total,
            }
        )
        return _chat_attachments_payload()

    return await asyncio.to_thread(_update_sync)


@router.patch("", dependencies=[Depends(common.private_draft_response)])
async def update_personal_settings(payload: SettingsUpdate):
    """Keep unapplied settings under the authenticated account until explicitly applied."""
    def _update_sync():
        if payload.pending is not None and payload.pending.catalog is not None:
            common._require_settings_admin()
        service = common.get_settings_draft_service()
        if payload.pending is None:
            service.clear()
            return {"pending": None}
        proposed = payload.pending.model_dump()
        if proposed.get("catalog") is not None:
            proposed = merge_draft_secrets(
                proposed, service.load(), common.get_model_catalog_service().load()
            )
        if is_empty_draft(proposed):
            service.clear()
            return {"pending": None}
        return {"pending": redact_draft(service.save(proposed))}

    return await asyncio.to_thread(_update_sync)


@router.put(
    "/theme",
    response_model=settings_responses.UpdateThemeResponse,
    response_model_exclude_unset=True,
)
async def update_theme(update: ThemeUpdate):
    await asyncio.to_thread(patch_ui_settings, theme=update.theme)
    return {"theme": update.theme}


@router.put(
    "/language",
    response_model=settings_responses.UpdateLanguageResponse,
    response_model_exclude_unset=True,
)
def update_language(update: LanguageUpdate):
    patch_ui_settings(language=update.language)
    return {"language": update.language}


@router.put(
    "/voice-autoplay",
    response_model=settings_responses.UpdateVoiceAutoplayResponse,
    response_model_exclude_unset=True,
)
def update_voice_autoplay(update: VoiceAutoplayUpdate):
    """Persist the global default for auto-playing chat replies via TTS.

    A personal UI preference (any authenticated user); the chat surface layers
    a per-session override on top of this value.
    """
    patch_ui_settings(voice_autoplay=update.voice_autoplay)
    return {"voice_autoplay": update.voice_autoplay}


@router.put(
    "/default-knowledge-base",
    response_model=settings_responses.UpdateDefaultKnowledgeBaseResponse,
    response_model_exclude_unset=True,
)
def update_default_knowledge_base(update: DefaultKnowledgeBaseUpdate):
    """Set or clear the workspace's default textbook (L2).

    Validated here rather than at turn time: a name that no knowledge base
    answers to is a user mistake worth surfacing in settings. The turn path
    re-validates anyway (the book can be deleted later) and fails closed.
    """
    name = (update.name or "").strip()
    if name:
        from deeptutor.knowledge.default_textbook import default_textbook_valid

        if not default_textbook_valid(name):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="That textbook or knowledge base is not ready yet.",
            )
    patch_ui_settings(default_knowledge_base=name)
    return {"default_knowledge_base": name}


@router.put(
    "/voice-math-speak",
    response_model=settings_responses.UpdateVoiceMathSpeakResponse,
    response_model_exclude_unset=True,
)
async def update_voice_math_speak(update: VoiceMathSpeakUpdate):
    """Persist whether TTS verbalizes LaTeX as spoken math.

    A personal UI preference (any authenticated user). The voice router reads
    this on each synthesis call; chat does not send a per-request override.
    Dollar-sign delimiters are stripped even when this is off.
    """
    await asyncio.to_thread(patch_ui_settings, voice_math_speak=update.voice_math_speak)
    return {"voice_math_speak": update.voice_math_speak}


@router.put(
    "/chat-response-timeout",
    response_model=settings_responses.UpdateChatResponseTimeoutResponse,
    response_model_exclude_unset=True,
)
def update_chat_response_timeout(update: ChatResponseTimeoutUpdate):
    """Persist how long the chat UI waits for a turn event before timing out.

    A personal UI preference (any authenticated user). Slow tools like image /
    video generation can take longer than the old 60s default, so this is
    user-adjustable; the chat surface reads it client-side.
    """
    patch_ui_settings(chat_response_timeout=update.chat_response_timeout)
    return {"chat_response_timeout": update.chat_response_timeout}


PRESESSION_UI_FIELDS = ("theme", "language", "response_language")


@public_router.get(
    "/ui",
    response_model=settings_responses.GetUiSettingsResponse,
    response_model_exclude_unset=True,
)
async def get_ui_settings():
    """Return the pre-session UI preferences: theme and the two languages.

    Public by design, which is why it is a narrow projection rather than the
    saved ``ui`` blob. The app shell — and the statically prerendered auth
    pages, which have no session at all — adopt the persisted languages here
    during bootstrap. Theme rides along so those pages can paint in the right
    one instead of flashing.

    Everything else under ``ui`` (sidebar_nav_order, enabled_optional_tools,
    chat_response_timeout, …) describes what the deployment has turned on, so
    it stays behind auth: read it from the ``ui`` key of GET /settings.
    """
    settings = await asyncio.to_thread(common.load_ui_settings)
    return {field: settings.get(field) for field in PRESESSION_UI_FIELDS}


def _page_customization() -> PageCustomization:
    return PageCustomization.model_validate(
        common.load_ui_settings().get("page_customization") or {}
    )


@router.get(
    "/page-customization",
    response_model=settings_responses.GetPageCustomizationResponse,
    response_model_exclude_unset=True,
)
async def get_page_customization():
    return await asyncio.to_thread(lambda: _page_customization().model_dump())


def _save_page_section(section: str, value: BaseModel) -> dict[str, Any]:
    def update(stored):
        current = PageCustomization.model_validate(stored.get("page_customization") or {})
        setattr(current, section, value)
        return {**stored, "page_customization": current.model_dump()}

    atomic_update(common._settings_file(), update)
    return _page_customization().model_dump()


@router.put(
    "/page-customization/chat",
    response_model=settings_responses.UpdateChatPageCustomizationResponse,
    response_model_exclude_unset=True,
)
async def update_chat_page_customization(update: ChatPageCustomization):
    return await asyncio.to_thread(_save_page_section, "chat", update)


@router.put(
    "/page-customization/learning",
    response_model=settings_responses.UpdateLearningPageCustomizationResponse,
    response_model_exclude_unset=True,
)
async def update_learning_page_customization(update: LearningPageCustomization):
    return await asyncio.to_thread(_save_page_section, "learning", update)


@router.get("/display", response_model=DisplaySettings)
async def get_display_settings() -> DisplaySettings:
    """Read learning typography through the authenticated, request-scoped router."""
    return await asyncio.to_thread(
        lambda: DisplaySettings(**resolve_display_settings(common.load_ui_settings()))
    )


@router.put(
    "/ui",
    response_model=settings_responses.UpdateUiSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_ui_settings(update: UISettingsUpdate):
    """Merge frontend partial update into current UI settings.

    Uses exclude_unset=True semantics so that only fields explicitly provided
    by the frontend override saved values. Fields not in the frontend payload
    (even if they equal the model defaults) are omitted from the merge.
    """
    def _update_sync():
        dump = update.model_dump(exclude_unset=True)  # Only merge explicitly provided fields
        # Merged into the stored document, not into the defaults-merged view: saving
        # that view back would freeze today's defaults as this user's explicit
        # choices. The response keeps returning the merged view clients expect.
        patch_ui_settings(**dump)
        return common.load_ui_settings()

    return await asyncio.to_thread(_update_sync)


@router.post("/reset")
def reset_settings():
    save_ui_settings(DEFAULT_UI_SETTINGS)
    return DEFAULT_UI_SETTINGS


@router.get(
    "/themes",
    response_model=settings_responses.GetThemesResponse,
    response_model_exclude_unset=True,
)
async def get_themes():
    return await asyncio.to_thread(
        lambda: {
            "themes": [
                {"id": "system", "name": "System"},
                {"id": "light", "name": "Warm Paper"},
                {"id": "dark", "name": "Dark"},
            ]
        }
    )


@router.get("/sidebar")
def get_sidebar_settings():
    current_ui = common.load_ui_settings()
    return {
        "description": current_ui.get(
            "sidebar_description", DEFAULT_UI_SETTINGS["sidebar_description"]
        ),
        "nav_order": current_ui.get("sidebar_nav_order", DEFAULT_UI_SETTINGS["sidebar_nav_order"]),
    }


@router.put(
    "/sidebar/description",
    response_model=settings_responses.UpdateSidebarDescriptionResponse,
    response_model_exclude_unset=True,
)
def update_sidebar_description(update: SidebarDescriptionUpdate):
    patch_ui_settings(sidebar_description=update.description)
    return {"description": update.description}


@router.put(
    "/sidebar/nav-order",
    response_model=settings_responses.UpdateSidebarNavOrderResponse,
    response_model_exclude_unset=True,
)
def update_sidebar_nav_order(update: SidebarNavOrderUpdate):
    patch_ui_settings(sidebar_nav_order=update.nav_order.model_dump())
    return {"nav_order": update.nav_order.model_dump()}


@router.put(
    "/enabled-tools",
    response_model=settings_responses.UpdateEnabledToolsResponse,
    response_model_exclude_unset=True,
)
async def update_enabled_tools(update: EnabledToolsUpdate):
    def _update_sync():
        sanitized = sanitize_enabled_tools(update.enabled_tools)
        patch_ui_settings(enabled_optional_tools=sanitized)
        return {"enabled_optional_tools": sanitized}

    return await asyncio.to_thread(_update_sync)


class LearningProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["account", "workspace"] = "account"
    clear: bool = False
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
    pedagogy_rhythm: PedagogyRhythmPrefs | None = None
    analogy_feedback: AnalogyFeedbackAction | None = None
    analogy_subject_id: str = Field(default="", max_length=64)
    analogy_domain_key: str = Field(default="", max_length=64)


def _load_learning_profile_bundle(
    scope: Literal["account", "workspace", "effective"] = "effective",
) -> dict[str, Any]:
    from deeptutor.services.settings.cognitive_profile import (
        WorkspaceLearningOverride,
        get_account_learning_profile,
        get_workspace_learning_override,
        resolve_effective_learning_profile,
    )

    account = get_account_learning_profile()
    try:
        workspace = get_workspace_learning_override()
    except Exception:
        workspace = WorkspaceLearningOverride()
    effective = resolve_effective_learning_profile(
        account=account,
        workspace_override=workspace,
    )
    return {
        "scope": scope,
        "account": account,
        "workspace": workspace,
        "effective": effective,
    }


def _save_learning_profile_update(payload: LearningProfileUpdate) -> dict[str, Any]:
    from deeptutor.services.settings.cognitive_profile import (
        WorkspaceLearningOverride,
        clear_workspace_learning_override,
        get_workspace_learning_override,
        record_analogy_feedback,
        save_workspace_learning_override,
        update_account_learning_profile,
    )

    patch = payload.model_dump(exclude_unset=True)
    patch.pop("scope", None)
    clear = bool(patch.pop("clear", False))
    analogy_feedback = patch.pop("analogy_feedback", None)
    analogy_subject_id = str(patch.pop("analogy_subject_id", "") or "").strip()
    analogy_domain_key = str(patch.pop("analogy_domain_key", "") or "").strip()

    if payload.scope == "account":
        if "pedagogy_rhythm" in patch and patch["pedagogy_rhythm"] is None:
            raise ValueError("pedagogy_rhythm cannot be null for account scope")
        if patch or analogy_feedback is None:
            update_account_learning_profile(patch)
        if analogy_feedback is not None:
            record_analogy_feedback(
                analogy_feedback,
                subject_id=analogy_subject_id,
                domain_key=analogy_domain_key,
            )
    else:
        allowed_workspace_keys = {
            "cognitive_band",
            "sub_band",
            "ui_surface_preset",
            "pedagogy_rhythm",
        }
        has_workspace_patch = any(key in patch for key in allowed_workspace_keys)
        if clear:
            clear_workspace_learning_override()
        elif has_workspace_patch or analogy_feedback is None:
            try:
                current = get_workspace_learning_override().model_dump(mode="json")
            except Exception:
                current = WorkspaceLearningOverride().model_dump(mode="json")
            for key in allowed_workspace_keys:
                if key in patch:
                    current[key] = patch[key]
            if (
                "cognitive_band" in patch
                and patch["cognitive_band"] != "foundational"
                and "sub_band" not in patch
            ):
                current["sub_band"] = "default"
            save_workspace_learning_override(WorkspaceLearningOverride.model_validate(current))
        if analogy_feedback is not None:
            # Analogy worldview & telemetry are account-scoped and surfaced in `effective`.
            record_analogy_feedback(
                analogy_feedback,
                subject_id=analogy_subject_id,
                domain_key=analogy_domain_key,
            )

    return _load_learning_profile_bundle(payload.scope)


@router.get(
    "/learning-profile",
    response_model=settings_responses.LearningProfileResponse,
)
async def get_learning_profile(
    scope: Literal["account", "workspace", "effective"] = "effective",
):
    """Return account-level, workspace-override, and effective resolved learning profile."""
    return await asyncio.to_thread(_load_learning_profile_bundle, scope)


@router.put(
    "/learning-profile",
    response_model=settings_responses.LearningProfileResponse,
)
async def update_learning_profile(payload: LearningProfileUpdate):
    """Instant-save account defaults or workspace override for the unified learning profile."""
    try:
        return await asyncio.to_thread(_save_learning_profile_update, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/guidance-policy",
    response_model=settings_responses.GuidancePolicySettings,
    operation_id="get_guidance_policy",
)
async def get_guidance_policy_endpoint():
    """Return the user's 3-tier guidance policy and redacted PIN status."""
    return await asyncio.to_thread(get_guidance_policy)


@router.post(
    "/guidance-policy",
    response_model=settings_responses.GuidancePolicyUpdateResponse,
    operation_id="update_guidance_policy",
)
async def update_guidance_policy_endpoint(payload: settings_responses.GuidancePolicyUpdateRequest):
    """Update 3-tier guidance policy and optional 4-digit local PIN (PBKDF2-SHA256)."""
    try:
        return await asyncio.to_thread(
            update_guidance_policy,
            payload.model_dump(exclude_unset=True),
        )
    except GuidancePolicyPinException as exc:
        detail = settings_responses.GuidancePolicyPinErrorDetail(
            error_code=exc.error_code,
            message_zh=exc.message_zh,
            retry_after_seconds=exc.retry_after_seconds,
        ).model_dump()
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc
