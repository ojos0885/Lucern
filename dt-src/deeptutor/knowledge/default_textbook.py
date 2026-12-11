"""Workspace default textbook (L2).

The learner can nominate either a bookshelf reading material (``material:<id>``)
or a vector knowledge base (``<kb_name>``) as the workspace default in settings
(``data/user/settings/interface.json`` → ``default_knowledge_base``).

When a bookshelf material is selected:
- If an indexed knowledge base matches its content digest via ``kb_link``, the
  turn mounts both the vector index and the reading material;
- If no vector index exists yet (e.g. zero embedding key configured), the turn
  falls back cleanly to ``ReadingStore`` page-level full-text grounding.

Fail-closed by construction: a missing, renamed, half-ingested or unreadable
default resolves to ``None`` and the turn quietly falls back to the L0 guard.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

SETTING_KEY = "default_knowledge_base"
MATERIAL_PREFIX = "material:"
_REQUIRED_INDEX_FILES = ("docstore.json", "index_store.json")


def knowledge_bases_root() -> Path:
    """Where knowledge bases live for this workspace."""
    from deeptutor.services.path_service import get_path_service

    return Path(get_path_service().get_knowledge_bases_root())


def configured_default() -> str:
    """The identifier stored in settings, or ``""`` when unset."""
    try:
        from deeptutor.services.path_service import get_path_service

        path = get_path_service().get_settings_file("interface")
        stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        value = stored.get(SETTING_KEY)
    except Exception:  # pragma: no cover - settings are best effort here
        logger.debug("default textbook: settings unreadable", exc_info=True)
        return ""
    return str(value or "").strip()


def _known_knowledge_bases() -> set[str]:
    root = knowledge_bases_root()
    if not root.exists():
        return set()
    try:
        return {entry.name for entry in root.iterdir() if entry.is_dir()}
    except OSError:  # pragma: no cover - unreadable library
        return set()


def knowledge_base_available(name: str) -> bool:
    """True when ``name`` exists as a knowledge base *and* has a usable index."""
    if not name or name.startswith(MATERIAL_PREFIX):
        return False
    directory = knowledge_bases_root() / name
    metadata = directory / "metadata.json"
    if not metadata.is_file():
        return False
    try:
        with open(metadata, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except Exception:
        return False
    if not isinstance(loaded, dict):
        return False
    try:
        versions = sorted(
            (entry for entry in directory.iterdir() if entry.is_dir() and entry.name.startswith("version-")),
            key=lambda entry: entry.name,
        )
    except OSError:
        return False
    if not versions:
        return False
    for version in reversed(versions):
        if all((version / filename).is_file() for filename in _REQUIRED_INDEX_FILES):
            return True
    return False


def reading_material_available(material_id: str) -> bool:
    """True when ``material_id`` exists in ``ReadingStore`` with ``ready`` status."""
    mid = str(material_id or "").strip()
    if not mid:
        return False
    try:
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.reading.catalog_store import ReadingCatalogStore
        from deeptutor.reading.store import ReadingStore

        allowed = assigned_reading_material_ids()
        if allowed is not None and mid not in allowed:
            return False
        catalog = ReadingCatalogStore()
        manifest = ReadingStore(catalog.root).manifest(mid)
        status_val = getattr(manifest, "status", "")
        status_str = getattr(status_val, "value", status_val)
        return str(status_str or "").lower() == "ready"
    except Exception:
        logger.debug("default textbook: material %r unavailable", mid, exc_info=True)
        return False


def default_textbook_valid(value: str) -> bool:
    """Validate a candidate default textbook identifier before saving in settings."""
    cleaned = str(value or "").strip()
    if not cleaned:
        return True
    if cleaned.startswith(MATERIAL_PREFIX):
        return reading_material_available(cleaned[len(MATERIAL_PREFIX) :].strip())
    return knowledge_base_available(cleaned)


def resolve_default_textbook_grounding() -> dict[str, str | None] | None:
    """Resolve the workspace default textbook to ``{"knowledge_base", "material_id"}``."""
    raw = configured_default()
    if not raw:
        return None
    if raw.startswith(MATERIAL_PREFIX):
        material_id = raw[len(MATERIAL_PREFIX) :].strip()
        if not reading_material_available(material_id):
            logger.info("default bookshelf material %r is not ready; ignoring", material_id)
            return None
        linked_kb: str | None = None
        try:
            from deeptutor.reading import kb_link

            candidate = kb_link.knowledge_base_for_material(material_id)
            if candidate and knowledge_base_available(candidate):
                linked_kb = candidate
        except Exception:
            logger.debug("default textbook kb_link lookup failed for %r", material_id, exc_info=True)
        return {"knowledge_base": linked_kb, "material_id": material_id}

    if raw not in _known_knowledge_bases():
        logger.info("default textbook %r is not in this workspace; ignoring", raw)
        return None
    if not knowledge_base_available(raw):
        logger.info("default textbook %r has no usable index; ignoring", raw)
        return None
    return {"knowledge_base": raw, "material_id": None}


def resolve_default_knowledge_base() -> str | None:
    """The workspace default KB name when indexed, or ``None``."""
    grounding = resolve_default_textbook_grounding()
    if not grounding:
        return None
    return grounding.get("knowledge_base")
