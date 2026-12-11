"""Isolated out-of-process Whisper sidecar worker (ADR-VID-200 T-05 & §2.3).

Invariants:
- Runs strictly in a separate OS child process so `ResourceGuard` CRITICAL can
  terminate/kill it immediately and return 100% of 300–800 MiB RAM to the OS.
- Injects `dependencies_path()` into `sys.path` on startup so packaged builds locate
  MIT-licensed `faster_whisper` + `ctranslate2`.
- Accepts ONLY standard 16 kHz mono signed 16-bit PCM WAV files, decoding via Python
  stdlib `wave` + `numpy.float32` ndarray — **100% ZERO `av` / ZERO `ffmpeg`**.
- Single-concurrency, `cpu_threads = min(4, max(1, cpu_count // 2))`, auto-exits
  after `IDLE_TIMEOUT_SECONDS = 120` of inactivity.

Wire protocol (newline-delimited JSON over stdin/stdout):
  Request:  {"id": "...", "wav_path": "...", "language": "zh", "initial_prompt": "..."}
  Response: {"id": "...", "ok": true, "segments": [{"start": 0.0, "end": 3.2, "text": "..."}]}
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import select
import sys
import time
import wave

IDLE_TIMEOUT_SECONDS = 120.0


def load_pcm16_wav_float32(wav_path: str | Path):
    """Read a 16 kHz mono 16-bit PCM WAV into a normalized float32 numpy ndarray (zero av/ffmpeg)."""
    import numpy as np

    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        comptype = wf.getcomptype()
        if sampwidth != 2 or comptype != "NONE":
            raise ValueError(f"Unsupported WAV format: sampwidth={sampwidth}, comptype={comptype}")
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return np.zeros(0, dtype=np.float32)
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        arr = arr.reshape(-1, channels).mean(axis=1)
    if framerate != 16000 and arr.size > 1:
        # Linear resample to 16 kHz if caller sent another PCM rate
        out_len = max(1, int(round(arr.size * 16000.0 / float(framerate))))
        xp = np.linspace(0.0, 1.0, arr.size, dtype=np.float32)
        x = np.linspace(0.0, 1.0, out_len, dtype=np.float32)
        arr = np.interp(x, xp, arr).astype(np.float32)
    return arr


def _prepare_vendor_path() -> None:
    try:
        from deeptutor.reading.media_assets import dependencies_path

        deps = dependencies_path()
        if deps.is_dir() and str(deps) not in sys.path:
            sys.path.insert(0, str(deps))
    except Exception:
        pass


def main() -> int:
    _prepare_vendor_path()
    cpu_threads = min(4, max(1, (os.cpu_count() or 2) // 2))
    model = None
    last_activity = time.monotonic()

    def _get_model():
        nonlocal model
        if model is None:
            from faster_whisper import WhisperModel

            model_size = os.environ.get("LUCERN_WHISPER_LIVE_MODEL", "base").strip() or "base"
            model = WhisperModel(
                model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=cpu_threads,
            )
        return model

    # Signal ready
    sys.stdout.write(json.dumps({"ready": True, "pid": os.getpid(), "cpu_threads": cpu_threads}) + "\n")
    sys.stdout.flush()

    while True:
        if os.name != "nt":
            readable, _, _ = select.select([sys.stdin], [], [], 5.0)
            if not readable:
                if time.monotonic() - last_activity >= IDLE_TIMEOUT_SECONDS:
                    break
                continue
        line = sys.stdin.readline()
        if not line:
            break
        last_activity = time.monotonic()
        line = line.strip()
        if not line:
            continue
        req_id = ""
        try:
            req = json.loads(line)
            if req.get("cmd") == "shutdown":
                break
            req_id = str(req.get("id") or "")
            wav_path = str(req.get("wav_path") or "")
            language = str(req.get("language") or "zh") or None
            if language == "auto":
                language = None
            initial_prompt = str(req.get("initial_prompt") or "").strip() or None

            audio_np = load_pcm16_wav_float32(wav_path)
            if audio_np.size < 1600:  # < 100 ms
                resp = {"id": req_id, "ok": True, "segments": []}
            else:
                fw_model = _get_model()
                segs, _info = fw_model.transcribe(
                    audio_np,
                    language=language,
                    initial_prompt=initial_prompt,
                    beam_size=1,
                    vad_filter=True,
                )
                out = []
                for seg in segs:
                    txt = str(getattr(seg, "text", "") or "").strip()
                    if txt:
                        out.append(
                            {
                                "start": float(getattr(seg, "start", 0.0) or 0.0),
                                "end": float(getattr(seg, "end", 0.0) or 0.0),
                                "text": txt,
                            }
                        )
                resp = {"id": req_id, "ok": True, "segments": out}
        except Exception as exc:  # noqa: BLE001
            resp = {"id": req_id, "ok": False, "error": str(exc)[:300], "segments": []}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
