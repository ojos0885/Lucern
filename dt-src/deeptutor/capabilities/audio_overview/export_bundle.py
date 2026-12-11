"""Offline Pocket bundle packager (``lucern-episode-{episode_id}.zip``) for L3-B Lucern Pocket.

Freezes the flat zero-traversal archive contract (ADR-AUDIO-2.0 §5.3 + D-AUD-2):
- ``bundle.json`` (schema_version=1, kind="lucern_pocket_audio_bundle", sha256 manifest)
- ``audio.wav`` (default pure-Python 24 kHz mono) or optional ``audio.mp3`` ONLY when
  ``prefer_mp3=True`` AND local ``ffmpeg`` is detected on PATH
- ``episode.manifest.json`` (exact ms timings, KaTeX display_text, citations, entry_id)
- ``subtitles.vtt`` (WebVTT)
- ``subtitles.lrc`` (mobile lock-screen synced lyrics)
- ``transcript.md`` (full Markdown study notes with LaTeX formulas)
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
import zipfile

from deeptutor.services.file_io import atomic_write_json
from deeptutor.utils.subprocess_env import build_sanitized_env

_SAFE_EPISODE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,80}$")


def validate_episode_id(episode_id: str) -> str:
    clean = (episode_id or "").strip()
    if not _SAFE_EPISODE_ID_RE.fullmatch(clean):
        raise ValueError(f"Invalid episode_id: {episode_id!r}")
    return clean


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _episode_registry_path() -> Path:
    from deeptutor.multi_user.paths import get_account_path_service

    settings_dir = get_account_path_service().get_settings_dir()
    settings_dir.mkdir(parents=True, exist_ok=True)
    return settings_dir / "audio_overview_episodes.json"


def register_published_episode(
    *,
    episode_id: str,
    audio_path: Path,
    manifest_path: Path,
    vtt_path: Path,
    lrc_path: Path,
    transcript_path: Path,
) -> None:
    """Record published episode artifact paths so ``export-bundle`` can package them safely."""
    ep = validate_episode_id(episode_id)
    reg_path = _episode_registry_path()
    try:
        current = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.is_file() else {}
    except (OSError, ValueError):
        current = {}
    if not isinstance(current, dict):
        current = {}
    current[ep] = {
        "audio_path": str(audio_path.resolve()),
        "manifest_path": str(manifest_path.resolve()),
        "vtt_path": str(vtt_path.resolve()),
        "lrc_path": str(lrc_path.resolve()),
        "transcript_path": str(transcript_path.resolve()),
    }
    # Keep registry bounded to most recent 200 episodes
    if len(current) > 200:
        keys = list(current.keys())[-200:]
        current = {k: current[k] for k in keys}
    try:
        atomic_write_json(reg_path, current)
    except OSError:
        pass


def lookup_published_episode(episode_id: str) -> dict[str, Path] | None:
    ep = validate_episode_id(episode_id)
    reg_path = _episode_registry_path()
    if not reg_path.is_file():
        return None
    try:
        current = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entry = current.get(ep) if isinstance(current, dict) else None
    if not isinstance(entry, dict):
        return None
    paths = {k: Path(str(v)) for k, v in entry.items() if isinstance(v, str) and v}
    if not paths.get("audio_path") or not paths["audio_path"].is_file():
        return None
    if not paths.get("manifest_path") or not paths["manifest_path"].is_file():
        return None
    return paths


def _maybe_transcode_wav_to_mp3(wav_bytes: bytes) -> bytes | None:
    """Optional Pocket MP3 slimming ONLY when local ffmpeg is detected (D-AUD-2)."""
    if shutil.which("ffmpeg") is None:
        return None
    with tempfile.TemporaryDirectory(prefix="lucern-pocket-mp3-") as tmp:
        src = Path(tmp) / "in.wav"
        dst = Path(tmp) / "out.mp3"
        src.write_bytes(wav_bytes)
        try:
            proc = subprocess.run(  # nosec B607 - fixed argv, no shell
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-i",
                    str(src),
                    "-codec:a",
                    "libmp3lame",
                    "-b:a",
                    "80k",
                    "-y",
                    str(dst),
                ],
                capture_output=True,
                check=False,
                timeout=90,
                env=build_sanitized_env(),
            )
            if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
                return dst.read_bytes()
        except Exception:
            return None
    return None


def build_pocket_episode_bundle_zip(
    *,
    episode_id: str,
    audio_path: Path,
    manifest_path: Path,
    vtt_path: Path | None = None,
    lrc_path: Path | None = None,
    transcript_path: Path | None = None,
    prefer_mp3: bool = False,
) -> bytes:
    """Build a flat, zero-path-traversal ``lucern-episode-{episode_id}.zip`` in memory."""
    ep = validate_episode_id(episode_id)
    audio_bytes = audio_path.read_bytes()
    manifest_bytes = manifest_path.read_bytes()
    manifest_obj: dict[str, Any] = json.loads(manifest_bytes.decode("utf-8"))

    audio_ext = audio_path.suffix.lower()
    audio_filename = "audio.mp3" if audio_ext == ".mp3" else "audio.wav"
    if prefer_mp3 and audio_filename == "audio.wav":
        mp3_bytes = _maybe_transcode_wav_to_mp3(audio_bytes)
        if mp3_bytes:
            audio_bytes = mp3_bytes
            audio_filename = "audio.mp3"

    from deeptutor.capabilities.audio_overview.audio_stitch import build_lrc, build_webvtt

    vtt_bytes = (
        vtt_path.read_bytes()
        if (vtt_path is not None and vtt_path.is_file())
        else build_webvtt(manifest_obj).encode("utf-8")
    )
    lrc_bytes = (
        lrc_path.read_bytes()
        if (lrc_path is not None and lrc_path.is_file())
        else build_lrc(manifest_obj).encode("utf-8")
    )
    notes_bytes = (
        transcript_path.read_bytes()
        if (transcript_path is not None and transcript_path.is_file())
        else f"# {manifest_obj.get('title', ep)}\n".encode("utf-8")
    )

    files: dict[str, bytes] = {
        audio_filename: audio_bytes,
        "episode.manifest.json": manifest_bytes,
        "subtitles.vtt": vtt_bytes,
        "subtitles.lrc": lrc_bytes,
        "transcript.md": notes_bytes,
    }
    bundle_meta = {
        "schema_version": 1,
        "kind": "lucern_pocket_audio_bundle",
        "episode_id": ep,
        "audio_file": audio_filename,
        "manifest_file": "episode.manifest.json",
        "vtt_file": "subtitles.vtt",
        "lrc_file": "subtitles.lrc",
        "notes_file": "transcript.md",
        "sha256": {name: _sha256_bytes(blob) for name, blob in files.items()},
    }
    files["bundle.json"] = (json.dumps(bundle_meta, ensure_ascii=False, indent=2) + "\n").encode(
        "utf-8"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname in sorted(files.keys()):
            # Strictly flat member names — zero slashes or traversal segments
            assert "/" not in arcname and "\\" not in arcname and ".." not in arcname
            zf.writestr(arcname, files[arcname])
    return buf.getvalue()
