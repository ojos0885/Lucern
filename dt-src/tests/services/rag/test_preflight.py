from deeptutor.services.rag.preflight import engine_preflight


def test_llamaindex_preflight_returns_structured_checks() -> None:
    report = engine_preflight("llamaindex")
    assert "ok" in report
    assert isinstance(report["checks"], list)
    assert any(check["key"] == "embedding" for check in report["checks"])


def test_pageindex_oss_preflight_returns_structured_checks() -> None:
    report = engine_preflight("pageindex-oss")
    assert "ok" in report
    assert isinstance(report["checks"], list)
    assert len(report["checks"]) >= 1
