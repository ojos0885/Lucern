"""One bounded CPU transcription worker. Never imported by the API startup path."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

from deeptutor.reading.media_assets import MediaJobError, dependencies_path, ensure_model
from deeptutor.reading.media_jobs import MediaJobService
from deeptutor.reading.store import ReadingStore
from deeptutor.services.file_io import atomic_write_json

CHUNK_SECONDS = 120
MAX_AUDIO_BYTES = 512 * 1024 * 1024
MAX_SECONDS = 4 * 3600


def download_audio(url, directory, progress, cancel, network_options=None):
    """Only official video URLs; no config files, cookies, plugins or playlists."""
    from deeptutor.reading.ingestion import parse_youtube_url
    try:
        canonical = parse_youtube_url(url).canonical_url
    except Exception as exc:
        raise MediaJobError("video_source_unsupported") from exc
    from yt_dlp import YoutubeDL
    from yt_dlp.globals import plugin_dirs
    plugin_dirs.value = []
    cached = directory / "audio.json"
    if cached.exists():
        row = json.loads(cached.read_bytes())
        path = directory / row.get("filename", "")
        if path.parent == directory and row.get("url") == canonical and path.is_file() and path.stat().st_size == row.get("size"):
            return path

    def hook(data):
        cancel()
        if data["status"] == "downloading":
            received = data.get("downloaded_bytes", 0)
            total = data.get("total_bytes")
            if received > MAX_AUDIO_BYTES or total and total > MAX_AUDIO_BYTES:
                raise MediaJobError("video_audio_too_large")
            progress("downloading_audio", received, total, "bytes")

    def allowed(info, *, incomplete=False):
        if info.get("is_live") or float(info.get("duration") or 0) > MAX_SECONDS:
            return "video_duration_limit"
        return None

    class Quiet:
        def debug(self, *_args): pass
        def warning(self, *_args): pass
        def error(self, *_args): pass

    options = {"format": "bestaudio[abr<=96][abr>=32]/bestaudio[ext=m4a]/bestaudio", "outtmpl": str(directory / "audio.%(ext)s"),
        "noplaylist": True, "playlistend": 1, "max_filesize": MAX_AUDIO_BYTES,
        "socket_timeout": 20, "retries": 1, "fragment_retries": 1, "concurrent_fragment_downloads": 1,
        "quiet": True, "no_warnings": True, "logger": Quiet(), "progress_hooks": [hook],
        "match_filter": allowed, "cachedir": False,
        "overwrites": False, "continuedl": True, "extractor_args": {},
        "skip_unavailable_fragments": False, "hls_prefer_native": True}
    if network_options is not None and network_options.get("trust_env") is False:
        options["proxy"] = network_options.get("proxy") or ""
    try:
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(canonical, download=True)
            if not info or info.get("entries") is not None:
                raise MediaJobError("video_single_episode_required")
            duration = float(info.get("duration") or 0)
            if duration > MAX_SECONDS:
                raise MediaJobError("video_duration_limit")
            path = Path(downloader.prepare_filename(info))
        if path.parent.resolve() != directory.resolve() or not path.is_file():
            raise MediaJobError("video_download_failed")
        if path.stat().st_size > MAX_AUDIO_BYTES:
            raise MediaJobError("video_audio_too_large")
        atomic_write_json(cached, {"url": canonical, "filename": path.name, "size": path.stat().st_size})
        return path
    except MediaJobError:
        raise
    except Exception as exc:
        cancel()
        raise MediaJobError("video_download_failed") from exc


def decoded_chunks(path, cancel):
    """Decode 120 seconds at a time, rather than retaining a whole lecture."""
    import av
    import numpy as np
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    buffer = bytearray()
    size = CHUNK_SECONDS * 16000 * 2
    offset = 0
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise MediaJobError("video_no_speech")
        duration = float(container.duration or 0) / av.time_base
        if duration > MAX_SECONDS:
            raise MediaJobError("video_duration_limit")
        for frame in container.decode(audio=0):
            cancel()
            for converted in resampler.resample(frame):
                buffer.extend(converted.to_ndarray().tobytes())
            while len(buffer) >= size:
                if offset + CHUNK_SECONDS > MAX_SECONDS:
                    raise MediaJobError("video_duration_limit")
                chunk = np.frombuffer(bytes(buffer[:size]), dtype=np.int16).astype(np.float32) / 32768.0
                del buffer[:size]
                yield offset, chunk, duration
                offset += CHUNK_SECONDS
        for converted in resampler.resample(None):
            buffer.extend(converted.to_ndarray().tobytes())
        if buffer:
            if offset + len(buffer) / 32000 > MAX_SECONDS:
                raise MediaJobError("video_duration_limit")
            yield offset, np.frombuffer(bytes(buffer), dtype=np.int16).astype(np.float32) / 32768.0, duration


def run(root: Path, material: str, cache: Path, nonce: str):
    service = MediaJobService(ReadingStore(root), cache)
    progress_stamp = [0.0]

    def cancel(): service.check_cancel(material, nonce)

    def progress(stage, completed=0, total=None, unit="seconds", *, force=False):
        now = time.monotonic()
        if force or now - progress_stamp[0] >= .4:
            service.progress(material, nonce, stage, completed, total, unit)
            progress_stamp[0] = now

    lease = None
    try:
        import sqlite3
        activity = os.environ.get("DEEPTUTOR_VIDEO_ACTIVITY")
        if activity:
            lease = sqlite3.connect(Path(activity).as_uri() + "?mode=rw", uri=True, timeout=0)
            lease.execute("BEGIN")
            lease.execute("PRAGMA user_version").fetchone()
        cancel()
        # Dependency imports and inference occur only after this worker starts.
        sys.path.insert(0, str(dependencies_path()))
        from filelock import FileLock, Timeout
        cache.mkdir(parents=True, exist_ok=True)
        gate = FileLock(cache / "transcription.lock")
        while True:
            cancel()
            try:
                gate.acquire(timeout=0)
                break
            except Timeout:
                time.sleep(.25)
        try:
            cancel()
            row = service._read(material)
            manifest = service.store.manifest(material)
            directory = service.directory(material)
            routes = json.loads(os.environ.get("DEEPTUTOR_VIDEO_ROUTES", "{}"))
            if row.get("source_url"):
                progress("downloading_audio", force=True)
                audio = download_audio(row["source_url"], directory, progress, cancel, routes.get("audio"))
            else:
                audio = service.store.raw_path(material)
                if audio is None or not audio.is_file():
                    raise MediaJobError("video_source_missing")
            progress("downloading_model", 0, None, "bytes", force=True)
            model_route = routes.get("model") or {}
            model_dir = ensure_model(cache, progress, cancel, proxy=model_route.get("proxy"), trust_env=model_route.get("trust_env", True))
            progress("loading_model", force=True)
            from faster_whisper import WhisperModel
            model = WhisperModel(str(model_dir), device="cpu", compute_type="int8", cpu_threads=4,
                                 num_workers=1, local_files_only=True)
            cues = []
            warnings = set()
            languages = set()
            # A new transcript revision reuses ASR chunks only when all inputs match.
            chunks = directory / ("chunks-" + row["input_signature"])
            chunks.mkdir(exist_ok=True)
            reused = 0
            for offset, signal, duration in decoded_chunks(audio, cancel):
                cancel()
                chunk_path = chunks / f"{offset:08d}.json"
                if chunk_path.exists():
                    saved = json.loads(chunk_path.read_bytes())
                    cues.extend(saved["cues"])
                    warnings.update(saved.get("warnings", []))
                    if saved["cues"]:
                        languages.add(saved.get("language"))
                    reused += 1
                else:
                    found, detected = model.transcribe(signal, language=None if row["language"] == "auto" else row["language"],
                        beam_size=5, vad_filter=True, condition_on_previous_text=False,
                        vad_parameters={"min_silence_duration_ms": 500})
                    part = []
                    part_warnings = set()
                    for segment in found:
                        cancel()
                        text = segment.text.strip()
                        if not text:
                            continue
                        if segment.avg_logprob < -.8 or segment.compression_ratio > 2.4:
                            part_warnings.add("video_check_transcript")
                        end = min(segment.end, len(signal) / 16000)
                        if end > segment.start:
                            part.append({"start": offset + segment.start, "end": offset + end, "text": text})
                        progress("transcribing", offset + end, duration or None)
                    detected_language = getattr(detected, "language", None)
                    if part:
                        languages.add(detected_language)
                    atomic_write_json(chunk_path, {"cues": part, "warnings": sorted(part_warnings), "language": detected_language})
                    cues.extend(part)
                    warnings.update(part_warnings)
                progress("transcribing", offset + len(signal) / 16000, duration or None, force=True)
            cancel()
            progress("saving", force=True)
            with service.store._locked(material):
                cancel()
                language = row["language"] if row["language"] != "auto" else (next(iter(languages)) if len(languages) == 1 else None)
                result = service.apply(material, cues, row["base_revision"], "local-whisper", language=language)
                current = service._read(material)
                service._write(material, {**current, "state": "completed", "applied_revision": result["revision"],
                    "segments": result["segments"], "reused_chunks": reused, "warnings": sorted(warnings), "error": None})
        finally:
            gate.release()
    except Exception as exc:
        import traceback
        atomic_write_json(service.directory(material) / "diagnostic.json", {
            "exception": type(exc).__name__,
            "frames": [{"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
                       for frame in traceback.extract_tb(exc.__traceback__)][-8:],
        })
        with service.store._locked(material):
            current = service._read(material)
            if current and current["run_nonce"] == nonce and current["state"] in {"queued", "downloading_audio", "downloading_model", "loading_model", "transcribing", "saving"}:
                code = str(exc) if isinstance(exc, MediaJobError) else "video_transcription_failed"
                service._write(material, {**current, "state": "cancelled" if code == "video_cancelled" else "failed", "error": code})
    finally:
        if lease is not None:
            lease.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), sys.argv[4])
