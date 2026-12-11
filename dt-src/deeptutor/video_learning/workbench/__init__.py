"""Modular Video 2.0 Lecture Workbench package (ADR-VID-200 V2-P1)."""

from __future__ import annotations

from .asr_router import (
    WhisperSidecarSupervisor,
    build_workspace_hotword_prompt,
    get_whisper_sidecar,
    transcribe_wav_bytes,
)
from .transcript_store import (
    append_transcript_cues,
    ensure_transcript_cues_table,
    list_transcript_cues,
    stitch_overlapping_segments,
)

__all__ = [
    "WhisperSidecarSupervisor",
    "append_transcript_cues",
    "build_workspace_hotword_prompt",
    "ensure_transcript_cues_table",
    "get_whisper_sidecar",
    "list_transcript_cues",
    "stitch_overlapping_segments",
    "transcribe_wav_bytes",
]
