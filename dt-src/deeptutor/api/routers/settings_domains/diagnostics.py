"""Diagnostics, usage and service previews."""

from __future__ import annotations

import asyncio
from contextlib import aclosing, suppress
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers._streaming import StreamingResponse, stream_disconnected
from deeptutor.api.routers.auth import require_admin
from deeptutor.services.config import restore_catalog_secrets
from deeptutor.services.session.usage_statistics import UsageStatistics

from . import common
from .common import (
    CatalogPayload,
)

router = APIRouter()


def get_config_test_runner():
    # Import the HTTP/provider diagnostics only when an administrator actually runs a test.
    from deeptutor.services.config.test_runner import get_config_test_runner as resolve

    return resolve()


class BundleOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_beta_telemetry: bool = True
    include_logs: bool = True
    desktop_log_tail: str | None = Field(default=None, max_length=262144)


class BundleMember(BaseModel):
    name: str
    size: int
    sha256: str
    content: str


class BundleGate(BaseModel):
    passed: bool
    pass1_scrubs: int
    pass2_findings: int
    zero_leak_verified: bool


class BundlePreview(BaseModel):
    filename: str
    members: list[BundleMember]
    redaction_gate: BundleGate
    environment: dict[str, str]


async def _collect_bundle(options: BundleOptions, *, export: bool):
    from deeptutor.services.diagnostics.bundle import (
        DiagnosticsBundleBuilder,
        DiagnosticsLimitError,
        DiagnosticsRedactionGateError,
    )

    builder = DiagnosticsBundleBuilder()
    try:
        return await asyncio.to_thread(
            builder.export if export else builder.preview, **options.model_dump()
        )
    except (DiagnosticsRedactionGateError, DiagnosticsLimitError) as exc:
        from fastapi.responses import JSONResponse

        return JSONResponse(
            {"code": exc.code}, status_code=500, headers={"Cache-Control": "no-store"}
        )


@router.get(
    "/diagnostics/bundle/preview",
    dependencies=[Depends(require_admin)],
    response_model=BundlePreview,
)
async def preview_diagnostics_bundle(
    response: Response, include_beta_telemetry: bool = True, include_logs: bool = True
):
    common._require_settings_admin()
    response.headers["Cache-Control"] = "no-store"
    return await _collect_bundle(
        BundleOptions(include_beta_telemetry=include_beta_telemetry, include_logs=include_logs),
        export=False,
    )


@router.post(
    "/diagnostics/bundle/export",
    dependencies=[Depends(require_admin)],
    response_class=WireResponse,
    responses=media_response("application/zip"),
)
async def export_diagnostics_bundle(options: BundleOptions) -> Response:
    common._require_settings_admin()
    result = await _collect_bundle(options, export=True)
    if isinstance(result, Response):
        return result
    filename, archive = result
    return StreamingResponse(
        iter([archive]),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(archive)),
            "Cache-Control": "no-store",
        },
    )


class VoicePreviewPayload(BaseModel):
    catalog: dict[str, Any]
    profile_id: str
    model_id: str
    text: str = Field(min_length=1, max_length=500)


class VoiceDiscoveryPayload(BaseModel):
    catalog: dict[str, Any]
    profile_id: str
    model_id: str


class ServicePreviewPayload(BaseModel):
    catalog: dict[str, Any]
    profile_id: str
    model_id: str | None = None
    text: str = Field(default="", max_length=2000)
    audio: str = Field(default="", max_length=11184812)
    content_type: str = ""


@router.get(
    "/readiness",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.GetSettingsReadinessResponse,
    response_model_exclude_unset=True,
)
async def get_settings_readiness():
    """Return the value-free cross-setting capability readiness matrix."""

    common._require_settings_admin()
    from deeptutor.services.config.readiness import build_settings_readiness

    return await build_settings_readiness()


@router.post("/voice/voices", dependencies=[Depends(require_admin)])
async def list_voice_choices(payload: VoiceDiscoveryPayload):
    """Read live account voices for a draft selection, without applying it."""
    common._require_settings_admin()
    from deeptutor.services.voice.discovery import discover_voices

    service = common.get_model_catalog_service()
    current = service.load()
    saved = common.get_settings_draft_service().load().get("catalog")
    catalog = (
        restore_catalog_secrets(payload.catalog, saved, preserve_empty_mask=True)
        if isinstance(saved, dict)
        else payload.catalog
    )
    catalog = service.resolve_connections(restore_catalog_secrets(catalog, current))
    try:
        result = await discover_voices(catalog, payload.profile_id, payload.model_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        json.dumps(result), media_type="application/json", headers={"Cache-Control": "no-store"}
    )


@router.post(
    "/voice/preview",
    response_class=Response,
    responses={200: {"content": {"audio/wav": {}, "audio/mpeg": {}}}},
    dependencies=[Depends(require_admin)],
)
async def preview_voice(payload: VoicePreviewPayload) -> Response:
    """Audition the model being edited without saving or activating its catalog."""
    common._require_settings_admin()
    from deeptutor.services.voice.base import VoiceProviderError, VoiceProviderTimeout
    from deeptutor.services.voice.preview import preview_failure_message, synthesize_preview

    service = common.get_model_catalog_service()
    current = service.load()
    saved = common.get_settings_draft_service().load().get("catalog")
    # Resolve against saved draft first while preserving masks for empty draft
    # slots so live credentials still fill any field not overridden in the draft.
    catalog = (
        restore_catalog_secrets(payload.catalog, saved, preserve_empty_mask=True)
        if isinstance(saved, dict)
        else payload.catalog
    )
    catalog = restore_catalog_secrets(catalog, current)
    catalog = service.resolve_connections(catalog)
    try:
        audio, content_type = await synthesize_preview(
            catalog, payload.profile_id, payload.model_id, payload.text
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except VoiceProviderTimeout as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except VoiceProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail=preview_failure_message(exc),
        ) from exc
    return Response(audio, media_type=content_type, headers={"Cache-Control": "no-store"})


@router.post(
    "/services/{service}/preview",
    dependencies=[Depends(require_admin)],
    response_class=WireResponse,
    responses=media_response("application/x-ndjson"),
)
async def preview_service(service: str, payload: ServicePreviewPayload):
    """Stream a real result from the selected draft without applying it."""
    common._require_settings_admin()
    from deeptutor.services.settings.service_preview import preview_events, validate_input
    from deeptutor.services.voice.discovery import selected_catalog

    try:
        audio = validate_input(service, payload.text, payload.audio, payload.content_type)
        catalog_service = common.get_model_catalog_service()
        current = catalog_service.load()
        saved = common.get_settings_draft_service().load().get("catalog")
        catalog = (
            restore_catalog_secrets(payload.catalog, saved, preserve_empty_mask=True)
            if isinstance(saved, dict)
            else payload.catalog
        )
        catalog = catalog_service.resolve_connections(restore_catalog_secrets(catalog, current))
        selected_catalog(catalog, service, payload.profile_id, payload.model_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def stream():
        events = preview_events(
            catalog,
            service,
            payload.profile_id,
            payload.model_id,
            payload.text,
            audio,
            payload.content_type,
        )
        async with aclosing(events):
            async for event in events:
                yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/tests/{service}/start", dependencies=[Depends(require_admin)])
async def start_service_test(service: str, payload: CatalogPayload | None = None):
    def _start_sync():
        common._require_settings_admin()
        catalog = None
        if payload is not None:
            catalog_service = common.get_model_catalog_service()
            current = catalog_service.load()
            saved = common.get_settings_draft_service().load().get("catalog")
            catalog = (
                restore_catalog_secrets(payload.catalog, saved, preserve_empty_mask=True)
                if isinstance(saved, dict)
                else payload.catalog
            )
            catalog = restore_catalog_secrets(catalog, current)
            catalog = catalog_service.resolve_connections(catalog)
        run = get_config_test_runner().start(service, catalog)
        return {"run_id": run.id}

    return await asyncio.to_thread(_start_sync)


@router.get(
    "/tests/{service}/{run_id}/events",
    dependencies=[Depends(require_admin)],
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
)
async def stream_service_test_events(service: str, run_id: str, request: Request):
    common._require_settings_admin()
    runner = get_config_test_runner()
    run = runner.get(run_id)

    async def event_stream():
        sent = 0
        while True:
            if await stream_disconnected(request):
                return
            events = run.snapshot(sent)
            if events:
                for event in events:
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                sent += len(events)
                if events[-1]["type"] in {"completed", "failed"}:
                    return
            else:
                yield "event: heartbeat\ndata: {}\n\n"
            await asyncio.sleep(0.35)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post(
    "/tests/{service}/{run_id}/cancel",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.CancelServiceTestResponse,
    response_model_exclude_unset=True,
)
def cancel_service_test(service: str, run_id: str):
    common._require_settings_admin()
    get_config_test_runner().cancel(run_id)
    return {"message": "Cancelled"}


@router.get("/usage", response_model=UsageStatistics)
async def get_usage_statistics(
    year: int = Query(..., ge=1970, le=9998),
    timezone: str = Query("UTC", max_length=100),
) -> UsageStatistics:
    from datetime import datetime
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    from deeptutor.services.session import get_session_store
    from deeptutor.services.session.usage_statistics import aggregate_usage

    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid timezone") from exc
    start = datetime(year, 1, 1, tzinfo=zone).timestamp()
    end = datetime(year + 1, 1, 1, tzinfo=zone).timestamp()
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.activity import data_activity
    from deeptutor.services.workspace.context import workspace_context
    from deeptutor.services.workspace.models import WorkspaceError

    records = []
    with data_activity():
        workspace_ids = [""] + [
            row["workspace_id"]
            for row in get_content_workspace_service()._catalog()
            if row.get("kind") == "workspace"
        ]
        for workspace_id in workspace_ids:
            try:
                with workspace_context(workspace_id):
                    records.extend(await get_session_store().usage_records(start, end))
            except WorkspaceError:
                continue
    from deeptutor.services.llm.usage_ledger import combined_usage_records, unresolved_call_count

    combined = await asyncio.to_thread(combined_usage_records, records, start, end)
    result = await asyncio.to_thread(aggregate_usage, combined, year=year, timezone=timezone)
    result.unresolved_calls = await asyncio.to_thread(unresolved_call_count, start, end)
    return result


class BetaTelemetryEventPayload(BaseModel):
    """Strictly allowlisted local beta funnel milestone payload (zero content/PII)."""

    event_name: str = Field(min_length=1, max_length=64)
    elapsed_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    status_code: str | None = Field(default=None, max_length=32)
    meta: dict[str, Any] = Field(default_factory=dict)


def _active_provider_binding_for_telemetry() -> str:
    try:
        catalog = common.get_model_catalog_service().load()
        llm_service = (catalog.get("services") or {}).get("llm") or {}
        active_id = llm_service.get("active_profile_id")
        for profile in llm_service.get("profiles") or []:
            if profile.get("id") == active_id:
                return str(profile.get("binding") or profile.get("provider") or "custom")
    except Exception:  # noqa: BLE001
        pass
    return "none"


def _app_version_for_telemetry() -> str:
    try:
        from deeptutor import __version__

        return str(__version__ or "unknown")
    except Exception:  # noqa: BLE001
        return "unknown"


@router.post(
    "/beta-telemetry/event",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.PostBetaTelemetryEventResponse,
    response_model_exclude_unset=True,
)
async def post_beta_telemetry_event(payload: BetaTelemetryEventPayload) -> dict[str, Any]:
    """Record a single strictly sanitized local funnel milestone event."""
    common._require_settings_admin()
    from deeptutor.services.settings.beta_telemetry import record_beta_event

    try:
        recorded = await asyncio.to_thread(
            record_beta_event,
            payload.event_name,
            elapsed_ms=payload.elapsed_ms,
            status_code=payload.status_code,
            meta=payload.meta,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "event": recorded}


@router.get(
    "/beta-telemetry/export",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.ExportBetaTelemetryHealthResponse,
    response_model_exclude_unset=True,
)
async def export_beta_telemetry_health() -> dict[str, Any]:
    """Return a redacted, user-auditable local Beta Health JSON report."""
    common._require_settings_admin()
    from deeptutor.services.settings.beta_telemetry import build_beta_health_export

    ui_cfg = common.load_ui_settings()
    ui_lang = str(ui_cfg.get("language") or "zh")
    provider = _active_provider_binding_for_telemetry()
    version = _app_version_for_telemetry()
    return await asyncio.to_thread(
        build_beta_health_export,
        ui_language=ui_lang,
        app_version=version,
        active_provider=provider,
    )


@router.delete(
    "/beta-telemetry",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.DeleteBetaTelemetryResponse,
    response_model_exclude_unset=True,
)
async def delete_beta_telemetry() -> dict[str, Any]:
    """Erase all locally stored beta funnel milestone events."""
    common._require_settings_admin()
    from deeptutor.services.settings.beta_telemetry import clear_beta_telemetry

    deleted = await asyncio.to_thread(clear_beta_telemetry)
    return {"ok": True, "deleted": deleted}


@router.get(
    "/local-runtimes/probe",
    response_model=settings_responses.ProbeLocalModelRuntimesResponse,
    response_model_exclude_unset=True,
)
async def probe_local_model_runtimes(
    ollama_url: str = Query(default="", max_length=200),
    lmstudio_url: str = Query(default="", max_length=200),
    jan_url: str = Query(default="", max_length=200),
    lightweight: bool = Query(default=False),
) -> dict[str, Any]:
    """Capability-probe loopback Ollama, LM Studio & Jan servers (Chat/Embed/Vision + num_ctx guard)."""
    if not common.get_current_user().is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required to probe local runtimes.",
        )
    from deeptutor.services.local_runtime_probe import (
        DEFAULT_LMSTUDIO_URL,
        DEFAULT_OLLAMA_URL,
        probe_local_runtimes,
    )

    try:
        report = await probe_local_runtimes(
            ollama_url=ollama_url or DEFAULT_OLLAMA_URL,
            lmstudio_url=lmstudio_url or DEFAULT_LMSTUDIO_URL,
            jan_url=jan_url or None,
            lightweight=lightweight,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    all_runtimes = list(report.get("runtimes") or [])
    core_runtimes = [rt for rt in all_runtimes if rt.get("id") in {"ollama", "lmstudio"}]
    extra_runtimes = [
        {
            "id": rt["id"],
            "label": rt.get("label") or str(rt["id"]).title(),
            "base_url": rt.get("base_url") or "",
            "binding": rt.get("binding") or "openai",
            "reachable": bool(rt.get("reachable")),
            "models": [
                str(m.get("name") or "")
                for m in rt.get("models", [])
                if isinstance(m, dict) and m.get("name")
            ],
        }
        for rt in all_runtimes
        if rt.get("id") == "jan"
    ]
    result = {**report, "runtimes": core_runtimes}
    if extra_runtimes:
        result["extra_runtimes"] = extra_runtimes
    return result


@router.get(
    "/local-runtimes/silent-discovery",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.SilentLocalDiscoveryResponse,
    response_model_exclude_unset=True,
)
async def silent_discover_local_runtimes(
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    """Return cached or freshly probed loopback local runtime availability (<= 350ms cap)."""
    common._require_settings_admin()
    from deeptutor.services.local_runtime_probe import (
        get_cached_silent_discovery,
        run_silent_local_discovery,
    )

    if refresh:
        return await run_silent_local_discovery(force=True)
    cached = get_cached_silent_discovery()
    if cached.get("probed"):
        return cached
    return await run_silent_local_discovery(force=False)


class LocalModelPullPayload(BaseModel):
    model: str = Field(min_length=1, max_length=128)
    ollama_url: str = Field(default="", max_length=200)


def _bind_verified_chat(origin: str, model: str, slots: list[str]) -> None:
    from deeptutor.api.routers.settings_domains.catalog import _runtime_catalog_write
    from deeptutor.services.settings.provider_edit import merge_provider_edit

    service = common.get_model_catalog_service()
    profile_id = "wizard-local-ollama"

    def bind(current):
        profiles = current["services"]["llm"]["profiles"]
        old = next((p for p in profiles if p.get("id") == profile_id), {})
        models = [m for m in old.get("models", []) if m.get("id") != "wizard-local-chat"]
        models.append(
            {
                "id": "wizard-local-chat",
                "model": model,
                "name": model,
                "capabilities": {"vision": "vision" in slots},
            }
        )
        profile = {
            **old,
            "id": profile_id,
            "name": "Ollama",
            "binding": "ollama",
            "provider": "ollama",
            "base_url": origin + "/v1",
            "models": models,
        }
        current.update(
            merge_provider_edit(
                current, "llm", profile, active_model_id="wizard-local-chat", activate=True
            )
        )

    with _runtime_catalog_write():
        service.update(bind)


@router.post(
    "/local-runtimes/pull",
    dependencies=[Depends(require_admin)],
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def pull_local_model(payload: LocalModelPullPayload, request: Request):
    import httpx

    from deeptutor.api.local_origin_guard import (
        FRONTEND_HOST_HEADER,
        extract_hostname,
        is_loopback_hostname,
    )
    from deeptutor.services.ollama_pull import pull_and_verify, pull_target

    peer = request.client.host if request.client else ""
    forwarded_host = request.headers.get(FRONTEND_HOST_HEADER, "")
    if not is_loopback_hostname(peer) or (
        forwarded_host and not is_loopback_hostname(extract_hostname(forwarded_host))
    ):
        raise HTTPException(403, "Only a local administrator can download a model.")
    try:
        origin, model = pull_target(payload.model, payload.ollama_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    def event(kind, data):
        return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def stream():
        updates = pull_and_verify(origin, model)
        try:
            async for kind, data in updates:
                if await stream_disconnected(request):
                    return
                if kind == "downloaded":
                    active = "chat" in data["slots"]
                    if active:
                        await asyncio.to_thread(_bind_verified_chat, origin, model, data["slots"])
                        from deeptutor.services.settings.beta_telemetry import record_beta_event

                        await asyncio.to_thread(record_beta_event, "ollama_local_verified")
                    yield event("done", {**data, "activated": active})
                else:
                    yield event(kind, data)
        except (ValueError, OSError, httpx.HTTPError, HTTPException):
            # Closing the local HTTP stream can replace a pending cancellation.
            owner = asyncio.current_task()
            if owner is not None and owner.cancelling():
                raise asyncio.CancelledError from None
            yield event("error", {"model": model, "status": "local_model_unavailable"})
        finally:
            # A failed client send closes this generator at yield. Never try
            # to emit an error frame if the upstream transport also fails.
            with suppress(OSError, httpx.TransportError):
                await updates.aclose()

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
