"""Tier 0 zero-download offline TTS via OS native speech engines (Windows SAPI5/WinRT, macOS say).

Zero third-party dependencies, 0 MB download, 100% offline day-1:
- Windows: PowerShell 5.1 receives Base64-UTF8 JSONL on ``stdin`` (eliminating CP936 mojibake
  and shell/argument injection) and emits canonical 24,000 Hz Mono 16-bit PCM WAV files.
  ``synthesize_batch()`` reuses a single PowerShell process across all segments in an episode.
- macOS: ``/usr/bin/say`` reading UTF-8 text via ``stdin`` (``-f -``) to 24 kHz LEI16 WAV.
- Linux / missing system voices: raises ``VoiceProviderError("os_native_unavailable")``.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading

from deeptutor.services.voice.base import BaseTTSAdapter, VoiceProviderError
from deeptutor.services.voice.config import TTSConfig
from deeptutor.utils.subprocess_env import build_sanitized_env

logger = logging.getLogger(__name__)

_VOICE_CACHE_LOCK = threading.Lock()
_CACHED_VOICES: list[dict[str, str]] | None = None

# Windows PowerShell 5.1 batch synthesis script (reads Base64-UTF8 JSONL from stdin)
_WIN_PS_LIST_VOICES = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$rows = @()
foreach ($v in $synth.GetInstalledVoices()) {
  if ($v.Enabled) {
    $info = $v.VoiceInfo
    $rows += @{
      id = [string]$info.Name
      label = [string]$info.Name
      lang = [string]$info.Culture.Name
      gender = ([string]$info.Gender).ToLowerInvariant()
    }
  }
}
$synth.Dispose()
$json = ConvertTo-Json -InputObject $rows -Compress
$bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
[Console]::Out.WriteLine([Convert]::ToBase64String($bytes))
"""

_WIN_PS_BATCH_SYNTH = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
  24000,
  [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
  [System.Speech.AudioFormat.AudioChannel]::Mono
)
$installed = @{}
foreach ($v in $synth.GetInstalledVoices()) {
  if ($v.Enabled) { $installed[$v.VoiceInfo.Name] = $v.VoiceInfo.Culture.Name }
}
while ($null -ne ($line = [Console]::In.ReadLine())) {
  if ([string]::IsNullOrWhiteSpace($line)) { continue }
  $raw = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line.Trim()))
  $req = ConvertFrom-Json $raw
  $voiceName = [string]$req.voice
  if ($voiceName -and $installed.ContainsKey($voiceName)) {
    $synth.SelectVoice($voiceName)
  }
  $rate = [int]$req.rate
  if ($rate -lt -10) { $rate = -10 }
  if ($rate -gt 10) { $rate = 10 }
  $synth.Rate = $rate
  $outPath = [string]$req.output_path
  $synth.SetOutputToWaveFile($outPath, $fmt)
  try {
    $synth.Speak([string]$req.text)
  } finally {
    $synth.SetOutputToNull()
  }
  [Console]::Out.WriteLine("OK:" + [string]$req.id)
}
$synth.Dispose()
"""


def _speed_to_sapi_rate(speed: float | None) -> int:
    """Map multiplier 0.5..2.0 onto SAPI5 Rate (-10..+10); preserve subtle 1.07x -> +1 contrast."""
    if speed is None:
        return 0
    if abs(speed - 1.0) < 0.02:
        return 0
    if speed > 1.0:
        return max(1, min(10, round((speed - 1.0) * 14.0)))
    return max(-10, min(-1, round((speed - 1.0) * 14.0)))


def _speed_to_macos_wpm(speed: float | None) -> int:
    mult = 1.0 if speed is None else max(0.5, min(2.0, float(speed)))
    return max(90, min(360, round(185 * mult)))


def _detect_text_lang(text: str, hint: str | None = None) -> str:
    h = (hint or "").strip().lower()
    if h.startswith("zh") or h == "chinese":
        return "zh"
    if h.startswith("en") or h == "english":
        return "en"
    if re.search(r"[\u3400-\u9fff]", text or ""):
        return "zh"
    return "en"


def _win_powershell_exe() -> str | None:
    if sys.platform != "win32":
        return None
    found = shutil.which("powershell.exe") or shutil.which("powershell")
    if found:
        return found
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    candidate = Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(candidate) if candidate.is_file() else None


def _macos_say_exe() -> str | None:
    if sys.platform != "darwin":
        return None
    return "/usr/bin/say" if Path("/usr/bin/say").is_file() else shutil.which("say")


def is_os_native_tts_supported() -> bool:
    if sys.platform == "win32":
        return _win_powershell_exe() is not None
    if sys.platform == "darwin":
        return _macos_say_exe() is not None
    return False


async def list_os_native_voices(*, force_refresh: bool = False) -> list[dict[str, str]]:
    """Discover installed OS offline speech voices (cached per process)."""
    global _CACHED_VOICES
    with _VOICE_CACHE_LOCK:
        if _CACHED_VOICES is not None and not force_refresh:
            return list(_CACHED_VOICES)

    voices: list[dict[str, str]] = []
    if sys.platform == "win32":
        ps = _win_powershell_exe()
        if ps:
            try:
                proc = await asyncio.create_subprocess_exec(
                    ps,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    _WIN_PS_LIST_VOICES,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=build_sanitized_env(),
                    creationflags=getattr(asyncio.subprocess, "CREATE_NO_WINDOW", 0)
                    if hasattr(asyncio.subprocess, "CREATE_NO_WINDOW")
                    else 0,
                )
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
                if proc.returncode == 0 and stdout.strip():
                    raw_b64 = stdout.decode("ascii", errors="ignore").strip().splitlines()[-1]
                    decoded = base64.b64decode(raw_b64).decode("utf-8")
                    parsed = json.loads(decoded)
                    if isinstance(parsed, dict):
                        parsed = [parsed]
                    if isinstance(parsed, list):
                        voices = [v for v in parsed if isinstance(v, dict) and v.get("id")]
            except Exception as exc:
                logger.warning("Failed to list Windows SAPI5 voices: %s", exc)
    elif sys.platform == "darwin":
        say = _macos_say_exe()
        if say:
            try:
                proc = await asyncio.create_subprocess_exec(
                    say,
                    "-v",
                    "?",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=build_sanitized_env(),
                )
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
                if proc.returncode == 0:
                    for line in stdout.decode("utf-8", errors="ignore").splitlines():
                        m = re.match(r"^(\S+(?:\s+\S+)*?)\s+([a-z]{2}_[A-Z]{2})\s+#", line)
                        if m:
                            voices.append(
                                {
                                    "id": m.group(1).strip(),
                                    "label": m.group(1).strip(),
                                    "lang": m.group(2).replace("_", "-"),
                                    "gender": "unknown",
                                }
                            )
            except Exception as exc:
                logger.warning("Failed to list macOS say voices: %s", exc)

    with _VOICE_CACHE_LOCK:
        _CACHED_VOICES = list(voices)
    return voices


def pick_os_native_voice(
    voices: list[dict[str, str]], *, requested: str = "", language: str = "zh"
) -> str:
    if requested and any(v["id"] == requested for v in voices):
        return requested
    prefix = "zh" if language.startswith("zh") else "en"
    for v in voices:
        if v.get("lang", "").lower().startswith(prefix):
            return v["id"]
    return voices[0]["id"] if voices else ""


@dataclass(frozen=True)
class BatchSynthItem:
    item_id: str
    text: str
    voice: str = ""
    speed: float | None = None
    language: str | None = None


class OsNativeTTSAdapter(BaseTTSAdapter):
    """Tier 0 zero-download OS offline speech adapter producing 24 kHz mono s16le WAV."""

    async def synthesize(self, text: str, config: TTSConfig) -> tuple[bytes, str]:
        if not text or not text.strip():
            raise VoiceProviderError("Nothing to speak.")
        results = await self.synthesize_batch(
            [
                BatchSynthItem(
                    item_id="0",
                    text=text,
                    voice=config.voice or "",
                    speed=config.speed,
                    language=config.language,
                )
            ],
            timeout_seconds=max(20, int(config.request_timeout or 60)),
        )
        return results[0], "audio/wav"

    async def synthesize_batch(
        self,
        items: list[BatchSynthItem],
        *,
        timeout_seconds: int = 120,
    ) -> list[bytes]:
        if not items:
            return []
        if sys.platform == "win32":
            return await self._synthesize_windows_batch(items, timeout_seconds=timeout_seconds)
        if sys.platform == "darwin":
            return await self._synthesize_macos_batch(items, timeout_seconds=timeout_seconds)
        raise VoiceProviderError(
            "os_native_unavailable",
            public_message="No OS native offline speech engine is available on this platform. "
            "Download the offline Kokoro voice pack or configure a cloud TTS provider.",
        )

    async def _synthesize_windows_batch(
        self,
        items: list[BatchSynthItem],
        *,
        timeout_seconds: int,
    ) -> list[bytes]:
        ps = _win_powershell_exe()
        if not ps:
            raise VoiceProviderError("os_native_unavailable")
        voices = await list_os_native_voices()
        if not voices:
            raise VoiceProviderError(
                "os_native_unavailable",
                public_message="No Windows speech voices are installed on this system.",
            )

        with tempfile.TemporaryDirectory(prefix="lucern-os-tts-") as tmp_dir:
            tmp_path = Path(tmp_dir)
            out_paths: list[Path] = []
            jsonl_lines: list[str] = []
            for idx, item in enumerate(items):
                lang = _detect_text_lang(item.text, item.language)
                chosen_voice = pick_os_native_voice(voices, requested=item.voice, language=lang)
                out_file = tmp_path / f"seg_{idx:04d}.wav"
                out_paths.append(out_file)
                payload = {
                    "id": item.item_id,
                    "text": item.text,
                    "voice": chosen_voice,
                    "rate": _speed_to_sapi_rate(item.speed),
                    "output_path": str(out_file),
                }
                encoded = base64.b64encode(
                    json.dumps(payload, ensure_ascii=False).encode("utf-8")
                ).decode("ascii")
                jsonl_lines.append(encoded)

            stdin_bytes = ("\n".join(jsonl_lines) + "\n").encode("ascii")
            proc = await asyncio.create_subprocess_exec(
                ps,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                _WIN_PS_BATCH_SYNTH,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=build_sanitized_env(),
            )
            try:
                _stdout, stderr = await asyncio.wait_for(
                    proc.communicate(stdin_bytes), timeout=timeout_seconds
                )
            except (TimeoutError, asyncio.CancelledError):
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()
                raise
            if proc.returncode != 0:
                detail = stderr.decode("utf-8", errors="replace").strip()[:240]
                raise VoiceProviderError(f"Windows native TTS failed: {detail}")

            outputs: list[bytes] = []
            for p in out_paths:
                if not p.is_file() or p.stat().st_size <= 44:
                    raise VoiceProviderError("Windows native TTS produced empty audio.")
                outputs.append(p.read_bytes())
            return outputs

    async def _synthesize_macos_batch(
        self,
        items: list[BatchSynthItem],
        *,
        timeout_seconds: int,
    ) -> list[bytes]:
        say = _macos_say_exe()
        if not say:
            raise VoiceProviderError("os_native_unavailable")
        voices = await list_os_native_voices()
        outputs: list[bytes] = []
        with tempfile.TemporaryDirectory(prefix="lucern-os-tts-") as tmp_dir:
            tmp_path = Path(tmp_dir)
            for idx, item in enumerate(items):
                lang = _detect_text_lang(item.text, item.language)
                chosen_voice = pick_os_native_voice(voices, requested=item.voice, language=lang)
                out_file = tmp_path / f"seg_{idx:04d}.wav"
                cmd = [
                    say,
                    "-r",
                    str(_speed_to_macos_wpm(item.speed)),
                    "-o",
                    str(out_file),
                    "--data-format=LEI16@24000",
                    "-f",
                    "-",
                ]
                if chosen_voice:
                    cmd[1:1] = ["-v", chosen_voice]
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                    env=build_sanitized_env(),
                )
                try:
                    _, stderr = await asyncio.wait_for(
                        proc.communicate(item.text.encode("utf-8")),
                        timeout=max(15, timeout_seconds // max(1, len(items))),
                    )
                except (TimeoutError, asyncio.CancelledError):
                    if proc.returncode is None:
                        proc.kill()
                    await proc.wait()
                    raise
                if proc.returncode != 0 or not out_file.is_file():
                    detail = stderr.decode("utf-8", errors="replace").strip()[:200]
                    raise VoiceProviderError(f"macOS say TTS failed: {detail}")
                outputs.append(out_file.read_bytes())
        return outputs
