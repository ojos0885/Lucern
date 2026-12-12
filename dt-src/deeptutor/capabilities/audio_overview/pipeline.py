"""AudioOverview 2.0 grounded multi-source generation & publishing pipeline."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import io
import logging
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any
import uuid
import wave

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from deeptutor.capabilities.audio_overview.audio_stitch import (
    CANONICAL_SAMPLE_RATE,
    build_lrc,
    build_webvtt,
    stitch_segments_to_wav,
)
from deeptutor.capabilities.audio_overview.export_bundle import register_published_episode
from deeptutor.capabilities.audio_overview.request_config import AudioOverviewRequestConfig
from deeptutor.capabilities.audio_overview.sources import (
    RagSearchFunc,
    RetrievedContext,
    SourceCitation,
    normalize_rag_result,
    retrieve_kb_source,
)
from deeptutor.capabilities.audio_overview.synthesizer import (
    ProgressCallback,
    SpeechFunc,
    SynthSegmentInput,
    synthesize_episode_segments,
)
from deeptutor.core.document_boundary import wrap_untrusted_document
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.voice.base import strip_markdown_for_speech
from deeptutor.utils.json_parser import parse_json_response
from deeptutor.utils.subprocess_env import build_sanitized_env

logger = logging.getLogger(__name__)


class AudioOverviewError(ValueError):
    """A user-readable failure in one of the deterministic pipeline gates."""


class ScriptSegment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    speaker: str
    text: str = Field(default="", max_length=4_000)
    display_text: str = Field(default="", max_length=4_000)
    spoken_text: str = Field(default="", max_length=4_000)
    kind: str = Field(default="dialogue", max_length=32)
    source_ids: list[str] = Field(default_factory=list)
    quote: str | None = Field(default=None, max_length=800)
    entry_id: int | None = None
    grounded_verified: bool = True

    @model_validator(mode="after")
    def _sync_dual_tracks(self) -> ScriptSegment:
        display = (self.display_text or self.text or self.spoken_text).strip()
        spoken = (self.spoken_text or self.text or self.display_text).strip()
        if not display:
            raise ValueError("segment text/display_text must be non-empty")
        self.text = display
        self.display_text = display
        self.spoken_text = spoken or display
        self.source_ids = list(dict.fromkeys(str(s).strip() for s in self.source_ids if str(s).strip()))
        return self


class MathOrTableIntuition(BaseModel):
    model_config = ConfigDict(extra="ignore")

    raw_formula_or_table: str = Field(min_length=1, max_length=1000)
    auditory_intuition: str = Field(min_length=1, max_length=800)


class OutlineBeatSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    beat_id: str = Field(min_length=1, max_length=64)
    hook_or_question: str = Field(min_length=1, max_length=400)
    key_mechanism: str = Field(min_length=1, max_length=800)
    common_misconception: str = Field(default="", max_length=500)
    source_ids: list[str] = Field(default_factory=list)
    verbatim_quotes: list[str] = Field(default_factory=list)
    math_or_table_intuitions: list[MathOrTableIntuition] = Field(default_factory=list)


class AudioOutlineSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1, max_length=200)
    central_tension: str = Field(min_length=1, max_length=600)
    beats: list[OutlineBeatSpec] = Field(min_length=1, max_length=12)


class AudioOverviewScript(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1, max_length=200)
    pedagogy_mode: str = Field(default="dialogue")
    segments: list[ScriptSegment] = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def _validate_roles_by_mode(self) -> AudioOverviewScript:
        mode = (self.pedagogy_mode or "dialogue").strip().lower()
        if mode == "dialogue":
            if len(self.segments) < 2:
                raise ValueError("dialogue script must have at least 2 segments")
            for index, segment in enumerate(self.segments):
                expected = "host" if index % 2 == 0 else "expert"
                if segment.speaker != expected:
                    raise ValueError(
                        f"segment {index + 1} must be spoken by {expected}, "
                        f"not {segment.speaker or 'unknown'}"
                    )
        elif mode == "monologue":
            for segment in self.segments:
                segment.speaker = "host"
                if segment.kind == "dialogue":
                    segment.kind = "monologue"
        elif mode == "exam_drill":
            for index, segment in enumerate(self.segments):
                if segment.speaker not in {"host", "expert"}:
                    segment.speaker = "host" if index % 2 == 0 else "expert"
                if segment.kind == "dialogue":
                    segment.kind = "drill_prompt" if segment.speaker == "host" else "drill_answer"
        return self


@dataclass(frozen=True, slots=True)
class AudioOverviewArtifacts:
    title: str
    script: AudioOverviewScript
    transcript: str
    audio_path: Path
    transcript_path: Path
    citations: list[dict[str, str]]
    workspace_items: list[dict[str, Any]]
    episode_id: str = ""
    manifest_path: Path | None = None
    vtt_path: Path | None = None
    lrc_path: Path | None = None
    manifest: dict[str, Any] | None = None


CompleteFunc = Callable[[str, str], Awaitable[str]]


def _wave_parameters(audio: bytes) -> tuple[int, int, int] | None:
    try:
        with wave.open(io.BytesIO(audio), "rb") as source:
            return source.getnchannels(), source.getsampwidth(), source.getframerate()
    except (EOFError, wave.Error):
        return None


def _render_audio(parts: list[tuple[bytes, str]], output_dir: Path, stem: str) -> Path:
    """Join decoded audio frames (kept for backward-compatible MP3 remux callers)."""
    if not parts or any(not audio for audio, _ in parts):
        raise AudioOverviewError("The speech provider returned empty audio.")
    wave_params = [_wave_parameters(audio) for audio, _ in parts]
    if all(params is not None and params == wave_params[0] for params in wave_params):
        output = output_dir / f"{stem}.wav"
        channels, sample_width, sample_rate = wave_params[0]
        with wave.open(str(output), "wb") as target:
            target.setnchannels(channels)
            target.setsampwidth(sample_width)
            target.setframerate(sample_rate)
            for audio, _ in parts:
                with wave.open(io.BytesIO(audio), "rb") as source:
                    target.writeframes(source.readframes(source.getnframes()))
        return output

    output = output_dir / f"{stem}.mp3"
    with tempfile.TemporaryDirectory(prefix="audio-overview-", dir=output_dir) as directory:
        raw_path = Path(directory) / "joined.pcm"
        encoded_path = Path(directory) / "joined.mp3"
        try:
            with raw_path.open("wb") as raw:
                for audio, content_type in parts:
                    input_args: list[str] = []
                    from deeptutor.services.voice.audio import _parse_pcm_content_type

                    pcm = _parse_pcm_content_type(content_type)
                    if pcm is not None:
                        sample_rate, channels = pcm
                        input_args = ["-f", "s16le", "-ar", str(sample_rate), "-ac", str(channels)]
                    decoded = subprocess.run(  # nosec B607 - fixed ffmpeg argv, no shell
                        [
                            "ffmpeg",
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-nostdin",
                            *input_args,
                            "-i",
                            "pipe:0",
                            "-f",
                            "s16le",
                            "-ar",
                            "24000",
                            "-ac",
                            "1",
                            "pipe:1",
                        ],
                        input=audio,
                        capture_output=True,
                        check=False,
                        timeout=120,
                        env=build_sanitized_env(),
                    )
                    if decoded.returncode != 0 or not decoded.stdout:
                        raise AudioOverviewError(
                            "The speech provider returned audio that could not be decoded."
                        )
                    raw.write(decoded.stdout)
            encoded = subprocess.run(  # nosec B607 - same fixed ffmpeg argv as the decode step
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-f",
                    "s16le",
                    "-ar",
                    "24000",
                    "-ac",
                    "1",
                    "-i",
                    str(raw_path),
                    "-codec:a",
                    "libmp3lame",
                    "-q:a",
                    "4",
                    "-y",
                    str(encoded_path),
                ],
                capture_output=True,
                check=False,
                timeout=120,
                env=build_sanitized_env(),
            )
        except subprocess.TimeoutExpired as exc:
            raise AudioOverviewError("Timed out while preparing the audio overview.") from exc
        except FileNotFoundError as exc:
            raise AudioOverviewError("ffmpeg is required to join this speech format.") from exc
        if (
            encoded.returncode != 0
            or not encoded_path.is_file()
            or encoded_path.stat().st_size == 0
        ):
            raise AudioOverviewError("Could not encode the audio overview.")
        encoded_path.replace(output)
    return output


_NORM_TOKEN_RE = re.compile(r"[\u3400-\u9fff]|[a-z0-9]+")


def _normalize_for_quote_match(text: str) -> str:
    return "".join(_NORM_TOKEN_RE.findall((text or "").lower()))


def _verify_quote_against_snippets(quote: str, snippets: list[str]) -> bool:
    """Confirm a claimed verbatim quote actually appears in referenced source snippets."""
    q_norm = _normalize_for_quote_match(quote)
    if len(q_norm) < 4:
        return False
    combined = " ".join(snippets)
    if q_norm in _normalize_for_quote_match(combined):
        return True
    q_tokens = set(_NORM_TOKEN_RE.findall(quote.lower()))
    if not q_tokens:
        return False
    s_tokens = set(_NORM_TOKEN_RE.findall(combined.lower()))
    overlap = len(q_tokens & s_tokens) / float(len(q_tokens))
    return overlap >= 0.72


def parse_script(
    raw_response: str,
    citation_ids: set[str],
    *,
    pedagogy_mode: str = "dialogue",
    citations_by_id: Mapping[str, SourceCitation] | None = None,
) -> AudioOverviewScript:
    """Parse and strictly validate LLM script, verifying citation IDs and verbatim quotes."""
    payload = parse_json_response(raw_response, fallback=None)
    if not isinstance(payload, dict):
        raise AudioOverviewError("The audio overview model did not return a JSON object.")
    payload = {**payload, "pedagogy_mode": pedagogy_mode}
    try:
        script = AudioOverviewScript.model_validate(payload)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        raise AudioOverviewError(f"Invalid audio overview script: {details}") from exc

    for index, segment in enumerate(script.segments, start=1):
        unknown = sorted(set(segment.source_ids) - citation_ids)
        if unknown:
            raise AudioOverviewError(f"Invalid citation in segment {index}: {', '.join(unknown)}.")
        if segment.quote and citations_by_id:
            ref_snippets = [
                citations_by_id[sid].snippet
                for sid in segment.source_ids
                if sid in citations_by_id and citations_by_id[sid].snippet
            ]
            if not ref_snippets or not _verify_quote_against_snippets(segment.quote, ref_snippets):
                # Strip fabricated quote so hallucinated excerpts never reach the learner
                segment.quote = None
                segment.grounded_verified = False
    return script


def build_zero_token_exam_drill_script(
    context: RetrievedContext,
    *,
    language: str,
    topic: str = "",
) -> AudioOverviewScript:
    """Deterministic 0-Token active-recall drill script from FSRS review items (works 100% offline)."""
    zh = language.lower().startswith("zh")
    title = topic.strip() or ("今日错题与薄弱点主动回忆" if zh else "Active-Recall Review Drill")
    segments: list[ScriptSegment] = [
        ScriptSegment(
            speaker="host",
            kind="monologue",
            display_text=(
                f"欢迎收听《{title}》。接下来每道题我会在提问后留出三秒半静默，请先在脑海中组织思路。"
                if zh
                else f"Welcome to {title}. After each question, take three and a half seconds to recall the core idea before the answer."
            ),
            source_ids=[],
        )
    ]
    for idx, cit in enumerate(context.citations[:12], start=1):
        row = context.raw_rows[idx - 1] if idx - 1 < len(context.raw_rows) else {}
        q = str(row.get("question_text") or row.get("question") or cit.snippet[:180]).strip()
        ans = str(
            row.get("correct_answer") or row.get("reference_answer") or row.get("explanation") or cit.snippet[:260]
        ).strip()
        segments.append(
            ScriptSegment(
                speaker="host",
                kind="drill_prompt",
                display_text=(f"第 {idx} 题：{q}" if zh else f"Question {idx}: {q}"),
                source_ids=[cit.source_id],
                entry_id=cit.entry_id,
            )
        )
        segments.append(
            ScriptSegment(
                speaker="expert",
                kind="drill_answer",
                display_text=(f"参考思路：{ans}" if zh else f"Key takeaway: {ans}"),
                source_ids=[cit.source_id],
                entry_id=cit.entry_id,
            )
        )
    return AudioOverviewScript(title=title[:200], pedagogy_mode="exam_drill", segments=segments)


def _safe_stem(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.")
    return (cleaned[:100] or fallback).lower()


def _transcript(script: AudioOverviewScript, citations: list[SourceCitation], language: str) -> str:
    labels = (
        {"host": "Host", "expert": "Expert"}
        if not language.startswith("zh")
        else {
            "host": "主持人",
            "expert": "导师",
        }
    )
    lines = [f"# {script.title}", ""]
    if citations:
        lines.extend(["## Sources", ""])
        lines.extend(
            f"- [{citation.source_id}] {citation.title}"
            + (f" — {citation.locator}" if citation.locator else "")
            for citation in citations
        )
        lines.append("")
    lines.append("## Transcript")
    lines.append("")
    for segment in script.segments:
        marker = " ".join(f"[{source_id}]" for source_id in segment.source_ids)
        suffix = f" {marker}" if marker else ""
        lines.append(f"### {labels.get(segment.speaker, segment.speaker)}")
        lines.append("")
        lines.append(f"{segment.display_text}{suffix}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


_PIPE_RUN_RE = re.compile(r"\s*\|+\s*")
_RESIDUAL_CMD_RE = re.compile(r"\\([A-Za-z]+)")
_RESIDUAL_CITE_RE = re.compile(r"\[(?:S|N)\d+(?:\s*[,;\-–]\s*(?:S|N)?\d+)*\]")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_PUNCT_SPACE_RE = re.compile(r"\s+([,.;:!?，。；：！？])")


def _qa_clean_spoken_text(spoken: str, *, language: str = "en") -> str:
    """0-Token auditory QA pass removing residual $, \\, |, and [S#] from spoken_text."""
    raw = (spoken or "").strip()
    if not raw:
        return ""
    cleaned = strip_markdown_for_speech(raw, math_speak=True, language=language) or raw
    if any(ch in cleaned for ch in ("$", "\\", "|", "[")):
        lines: list[str] = []
        for line in cleaned.splitlines():
            if "|" in line:
                line = _PIPE_RUN_RE.sub(", ", line).strip(" ,")
            if line:
                lines.append(line)
        cleaned = "\n".join(lines)
        cleaned = cleaned.replace("$", "")
        cleaned = _RESIDUAL_CMD_RE.sub(r" \1 ", cleaned)
        cleaned = cleaned.replace("\\", "")
        cleaned = _RESIDUAL_CITE_RE.sub("", cleaned)
        cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
        cleaned = _PUNCT_SPACE_RE.sub(r"\1", cleaned)
    return cleaned.strip() or raw


def _recommended_segment_range(target_minutes: int) -> str:
    mins = max(1, min(15, int(target_minutes or 5)))
    if mins <= 3:
        return "8-12 segments"
    if mins <= 6:
        return "14-20 segments"
    if mins <= 10:
        return "22-36 segments"
    return "36-55 segments"


class AudioOverviewPipeline:
    """Generate and publish one bounded, multi-source grounded audio overview episode."""

    def __init__(
        self,
        *,
        language: str = "en",
        system_prompt: str,
        instruction_prompt: str,
        stage1_outline_prompt: str | None = None,
        stage2_rewrite_prompt: str | None = None,
        rag_search_func: RagSearchFunc | None = None,
        complete_func: CompleteFunc | None = None,
        speech_func: SpeechFunc | None = None,
        workspace_output_dir: str | Path | None = None,
        workspace_logical_dir: str = "",
        workspace_id: str = "",
    ) -> None:
        self.language = language
        self.system_prompt = system_prompt
        self.instruction_prompt = instruction_prompt
        if stage1_outline_prompt is None or stage2_rewrite_prompt is None:
            loaded_s1, loaded_s2 = self._load_stage_prompts(language)
            self.stage1_outline_prompt = (
                loaded_s1 if stage1_outline_prompt is None else stage1_outline_prompt
            )
            self.stage2_rewrite_prompt = (
                loaded_s2 if stage2_rewrite_prompt is None else stage2_rewrite_prompt
            )
        else:
            self.stage1_outline_prompt = stage1_outline_prompt
            self.stage2_rewrite_prompt = stage2_rewrite_prompt
        self._rag_search_func = rag_search_func
        self._complete_func = complete_func
        self._speech_func = speech_func
        self.workspace_output_dir = (
            Path(workspace_output_dir).resolve() if workspace_output_dir else None
        )
        self.workspace_logical_dir = workspace_logical_dir.strip("/")
        self.workspace_id = workspace_id

    @staticmethod
    def _load_stage_prompts(language: str) -> tuple[str, str]:
        try:
            from deeptutor.services.prompt import get_prompt_manager

            prompts = get_prompt_manager().load_prompts(
                "capabilities", "audio_overview", language=language
            )
            return (
                str(prompts.get("stage1_outline") or ""),
                str(prompts.get("stage2_rewrite") or ""),
            )
        except Exception:  # noqa: BLE001
            return "", ""

    async def retrieve(
        self, *, topic: str, kb_name: str, request_config: AudioOverviewRequestConfig
    ) -> RetrievedContext:
        return await retrieve_kb_source(
            topic=topic,
            kb_name=kb_name,
            request_config=request_config,
            language=self.language,
            rag_search_func=self._rag_search_func,
            error_cls=AudioOverviewError,
        )

    def _build_wrapped_sources(self, context: RetrievedContext) -> str:
        citation_block = (
            "\n".join(
                f"- [{citation.source_id}] {citation.title}"
                + (f" ({citation.locator})" if citation.locator else "")
                + f"\n  {citation.snippet}"
                for citation in context.citations
            )
            or "- No source metadata was returned; rely only on the retrieved answer."
        )
        raw_sources = (
            "Valid citation IDs:\n"
            f"{citation_block}\n\n"
            f"Retrieved context:\n{context.answer or '(no synthesized answer)'}"
        )
        return wrap_untrusted_document(raw_sources, source="audio_overview_sources")

    async def _generate_single_pass_script(
        self,
        *,
        complete: CompleteFunc,
        topic: str,
        context: RetrievedContext,
        request_config: AudioOverviewRequestConfig,
        wrapped_sources: str,
        citations_by_id: Mapping[str, SourceCitation],
    ) -> AudioOverviewScript:
        language_label = "Simplified Chinese" if self.language.startswith("zh") else "English"
        prompt = (
            f"{self.instruction_prompt}\n\n"
            f"Language: {language_label}\n"
            f"Pedagogy mode: {request_config.pedagogy_mode}\n"
            f"Topic: {topic}\n"
            f"Target duration: about {request_config.target_minutes} minutes "
            f"(recommended {_recommended_segment_range(request_config.target_minutes)})\n"
            f"{wrapped_sources}"
        )
        raw = await complete(prompt, self.system_prompt)
        return parse_script(
            raw,
            context.citation_ids,
            pedagogy_mode=request_config.pedagogy_mode,
            citations_by_id=citations_by_id,
        )

    @staticmethod
    def _verify_outline_citations(
        outline: AudioOutlineSpec,
        *,
        citation_ids: set[str],
        citations_by_id: Mapping[str, SourceCitation],
    ) -> AudioOutlineSpec:
        for beat in outline.beats:
            valid_sids = [
                sid
                for sid in dict.fromkeys(str(s).strip() for s in beat.source_ids)
                if sid and sid in citation_ids
            ]
            beat.source_ids = valid_sids
            if beat.verbatim_quotes:
                ref_snippets = [
                    citations_by_id[sid].snippet
                    for sid in valid_sids
                    if sid in citations_by_id and citations_by_id[sid].snippet
                ]
                beat.verbatim_quotes = [
                    q
                    for q in beat.verbatim_quotes
                    if ref_snippets and _verify_quote_against_snippets(q, ref_snippets)
                ]
        return outline

    async def generate_script(
        self,
        *,
        topic: str,
        context: RetrievedContext,
        request_config: AudioOverviewRequestConfig,
    ) -> AudioOverviewScript:
        # 0-Token deterministic offline exam drill when fsrs_review + exam_drill + no LLM override
        if (
            context.source_kind == "fsrs_review"
            and request_config.pedagogy_mode == "exam_drill"
            and self._complete_func is None
        ):
            script = build_zero_token_exam_drill_script(
                context, language=self.language, topic=topic
            )
            for seg in script.segments:
                seg.spoken_text = _qa_clean_spoken_text(
                    seg.spoken_text or seg.display_text, language=self.language
                )
            return script

        complete = self._complete_func
        if complete is None:
            from deeptutor.services.llm import factory as llm_factory
            from deeptutor.services.llm.config import get_llm_config

            llm_config = get_llm_config()

            async def complete(prompt: str, system_prompt: str) -> str:
                return await llm_factory.complete_with_config(
                    llm_config,
                    prompt,
                    system_prompt=system_prompt,
                )

        wrapped_sources = self._build_wrapped_sources(context)
        citations_by_id = {c.source_id: c for c in context.citations}
        language_label = "Simplified Chinese" if self.language.startswith("zh") else "English"

        script: AudioOverviewScript | None = None
        if (
            request_config.script_style == "two_stage_conversational"
            and self.stage1_outline_prompt
            and self.stage2_rewrite_prompt
        ):
            verified_outline: AudioOutlineSpec | None = None
            try:
                stage1_prompt = (
                    f"{self.stage1_outline_prompt}\n\n"
                    f"Language: {language_label}\n"
                    f"Pedagogy mode: {request_config.pedagogy_mode}\n"
                    f"Topic: {topic}\n"
                    f"Target duration: about {request_config.target_minutes} minutes "
                    f"(recommended {_recommended_segment_range(request_config.target_minutes)})\n"
                    f"{wrapped_sources}"
                )
                raw_outline = await complete(stage1_prompt, self.system_prompt)
                outline_payload = parse_json_response(raw_outline, fallback=None)
                if not isinstance(outline_payload, dict):
                    raise AudioOverviewError("Stage 1 outline did not return a JSON object.")
                outline_spec = AudioOutlineSpec.model_validate(outline_payload)
                verified_outline = self._verify_outline_citations(
                    outline_spec,
                    citation_ids=context.citation_ids,
                    citations_by_id=citations_by_id,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "AudioOverview Stage 1 outline failed (%s); falling back to single-pass",
                    exc,
                )
                verified_outline = None

            if verified_outline is not None:
                stage2_prompt = (
                    f"{self.stage2_rewrite_prompt}\n\n"
                    f"Language: {language_label}\n"
                    f"Pedagogy mode: {request_config.pedagogy_mode}\n"
                    f"Topic: {topic}\n"
                    f"Target duration: about {request_config.target_minutes} minutes "
                    f"(recommended {_recommended_segment_range(request_config.target_minutes)})\n"
                    f"Verified Stage 1 Outline:\n{verified_outline.model_dump_json(indent=2)}\n\n"
                    f"{wrapped_sources}"
                )
                raw_script = await complete(stage2_prompt, self.system_prompt)
                script = parse_script(
                    raw_script,
                    context.citation_ids,
                    pedagogy_mode=request_config.pedagogy_mode,
                    citations_by_id=citations_by_id,
                )

        if script is None:
            script = await self._generate_single_pass_script(
                complete=complete,
                topic=topic,
                context=context,
                request_config=request_config,
                wrapped_sources=wrapped_sources,
                citations_by_id=citations_by_id,
            )

        for seg in script.segments:
            seg.spoken_text = _qa_clean_spoken_text(
                seg.spoken_text or seg.display_text, language=self.language
            )
        return script

    async def publish(
        self,
        *,
        turn_id: str,
        script: AudioOverviewScript,
        context: RetrievedContext,
        request_config: AudioOverviewRequestConfig,
        cancel_event: asyncio.Event | None = None,
        on_progress: ProgressCallback | None = None,
        zero_pause: bool = False,
    ) -> AudioOverviewArtifacts:
        if self.workspace_output_dir is None:
            raise AudioOverviewError("No writable runtime workspace is available.")

        # Prepare clean spoken track per segment before checking 40k spoken ceiling
        synth_inputs: list[SynthSegmentInput] = []
        cleaned_spoken_list: list[str] = []
        for idx, segment in enumerate(script.segments):
            spoken = _qa_clean_spoken_text(
                segment.spoken_text or segment.display_text,
                language=self.language,
            )
            cleaned_spoken_list.append(spoken)
            synth_inputs.append(
                SynthSegmentInput(
                    index=idx,
                    speaker=segment.speaker,
                    display_text=segment.display_text,
                    spoken_text=spoken,
                    kind=segment.kind,
                )
            )

        if sum(len(s) for s in cleaned_spoken_list) > 40_000:
            raise AudioOverviewError("Audio overview exceeds 40,000 characters")

        episode_id = (
            re.sub(r"[^A-Za-z0-9_-]+", "", request_config.episode_id or "")
            or f"ep_{uuid.uuid5(uuid.NAMESPACE_URL, 'lucern:audio:' + turn_id).hex[:24]}"
        )
        stem = _safe_stem(f"{turn_id}-audio-overview", "audio-overview")
        audio_path = self.workspace_output_dir / f"{stem}.wav"
        manifest_path = self.workspace_output_dir / f"{stem}.manifest.json"
        vtt_path = self.workspace_output_dir / f"{stem}.vtt"
        lrc_path = self.workspace_output_dir / f"{stem}.lrc"
        transcript_path = self.workspace_output_dir / f"{stem}.md"

        synth_result = await synthesize_episode_segments(
            segments=synth_inputs,
            language=self.language,
            pedagogy_mode=request_config.pedagogy_mode,
            workspace_output_dir=self.workspace_output_dir,
            episode_id=episode_id,
            speech_func=self._speech_func,
            host_voice_override=request_config.host_voice,
            expert_voice_override=request_config.expert_voice,
            cancel_event=cancel_event,
            on_progress=on_progress,
            zero_pause=zero_pause,
        )

        timings, total_duration_ms = await asyncio.to_thread(
            stitch_segments_to_wav,
            synth_result.segments_pcm,
            audio_path,
        )

        citations_by_id = {c.source_id: c for c in context.citations}
        zh = self.language.lower().startswith("zh")
        speakers_meta = {
            "host": {
                "label": "主持人" if zh else "Host",
                "voice_id": synth_result.voice_plan.host_voice,
            },
            "expert": {
                "label": "导师" if zh else "Mentor",
                "voice_id": synth_result.voice_plan.expert_voice,
            },
        }

        manifest_segments: list[dict[str, Any]] = []
        for idx, segment in enumerate(script.segments):
            start_ms, end_ms, pause_after_ms = timings[idx]
            seg_cits: list[dict[str, Any]] = []
            for sid in segment.source_ids:
                src = citations_by_id.get(sid)
                if src is None:
                    continue
                seg_cits.append(
                    {
                        "source_id": src.source_id,
                        "material_id": src.material_id or None,
                        "page_or_timestamp": src.page_or_timestamp or src.locator or "",
                        "locator_href": src.locator_href or src.locator or "",
                        "quote": segment.quote or src.quote or src.snippet[:240],
                        "grounded_verified": bool(segment.grounded_verified),
                    }
                )
            manifest_segments.append(
                {
                    "index": idx,
                    "id": f"seg_{idx:03d}",
                    "speaker": segment.speaker,
                    "kind": segment.kind,
                    "start_ms": start_ms,
                    "end_ms": end_ms,
                    "pause_after_ms": pause_after_ms,
                    "display_text": segment.display_text,
                    "spoken_text": cleaned_spoken_list[idx],
                    "citations": seg_cits,
                    "entry_id": segment.entry_id,
                }
            )

        manifest_obj: dict[str, Any] = {
            "schema_version": 1,
            "episode_id": episode_id,
            "title": script.title,
            "language": "zh" if zh else "en",
            "pedagogy_mode": request_config.pedagogy_mode,
            "source_kind": context.source_kind,
            "duration_ms": total_duration_ms,
            "sample_rate": CANONICAL_SAMPLE_RATE,
            "audio_filename": audio_path.name,
            "audio_mime": "audio/wav",
            "voice_engine": synth_result.voice_plan.engine_id,
            "voice_degraded": synth_result.voice_plan.voice_degraded,
            "voice_degraded_notice": synth_result.voice_plan.voice_degraded_notice,
            "speakers": speakers_meta,
            "sources": [c.manifest_dict() for c in context.citations],
            "segments": manifest_segments,
        }

        transcript = _transcript(script, context.citations, self.language)
        vtt_text = build_webvtt(manifest_obj)
        lrc_text = build_lrc(manifest_obj)

        try:
            self.workspace_output_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(manifest_path, manifest_obj)
            vtt_path.write_text(vtt_text, encoding="utf-8")
            lrc_path.write_text(lrc_text, encoding="utf-8")
            transcript_path.write_text(transcript, encoding="utf-8")
        except OSError as exc:
            raise AudioOverviewError(f"Could not write audio overview artifacts: {exc}") from exc

        register_published_episode(
            episode_id=episode_id,
            audio_path=audio_path,
            manifest_path=manifest_path,
            vtt_path=vtt_path,
            lrc_path=lrc_path,
            transcript_path=transcript_path,
        )

        workspace_items = self._publish_workspace_items(
            audio_path=audio_path,
            manifest_path=manifest_path,
            vtt_path=vtt_path,
            lrc_path=lrc_path,
            transcript_path=transcript_path,
            title=script.title,
        )
        return AudioOverviewArtifacts(
            title=script.title,
            script=script,
            transcript=transcript,
            audio_path=audio_path,
            transcript_path=transcript_path,
            citations=[citation.reference_dict() for citation in context.citations],
            workspace_items=workspace_items,
            episode_id=episode_id,
            manifest_path=manifest_path,
            vtt_path=vtt_path,
            lrc_path=lrc_path,
            manifest=manifest_obj,
        )

    def _publish_workspace_items(
        self,
        *,
        audio_path: Path,
        manifest_path: Path,
        vtt_path: Path,
        lrc_path: Path,
        transcript_path: Path,
        title: str,
    ) -> list[dict[str, Any]]:
        if not self.workspace_id or not self.workspace_logical_dir:
            return []
        from deeptutor.services.workspace import get_content_workspace_service

        service = get_content_workspace_service()
        binding = service.binding_by_id(self.workspace_id)
        logical = self.workspace_logical_dir
        rows = [
            {
                "path": f"{logical}/{audio_path.name}",
                "title": title,
                "caption": "Audio overview",
            },
            {
                "path": f"{logical}/{transcript_path.name}",
                "title": title,
                "caption": "Audio overview transcript",
            },
            {
                "path": f"{logical}/{manifest_path.name}",
                "title": f"{title} (manifest)",
                "caption": "Audio overview manifest",
            },
            {
                "path": f"{logical}/{vtt_path.name}",
                "title": f"{title} (subtitles)",
                "caption": "Audio overview WebVTT subtitles",
            },
            {
                "path": f"{logical}/{lrc_path.name}",
                "title": f"{title} (LRC)",
                "caption": "Audio overview LRC lyrics",
            },
        ]
        items = service.publish(binding, rows)
        return [item.to_dict() for item in items]


__all__ = [
    "AudioOutlineSpec",
    "AudioOverviewArtifacts",
    "AudioOverviewError",
    "AudioOverviewPipeline",
    "AudioOverviewScript",
    "MathOrTableIntuition",
    "OutlineBeatSpec",
    "RetrievedContext",
    "ScriptSegment",
    "SourceCitation",
    "_qa_clean_spoken_text",
    "_render_audio",
    "build_zero_token_exam_drill_script",
    "normalize_rag_result",
    "parse_script",
]
