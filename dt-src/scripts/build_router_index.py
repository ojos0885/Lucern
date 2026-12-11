"""Regenerate the lazy API routing index after changing router declarations.

Run with the project's Python environment: python scripts/build_router_index.py
The index is an optimization only: a stale fingerprint falls back to eager load.
"""

import json
import os
from pathlib import Path
import sys
import argparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DEEPTUTOR_DESKTOP_LAZY_ROUTERS"] = "0"

from deeptutor.api.router_index_fingerprint import validate_router_index  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true", help="Check the source fingerprint without importing the API")
args = parser.parse_args()
if args.check:
    validate_router_index(Path(__file__).resolve().parents[1] / "deeptutor/api")
    print("Router source index is current")
    raise SystemExit(0)

from deeptutor.api.main import _router_loader  # noqa: E402
from deeptutor.api.router_loader import (  # noqa: E402
    INDEX_PATH,
    deferrable_lifespan,
    index_patterns,
    source_fingerprint,
)

routers = {}
for reference, router in _router_loader.records.items():
    # Router-level lifecycle callbacks must be installed eagerly by FastAPI.
    if not deferrable_lifespan(router):
        continue
    routers[reference] = index_patterns(router)

INDEX_PATH.write_text(
    json.dumps({"fingerprint": source_fingerprint(), "routers": routers}, indent=2) + "\n",
    encoding="utf-8",
)
print(f"Indexed {len(routers)} routers; {sum(map(len, routers.values()))} routes")
