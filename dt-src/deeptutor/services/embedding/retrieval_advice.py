"""Read-only hardware reports and advisory local-retrieval model profiles."""

from pathlib import Path

from deeptutor.services.hardware.probe import get_hardware_report

from .current_projection import current_configuration
from .retrieval_profiles import model_registry
from .retrieval_recommendations import ApiCostTier, Preference, recommend_models


def get_model_recommendations(
    runtime_home: Path,
    *,
    refresh: bool = False,
    api_cost_tier: ApiCostTier = "unspecified",
    preference: Preference = "balanced",
) -> dict:
    result = recommend_models(
        get_hardware_report(runtime_home, refresh=refresh),
        api_cost_tier=api_cost_tier,
        preference=preference,
    )
    result["current_configuration"] = current_configuration()
    return result


__all__ = ["get_hardware_report", "get_model_recommendations", "model_registry"]
