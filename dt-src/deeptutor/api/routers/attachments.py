"""HTTP endpoint for chat attachment downloads / previews.

The chat turn runtime persists every uploaded attachment to the
:class:`~deeptutor.services.storage.AttachmentStore` and records the public
URL on the message. The frontend preview drawer loads files via this
router, which only serves paths the store hands back — every component is
sanitised to defend against directory traversal.

URL shape::

    GET /files/attachments/{session_id}/{attachment_id}/{filename}

The session id functions as the ACL boundary, mirroring how the rest of
the app treats sessions today (single-tenant, session ownership is local
trust). Once multi-user auth lands we should swap this for signed URLs.
"""

from __future__ import annotations

import logging
import mimetypes

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from deeptutor.api.utils.http_headers import content_disposition
from deeptutor.services.storage import (
    LocalDiskAttachmentStore,
    get_attachment_store,
)

logger = logging.getLogger(__name__)

router = APIRouter()


_content_disposition = content_disposition


_ACTIVE_WEB_EXTENSIONS = frozenset({".html", ".htm", ".xhtml", ".svg", ".svgz", ".xml", ".js", ".mjs"})
_ATTACHMENT_SANDBOX_CSP = (
    "sandbox; default-src 'none'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; style-src 'unsafe-inline'"
)


@router.get("/{session_id}/{attachment_id}/{filename:path}")
def get_attachment(
    session_id: str,
    attachment_id: str,
    filename: str,
):
    """Serve a previously uploaded chat attachment with strict CSP sandboxing."""
    store = get_attachment_store()
    if not isinstance(store, LocalDiskAttachmentStore):
        # Future remote backends should issue a redirect to the signed URL
        # here. Local-disk is the only backend today, so this branch just
        # guards against an unexpected configuration.
        raise HTTPException(status_code=501, detail="Attachment backend not servable")

    target = store.resolve_path(
        session_id=session_id,
        attachment_id=attachment_id,
        filename=filename,
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Attachment not found")

    display_name = store.display_name(filename)
    media_type, _ = mimetypes.guess_type(display_name)
    if not media_type:
        media_type = "application/octet-stream"

    is_active = target.suffix.lower() in _ACTIVE_WEB_EXTENSIONS or media_type in {
        "text/html",
        "application/xhtml+xml",
        "image/svg+xml",
        "application/javascript",
        "text/javascript",
    }
    disposition = (
        _content_disposition(display_name).replace("inline;", "attachment;", 1)
        if is_active
        else _content_disposition(display_name)
    )
    headers = {
        "Content-Disposition": disposition,
        "Content-Security-Policy": _ATTACHMENT_SANDBOX_CSP,
        "X-Content-Type-Options": "nosniff",
        # User-uploaded data; do not let intermediaries cache it.
        "Cache-Control": "private, max-age=0, must-revalidate",
    }
    return FileResponse(path=str(target), media_type=media_type, headers=headers)
