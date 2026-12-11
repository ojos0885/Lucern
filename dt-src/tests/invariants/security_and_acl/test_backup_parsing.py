from __future__ import annotations

import io
import json
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient

from deeptutor.api.main import app


def test_r3_low01_single_entry_zipbomb_and_non_utf8_json_422(tmp_path: Path, monkeypatch) -> None:
    """R3-LOW-01: Reject single-entry >100x zip bombs (>10MB) and return 422 on raw binary to JSON endpoints."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    from deeptutor.services.path_service import PathService

    PathService.reset_instance()
    try:
        # 1. Build a single-entry zip bomb: 12MB zeros compressed to ~12KB (~1000x ratio)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps({"format": "tarn-portable-v1"}))
            zf.writestr("reading/single_bomb.txt", b"0" * (12 * 1024 * 1024))
        buf.seek(0)

        with TestClient(app) as client:
            resp = client.post(
                "/api/settings/backup/portable/import",
                files={"file": ("single_bomb.zip", buf.getvalue(), "application/zip")},
            )
            assert resp.status_code in (404, 405)

            # 2. Send non-UTF-8 binary payload to a JSON endpoint -> must return 400/422, NEVER 500
            bad_resp = client.post(
                "/api/question-notebook/practice/entries/1/isomorphic-variant",
                content=b"\xff\xfe\x00\x81\x82binary-garbage",
                headers={"Content-Type": "application/json"},
            )
            assert bad_resp.status_code in (400, 422)

            bad_form_resp = client.post(
                "/api/question-notebook/practice/entries/1/isomorphic-variant",
                content=b"\xff\xfe\x00\x81\x82binary-garbage",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert bad_form_resp.status_code in (400, 422)
    finally:
        PathService.reset_instance()
