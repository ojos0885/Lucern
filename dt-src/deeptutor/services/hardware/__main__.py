"""python -m deeptutor.services.hardware [--registry] [--refresh]."""

import argparse
import json

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.embedding.retrieval_advice import get_model_recommendations, model_registry


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read-only local hardware/model candidate report; no downloads or configuration changes."
    )
    parser.add_argument("--registry", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument(
        "--api-cost-tier",
        choices=("unspecified", "free", "value", "quality"),
        default="unspecified",
    )
    parser.add_argument(
        "--preference", choices=("balanced", "speed", "quality"), default="balanced"
    )
    args = parser.parse_args()
    result = (
        model_registry()
        if args.registry
        else get_model_recommendations(
            get_runtime_home(),
            refresh=args.refresh,
            api_cost_tier=args.api_cost_tier,
            preference=args.preference,
        )
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
