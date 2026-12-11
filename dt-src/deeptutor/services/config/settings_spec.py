"""Read-only setting descriptions used by setup diagnostics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

Scope = Literal["personal", "global"]
Effect = Literal["instant", "restart", "reindex"]

# Areas group rows for ``inspect_setup`` so the agent can ask about one part of
# the install ("what's my parsing set up like?") without reading everything.
Area = Literal["interface", "models", "parsing"]


@dataclass(frozen=True, slots=True)
class SettingChoice:
    """One selectable value, shaped so it can be rendered as an ask_user option.

    ``label`` / ``description`` map onto the ``{label, description}`` pair the
    ``ask_user`` card already renders, so a proposal never needs to reformat.
    ``available`` is False for a choice that is legal but not usable yet — a
    parsing engine whose package is not installed — which the setup agent turns
    into an install offer rather than hiding.
    """

    value: str
    label: str
    description: str = ""
    available: bool = True
    current: bool = False


@dataclass(frozen=True, slots=True)
class SettingSpec:
    """A setting and its visible choices."""

    key: str
    area: Area
    scope: Scope
    effect: Effect
    label: str
    summary: str
    read: Callable[[], str]
    choices: Callable[[], tuple[SettingChoice, ...]]
    effect_detail: str = ""
# --------------------------------------------------------------------------
# interface.json rows (personal scope)
# --------------------------------------------------------------------------

_LANGUAGE_CHOICES: tuple[tuple[str, str, str], ...] = (
    ("en", "English", "Interface and replies in English."),
    ("zh", "简体中文", "Interface and replies in Simplified Chinese."),
)

_RESPONSE_LANGUAGE_CHOICES: tuple[tuple[str, str, str], ...] = (
    ("en", "English", "Replies in English."),
    ("zh", "简体中文", "Replies in Simplified Chinese."),
)

_THEME_CHOICES: tuple[tuple[str, str, str], ...] = (
    ("system", "System", "Follow the operating system appearance."),
    ("light", "Warm Paper", "Warm paper and ink for daytime reading."),
    ("dark", "Dark", "Dark theme."),
)


def _read_ui(key: str, default: str) -> Callable[[], str]:
    def _read() -> str:
        from deeptutor.services.settings.interface_settings import get_ui_settings

        value = get_ui_settings().get(key, default)
        return str(value or default)

    return _read


def _static_choices(
    rows: tuple[tuple[str, str, str], ...],
    current: Callable[[], str],
) -> Callable[[], tuple[SettingChoice, ...]]:
    def _choices() -> tuple[SettingChoice, ...]:
        active = current()
        return tuple(
            SettingChoice(value=value, label=label, description=desc, current=value == active)
            for value, label, desc in rows
        )

    return _choices


def _interface_specs() -> list[SettingSpec]:
    language_read = _read_ui("language", "en")
    response_read = _read_ui("response_language", "en")
    theme_read = _read_ui("theme", "system")
    return [
        SettingSpec(
            key="interface.language",
            area="interface",
            scope="personal",
            effect="instant",
            label="Interface language",
            summary="Language of the DeepTutor UI (menus, buttons, settings).",
            read=language_read,
            choices=_static_choices(_LANGUAGE_CHOICES, language_read),
        ),
        SettingSpec(
            key="interface.response_language",
            area="interface",
            scope="personal",
            effect="instant",
            label="Reply language",
            summary="Language the assistant writes its answers in.",
            read=response_read,
            choices=_static_choices(_RESPONSE_LANGUAGE_CHOICES, response_read),
            effect_detail="Applies from the next turn onwards.",
        ),
        SettingSpec(
            key="interface.theme",
            area="interface",
            scope="personal",
            effect="instant",
            label="Theme",
            summary="Visual theme of the web interface.",
            read=theme_read,
            choices=_static_choices(_THEME_CHOICES, theme_read),
        ),
    ]


# --------------------------------------------------------------------------
# document_parsing.json rows (global scope)
# --------------------------------------------------------------------------


def _read_parsing_engine() -> str:
    from deeptutor.services.config.runtime_settings import get_runtime_settings_service

    settings = get_runtime_settings_service().load_document_parsing()
    return str(settings.get("engine") or "text_only")


def _parsing_engine_choices() -> tuple[SettingChoice, ...]:
    """Engine options, with availability answered by the engine registry itself.

    ``list_engines`` reports whether each engine's package actually imports, so
    an engine that merely *could* be installed still appears — the setup agent
    turns an unavailable choice into an install offer instead of pretending the
    engine does not exist.
    """
    from deeptutor.modules.catalog import module_enabled

    if not module_enabled("parsing"):
        return ()
    from deeptutor.services.parsing.engines._install import installable_engines
    from deeptutor.services.parsing.engines.factory import list_engines

    active = _read_parsing_engine()
    installable = installable_engines()
    out: list[SettingChoice] = []
    for engine in list_engines():
        engine_id = str(engine.get("id") or "")
        if not engine_id:
            continue
        available = bool(engine.get("available"))
        description = str(engine.get("description") or "")
        if not available:
            description = (
                f"{description} Not installed yet"
                f"{'; can be installed in one step.' if engine_id in installable else '.'}"
            ).strip()
        out.append(
            SettingChoice(
                value=engine_id,
                label=str(engine.get("name") or engine_id),
                description=description,
                available=available,
                current=engine_id == active,
            )
        )
    return tuple(out)


def _parsing_specs() -> list[SettingSpec]:
    return [
        SettingSpec(
            key="document_parsing.engine",
            area="parsing",
            scope="global",
            effect="instant",
            label="Document parsing engine",
            summary=(
                "Which engine converts uploaded PDFs and Office files into text. "
                "Heavier engines read layout, tables and formulas more faithfully."
            ),
            read=_read_parsing_engine,
            choices=_parsing_engine_choices,
            effect_detail=(
                "Applies to documents parsed from now on; already-parsed documents keep "
                "their existing text until they are re-uploaded."
            ),
        )
    ]


# --------------------------------------------------------------------------
# model_catalog.json rows (global scope)
# --------------------------------------------------------------------------

# ``llm`` and ``embedding`` select a profile *and* a model, so their value is
# the composite below; ``search`` selects a profile alone.
_COMPOSITE_SEPARATOR = "::"


def _compose(profile_id: str, model_id: str) -> str:
    return f"{profile_id}{_COMPOSITE_SEPARATOR}{model_id}"


def _catalog_service():
    from deeptutor.services.config.model_catalog import get_model_catalog_service

    return get_model_catalog_service()


def _read_catalog_model(service_name: str) -> Callable[[], str]:
    def _read() -> str:
        service = _catalog_service()
        catalog = service.load()
        profile = service.get_active_profile(catalog, service_name)
        model = service.get_active_model(catalog, service_name)
        if not profile:
            return ""
        return _compose(str(profile.get("id") or ""), str((model or {}).get("id") or ""))

    return _read


def _catalog_model_choices(service_name: str) -> Callable[[], tuple[SettingChoice, ...]]:
    def _choices() -> tuple[SettingChoice, ...]:
        service = _catalog_service()
        catalog = service.load()
        active = _read_catalog_model(service_name)()
        out: list[SettingChoice] = []
        for profile in catalog.get("services", {}).get(service_name, {}).get("profiles", []) or []:
            profile_id = str(profile.get("id") or "")
            profile_name = str(profile.get("name") or profile_id)
            binding = str(profile.get("binding") or "")
            for model in profile.get("models", []) or []:
                model_id = str(model.get("id") or "")
                value = _compose(profile_id, model_id)
                model_name = str(model.get("name") or model.get("model") or model_id)
                out.append(
                    SettingChoice(
                        value=value,
                        label=f"{model_name} · {profile_name}",
                        description=f"Served by {binding or 'an OpenAI-compatible endpoint'}.",
                        current=value == active,
                    )
                )
        return tuple(out)

    return _choices


def _read_catalog_profile(service_name: str) -> Callable[[], str]:
    def _read() -> str:
        service = _catalog_service()
        profile = service.get_active_profile(service.load(), service_name)
        return str((profile or {}).get("id") or "")

    return _read


def _catalog_profile_choices(service_name: str) -> Callable[[], tuple[SettingChoice, ...]]:
    def _choices() -> tuple[SettingChoice, ...]:
        from deeptutor.services.config.provider_runtime import SEARCH_PROVIDERS

        service = _catalog_service()
        catalog = service.load()
        active = _read_catalog_profile(service_name)()
        out: list[SettingChoice] = []
        for profile in catalog.get("services", {}).get(service_name, {}).get("profiles", []) or []:
            profile_id = str(profile.get("id") or "")
            provider = str(profile.get("provider") or "")
            spec = SEARCH_PROVIDERS.get(provider)
            has_key = bool(str(profile.get("api_key") or "").strip())
            needs_key = bool(spec and spec.requires_api_key)
            description = f"{spec.label} provider." if spec else f"{provider} provider."
            if needs_key and not has_key:
                description += " No API key stored yet."
            out.append(
                SettingChoice(
                    value=profile_id,
                    label=str(profile.get("name") or provider or profile_id),
                    description=description,
                    available=not (needs_key and not has_key),
                    current=profile_id == active,
                )
            )
        return tuple(out)

    return _choices


def _catalog_specs() -> list[SettingSpec]:
    return [
        SettingSpec(
            key="catalog.llm",
            area="models",
            scope="global",
            effect="instant",
            label="Chat model",
            summary="The language model that answers in chat and drives every capability.",
            read=_read_catalog_model("llm"),
            choices=_catalog_model_choices("llm"),
            effect_detail="Applies from the next turn onwards.",
        ),
        SettingSpec(
            key="catalog.embedding",
            area="models",
            scope="global",
            effect="reindex",
            label="Embedding model",
            summary="The model that turns documents into vectors for knowledge-base search.",
            read=_read_catalog_model("embedding"),
            choices=_catalog_model_choices("embedding"),
            effect_detail=(
                "Existing knowledge bases were indexed with the previous model and must be "
                "rebuilt before they can be searched again — vectors from two different "
                "models are not comparable."
            ),
        ),
        SettingSpec(
            key="catalog.search",
            area="models",
            scope="global",
            effect="instant",
            label="Web search provider",
            summary="Which service answers web_search calls.",
            read=_read_catalog_profile("search"),
            choices=_catalog_profile_choices("search"),
            effect_detail="Applies from the next search onwards.",
        ),
    ]


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------


def setting_specs() -> dict[str, SettingSpec]:
    """All inspectable rows, keyed by ``key``, in stable presentation order.

    Built per call rather than at import time: every row closes over deferred
    imports, and building lazily keeps this module importable from
    ``deeptutor.capabilities`` without closing an import cycle.
    """
    rows = [*_interface_specs(), *_parsing_specs(), *_catalog_specs()]
    return {spec.key: spec for spec in rows}


def get_setting_spec(key: str) -> SettingSpec | None:
    return setting_specs().get(str(key or "").strip())


def specs_for_area(area: str) -> tuple[SettingSpec, ...]:
    wanted = str(area or "").strip().lower()
    return tuple(spec for spec in setting_specs().values() if not wanted or spec.area == wanted)


SETTING_AREAS: tuple[str, ...] = ("interface", "models", "parsing")

__all__ = [
    "SETTING_AREAS",
    "Area",
    "Effect",
    "Scope",
    "SettingChoice",
    "SettingSpec",
    "get_setting_spec",
    "setting_specs",
    "specs_for_area",
]
