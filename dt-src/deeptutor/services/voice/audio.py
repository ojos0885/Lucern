"""Audio containers and bounded normalization shared by native speech adapters."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
import tempfile
import wave

from deeptutor.utils.subprocess_env import build_sanitized_env

from .base import VoiceProviderError

FFMPEG_STT_INSTALL_HINT = (
    "Install FFmpeg, add its bin directory to Lucern's PATH, then restart Lucern."
)


def pcm_to_wav(audio: bytes, sample_rate: int = 24000) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(audio)
    return output.getvalue()


_SAFE_AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".wav",
        ".webm",
        ".ogg",
        ".opus",
        ".mp3",
        ".m4a",
        ".mp4",
        ".flac",
        ".aac",
        ".pcm",
    }
)

_CONTENT_TYPE_TO_EXTENSION: dict[str, str] = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/flac": ".flac",
    "audio/aac": ".aac",
}


def _safe_audio_extension(filename: str = "", content_type: str = "") -> str:
    """Return an allowlisted container suffix for temp input probing (never untrusted paths)."""
    raw_name = Path(str(filename or "").replace("\\", "/")).name
    suffix = Path(raw_name).suffix.lower()
    if suffix in _SAFE_AUDIO_EXTENSIONS:
        return suffix
    media_type = str(content_type or "").split(";", 1)[0].strip().lower()
    return _CONTENT_TYPE_TO_EXTENSION.get(media_type, ".bin")


def _distinct_transcode_paths(
    directory: Path, *, filename: str = "", content_type: str = ""
) -> tuple[Path, Path]:
    """Return strictly distinct ``(source_path, target_wav_path)`` inside *directory*.

    Prevents ffmpeg in-place path collisions (e.g. when a caller submits a
    non-canonical ``.wav`` recording such as ``output.wav`` or ``audio.wav``).
    """
    ext = _safe_audio_extension(filename, content_type)
    source = directory / f"source_input{ext}"
    target = directory / "transcoded_output.wav"
    if source.resolve() == target.resolve():
        target = directory / "transcoded_output_16k.wav"
    return source, target


async def normalize_wav(
    audio: bytes,
    *,
    filename: str = "",
    content_type: str = "",
) -> bytes:
    """16 kHz mono signed PCM WAV; ffmpeg handles browser WebM/Opus and non-16k WAV too."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) == (
                1,
                2,
                16000,
                "NONE",
            ):
                return audio
    except (wave.Error, EOFError):
        pass
    with tempfile.TemporaryDirectory(prefix="lucern-voice-", ignore_cleanup_errors=True) as directory:
        source, target = _distinct_transcode_paths(
            Path(directory), filename=filename, content_type=content_type
        )
        source.write_bytes(audio)
        try:
            process = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-vn",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "16000",
                "-ac",
                "1",
                str(target),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                env=build_sanitized_env(),
            )
        except OSError as exc:
            raise VoiceProviderError(
                "ffmpeg is required to convert this recording to WAV. " + FFMPEG_STT_INSTALL_HINT
            ) from exc
        try:
            _, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
        except (TimeoutError, asyncio.CancelledError) as exc:
            if process.returncode is None:
                process.kill()
            await process.wait()
            if isinstance(exc, TimeoutError):
                raise VoiceProviderError("Audio conversion timed out.") from exc
            raise
        if process.returncode:
            raise VoiceProviderError(
                "Audio conversion failed: " + stderr.decode(errors="replace")[:200]
            )
        return target.read_bytes()


def _parse_pcm_content_type(content_type: str) -> tuple[int, int] | None:
    """Return ``(sample_rate, channels)`` when a provider sent raw PCM audio."""
    media_type, *params = (content_type or "").split(";")
    if media_type.strip().lower() not in {"audio/pcm", "audio/x-pcm", "audio/l16"}:
        return None
    sample_rate = 24000
    channels = 1
    for item in params:
        key, sep, value = item.strip().partition("=")
        if not sep:
            continue
        key = key.strip().lower()
        value = value.strip().strip('"')
        try:
            parsed = int(value)
        except ValueError:
            continue
        if key in {"rate", "sample-rate", "samplerate"} and parsed > 0:
            sample_rate = parsed
        elif key in {"channels", "channel"} and parsed > 0:
            channels = parsed
    return sample_rate, channels


def _pcm16_to_wav(audio: bytes, *, sample_rate: int, channels: int) -> bytes:
    """Wrap provider PCM16 bytes in a WAV container browsers can play."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(audio)
    return buffer.getvalue()
