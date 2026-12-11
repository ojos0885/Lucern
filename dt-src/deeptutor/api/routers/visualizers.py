"""Built-in visualizer catalog."""

from fastapi import APIRouter

from deeptutor.api.contracts.responses import visualize as visualize_responses
from deeptutor.visualizers.registry import get_visualizer_registry

router = APIRouter()


@router.get(
    "/list",
    response_model=visualize_responses.ListVisualizersResponse,
    response_model_exclude_unset=True,
)
def list_visualizers() -> dict[str, object]:
    registry = get_visualizer_registry()
    return {
        "schema_version": "deeptutor.visualizer-catalog/v1",
        "visualizers": registry.public_catalog(),
    }
