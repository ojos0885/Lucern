"""A prepared page index becomes readable at the material manifest commit."""

import json
from pathlib import Path
import re

from .models import ReadingError

GUARD = ".page-repair-activation.json"


def _reading_store():
    from deeptutor.reading.store import ReadingStore

    return ReadingStore()


def activation_ready(storage: Path) -> bool:
    path = storage / GUARD
    if not path.exists():
        return True
    try:
        from deeptutor.services.workspace.context import current_workspace_id

        value = json.loads(path.read_bytes())
        if not isinstance(value, dict):
            return False
        # No filesystem paths from index metadata are followed. A different
        # workspace retains its own previous index until its material is updated.
        if value.get("workspace") != current_workspace_id():
            return False
        content = value["content_id"]
        identity = value["repair_id"]
        revision = value["revision"]
        if not re.fullmatch(r"[0-9a-f]{8,64}", content) or not re.fullmatch(
            r"[0-9a-f]{32}", identity
        ):
            return False
        if type(revision) is not int or not 1 < revision <= 999999:
            return False
        store = _reading_store()
        manifest = store.manifest(content)
        if manifest.revision < revision:
            return False
        if manifest.revision == revision:
            return manifest.page_repair_id == identity
        archived = json.loads(
            (store._dir(content) / "revisions" / f"{revision:06d}" / "manifest.json").read_bytes()
        )
        return archived.get("page_repair_id") == identity and archived.get("revision") == revision
    except (OSError, ValueError, TypeError, KeyError, ReadingError):
        return False
