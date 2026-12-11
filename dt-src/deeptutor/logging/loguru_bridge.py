"""Bridge optional loguru records into stdlib logging."""

from __future__ import annotations

import logging
from typing import Any

from .redaction import SecretRedactionFilter


def install_loguru_bridge(level: int = logging.DEBUG) -> bool:
    """Forward loguru logs to stdlib if loguru is installed."""
    try:
        from loguru import logger as loguru_logger
    except Exception:
        return False

    def sink(message: Any) -> None:
        record = message.record
        std_logger = logging.getLogger(record["name"])
        level = record["level"].no
        if not std_logger.isEnabledFor(level):
            return
        forwarded = std_logger.makeRecord(
            std_logger.name,
            level,
            record["file"].path,
            record["line"],
            record["message"],
            (),
            record["exception"],
            extra={"loguru": True},
        )
        SecretRedactionFilter().filter(forwarded)
        std_logger.handle(forwarded)

    root = logging.getLogger()
    if root.level > level:
        root.setLevel(level)
    loguru_logger.remove()
    loguru_logger.add(sink, level=level, enqueue=False, backtrace=False, diagnose=False)
    return True
