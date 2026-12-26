"""Unified Books API — single-upload ingestion across reading, doc_hub, and global KBs."""

from __future__ import annotations

import logging
from pathlib import Path
import shutil
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from deeptutor.api.contracts.responses.books import (
    SmartTocExtractRequest,
    SmartTocExtractResponse,
    UnifiedBookIngestResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_BOOK_BYTES = 200 * 1024 * 1024
_UPLOAD_CHUNK = 1024 * 1024


@router.post(
    "/ingest",
    response_model=UnifiedBookIngestResponse,
    response_model_exclude_unset=True,
)
async def ingest_book(
    file: UploadFile = File(...),  # noqa: B008
    kb_name: str | None = Form(default=None),
    subject_id: str | None = Form(default=None),
    title: str | None = Form(default=None),
    reuse: bool = Query(default=True),
) -> UnifiedBookIngestResponse:
    """Ingest a document once into global doc_hub, ReadingStore, and account:kb:<name>."""
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading.models import ReadingError
    from deeptutor.services.doc_hub.ingest import IR_INPUT_EXTENSIONS
    from deeptutor.services.doc_hub.unified_book import unified_book_ingest
    from deeptutor.utils.document_validator import DocumentValidator

    try:
        assert_learning_material("", upload=True)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    raw_name = (file.filename or "").strip()
    if not raw_name:
        raise HTTPException(status_code=400, detail="The upload has no filename.")
    filename = Path(raw_name).name
    if filename.lower().endswith(".epub.zip"):
        filename = filename[: -len(".zip")]
    suffix = Path(filename).suffix.lower()
    if suffix not in IR_INPUT_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported book format {suffix or '(none)'}.",
        )

    max_bytes = min(MAX_BOOK_BYTES, DocumentValidator.MAX_FILE_SIZE)
    tmp_dir = Path(tempfile.mkdtemp(prefix="dt-books-"))
    tmp_path = tmp_dir / filename
    written = 0
    try:
        with tmp_path.open("wb") as sink:
            while chunk := await file.read(_UPLOAD_CHUNK):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            f"{filename} exceeds the "
                            f"{max_bytes // (1024 * 1024)} MB limit."
                        ),
                    )
                sink.write(chunk)
        if written == 0:
            raise HTTPException(status_code=400, detail=f"{filename} is empty.")

        return await unified_book_ingest(
            tmp_path,
            filename=filename,
            kb_name=kb_name,
            subject_id=subject_id,
            title=title,
            reuse=reuse,
            global_reading=True,
        )
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ReadingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Unexpected book ingest failure", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to ingest book.") from exc
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@router.post(
    "/smart-toc",
    response_model=SmartTocExtractResponse,
    operation_id="extract_book_smart_toc",
)
async def extract_book_smart_toc(
    payload: SmartTocExtractRequest,
) -> SmartTocExtractResponse:
    """Run on-demand VLM Smart TOC extraction for a scanned PDF in a KB or ReadingStore."""
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.services.doc_hub.unified_book import extract_smart_toc_for_target

    if not (payload.kb_name or payload.material_id or payload.doc_id):
        raise HTTPException(
            status_code=400,
            detail="Provide kb_name, material_id, or doc_id to extract a table of contents.",
        )
    try:
        assert_learning_material(
            payload.material_id or payload.doc_id or "",
            upload=bool(payload.kb_name and not payload.material_id and not payload.doc_id),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    try:
        return await extract_smart_toc_for_target(
            kb_name=payload.kb_name,
            material_id=payload.material_id,
            doc_id=payload.doc_id,
            force=payload.force,
            reextract_toc=payload.reextract_toc,
            refresh_text_toc=payload.refresh_text_toc,
            body_page_one_physical_page=payload.body_page_one_physical_page,
            manual_printed_page_offset=payload.manual_printed_page_offset,
        )
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Unexpected smart-toc extraction failure", exc_info=True)
        raise HTTPException(
            status_code=500, detail="Failed to extract smart table of contents."
        ) from exc


__all__ = ["MAX_BOOK_BYTES", "extract_book_smart_toc", "ingest_book", "router"]
