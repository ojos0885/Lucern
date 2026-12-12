"""Model selection shared by the existing document image-description passes."""

from typing import Any

from deeptutor.services.config.model_catalog import get_model_catalog_service
from deeptutor.services.config.runtime_settings import load_document_parsing_settings
from deeptutor.services.model_selection.llm import LLMSelection, list_llm_options
from deeptutor.services.model_selection.runtime import resolve_llm_config_for_selection

from .capabilities import supports_vision_declared
from .client import LLMClient, get_llm_client
from .config import LLMConfig
from .factory import complete_with_config


def _vision_support(selection: LLMSelection, config: LLMConfig) -> bool:
    """Take the verdict from the picker so the two can never disagree.

    Falls back to the resolved binding for selections the global catalog does
    not list, such as a per-user model.
    """
    for option in list_llm_options(get_model_catalog_service().load())["options"]:
        if (option["profile_id"], option["model_id"]) == (
            selection.profile_id,
            selection.model_id,
        ):
            return option["supports_vision"]
    return supports_vision_declared(None, config.binding, config.model)


def resolve_image_description_config(selection: dict[str, str]) -> LLMConfig:
    """Validate an explicit selection without installing a global override."""
    payload = LLMSelection.from_payload(selection)
    config = resolve_llm_config_for_selection(payload)
    if not _vision_support(payload, config):
        raise ValueError("The image description model must support image input.")
    return config


class _ImageDescriptionClient(LLMClient):
    def supports_multimodal_images(self) -> bool:
        """Trust the gate: this client only exists for a validated selection.

        ``self.config.binding`` is the provider detected from ``base_url``, which
        can differ from the declared binding ``resolve_image_description_config``
        validated, so re-deriving capability here would veto a valid selection.
        """
        return True

    async def complete_messages(
        self, messages: list[dict[str, Any]], **kwargs: Any
    ) -> str:
        # Keep the same resolved profile and mandatory image policy on both APIs.
        return await self.complete("", history=messages, **kwargs)

    async def complete(
        self,
        prompt: str,
        system_prompt: str | None = None,
        history: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> str:
        # The caption batcher passes this flag too; the validated verdict wins.
        kwargs.update(allow_image_fallback=False, require_image=True)
        config = self.config
        if "reasoning_effort" in kwargs:
            effort = kwargs.pop("reasoning_effort")
            if effort != getattr(config, "reasoning_effort", None):
                config = config.model_copy(update={"reasoning_effort": effort})
        # Preserve the full resolved profile (including wire API and endpoint)
        # rather than rebuilding an override from a subset of its fields.
        return await complete_with_config(
            config=config,
            prompt=prompt,
            system_prompt=system_prompt or "You are a helpful assistant.",
            messages=history or None,
            **kwargs,
        )


def get_image_description_client() -> LLMClient:
    selection = load_document_parsing_settings().get("image_description_model")
    if not selection:
        return get_llm_client()
    return _ImageDescriptionClient(resolve_image_description_config(selection), configure_env=False)
