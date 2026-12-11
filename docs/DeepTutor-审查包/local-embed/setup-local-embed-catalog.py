"""Register the local GPU embedding server as a DeepTutor embedding provider.

Adds (idempotently) a `custom` (OpenAI-compatible) connection + profile that
points at local-embed/server.py, then switches the active embedding model to it
by updating both `active_profile_id` and `active_model_id`.

Two details that cost real debugging time:

* ``batch_size`` must sit on the **profile**, not only on the model —
  ``provider_runtime._clamp_batch_size(profile)`` reads the profile level and
  silently falls back to 10 otherwise.
* the catalog's ``model`` must equal ``LOCAL_EMBED_NAME`` of the server
  (``qwen3-embedding-0.6b``). A mismatch produces a broken index that is only
  noticed later, so the server rejects unknown model ids outright.

Switching the model changes the vector dimension (2560 DashScope -> 1024), so
every existing knowledge base must be re-indexed afterwards.

Usage
-----
    python setup-local-embed-catalog.py [--home PATH] [--endpoint URL]
                                        [--model NAME] [--dim N] [--no-activate]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

CONNECTION_ID = "conn-local-embed"
PROFILE_ID = "embedding-profile-local-embed"
MODEL_ID = "embedding-model-local-embed"
DEFAULT_MODEL = "qwen3-embedding-0.6b"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--endpoint", default="http://127.0.0.1:8123/v1/embeddings")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--dim", type=int, default=1024)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--no-activate", action="store_true")
    args = parser.parse_args(argv)

    path = args.home / "data/user/settings/model_catalog.json"
    if not path.exists():
        print(f"catalog not found: {path}", file=sys.stderr)
        return 2
    catalog = json.loads(path.read_text(encoding="utf-8"))
    backup = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copyfile(path, backup)

    provider_ref = {
        "connection_id": CONNECTION_ID,
        "binding": "custom",
        "default_base_url": args.endpoint,
    }
    connection = {
        "id": CONNECTION_ID,
        "name": "Local GPU embedding",
        "provider": "custom",
        "source_service": "embedding",
        "api_key": "local",
        "base_url": args.endpoint,
        "api_version": "",
        "api_format": "auto",
        "extra_headers": {},
    }
    profile = {
        "id": PROFILE_ID,
        "name": "Local GPU embedding",
        "binding": "custom",
        "provider_ref": dict(provider_ref),
        "api_key": "",
        "base_url": args.endpoint,
        "api_version": "",
        # profile-level batch_size is the one the resolver actually reads
        "batch_size": args.batch_size,
        "batch_delay": 0.0,
        "models": [
            {
                "id": MODEL_ID,
                "model": args.model,
                "name": args.model,
                "provider_ref": dict(provider_ref),
                "dimension": str(args.dim),
                "supported_dimensions": str(args.dim),
                "batch_size": args.batch_size,
            }
        ],
        "extra_headers": {},
    }

    connections = [c for c in catalog.get("connections", []) if c.get("id") != CONNECTION_ID]
    connections.append(connection)
    catalog["connections"] = connections

    embedding = catalog.setdefault("services", {}).setdefault("embedding", {})
    profiles = [p for p in embedding.get("profiles", []) if p.get("id") != PROFILE_ID]
    profiles.append(profile)
    embedding["profiles"] = profiles

    if not args.no_activate:
        embedding["active_profile_id"] = PROFILE_ID
        embedding["active_model_id"] = MODEL_ID

    path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"catalog  -> {path}")
    print(f"backup   -> {backup.name}")
    print(f"endpoint -> {args.endpoint}  model={args.model} dim={args.dim} batch={args.batch_size}")
    print("active embedding:", (embedding.get("active_profile_id"), embedding.get("active_model_id")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
