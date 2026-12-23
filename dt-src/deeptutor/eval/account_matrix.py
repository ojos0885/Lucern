"""Read-only account journeys on a fresh local ASGI installation."""

from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROLES = {
    "admin": "admin",
    "teacher": "teacher",
    "student": "student",
    "regular": "user",
    "learner": "user",
}


READ_SURFACES = {
    "modules": "/api/modules",
    "reader": "/api/reading/materials",
    "categories": "/api/question-notebook/categories",
    "notebooks": "/api/notebooks",
    "journal": "/api/learning-journal",
    "mastery": "/api/mastery-paths/progress",
    "recording": "/api/memory/recording",
    "knowledge": "/api/knowledge-bases",
}


def _probe(root):
    from deeptutor.multi_user import identity
    from deeptutor.runtime.home import get_runtime_home

    if root != get_runtime_home().resolve() or not identity.USERS_FILE.resolve().is_relative_to(
        root
    ):
        raise RuntimeError("Evaluation account store must be inside its private runtime")
    import secrets

    from fastapi.testclient import TestClient

    from deeptutor.api.main import app
    from deeptutor.api.routers import auth as routes
    from deeptutor.services import auth

    routes.AUTH_ENABLED = auth.AUTH_ENABLED = True
    auth.AUTH_SECRET = secrets.token_urlsafe(48)
    for name, role in ROLES.items():
        identity.save_user(
            name,
            "fixture-account-without-password-login",
            role=role,
            preset="learner" if name == "learner" else "standard",
        )
    observations = {}
    client = TestClient(app, base_url="http://127.0.0.1")
    try:
        for name in (*ROLES, "anonymous"):
            headers = (
                {"Authorization": "Bearer " + auth.create_token(name, ROLES[name])}
                if name in ROLES
                else {}
            )
            profile = client.get("/api/auth/profile", headers=headers)
            directory = client.get("/api/auth/users", headers=headers)
            settings = client.get("/api/settings/catalog", headers=headers)
            rows = directory.json() if directory.status_code == 200 else []
            observations[name] = {
                "profile": profile.status_code,
                "directory": directory.status_code,
                "model_catalog": settings.status_code,
                "own_profile": profile.status_code == 200
                and profile.json().get("username") == name,
                "directory_count": len(rows),
                **{
                    field: client.get(path, headers=headers).status_code
                    for field, path in READ_SURFACES.items()
                },
            }
    finally:
        client.close()
    return observations


@lru_cache(maxsize=1)
def account_matrix():
    with TemporaryDirectory(prefix="lucern-eval-acl-") as directory:
        root = Path(directory).resolve()
        env = dict(
            os.environ,
            DEEPTUTOR_HOME=str(root),
            DEEPTUTOR_DATA_DIR=str(root / "data"),
            DEEPTUTOR_USER_DIR=str(root / "data" / "user"),
            OPEN_DEEPTUTOR_TEST_HOME=str(root),
            PYTHONUTF8="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        output = root / "acl.json"
        proc = subprocess.run(
            # File execution only exposes the eval subdirectory. Resolve the
            # package from this installation, even if the caller changed cwd.
            [sys.executable, "-m", "deeptutor.eval.account_matrix", str(root), str(output)],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            capture_output=True,
            timeout=60,
            check=False,
        )
        if proc.returncode or not output.is_file():
            raise RuntimeError("ASGI account evaluation did not finish")
        return json.loads(output.read_text(encoding="utf8"))


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    target = Path(sys.argv[2]).resolve()
    if target.parent != root or target.exists():
        raise ValueError("Evaluation result must be new and local to its runtime")
    target.write_text(json.dumps(_probe(root)), encoding="utf8")
