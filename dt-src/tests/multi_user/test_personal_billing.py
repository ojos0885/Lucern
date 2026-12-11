from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import billing
from deeptutor.multi_user.paths import get_owner_path_service
from deeptutor.services.llm import usage_ledger


def test_personal_report_and_export_only_contain_the_current_accounts_calls(as_user):
    app = FastAPI()
    app.include_router(billing.router, prefix="/billing")
    stamp = datetime(2026, 11, 5, tzinfo=timezone.utc).timestamp()
    for account, tokens in (("alice", 17), ("bob", 42)):
        with as_user(account):
            usage_ledger.record_call(
                get_owner_path_service().get_user_root() / "usage.sqlite3",
                {"call_id": account + "-call", "model": account + "-model",
                 "estimated": False, "status": "completed", "total_tokens": tokens},
                started_at=stamp,
                session_id=account + "-session",
            )

    with TestClient(app) as client:
        for account, tokens in (("alice", 17), ("bob", 42)):
            with as_user(account):
                for export in (False, True):
                    result = client.get("/billing", params={"month": "2026-11", "export": export})
                    assert result.status_code == 200
                    assert result.headers["cache-control"] == "no-store"
                    data = result.json()
                    assert data["summary"]["total_tokens"] == tokens
                    assert [row["call_id"] for row in data["rows"]] == [account + "-call"]
                    assert data["filters"]["model"] == [account + "-model"]
                assert client.get("/billing/budget-status").json()["account_id"] == account
                assert client.get("/billing/policy").status_code == 403
                assert client.put("/billing/budget", json={
                    "expected_version": 0, "request_id": "readonly-test", "record": None,
                }).status_code == 403


def test_managed_and_partner_accounts_cannot_open_billing(as_user, monkeypatch):
    app = FastAPI()
    app.include_router(billing.router, prefix="/billing")
    with TestClient(app) as client:
        for account, learner_policy in (("partner_tutor", None), ("managed", {"preset": "learner"})):
            with as_user(account):
                monkeypatch.setattr(
                    "deeptutor.multi_user.learning_access.current_learning_policy",
                    lambda: learner_policy,
                )
                assert client.get("/billing", params={"month": "2026-11"}).status_code == 403
                assert client.get("/billing/budget-status").status_code == 403
                assert client.get("/billing/free-capacity").status_code == 404
