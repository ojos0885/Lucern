"""Redacted local + remote user feedback intake for Lucern's Quick Feedback modal.

Security invariants:
- NEVER embeds or ships any GitHub PAT inside the client bundle.
- ALWAYS redacts API keys / bearer tokens before persisting locally or sending remotely.
- Validates uploaded screenshots by complete decode (PNG/JPEG/WebP), count (<= 3), and size (<= 5 MiB).
- Supports three clean delivery channels targeting ``ojos0885/Lucern``'s ``feedback`` branch:
  1. Configured relay URL (``LUCERN_FEEDBACK_RELAY_URL``) -> dispatches ``user_feedback``
     (text + screenshots) straight into ``feedback`` branch via GitHub Actions.
  2. Explicit host-only env token (``LUCERN_FEEDBACK_GITHUB_TOKEN``) -> direct GitHub
     Contents API commit into ``feedback`` branch (text + screenshots + ``INDEX.md``).
  3. Zero-config default -> local archive + pre-filled GitHub Issue handoff URL labeled
     ``user-feedback`` (auto-archived into ``feedback`` branch by ``feedback-intake.yml``).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
import logging
import os
from pathlib import Path
import re
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx

from deeptutor.services.path_service import get_path_service

logger = logging.getLogger(__name__)

DEFAULT_FEEDBACK_REPO = "ojos0885/Lucern"
DEFAULT_FEEDBACK_BRANCH = "feedback"
DEFAULT_FEEDBACK_RELAY_URL = "https://lucern-feedback-relay.lucern-relay.workers.dev"
MAX_SCREENSHOTS = 3
MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024  # 5 MiB per image
MAX_REMOTE_SCREENSHOT_BYTES = 4 * 1024 * 1024  # 4 MiB per image for Cloudflare Worker / Contents API

CATEGORY_LABELS_ZH = {
    "bug": "功能异常",
    "ui": "界面排版",
    "rag": "教材与检索",
    "idea": "优化建议",
}

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:sk|pk)-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bms-[0-9a-fA-F-]{20,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{16,}\b"),
    re.compile(r"(?i)(?:api[_-]?key|token|secret)\s*[:=]\s*['\"]?[A-Za-z0-9._-]{16,}['\"]?"),
)


def redact_secrets(text: str) -> str:
    cleaned = str(text or "")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


@dataclass(frozen=True)
class ValidatedScreenshot:
    filename: str
    mime_type: str
    ext: str
    raw_bytes: bytes
    remote_bytes: bytes

    @property
    def base64_data(self) -> str:
        return base64.b64encode(self.remote_bytes).decode("ascii")


def validate_screenshot(filename: str, data_url_or_b64: str) -> ValidatedScreenshot:
    raw = str(data_url_or_b64 or "").strip()
    if raw.startswith("data:"):
        comma = raw.find(",")
        if comma == -1:
            raise ValueError("Invalid screenshot data URL.")
        raw = raw[comma + 1 :]
    try:
        blob = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValueError("Invalid screenshot base64 payload.") from exc
    if not blob:
        raise ValueError("Empty screenshot file.")
    if len(blob) > MAX_SCREENSHOT_BYTES:
        raise ValueError("Each screenshot must be 5 MB or smaller.")

    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        mime_type, ext = "image/png", "png"
    elif blob.startswith(b"\xff\xd8\xff"):
        mime_type, ext = "image/jpeg", "jpg"
    elif blob.startswith(b"RIFF") and len(blob) >= 12 and blob[8:12] == b"WEBP":
        mime_type, ext = "image/webp", "webp"
    else:
        raise ValueError("Only PNG, JPEG, and WebP screenshots are supported.")

    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(blob), formats=["PNG", "JPEG", "WEBP"]) as image:
            if max(image.size) > 8192 or image.width * image.height > 16_000_000:
                raise ValueError("Screenshot dimensions exceed the pixel budget.")
            if getattr(image, "is_animated", False):
                raise ValueError("Animated screenshots are not supported.")
            image.verify()
        with Image.open(BytesIO(blob), formats=["PNG", "JPEG", "WEBP"]) as image:
            image.load()
            oriented = ImageOps.exif_transpose(image)
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            clean = oriented.convert(mode)
            clean.info.clear()
            output = BytesIO()
            clean.save(output, format=image.format, quality=90)
    except (OSError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid or incomplete screenshot.") from exc

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(str(filename or f"screenshot.{ext}")).name)[:64]
    if not safe_name or safe_name.startswith("."):
        safe_name = f"screenshot.{ext}"
    return ValidatedScreenshot(
        filename=safe_name,
        mime_type=mime_type,
        ext=ext,
        raw_bytes=blob,
        remote_bytes=output.getvalue(),
    )


def feedback_storage_root() -> Path:
    root = get_path_service().user_data_dir / "feedback"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _collect_server_diagnostics(client_diagnostics: dict[str, Any] | None) -> dict[str, str]:
    import platform as _platform

    diag: dict[str, str] = {}
    version = "Lucern v1.0"
    commit = ""
    try:
        from deeptutor.services.app_update import detect_installation

        inst = detect_installation()
        if inst and getattr(inst, "current_version", None):
            version = f"Lucern v{inst.current_version}"
        if inst and getattr(inst, "commit", None):
            commit = str(inst.commit)[:12]
    except Exception:
        pass

    diag["version"] = f"{version} ({commit})" if commit else version
    diag["platform"] = f"{_platform.system()} {_platform.release()} ({_platform.machine()})"

    if isinstance(client_diagnostics, dict):
        for key in ("route", "language", "theme", "viewport", "app_version"):
            val = client_diagnostics.get(key)
            if val is not None and str(val).strip():
                diag[key] = redact_secrets(str(val).strip())[:160]
    return diag


def _render_markdown(
    *,
    feedback_id: str,
    created_utc: str,
    category: str,
    title: str,
    description: str,
    contact: str,
    diagnostics: dict[str, str],
    screenshot_filenames: list[str],
    asset_prefix: str = "./",
) -> str:
    cat_label = CATEGORY_LABELS_ZH.get(category, category)
    lines = [
        f"# {feedback_id}: {title}",
        "",
        f"- **提交时间**: {created_utc}",
        f"- **分类**: {cat_label} (`{category}`)",
        f"- **版本**: {diagnostics.get('version', 'Lucern v1.0')}",
    ]
    if contact:
        lines.append(f"- **联系/备注**: {contact}")
    lines.extend(["", "## 问题描述", "", description, ""])

    if screenshot_filenames:
        lines.append(f"## 补充截图 ({len(screenshot_filenames)})")
        lines.append("")
        for idx, fn in enumerate(screenshot_filenames, 1):
            lines.append(f"![反馈截图 {idx}]({asset_prefix}{fn})")
        lines.append("")

    if diagnostics:
        lines.append("## 脱敏环境诊断")
        lines.append("")
        for k, v in diagnostics.items():
            lines.append(f"- **{k}**: `{v}`")
        lines.append("")

    return "\n".join(lines)


def _build_github_issue_url(*, repo: str, feedback_id: str, category: str) -> str:
    # Free-form titles may contain the description or personal information.
    params = urlencode({
        "labels": "user-feedback",
        "title": f"[{CATEGORY_LABELS_ZH[category]}] {feedback_id}",
    })
    return f"https://github.com/{repo}/issues/new?{params}"


async def _push_via_relay(
    relay_url: str,
    *,
    feedback_id: str,
    category: str,
    title: str,
    description: str,
    contact: str,
    diagnostics: dict[str, str],
    screenshots: list[ValidatedScreenshot],
) -> tuple[bool, str, str]:
    payload = {
        "feedback_id": feedback_id,
        "category": category,
        "title": title,
        "description": description,
        "contact": contact,
        "diagnostics": diagnostics,
        "screenshots": [
            {
                "filename": f"{feedback_id}-{idx}.{s.ext}",
                "mime_type": s.mime_type,
                "base64": s.base64_data,
            }
            for idx, s in enumerate(screenshots, 1)
        ],
    }
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            res = await client.post(relay_url, json=payload)
            if 200 <= res.status_code < 300:
                report_url = ""
                try:
                    data = res.json()
                    if isinstance(data, dict):
                        report_url = str(data.get("report_url") or data.get("branch_url") or "").strip()
                except Exception:
                    pass
                return True, report_url, ""
            return False, "", f"HTTP {res.status_code}"
    except Exception as exc:
        logger.warning("Feedback relay dispatch failed: %s", exc)
        return False, "", str(exc)


async def _push_directly_to_github_branch(
    token: str,
    *,
    repo: str,
    branch: str,
    ym: str,
    feedback_id: str,
    created_utc: str,
    category: str,
    title: str,
    description: str,
    contact: str,
    diagnostics: dict[str, str],
    screenshots: list[ValidatedScreenshot],
) -> tuple[bool, str, str, int]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "lucern-feedback-client/1.0",
    }
    saved_asset_names: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
            for idx, shot in enumerate(screenshots, 1):
                asset_name = f"{feedback_id}-{idx}.{shot.ext}"
                asset_path = f"reports/{ym}/assets/{asset_name}"
                res = await client.put(
                    f"https://api.github.com/repos/{repo}/contents/{asset_path}",
                    json={
                        "message": f"feedback({feedback_id}): attach screenshot {idx}",
                        "content": shot.base64_data,
                        "branch": branch,
                    },
                )
                if not (200 <= res.status_code < 300):
                    return False, "", f"Asset upload failed (HTTP {res.status_code})", len(saved_asset_names)
                saved_asset_names.append(asset_name)

            report_md = _render_markdown(
                feedback_id=feedback_id,
                created_utc=created_utc,
                category=category,
                title=title,
                description=description,
                contact=contact,
                diagnostics=diagnostics,
                screenshot_filenames=saved_asset_names,
                asset_prefix="./assets/",
            )
            report_path = f"reports/{ym}/{feedback_id}.md"
            res = await client.put(
                f"https://api.github.com/repos/{repo}/contents/{report_path}",
                json={
                    "message": f"feedback({feedback_id}): {title[:60]}",
                    "content": base64.b64encode(report_md.encode("utf-8")).decode("ascii"),
                    "branch": branch,
                },
            )
            if not (200 <= res.status_code < 300):
                return False, "", f"Report commit failed (HTTP {res.status_code})", len(saved_asset_names)
            report_url = f"https://github.com/{repo}/blob/{branch}/{report_path}"
            return True, report_url, "", len(saved_asset_names)
    except Exception as exc:
        logger.warning("Direct GitHub feedback push failed: %s", exc)
        return False, "", str(exc), len(saved_asset_names)


async def submit_user_feedback(
    *,
    category: str,
    title: str,
    description: str,
    contact: str = "",
    include_diagnostics: bool = True,
    client_diagnostics: dict[str, Any] | None = None,
    screenshots_raw: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    norm_category = str(category or "bug").strip().lower()
    if norm_category not in CATEGORY_LABELS_ZH:
        norm_category = "bug"

    clean_desc = redact_secrets(description).strip()
    if not clean_desc:
        raise ValueError("Please enter a description of the issue or suggestion.")
    if len(clean_desc) > 8000:
        raise ValueError("Feedback description must be 8000 characters or fewer.")

    clean_title = redact_secrets(title).strip()[:120]
    if not clean_title:
        first_line = clean_desc.splitlines()[0].strip()
        clean_title = (first_line[:48] + ("..." if len(first_line) > 48 else "")) or "用户快捷反馈"
    clean_contact = redact_secrets(contact).strip()[:120]

    raw_list = list(screenshots_raw or [])
    if len(raw_list) > MAX_SCREENSHOTS:
        raise ValueError(f"At most {MAX_SCREENSHOTS} screenshots are allowed.")
    validated: list[ValidatedScreenshot] = [
        validate_screenshot(
            str(item.get("filename") or f"screenshot-{idx}.png"),
            str(item.get("data_url") or item.get("base64") or ""),
        )
        for idx, item in enumerate(raw_list, 1)
    ]

    now = datetime.now(timezone.utc)
    ym = now.strftime("%Y-%m")
    created_utc = now.strftime("%Y-%m-%d %H:%M UTC")
    feedback_id = f"FB-{now.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"

    diagnostics = (
        _collect_server_diagnostics(client_diagnostics) if include_diagnostics else {}
    )

    # 1. Always persist locally under data/user/feedback/<feedback_id>/
    entry_dir = feedback_storage_root() / feedback_id
    entry_dir.mkdir(parents=True, exist_ok=True)
    local_shot_names: list[str] = []
    for idx, shot in enumerate(validated, 1):
        shot_name = f"screenshot-{idx}.{shot.ext}"
        (entry_dir / shot_name).write_bytes(shot.raw_bytes)
        local_shot_names.append(shot_name)

    local_md = _render_markdown(
        feedback_id=feedback_id,
        created_utc=created_utc,
        category=norm_category,
        title=clean_title,
        description=clean_desc,
        contact=clean_contact,
        diagnostics=diagnostics,
        screenshot_filenames=local_shot_names,
        asset_prefix="./",
    )
    (entry_dir / "report.md").write_text(local_md, encoding="utf-8")

    repo = os.environ.get("LUCERN_FEEDBACK_REPO", DEFAULT_FEEDBACK_REPO).strip() or DEFAULT_FEEDBACK_REPO
    branch = os.environ.get("LUCERN_FEEDBACK_BRANCH", DEFAULT_FEEDBACK_BRANCH).strip() or DEFAULT_FEEDBACK_BRANCH
    branch_url = f"https://github.com/{repo}/tree/{branch}"
    github_issue_url = _build_github_issue_url(
        repo=repo, feedback_id=feedback_id, category=norm_category,
    )
    eligible = [
        shot for shot in validated
        if max(len(shot.raw_bytes), len(shot.remote_bytes)) <= MAX_REMOTE_SCREENSHOT_BYTES
    ]
    uploaded = 0
    delivered = "github_issue_handoff"
    remote_url = branch_url
    remote_error = ""

    raw_relay_env = os.environ.get("LUCERN_FEEDBACK_RELAY_URL")
    if raw_relay_env is None:
        relay_url = DEFAULT_FEEDBACK_RELAY_URL
    elif raw_relay_env.strip().lower() in {"", "off", "false", "0", "none"}:
        relay_url = ""
    else:
        relay_url = raw_relay_env.strip()
    gh_token = os.environ.get("LUCERN_FEEDBACK_GITHUB_TOKEN", "").strip()

    if relay_url:
        ok, report_url, err = await _push_via_relay(
            relay_url,
            feedback_id=feedback_id,
            category=norm_category,
            title=clean_title,
            description=clean_desc,
            contact=clean_contact,
            diagnostics=diagnostics,
            screenshots=eligible,
        )
        if ok:
            delivered = "remote_branch"
            uploaded = len(eligible)
            if report_url:
                remote_url = report_url
        else:
            remote_error = err
    elif gh_token:
        ok, report_url, err, uploaded = await _push_directly_to_github_branch(
            gh_token,
            repo=repo,
            branch=branch,
            ym=ym,
            feedback_id=feedback_id,
            created_utc=created_utc,
            category=norm_category,
            title=clean_title,
            description=clean_desc,
            contact=clean_contact,
            diagnostics=diagnostics,
            screenshots=eligible,
        )
        if ok:
            delivered = "remote_branch"
            remote_url = report_url
        else:
            remote_error = err

    return {
        "feedback_id": feedback_id,
        "delivered": delivered,
        "branch_url": remote_url,
        "github_issue_url": github_issue_url,
        "local_dir": str(entry_dir),
        "screenshot_count": len(validated),
        "accepted_count": len(validated),
        "uploaded_count": uploaded,
        "omitted_count": len(validated) - uploaded,
        "oversize_count": len(validated) - len(eligible),
        "markdown": local_md,
        **({"remote_error": remote_error} if remote_error else {}),
    }
