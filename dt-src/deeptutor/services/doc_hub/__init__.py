"""Owner-scoped document catalog and immutable content storage."""

from .catalog import DocumentHub, can_access_document

__all__ = ["DocumentHub", "can_access_document"]
