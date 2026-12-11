#!/usr/bin/env python3
"""CLI wrapper for the backend-owned frontend contract exporter."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def export_all_modules() -> int:
    from deeptutor.modules.catalog import manifests, state_path

    config = state_path()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        json.dumps({"schema_version": 1, "enabled": dict.fromkeys(manifests(), True)}),
        encoding="utf-8",
    )
    from deeptutor.api.contracts.export import main

    return main()


if __name__ == "__main__":
    # The application keeps log/DB handles for the lifetime of its process. Exit that process
    # before removing the isolated profile, including on Windows.
    with TemporaryDirectory(prefix="lucern-contract-") as home:
        env = dict(
            os.environ,
            DEEPTUTOR_HOME=home,
            DEEPTUTOR_DATA_DIR=str(Path(home) / "data"),
            DEEPTUTOR_DESKTOP_LAZY_ROUTERS="0",
        )
        command = (
            "import sys; sys.path.insert(0, sys.argv.pop(1)); "
            "from scripts.export_frontend_contracts import export_all_modules; "
            "raise SystemExit(export_all_modules())"
        )
        raise SystemExit(
            subprocess.run(
                [sys.executable, "-c", command, str(PROJECT_ROOT), *sys.argv[1:]],
                env=env,
                check=False,
            ).returncode
        )
