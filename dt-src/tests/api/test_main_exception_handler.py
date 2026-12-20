from __future__ import annotations

from collections.abc import Iterator

from fastapi.testclient import TestClient
import pytest


@pytest.fixture
def client_with_failing_route() -> Iterator[TestClient]:
    from deeptutor.api.main import app

    @app.get("/api/__test_unhandled_exception__")
    def _raise_unhandled() -> None:
        raise RuntimeError("intentional test failure")

    client = TestClient(app, raise_server_exceptions=False)
    try:
        yield client
    finally:
        # This is the actual process-wide app. Never leave the throwing route
        # in the routing table or the cached schema used by a later export.
        app.router.routes[:] = [
            route
            for route in app.router.routes
            if getattr(route, "endpoint", None) is not _raise_unhandled
        ]
        app.openapi_schema = None
        client.close()


def test_unhandled_exception_returns_json_error(client_with_failing_route: TestClient) -> None:
    response = client_with_failing_route.get("/api/__test_unhandled_exception__")

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["type"] == "InternalServerError"
    assert body["trace_id"]
    assert body["detail"] == f"Internal server error (trace_id={body['trace_id']})"
    assert "intentional test failure" not in body["detail"]


def test_unhandled_exception_response_carries_cors_headers(
    client_with_failing_route: TestClient,
) -> None:
    """The 500 must travel back out through CORSMiddleware.

    An ``@app.exception_handler(Exception)`` is installed on Starlette's
    outermost ServerErrorMiddleware, so its response skips CORS entirely and a
    cross-origin caller sees an opaque CORS failure rather than the JSON body
    above — defeating the point of returning JSON at all. The boundary is a
    middleware registered inside CORS precisely so this header survives.
    """
    client = client_with_failing_route
    origin = "http://localhost:3000"

    ok = client.get("/health/live", headers={"Origin": origin})
    error = client.get("/api/__test_unhandled_exception__", headers={"Origin": origin})

    assert error.status_code == 500
    # Whatever the CORS policy grants a normal response, it must also grant this one.
    assert error.headers.get("access-control-allow-origin") == ok.headers.get(
        "access-control-allow-origin"
    )
    assert error.headers.get("access-control-allow-origin") is not None
