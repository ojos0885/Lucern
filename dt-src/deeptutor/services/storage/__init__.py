"""Storage services with independently importable SQLite primitives."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .attachment_store import AttachmentStore, LocalDiskAttachmentStore, get_attachment_store
    from .file_library import FileLibraryStore, get_file_library_store

_EXPORTS = {
    "AttachmentStore": "attachment_store",
    "LocalDiskAttachmentStore": "attachment_store",
    "get_attachment_store": "attachment_store",
    "FileLibraryStore": "file_library",
    "get_file_library_store": "file_library",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(name)
    value = getattr(import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value
