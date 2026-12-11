"""The IR-native tree index has no model prerequisite."""

import pytest

from deeptutor.services.rag.factory import list_pipelines
from deeptutor.services.rag.preflight import engine_preflight


def test_native_tree_preflight_uses_the_local_sql_index(monkeypatch):
    monkeypatch.setattr(
        "deeptutor.services.config.resolve_llm_runtime_config",
        lambda *a, **kw: pytest.fail("looked up a model"),
    )
    assert engine_preflight("pageindex-oss")["ok"]
    assert next(p for p in list_pipelines() if p["id"] == "pageindex-oss")["configured"]
