"""Capabilities settings endpoint.

Surfaces the per-capability tunables (temperature, max_tokens, stage
budgets, iteration limits) currently scattered across
``data/user/settings/agents.yaml`` and ``data/user/settings/main.yaml``.

Mirrors the pattern used by ``/api/memory/settings``:

* ``GET  /settings``  → returns the full schema with defaults merged in.
* ``PUT  /settings``  → merges payload back into both YAML files and
                        returns the new state.

Validation lives in
:mod:`deeptutor.services.config.capabilities_settings` so the API stays
a thin transport layer.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.api.routers.auth import require_admin

router = APIRouter()


@router.get(
    "/settings",
    response_model=workspace_responses.GetCapabilitiesSettingsEndpointResponse,
    response_model_exclude_unset=True,
)
def get_capabilities_settings_endpoint() -> dict[str, Any]:
    from deeptutor.services.config.capabilities_settings import capabilities_settings_dict

    return capabilities_settings_dict()


@router.put(
    "/settings",
    dependencies=[Depends(require_admin)],
    response_model=workspace_responses.PutCapabilitiesSettingsResponse,
    response_model_exclude_unset=True,
)
def put_capabilities_settings(payload: dict[str, Any]) -> dict[str, Any]:
    from deeptutor.services.config.capabilities_settings import save_capabilities_settings

    return save_capabilities_settings(payload)
