"""Read-only deployment inventory; code mutations run in the offline CLI."""

from typing import Literal

from fastapi import APIRouter

from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.modules.catalog import module_statuses

router = APIRouter()


@router.get(
    "", response_model=workspace_responses.ListModulesResponse, response_model_exclude_unset=True
)
def list_modules(view: Literal["full", "navigation"] = "full"):
    return {"modules": module_statuses(navigation_only=view == "navigation")}
