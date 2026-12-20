"""R81 RAG engine convergence tests: strictly native + pageindex-oss with smooth legacy fallback."""

from __future__ import annotations

import pytest

from deeptutor.services.rag.factory import (
    DEFAULT_PROVIDER,
    KNOWN_PROVIDERS,
    PAGEINDEX_OSS_PROVIDER,
    RETIRED_PROVIDERS,
    list_pipelines,
    normalize_provider_name,
    retired_provider_notice,
)


def test_only_native_and_pageindex_oss_are_registered() -> None:
    ids = [item["id"] for item in list_pipelines()]
    assert ids == [DEFAULT_PROVIDER, PAGEINDEX_OSS_PROVIDER]
    assert KNOWN_PROVIDERS == frozenset({DEFAULT_PROVIDER, PAGEINDEX_OSS_PROVIDER})


@pytest.mark.parametrize(
    "retired",
    sorted(RETIRED_PROVIDERS),
)
def test_retired_providers_fallback_smoothly_to_native(retired: str) -> None:
    assert normalize_provider_name(retired) == DEFAULT_PROVIDER
    notice = retired_provider_notice(retired)
    assert retired in notice
    assert DEFAULT_PROVIDER in notice


def test_active_providers_produce_no_retired_notice() -> None:
    assert normalize_provider_name("native") == "native"
    assert retired_provider_notice("native") is None
    assert normalize_provider_name("llamaindex") == "native"
    assert normalize_provider_name("pageindex-oss") == "pageindex-oss"
    assert retired_provider_notice("llamaindex") is None
    assert retired_provider_notice("pageindex-oss") is None
    assert retired_provider_notice(None) is None
