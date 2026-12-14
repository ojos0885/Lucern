from __future__ import annotations

import asyncio
import base64
from pathlib import Path
import pytest

from deeptutor.services.feedback_intake import (
    redact_secrets,
    submit_user_feedback,
    validate_screenshot,
)

TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_redact_secrets_strips_api_keys_and_tokens():
    text = (
        "My key is pk-abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuv and "
        "sk-1234567890abcdef1234567890 and Bearer eyJhbGciOiJIUzI1NiJ9.payload "
        "and ghp_1234567890abcdef1234567890"
    )
    redacted = redact_secrets(text)
    assert "pk-abcdef" not in redacted
    assert "sk-123456" not in redacted
    assert "eyJhbGci" not in redacted
    assert "ghp_123456" not in redacted
    assert redacted.count("[REDACTED]") >= 4


def test_validate_screenshot_accepts_png_and_rejects_non_images():
    data_url = "data:image/png;base64," + base64.b64encode(TINY_PNG).decode("ascii")
    shot = validate_screenshot("../evil/shot 1.png", data_url)
    assert shot.ext == "png"
    assert shot.mime_type == "image/png"
    assert "/" not in shot.filename and ".." not in shot.filename

    bad_b64 = base64.b64encode(b"<html>not an image</html>").decode("ascii")
    with pytest.raises(ValueError, match="PNG, JPEG, and WebP"):
        validate_screenshot("bad.html", bad_b64)


def test_submit_user_feedback_archives_locally_and_builds_issue_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("LUCERN_FEEDBACK_RELAY_URL", "off")
    monkeypatch.delenv("LUCERN_FEEDBACK_GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(
        "deeptutor.services.feedback_intake.feedback_storage_root",
        lambda: tmp_path,
    )

    data_url = "data:image/png;base64," + base64.b64encode(TINY_PNG).decode("ascii")
    res = asyncio.run(
        submit_user_feedback(
            category="ui",
            title="右边栏预览异常",
            description="打开第 25 页时报错，附带测试 key pk-abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuv",
            include_diagnostics=True,
            client_diagnostics={"route": "/chat", "language": "zh", "theme": "light"},
            screenshots_raw=[{"filename": "bug.png", "data_url": data_url}],
        )
    )

    assert res["delivered"] == "github_issue_handoff"
    assert res["screenshot_count"] == 1
    assert "labels=user-feedback" in res["github_issue_url"]
    assert "pk-abcdef" not in res["markdown"]
    assert "[REDACTED]" in res["markdown"]

    local_dir = Path(res["local_dir"])
    assert (local_dir / "report.md").is_file()
    assert (local_dir / "screenshot-1.png").read_bytes() == TINY_PNG


def test_submit_user_feedback_uses_default_relay_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from deeptutor.services import feedback_intake

    monkeypatch.delenv("LUCERN_FEEDBACK_RELAY_URL", raising=False)
    monkeypatch.delenv("LUCERN_FEEDBACK_GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(feedback_intake, "feedback_storage_root", lambda: tmp_path)

    captured: dict[str, object] = {}

    async def fake_relay(relay_url: str, **kwargs):
        captured["relay_url"] = relay_url
        captured["shots"] = len(kwargs.get("screenshots") or [])
        return True, "https://github.com/ojos0885/Lucern/blob/feedback/reports/2026-12/FB-test.md", ""

    monkeypatch.setattr(feedback_intake, "_push_via_relay", fake_relay)

    data_url = "data:image/png;base64," + base64.b64encode(TINY_PNG).decode("ascii")
    res = asyncio.run(
        submit_user_feedback(
            category="bug",
            title="默认中转直传测试",
            description="验证默认使用已部署的 Cloudflare Worker 中转",
            screenshots_raw=[{"filename": "shot.png", "data_url": data_url}],
        )
    )
    assert feedback_intake.DEFAULT_FEEDBACK_RELAY_URL == "https://feedback.lucern.cc"
    assert captured["relay_url"] == "https://feedback.lucern.cc"
    assert captured["shots"] == 1
    assert res["delivered"] == "remote_branch"
    assert res["branch_url"].endswith("FB-test.md")


def test_screenshot_rejects_truncation_and_pixel_overflow_and_strips_exif():
    from io import BytesIO
    from PIL import Image

    def encode(blob):
        return base64.b64encode(blob).decode("ascii")

    with pytest.raises(ValueError):
        validate_screenshot("broken.png", encode(TINY_PNG[:-12]))
    for size in [(8193, 1), (4001, 4000)]:
        buffer = BytesIO()
        Image.new("1", size).save(buffer, format="PNG")
        with pytest.raises(ValueError, match="pixel budget"):
            validate_screenshot("large.png", encode(buffer.getvalue()))
    exif = Image.Exif()
    exif[274], exif[315] = 6, "fixture-author"
    buffer = BytesIO()
    Image.new("RGB", (5, 3)).save(buffer, format="JPEG", exif=exif)
    shot = validate_screenshot("oriented.jpg", encode(buffer.getvalue()))
    with Image.open(BytesIO(base64.b64decode(shot.base64_data))) as clean:
        assert not clean.getexif()
        assert clean.size == (3, 5)


def test_feedback_counts_skipped_remote_images_and_never_encodes_body(tmp_path, monkeypatch):
    from deeptutor.services import feedback_intake as intake

    monkeypatch.setattr(intake, "feedback_storage_root", lambda: tmp_path)
    monkeypatch.setenv("LUCERN_FEEDBACK_RELAY_URL", "https://example.invalid")
    monkeypatch.delenv("LUCERN_FEEDBACK_GITHUB_TOKEN", raising=False)

    async def relay(url, **kwargs):
        assert len(kwargs["screenshots"]) == 1
        return True, "", ""

    monkeypatch.setattr(intake, "_push_via_relay", relay)
    shots = [{"base64": base64.b64encode(blob).decode("ascii")}
             for blob in (TINY_PNG, TINY_PNG + bytes(4 * 1024 * 1024))]
    result = asyncio.run(submit_user_feedback(
        category="bug", title="", description="private-description", contact="private-contact",
        include_diagnostics=False, screenshots_raw=shots,
    ))
    assert "private" not in result["github_issue_url"] and "body=" not in result["github_issue_url"]
    assert result["accepted_count"] == result["screenshot_count"] == 2
    assert result["uploaded_count"] == result["omitted_count"] == result["oversize_count"] == 1
