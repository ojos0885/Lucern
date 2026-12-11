import pytest

from deeptutor.api import local_origin_guard as origin
from deeptutor.api.module_routes import route_dependencies
from deeptutor.api.routers.auth import require_admin, require_auth, require_learning_surface


def test_all_routes_require_explicit_tiers_and_new_modules_cannot_publish_public_routes():
    assert route_dependencies("deeptutor.api.routers.auth:router", "public") == []
    for policy, guard in (
        ("authenticated", require_auth),
        ("learning", require_learning_surface),
        ("admin", require_admin),
    ):
        assert route_dependencies("example:router", policy)[0].dependency is guard
    for policy in ("", "public", "anonymous"):
        with pytest.raises(ValueError):
            route_dependencies("example:router", policy)


@pytest.mark.parametrize(
    "path",
    [
        "/api/settings/tests/llm/start",
        "/api/system/test/llm",
        "/api/memory/settings",
        "/api/capabilities/settings",
        "/api/knowledge-bases/probe-folder",
        "/api/knowledge-bases/project/link-folder",
    ],
)
def test_privileged_json_endpoints_accept_native_requests_and_reject_form_submissions(
    path, monkeypatch
):
    monkeypatch.setattr(origin, "load_auth_settings", lambda: {"enabled": False})
    scope = {"type": "http", "method": "POST", "path": path, "client": ("127.0.0.1", 1234)}

    def decide(content_type):
        return origin._evaluate_scope(
            {**scope, "headers": [(b"host", b"localhost"), (b"content-type", content_type)]}
        )

    assert decide(b"application/json") is None
    assert decide(b"multipart/form-data; boundary=form")[0] == 415
