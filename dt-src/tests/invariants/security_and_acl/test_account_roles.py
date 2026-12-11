"""Exercise normal read-only account journeys against the real ASGI app and identity store."""

from fastapi.testclient import TestClient
import pytest


@pytest.fixture
def account_client(mu_isolated_root, monkeypatch):
    from deeptutor.api.main import app
    from deeptutor.api.routers import auth as router
    from deeptutor.multi_user import identity
    from deeptutor.services import auth

    monkeypatch.setattr(router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth, "AUTH_SECRET", "local-role-contract-fixture-signing-material")
    roles = {
        "admin": "admin",
        "teacher": "teacher",
        "student": "student",
        "regular": "user",
        "learner": "user",
    }
    # Existing accounts sidestep the unrelated first-signup promotion flow.
    for name, role in roles.items():
        identity.save_user(
            name,
            "unused-fixture-password-hash",
            role=role,
            preset="learner" if name == "learner" else "standard",
        )
    headers = {
        name: {"Authorization": f"Bearer {auth.create_token(name, role)}"}
        for name, role in roles.items()
    }
    # These requests exercise routing and dependencies without starting background services.
    client = TestClient(app, base_url="http://127.0.0.1")
    try:
        yield client, headers
    finally:
        client.close()


@pytest.mark.parametrize(
    ("account", "role", "directory_status"),
    [
        ("admin", "admin", 200),
        ("teacher", "teacher", 403),
        ("student", "student", 403),
        ("regular", "user", 403),
        ("learner", "user", 403),
        ("anonymous", None, 401),
    ],
)
def test_self_profile_and_admin_directory(account_client, account, role, directory_status):
    client, accounts = account_client
    headers = accounts.get(account, {})
    profile = client.get("/api/auth/profile", headers=headers)
    if role is None:
        assert profile.status_code == 401
    else:
        assert profile.status_code == 200
        assert (profile.json()["username"], profile.json()["role"]) == (account, role)
    directory = client.get("/api/auth/users", headers=headers)
    assert directory.status_code == directory_status
    if directory_status == 200:
        assert {row["username"] for row in directory.json()} == set(accounts)


@pytest.mark.parametrize(
    ("path", "method", "surface"),
    [
        ("/api/reading/outline/bilinks", "GET", "reading"),
        ("/api/reading/outline/node-to-card", "POST", "reading"),
        ("/api/practice/closed-book/register", "POST", "chat"),
        ("/api/practice/closed-book/retests", "GET", "chat"),
        ("/api/practice/closed-book/submit", "POST", "chat"),
    ],
)
def test_native_routes_keep_their_learning_surface(path, method, surface):
    import json
    from pathlib import Path

    from deeptutor.api.routers.auth import _learning_surface_for_path

    schema = Path(__file__).resolve().parents[3] / "web/contracts/schema/openapi.json"
    operation = json.loads(schema.read_text(encoding="utf-8"))["paths"][path][method.lower()]
    assert operation["operationId"]
    assert _learning_surface_for_path(path, method, route_path=path) == surface


def test_model_configuration_is_readable_only_by_the_admin(account_client):
    client, accounts = account_client
    assert client.get("/api/settings/catalog").status_code == 401
    assert client.get("/api/settings/catalog", headers=accounts["regular"]).status_code == 403
    assert client.get("/api/settings/catalog", headers=accounts["learner"]).status_code == 403
    assert client.get("/api/settings/catalog", headers=accounts["admin"]).status_code == 200
