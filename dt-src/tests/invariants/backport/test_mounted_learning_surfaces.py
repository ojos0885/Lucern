"""Check learner authorization against the exported inventory of mounted HTTP operations."""

import json
from pathlib import Path

from deeptutor.api.routers.auth import _learning_surface_for_path


def test_mounted_learning_domains_have_a_matching_surface():
    # The exporter mounts all optional modules. CI checks this inventory against the app.
    schema = Path(__file__).resolve().parents[3] / "web/contracts/schema/openapi.json"
    routes = json.loads(schema.read_text(encoding="utf-8"))["paths"]
    domains = {
        "/api/courses": "reading",
        "/api/mastery-paths": "chat",
        "/api/practice": "chat",
        "/api/question-notebook": "chat",
        "/api/reading": "reading",
        "/api/sessions": "chat",
        "/api/video-learning/materials": "reading",
        "/api/voice": "reading",
    }
    covered = set()
    for path, operations in routes.items():
        for prefix, expected in domains.items():
            if path != prefix and not path.startswith(prefix + "/"):
                continue
            for method in operations.keys() & {"get", "post", "put", "patch", "delete"}:
                assert _learning_surface_for_path(path, method, route_path=path) == expected, (
                    method,
                    path,
                )
                covered.add(prefix)
    assert covered == domains.keys()
