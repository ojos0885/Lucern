"""AudioOverview 2.0 multi-source capability with ProgressChecklistSnapshot v2 streaming."""

from __future__ import annotations

from typing import Any, cast
import uuid

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.capabilities.audio_overview.pipeline import (
    AudioOverviewError,
    AudioOverviewPipeline,
)
from deeptutor.capabilities.audio_overview.request_config import AudioOverviewRequestConfig
from deeptutor.capabilities.audio_overview.sources import (
    load_fsrs_review_source,
    load_reading_range_source,
    load_video_lecture_source,
    split_note_by_headings,
)
from deeptutor.core.capability_protocol import StreamBusProtocol, TurnCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.i18n import StatusI18n
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.plan_steps import (
    PlanStepItem,
    build_steps_snapshot_metadata,
)


def _checklist_steps(
    *,
    zh: bool,
    retrieving: str,
    script_writing: str,
    voice_generation: str,
    publishing: str,
    voice_detail: str = "",
) -> list[PlanStepItem]:
    return [
        PlanStepItem(
            id="retrieving",
            title="整理学习资料与引文" if zh else "Gathering sources & citations",
            status=retrieving,  # type: ignore[arg-type]
        ),
        PlanStepItem(
            id="script_writing",
            title="编写双人讲解脚本" if zh else "Writing grounded script",
            status=script_writing,  # type: ignore[arg-type]
        ),
        PlanStepItem(
            id="voice_generation",
            title="逐句合成音频" if zh else "Synthesizing audio lines",
            status=voice_generation,  # type: ignore[arg-type]
            detail=voice_detail,
        ),
        PlanStepItem(
            id="publishing",
            title="对齐字幕时间戳并发布" if zh else "Aligning timestamps & publishing",
            status=publishing,  # type: ignore[arg-type]
        ),
    ]


class AudioOverviewCapability(TurnCapability):
    manifest = builtin_capability_manifest("audio_overview")

    async def run(self, context: UnifiedContext, protocol_stream: StreamBusProtocol) -> None:
        stream = cast(StreamBus, protocol_stream)
        zh = (context.language or "en").lower().startswith("zh")
        i18n = StatusI18n(self.name, context.language, module="capabilities")

        request_config = AudioOverviewRequestConfig.model_validate(context.config_overrides or {})
        kb_name = str(context.knowledge_bases[0]) if context.knowledge_bases else ""
        note_id = str(context.metadata.get("note_document_id") or "")
        material_id = str(
            request_config.material_id or context.metadata.get("reading_material_id") or ""
        )
        source_kind = request_config.source_kind
        if source_kind == "kb" and not kb_name:
            if note_id:
                source_kind = "note"
            elif material_id:
                source_kind = "reading_range"

        if source_kind == "kb" and not kb_name:
            raise AudioOverviewError(
                i18n.t("missing_kb", "Attach a knowledge base to create an audio overview.")
            )
        if source_kind == "note" and not note_id:
            raise AudioOverviewError("Attach a notebook document to create a note audio overview.")
        if source_kind in {"reading_range", "video_lecture"} and not material_id:
            raise AudioOverviewError("Select a reading material or lecture video first.")

        if request_config.topic and request_config.topic != context.user_message:
            topic = request_config.topic
        else:
            topic = context.user_message or ("音频概览" if zh else "Knowledge base overview")

        workspace = context.runtime.workspace
        if workspace is None or not workspace.output_dir:
            raise AudioOverviewError(
                i18n.t("missing_workspace", "No writable runtime workspace is available.")
            )

        from deeptutor.services.prompt import get_prompt_manager

        prompts = get_prompt_manager().load_prompts(
            "capabilities",
            self.name,
            language=context.language,
        )
        pipeline = AudioOverviewPipeline(
            language=context.language,
            system_prompt=str(prompts.get("system") or ""),
            instruction_prompt=str(prompts.get("instructions") or ""),
            workspace_output_dir=workspace.output_dir,
            workspace_logical_dir=workspace.logical_output_dir,
            workspace_id=workspace.workspace_id,
        )

        async def _emit_checklist(
            *,
            retrieving: str,
            script_writing: str,
            voice_generation: str,
            publishing: str,
            voice_detail: str = "",
            paused: bool = False,
            pause_reason_code: str = "",
            checkpoint_saved: bool = False,
        ) -> None:
            meta = build_steps_snapshot_metadata(
                _checklist_steps(
                    zh=zh,
                    retrieving=retrieving,
                    script_writing=script_writing,
                    voice_generation=voice_generation,
                    publishing=publishing,
                    voice_detail=voice_detail,
                ),
                source=self.name,
                title="音频播客制作" if zh else "Audio Overview",
                version=2,
                paused=paused,
                pause_reason_code=pause_reason_code,
                checkpoint_saved=checkpoint_saved,
            )
            await stream.progress(
                voice_detail or ("正在处理音频播客" if zh else "Preparing audio overview"),
                source=self.name,
                metadata=meta,
            )

        turn_id = str(context.metadata.get("turn_id", "") or context.session_id or uuid.uuid4().hex)
        async with stream.stage("retrieving", source=self.name):
            await _emit_checklist(
                retrieving="in_progress",
                script_writing="pending",
                voice_generation="pending",
                publishing="pending",
            )
            if source_kind == "note":
                from deeptutor.modules.catalog import require_module

                require_module("notebook")
                from deeptutor.notes.doc_store import get_co_writer_storage

                note = get_co_writer_storage().load_document(note_id)
                if note is None or not note.content.strip():
                    raise AudioOverviewError("The notebook page is missing or empty.")
                retrieved = split_note_by_headings(
                    note_id=note.id,
                    title=note.title,
                    content=note.content,
                )
            elif source_kind == "reading_range":
                from deeptutor.reading.store import get_reading_store

                retrieved = load_reading_range_source(
                    reading_store=get_reading_store(),
                    material_id=material_id,
                    workspace_id=request_config.workspace_id or workspace.workspace_id or "",
                    page_from=request_config.page_from or 1,
                    page_to=request_config.page_to,
                )
            elif source_kind == "fsrs_review":
                from deeptutor.multi_user.paths import get_account_path_service

                db_path = get_account_path_service().get_sessions_db_path()
                retrieved = load_fsrs_review_source(
                    db_path=db_path,
                    fsrs_scope=request_config.fsrs_scope,
                    entry_ids=request_config.entry_ids or None,
                    material_id=material_id,
                )
            elif source_kind == "video_lecture":
                from deeptutor.multi_user.paths import get_account_path_service
                from deeptutor.reading.store import get_reading_store

                retrieved = load_video_lecture_source(
                    reading_store=get_reading_store(),
                    material_id=material_id,
                    workspace_id=request_config.workspace_id or workspace.workspace_id or "",
                    db_path=get_account_path_service().get_sessions_db_path(),
                    time_range_sec=request_config.time_range_sec,
                )
            else:
                retrieved = await pipeline.retrieve(
                    topic=topic, kb_name=kb_name, request_config=request_config
                )

            if retrieved.citations:
                await stream.sources(
                    [
                        {"type": "rag", "kb_name": kb_name, **citation.reference_dict()}
                        for citation in retrieved.citations
                    ],
                    source=self.name,
                    stage="retrieving",
                )

        async with stream.stage("script_writing", source=self.name):
            await _emit_checklist(
                retrieving="done",
                script_writing="in_progress",
                voice_generation="pending",
                publishing="pending",
            )
            script = await pipeline.generate_script(
                topic=topic,
                context=retrieved,
                request_config=request_config,
            )

        async def _on_synth_progress(ev: dict[str, Any]) -> None:
            completed = int(ev.get("completed") or 0)
            total = int(ev.get("total") or len(script.segments))
            detail = f"第 {completed}/{total} 句" if zh else f"{completed}/{total} lines"
            is_paused = bool(ev.get("paused"))
            await _emit_checklist(
                retrieving="done",
                script_writing="done",
                voice_generation="paused" if is_paused else "in_progress",
                publishing="pending",
                voice_detail=detail,
                paused=is_paused,
                pause_reason_code=str(ev.get("pause_reason_code") or ""),
                checkpoint_saved=bool(ev.get("checkpoint_saved")),
            )

        artifacts: Any
        async with stream.stage("voice_generation", source=self.name):
            await _emit_checklist(
                retrieving="done",
                script_writing="done",
                voice_generation="in_progress",
                publishing="pending",
                voice_detail=f"第 0/{len(script.segments)} 句" if zh else f"0/{len(script.segments)} lines",
            )
            artifacts = await pipeline.publish(
                turn_id=turn_id,
                script=script,
                context=retrieved,
                request_config=request_config,
                on_progress=_on_synth_progress,
            )

        async with stream.stage("publishing", source=self.name):
            await _emit_checklist(
                retrieving="done",
                script_writing="done",
                voice_generation="done",
                publishing="in_progress",
            )
            if artifacts.workspace_items:
                await stream.sources(
                    [{"type": "workspace_item", **item} for item in artifacts.workspace_items],
                    source=self.name,
                    stage="publishing",
                )
            await _emit_checklist(
                retrieving="done",
                script_writing="done",
                voice_generation="done",
                publishing="done",
            )

        await emit_capability_result(
            stream,
            {
                "response": artifacts.transcript,
                "title": artifacts.title,
                "episode_id": artifacts.episode_id,
                "kb_name": kb_name,
                "selected_kbs": list(context.knowledge_bases),
                "citations": artifacts.citations,
                "segments": [segment.model_dump() for segment in artifacts.script.segments],
                "audio_path": artifacts.audio_path.name,
                "manifest_path": artifacts.manifest_path.name if artifacts.manifest_path else "",
                "transcript_path": artifacts.transcript_path.name,
                "workspace_items": artifacts.workspace_items,
            },
            source=self.name,
        )


__all__ = ["AudioOverviewCapability"]
