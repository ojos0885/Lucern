"""Safe current-config projection without the catalog's read/migrate writes."""

from __future__ import annotations

import json
from pathlib import Path


def current_configuration(catalog_path: Path | None = None) -> dict:
    unknown = {
        "status": "unknown",
        "embedding": None,
        "configuration_changed": False,
        "reason": "current_configuration_unavailable",
    }
    try:
        from deeptutor.services.embedding.config import get_embedding_config
        from deeptutor.services.path_service import get_path_service

        path = catalog_path or get_path_service().get_settings_file("model_catalog")
        # ModelCatalogService.load() can migrate/write defaults. Read an
        # existing bounded JSON snapshot and pass it to the pure resolver.
        if not path.is_file() or path.stat().st_size > 2_000_000:
            return unknown
        catalog = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(catalog, dict) or not catalog:
            return unknown
        config = get_embedding_config(catalog=catalog)
        return {
            "status": "configured",
            "embedding": {
                "model": config.model,
                "dimensions": config.dim if config.dim > 0 else None,
                "batch_size": config.batch_size,
                "provider_mode": config.provider_mode,
            },
            "configuration_changed": False,
            "reason": "current_configuration_preserved",
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        # Never return resolver error text: it can include endpoint details.
        return unknown
