"""Opaque routing/workspace provenance for future task-cost cohorts."""
from hashlib import sha256
import json
from .attribution import safe_identifier


def route_revision(catalog=None):
    if catalog is None:
        from deeptutor.services.config.model_catalog import get_model_catalog_service
        catalog = get_model_catalog_service().load()
    # Only the digest crosses this boundary; catalog credentials never do.
    return sha256(json.dumps(catalog, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def safe_context(value):
    if not isinstance(value, dict):
        return None
    revision = value.get('route_revision')
    workspace = value.get('workspace_id')
    if not isinstance(revision, str) or len(revision) != 64 or any(c not in '0123456789abcdef' for c in revision):
        return None
    if workspace != '' and safe_identifier(workspace) is None:
        return None
    return {'route_revision': revision, 'workspace_id': workspace}


def capture_context():
    try:
        from deeptutor.services.workspace.context import current_workspace_id
        return safe_context({'route_revision': route_revision(), 'workspace_id': current_workspace_id()})
    except Exception:
        # Missing forecast evidence never interrupts an otherwise billable call.
        return None
