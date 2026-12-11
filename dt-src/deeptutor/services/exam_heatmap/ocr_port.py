"""Optional offline OCR port protocol and process-local registration hook."""

from __future__ import annotations

import threading
from typing import Protocol, runtime_checkable


@runtime_checkable
class OfflineOcrPort(Protocol):
    """Pluggable local OCR engine used only when a PDF page requires OCR."""

    def is_available(self) -> bool: ...

    def ocr_png_bytes(self, png_bytes: bytes, page_width: float, page_height: float) -> str: ...


_PORT_LOCK = threading.RLock()
_OFFLINE_OCR_PORT: OfflineOcrPort | None = None


def register_offline_ocr_port(port: OfflineOcrPort | None) -> None:
    """Register or clear the process-local optional OfflineOcrPort."""
    global _OFFLINE_OCR_PORT
    with _PORT_LOCK:
        _OFFLINE_OCR_PORT = port


def get_offline_ocr_port() -> OfflineOcrPort | None:
    """Return the currently registered OfflineOcrPort, or None by default."""
    with _PORT_LOCK:
        return _OFFLINE_OCR_PORT
