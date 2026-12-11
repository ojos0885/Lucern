"""Describe the audience of each HTTP contract on the runtime OpenAPI document."""

from functools import cache
import json
from pathlib import Path


@cache
def _audiences():
    manifest = json.loads(Path(__file__).with_name("surfaces.json").read_text(encoding="utf-8"))
    return {
        operation: surface for surface, operations in manifest.items() for operation in operations
    }


def annotate_contract_surfaces(document):
    document["info"]["x-lucern-contract-version"] = 2
    audiences = _audiences()
    for url, path in document["paths"].items():
        for method, operation in path.items():
            if isinstance(operation, dict) and "responses" in operation:
                operation.setdefault(
                    "x-contract-surface", audiences.get(f"{method.upper()} {url}", "internal")
                )
    return document
