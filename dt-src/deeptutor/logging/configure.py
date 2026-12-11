"""DeepTutor logging bootstrap."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
from typing import TextIO

from deeptutor.utils.secret_files import (
    PrivateFileError,
    checked_private_path,
    ensure_private_directory,
    ensure_private_file,
)

from .config import LoggingConfig, load_logging_config
from .formatters import ConsoleFormatter, ContextFilter, JsonlFormatter
from .loguru_bridge import install_loguru_bridge
from .redaction import SecretRedactionFilter, install_exception_hooks

_CONFIGURED = False
_MANAGED_ATTR = "_deeptutor_managed"


def _level(value: str | int) -> int:
    if isinstance(value, int):
        return value
    return int(getattr(logging, str(value).upper(), logging.INFO))


class PrivateRotatingFileHandler(RotatingFileHandler):
    """Enforce owner-only permissions each time rollover opens a fresh active log."""

    def _open(self):
        path = checked_private_path(Path(self.baseFilename))
        try:
            if path.lstat().st_nlink != 1:
                raise PrivateFileError("Private logs must have a single filesystem link")
        except FileNotFoundError:
            pass
        stream = super()._open()
        try:
            ensure_private_file(path)
            return stream
        except BaseException:
            stream.close()
            raise


def _managed(handler: logging.Handler) -> logging.Handler:
    setattr(handler, _MANAGED_ATTR, True)
    handler.addFilter(ContextFilter())
    handler.addFilter(SecretRedactionFilter())
    return handler


def _remove_managed_handlers(root: logging.Logger) -> None:
    for handler in list(root.handlers):
        if getattr(handler, _MANAGED_ATTR, False):
            root.removeHandler(handler)
            handler.close()


def configure_logging(
    force: bool = False, *, console_stream: TextIO | None = None
) -> LoggingConfig:
    """Configure stdlib logging once for the whole process."""
    global _CONFIGURED

    config = load_logging_config()
    root = logging.getLogger()
    if _CONFIGURED and not force:
        return config

    if force:
        _remove_managed_handlers(root)

    level = _level(config.level)
    root.setLevel(logging.DEBUG)

    if config.console_output:
        console = _managed(
            logging.StreamHandler(console_stream if console_stream is not None else sys.stdout)
        )
        console.setLevel(level)
        console.setFormatter(ConsoleFormatter())
        root.addHandler(console)

    if config.file_output:
        log_dir = Path(config.log_dir) if config.log_dir else Path("data/user/logs")
        ensure_private_directory(log_dir)
        log_path = log_dir / "deeptutor.jsonl"
        file_handler = _managed(
            PrivateRotatingFileHandler(
                log_path,
                maxBytes=config.max_bytes,
                backupCount=config.backup_count,
                encoding="utf-8",
            )
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(JsonlFormatter())
        root.addHandler(file_handler)

    logging.getLogger("deeptutor").setLevel(logging.DEBUG)
    logging.getLogger("deeptutor").propagate = True
    install_exception_hooks()
    install_loguru_bridge(logging.DEBUG)
    _CONFIGURED = True
    return config
