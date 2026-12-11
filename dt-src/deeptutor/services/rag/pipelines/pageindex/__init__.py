"""Compatibility tools for historical PageIndex OSS knowledge bases."""

from __future__ import annotations

from .pipeline import PageIndexPipeline


def _bound_pageindex_provider(kb_name: str | None) -> str | None:
    if not kb_name:
        return None
    try:
        from deeptutor.multi_user.knowledge_access import resolve_kb
        from deeptutor.services.rag.provider_binding import resolve_bound_provider

        resource = resolve_kb(kb_name, require_write=False)
        return resolve_bound_provider(resource.base_dir, resource.name)
    except Exception:
        return None


def is_pageindex_kb(kb_name: str | None) -> bool:
    from deeptutor.services.rag.factory import PAGEINDEX_OSS_PROVIDER

    return _bound_pageindex_provider(kb_name) == PAGEINDEX_OSS_PROVIDER


def validate_pageindex_oss_selection(knowledge_bases: list[str]) -> None:
    from deeptutor.services.rag.factory import PAGEINDEX_OSS_PROVIDER

    selected = [
        name
        for name in dict.fromkeys(str(item or "").strip() for item in knowledge_bases)
        if name and _bound_pageindex_provider(name) == PAGEINDEX_OSS_PROVIDER
    ]
    if len(selected) > 1:
        from deeptutor.multi_user.knowledge_access import resolve_kb
        from deeptutor.services.rag.native_search import registered_scope

        selected = [
            name
            for name in selected
            if (
                (resource := resolve_kb(name, require_write=False))
                and registered_scope(resource.base_dir, resource.name, PAGEINDEX_OSS_PROVIDER, {})
                is None
            )
        ]
    if len(selected) > 1:
        raise ValueError(
            "Select at most one PageIndex OSS knowledge base per request. "
            f"Selected: {', '.join(selected)}"
        )


__all__ = ["PageIndexPipeline", "is_pageindex_kb", "validate_pageindex_oss_selection"]
