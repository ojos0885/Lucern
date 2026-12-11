"""Document parser configuration and installation."""

from __future__ import annotations

import asyncio
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers.auth import require_admin
from deeptutor.services.config import CATALOG_SECRET_MASK
from deeptutor.services.config.image_description import ImageDescriptionModelSelection
from deeptutor.services.config.model_catalog import (
    CatalogCredentialOriginError,
    require_credential_origin,
)

from . import common
from .common import (
    logger,
)


def _require_parsing():
    from deeptutor.modules.catalog import module_enabled

    if not module_enabled("parsing"):
        raise HTTPException(status_code=404, detail="Document parsing is unavailable.")


router = APIRouter(dependencies=[Depends(_require_parsing)])


class MinerUSettingsUpdate(BaseModel):
    """MinerU document-parsing backend settings.

    ``api_token`` is tri-state: ``None`` keeps the stored token (the UI sends
    None when the user didn't edit the secret field), ``""`` clears it, and a
    non-empty string or string array replaces it. The GET payload never echoes
    the raw token.
    """

    mode: Literal["local", "cloud"] = "local"
    api_base_url: str = "https://mineru.net"
    api_token: Optional[str | list[str]] = None
    local_cli_path: str = ""
    model_download_source: Literal["huggingface", "modelscope"] = "huggingface"
    model_download_endpoint: str = ""
    model_version: Literal["pipeline", "vlm"] = "pipeline"
    language: str = "auto"
    enable_formula: bool = True
    enable_table: bool = True
    is_ocr: bool = False
    # Off by default → a local parse fails fast rather than silently pulling
    # multi-GB model weights on first run.
    allow_local_model_download: bool = False


class MinerUModelDownloadPayload(BaseModel):
    """One-click model download request (draft form values, like /test)."""

    model_type: Literal["pipeline", "vlm", "all"] = "pipeline"
    source: Literal["huggingface", "modelscope"] = "huggingface"
    endpoint: str = ""
    local_cli_path: str = ""


class DocumentParsingUpdate(BaseModel):
    """Document-parsing settings update (the multi-engine control panel).

    ``engine`` (when provided) switches the active parse engine. ``engines``
    carries partial per-engine updates merged over the stored slices. For the
    MinerU engine, ``api_token`` stays tri-state: omit it (or send ``None``) to
    keep the stored token, ``""`` clears it, a non-empty string replaces it.
    The MinerU engine's own knobs can also be edited via the legacy
    ``/mineru`` endpoints; both preserve the other engines' settings.
    """

    engine: Optional[str] = None
    engines: Optional[dict[str, dict]] = None
    # Toggle for vision-model captions of embedded images (None = keep stored).
    image_caption: Optional[bool] = None
    # Omit to keep the selection; null restores the main LLM.
    image_description_model: Optional[ImageDescriptionModelSelection] = None


class DocumentParsingTest(BaseModel):
    """Readiness test for one engine (defaults to the active engine)."""

    engine: Optional[str] = None


class DoclingRemoteTest(BaseModel):
    """Draft Docling remote-server test. ``api_token`` is tri-state: ``None``
    falls back to the stored key, ``""`` clears it, a string supplies it (so
    the user can verify an unsaved key before saving)."""

    api_base_url: str = "http://localhost:5001"
    api_token: Optional[str] = None


class TikaRemoteTest(BaseModel):
    """Draft Tika server test. Tests the unsaved URL so the user can verify
    before saving."""

    server_url: str = "http://localhost:9998"


class DocumentParsingInstall(BaseModel):
    """One-click pip install of an optional parser engine's package(s)."""

    engine: str


def _mineru_settings_payload() -> dict[str, Any]:
    """MinerU settings for the UI, with the API token redacted to a boolean.

    ``local_cli`` is a fast PATH probe (no subprocess) so the page can show
    install status at config time instead of failing at parse time; the
    definitive ``--version`` check runs behind the explicit Test button.
    """
    from deeptutor.services.parsing.engines.mineru.backend import local_cli_probe

    service = common.get_runtime_settings_service()
    settings = service.load_mineru(include_process_overrides=True)
    public = {key: value for key, value in settings.items() if key != "api_token"}
    return {
        "settings": public,
        "api_token_set": bool(settings.get("api_token")),
        "local_cli": local_cli_probe(str(settings.get("local_cli_path") or "")),
    }


def _document_parsing_payload() -> dict[str, Any]:
    """State for the Document Parsing settings page: active engine, all engine
    slices (MinerU token redacted), engine availability, and per-engine
    readiness (so the UI can surface the "models not downloaded" gate)."""
    from deeptutor.services.parsing.engines._install import (
        installable_engines,
        model_downloadable_engines,
    )
    from deeptutor.services.parsing.engines.factory import (
        get_parser,
        list_engines,
    )
    from deeptutor.services.parsing.engines.mineru.backend import local_cli_probe

    service = common.get_runtime_settings_service()
    full = service.load_document_parsing(include_process_overrides=True)
    engines = full.get("engines", {})

    redacted: dict[str, Any] = {}
    for name, slice_ in engines.items():
        clean = dict(slice_)
        clean.pop("api_token", None)
        redacted[name] = clean

    readiness: dict[str, Any] = {}
    available = list_engines()
    for entry in available:
        try:
            parser = get_parser(entry["id"])
            report = parser.is_ready(parser.resolve_config())
            readiness[entry["id"]] = {
                "ready": report.ready,
                "reason": report.reason,
                "message": report.message,
            }
        except Exception:  # pragma: no cover - defensive
            continue

    mineru_slice = engines.get("mineru", {})
    docling_slice = engines.get("docling", {})
    return {
        "engine": full.get("engine"),
        **({"extension_channel": full["extension_channel"]} if "extension_channel" in full else {}),
        "image_caption": bool(full.get("image_caption", False)),
        "image_description_model": full.get("image_description_model"),
        "engines": redacted,
        "available_engines": available,
        "readiness": readiness,
        # Engine ids that support one-click pip install / model download here.
        "installable": sorted(installable_engines()),
        "model_downloadable": sorted(model_downloadable_engines()),
        # MinerU-specific UI state (token presence + CLI probe).
        "mineru": {
            "api_token_set": bool(mineru_slice.get("api_token")),
            "local_cli": local_cli_probe(str(mineru_slice.get("local_cli_path") or "")),
        },
        # Docling UI state (token presence for remote mode).
        "docling": {
            "api_token_set": bool(docling_slice.get("api_token")),
        },
    }


@router.get(
    "/mineru",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.GetMineruSettingsResponse,
    response_model_exclude_unset=True,
)
async def get_mineru_settings():
    def _get_sync():
        common._require_settings_admin()
        return _mineru_settings_payload()

    return await asyncio.to_thread(_get_sync)


@router.put(
    "/mineru",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.UpdateMineruSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_mineru_settings(payload: MinerUSettingsUpdate):
    def _update_sync():
        common._require_settings_admin()
        service = common.get_runtime_settings_service()
        current = service.load_mineru(include_process_overrides=False)
        # Tri-state token: None keeps the stored value, anything else replaces it.
        token = current.get("api_token", "")
        if payload.api_token is not None:
            token = (
                [value.strip() for value in payload.api_token if value.strip()]
                if isinstance(payload.api_token, list)
                else payload.api_token.strip()
            )
        service.save_mineru(
            {
                "mode": payload.mode,
                "api_base_url": payload.api_base_url,
                "api_token": token,
                "local_cli_path": payload.local_cli_path,
                "model_download_source": payload.model_download_source,
                "model_download_endpoint": payload.model_download_endpoint,
                "model_version": payload.model_version,
                "language": payload.language,
                "enable_formula": payload.enable_formula,
                "enable_table": payload.enable_table,
                "is_ocr": payload.is_ocr,
                "max_pages_per_part": current.get("max_pages_per_part", 180),
                "normalize_tiny_scans": current.get("normalize_tiny_scans", False),
                "allow_local_model_download": payload.allow_local_model_download,
            }
        )
        return _mineru_settings_payload()

    return await asyncio.to_thread(_update_sync)


@router.get(
    "/document-parsing",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.GetDocumentParsingSettingsResponse,
    response_model_exclude_unset=True,
)
def get_document_parsing_settings():
    common._require_settings_admin()
    return _document_parsing_payload()


@router.put(
    "/document-parsing",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.UpdateDocumentParsingSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_document_parsing_settings(payload: DocumentParsingUpdate):
    def _update_sync():
        common._require_settings_admin()
        service = common.get_runtime_settings_service()
        full = service.load_document_parsing(include_process_overrides=False)
        engines = {name: dict(slice_) for name, slice_ in full.get("engines", {}).items()}

        for name, update in (payload.engines or {}).items():
            if name not in engines:
                continue
            merged = dict(update or {})
            # Token tri-state for engines with a secret (MinerU, Docling remote):
            # omitted / None keeps the stored token; "" clears it; a string
            # replaces it.
            if "api_token" in (engines[name] or {}) and merged.get("api_token") is None:
                merged.pop("api_token", None)
            engines[name].update(merged)

        new_engine = payload.engine or full.get("engine")
        image_model = full.get("image_description_model")
        if "image_description_model" in payload.model_fields_set:
            image_model = (
                payload.image_description_model.model_dump()
                if payload.image_description_model is not None
                else None
            )
            if image_model is not None:
                from deeptutor.services.llm.image_description import (
                    resolve_image_description_config,
                )

                try:
                    resolve_image_description_config(image_model)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
        image_caption = (
            payload.image_caption
            if payload.image_caption is not None
            else bool(full.get("image_caption", False))
        )
        service.save_document_parsing(
            {
                "engine": new_engine,
                "extension_channel": full.get("extension_channel") if payload.engine is None else None,
                "image_caption": image_caption,
                "image_description_model": image_model,
                "engines": engines,
            }
        )
        return _document_parsing_payload()

    return await asyncio.to_thread(_update_sync)


@router.post(
    "/document-parsing/test",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.TestDocumentParsingResponse,
    response_model_exclude_unset=True,
)
def test_document_parsing(payload: DocumentParsingTest):
    """Readiness test for an engine. For MinerU's deeper checks (live cloud
    token / CLI ``--version``) the UI uses ``/mineru/test``; this generic test
    covers engine availability + model readiness for all engines."""
    common._require_settings_admin()
    from deeptutor.services.parsing.engines.factory import get_parser, is_engine_available

    service = common.get_runtime_settings_service()
    engine = payload.engine or service.load_document_parsing().get("engine") or ""
    if not is_engine_available(engine):
        return {"ok": False, "message": f"The '{engine}' parsing engine isn't installed."}
    try:
        parser = get_parser(engine)
        config = parser.resolve_config()
        report = parser.is_ready(config)
        # Remote engines get a live connectivity check (e.g. Docling Serve
        # /health) rather than a config-only readiness gate.
        verify = getattr(parser, "verify", None)
        if verify is not None and report.ready and callable(verify):
            ok, message = verify(config)
            return {"ok": ok, "message": message or ("Ready to parse." if ok else "Not ready.")}
    except Exception as exc:  # noqa: BLE001 - surface as a test result
        return {"ok": False, "message": str(exc)}
    return {
        "ok": report.ready,
        "message": report.message or ("Ready to parse." if report.ready else "Not ready."),
    }


@router.post(
    "/document-parsing/docling/test",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.TestDoclingRemoteConnectionResponse,
    response_model_exclude_unset=True,
)
async def test_docling_remote_connection(payload: DoclingRemoteTest):
    """Live connectivity check for the Docling remote-server draft values.
    Pings the server health + version endpoints and returns ``ok`` + a
    human-readable detail. Tests draft form values so the user can verify the
    URL/key before saving; falls back to the stored key when the secret field
    is untouched."""
    common._require_settings_admin()
    from deeptutor.services.parsing.engines.docling.config import (
        DoclingConfig,
        resolve_docling_config,
    )
    from deeptutor.services.parsing.engines.docling.remote import verify_remote

    stored = resolve_docling_config()
    base_url = payload.api_base_url.strip().rstrip("/") or "http://localhost:5001"
    use_stored = payload.api_token is None or payload.api_token == CATALOG_SECRET_MASK
    if use_stored and stored.api_token:
        try:
            require_credential_origin(base_url, stored.api_base_url)
        except CatalogCredentialOriginError as exc:
            raise HTTPException(400, str(exc)) from exc
    token = stored.api_token if use_stored else payload.api_token.strip()
    config = DoclingConfig(
        mode="remote",
        api_base_url=base_url,
        api_token=token,
        do_ocr=stored.do_ocr,
        do_table_structure=stored.do_table_structure,
    )
    ok, detail = await asyncio.to_thread(verify_remote, config)
    return {"ok": ok, "message": detail or ("Ready to parse." if ok else "Not ready.")}


@router.post(
    "/document-parsing/tika/test",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.TestTikaRemoteConnectionResponse,
    response_model_exclude_unset=True,
)
async def test_tika_remote_connection(payload: TikaRemoteTest):
    """Live connectivity check for the Tika server draft URL. Pings ``/version``
    so the user can verify the URL before saving."""
    common._require_settings_admin()
    from deeptutor.services.parsing.engines.tika.config import TikaConfig
    from deeptutor.services.parsing.engines.tika.remote import verify_remote

    server_url = payload.server_url.strip().rstrip("/") or "http://localhost:9998"
    config = TikaConfig(server_url=server_url)
    ok, detail = await asyncio.to_thread(verify_remote, config)
    return {"ok": ok, "message": detail or ("Ready to parse." if ok else "Not ready.")}


def _normalize_engine_name(name: str) -> str:
    return (name or "").strip().lower().replace("-", "_").replace(" ", "_")


@router.post(
    "/document-parsing/install",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.StartDocumentParsingInstallResponse,
    response_model_exclude_unset=True,
)
def start_document_parsing_install(payload: DocumentParsingInstall):
    """Return offline Docker/source/wheel guidance; never install into a live server.

    Keeps the existing ``{ok, message}`` response and engine allow-list for
    compatibility. Model downloads use their separate background-job endpoint.
    """
    common._require_settings_admin()
    from deeptutor.services.parsing.engines._install import (
        ENGINE_PIP_SPECS,
        get_background_job_manager,
    )

    engine = _normalize_engine_name(payload.engine)
    specs = ENGINE_PIP_SPECS.get(engine)
    if not specs:
        return {"ok": False, "message": f"No installable package for engine '{engine}'."}
    return get_background_job_manager().start_install(engine=engine, specs=specs)


@router.post(
    "/document-parsing/models/download",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.StartDocumentParsingModelDownloadResponse,
    response_model_exclude_unset=True,
)
def start_document_parsing_model_download(payload: DocumentParsingInstall):
    """Kick off a one-click model-weight download for an engine (e.g. Docling).

    Runs the engine's downloader console script (``docling-tools models
    download``) as a background subprocess; progress is polled via the shared job
    status endpoint. The engine must be in ``ENGINE_MODEL_DOWNLOADERS`` and its
    script reachable next to the server's python or on PATH."""
    common._require_settings_admin()
    from deeptutor.services.parsing.engines._install import (
        get_background_job_manager,
        model_downloadable_engines,
        resolve_model_downloader,
    )

    engine = _normalize_engine_name(payload.engine)
    if engine not in model_downloadable_engines():
        return {"ok": False, "message": f"No model download for engine '{engine}'."}
    cmd = resolve_model_downloader(engine)
    if not cmd:
        return {
            "ok": False,
            "message": (
                f"The {engine} model downloader wasn't found. Reinstall the engine "
                f"(pip install deeptutor[parse-{engine}]) so its CLI is on PATH."
            ),
        }
    return get_background_job_manager().start_model_download(engine=engine, cmd=cmd)


@router.get(
    "/document-parsing/job/status",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.DocumentParsingJobStatusResponse,
    response_model_exclude_unset=True,
)
def document_parsing_job_status(cursor: int = 0):
    common._require_settings_admin()
    from deeptutor.services.parsing.engines._install import get_background_job_manager

    return get_background_job_manager().status(cursor)


@router.post(
    "/document-parsing/job/cancel",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.CancelDocumentParsingJobResponse,
    response_model_exclude_unset=True,
)
def cancel_document_parsing_job():
    common._require_settings_admin()
    from deeptutor.services.parsing.engines._install import get_background_job_manager

    return get_background_job_manager().cancel()


@router.post(
    "/mineru/models/download",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.StartMineruModelsDownloadResponse,
    response_model_exclude_unset=True,
)
async def start_mineru_models_download(payload: MinerUModelDownloadPayload):
    """Kick off a one-click model download via ``mineru-models-download``.

    Returns ``{ok, message}`` immediately; progress is polled via the status
    endpoint. Only one download runs at a time (process-wide singleton).
    """
    from deeptutor.services.parsing.engines.mineru.models import (
        get_model_download_manager,
        resolve_models_downloader,
    )

    def _start_sync():
        common._require_settings_admin()
        resolved = resolve_models_downloader(payload.local_cli_path)
        if not resolved["found"]:
            if resolved["path"]:
                message = (
                    f"mineru-models-download not found next to the configured CLI "
                    f"(expected {resolved['path']}). The configured install may be "
                    "legacy magic-pdf — upgrade to MinerU >= 3.4.5 for one-click downloads."
                )
            else:
                message = (
                    "mineru-models-download not found on the server PATH. Install "
                    'current MinerU first (uv pip install -U "mineru[all]>=3.4.5") or set '
                    "the CLI path."
                )
            return {"ok": False, "message": message}

        return get_model_download_manager().start(
            downloader=resolved["path"],
            model_type=payload.model_type,
            source=payload.source,
            endpoint=payload.endpoint,
        )

    return await asyncio.to_thread(_start_sync)


@router.get(
    "/mineru/models/download/status",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.MineruModelsDownloadStatusResponse,
    response_model_exclude_unset=True,
)
async def mineru_models_download_status(cursor: int = 0):
    from deeptutor.services.parsing.engines.mineru.models import get_model_download_manager

    def _status_sync():
        common._require_settings_admin()
        return get_model_download_manager().status(cursor)

    return await asyncio.to_thread(_status_sync)


@router.post(
    "/mineru/models/download/cancel",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.CancelMineruModelsDownloadResponse,
    response_model_exclude_unset=True,
)
async def cancel_mineru_models_download():
    from deeptutor.services.parsing.engines.mineru.models import get_model_download_manager

    def _cancel_sync():
        common._require_settings_admin()
        return get_model_download_manager().cancel()

    return await asyncio.to_thread(_cancel_sync)


@router.post(
    "/mineru/test",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.TestMineruConnectionResponse,
    response_model_exclude_unset=True,
)
async def test_mineru_connection(payload: MinerUSettingsUpdate):
    """Validate the active backend. ``mode == "local"`` checks the CLI install
    (PATH probe + ``--version``); cloud mode validates the token against the
    live MinerU API (no parse quota consumed). Tests the draft form values so
    the user can verify before saving; falls back to the stored token when the
    secret field is untouched."""
    common._require_settings_admin()
    from deeptutor.services.parsing.engines.mineru.cloud import verify_credentials
    from deeptutor.services.parsing.engines.mineru.config import MinerUConfig, MinerUError

    if payload.mode == "local":
        from deeptutor.services.parsing.engines.mineru.backend import (
            local_cli_probe,
            local_cli_version,
        )
        from deeptutor.services.parsing.engines.mineru.formats import (
            MIN_MINERU_VERSION,
            mineru_version_is_current,
        )

        probe = local_cli_probe(payload.local_cli_path)
        if not probe["found"]:
            if probe.get("source") == "configured":
                return {
                    "ok": False,
                    "message": (
                        f"Configured CLI path is not an executable file: {probe['path']}. "
                        "Fix the path or clear it to auto-detect from PATH."
                    ),
                }
            return {
                "ok": False,
                "message": (
                    "MinerU CLI not found on the server PATH. Install it "
                    '(uv pip install -U "mineru[all]>=3.4.5"), set an explicit CLI path, '
                    "or switch to cloud mode."
                ),
            }
        # For a configured path, run --version against the path itself (the
        # bare command name may not be on this process's PATH).
        version_target = (
            probe["path"] if probe.get("source") == "configured" else str(probe["command"])
        )
        version = await asyncio.to_thread(local_cli_version, version_target)
        if not mineru_version_is_current(version):
            detail = version or "an unknown version"
            return {
                "ok": False,
                "message": (
                    f"Local MinerU CLI reported {detail}. DeepTutor needs MinerU >= "
                    f"{MIN_MINERU_VERSION}; upgrade with "
                    f"`pip install -U 'mineru[all]>={MIN_MINERU_VERSION}'`."
                ),
            }
        return {
            "ok": True,
            "message": f"Local MinerU CLI detected: {probe['command']} ({version})",
        }

    service = common.get_runtime_settings_service()
    stored = service.load_mineru(include_process_overrides=False)
    token = stored.get("api_token", "")
    if payload.api_token is not None:
        token = (
            [value.strip() for value in payload.api_token if value.strip()]
            if isinstance(payload.api_token, list)
            else payload.api_token.strip()
        )
    config = MinerUConfig(
        mode="cloud",
        api_base_url=(payload.api_base_url or "").strip().rstrip("/") or "https://mineru.net",
        api_token=token,
        model_version=payload.model_version,
        language=payload.language or "auto",
        enable_formula=payload.enable_formula,
        enable_table=payload.enable_table,
        is_ocr=payload.is_ocr,
    )
    try:
        await asyncio.to_thread(verify_credentials, config)
    except MinerUError as exc:
        return {"ok": False, "message": str(exc)}
    except Exception as exc:  # noqa: BLE001 — report any provider error to the UI
        logger.exception("MinerU connectivity test failed")
        return {"ok": False, "message": f"Unexpected error: {exc}"}
    return {"ok": True, "message": "MinerU API token is valid."}
