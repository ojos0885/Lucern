from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from deeptutor.api.contracts.export import render_contracts, write_contracts


def test_committed_contracts_match_all_modules_even_when_local_profile_disables_one(
    tmp_path,
) -> None:
    project = Path(__file__).resolve().parents[2]
    config = tmp_path / "data/system/modules.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"schema_version":1,"enabled":{"knowledge":false}}', encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(project / "scripts/export_frontend_contracts.py"), "--check"],
        cwd=tmp_path,
        env={**os.environ, "DEEPTUTOR_HOME": str(tmp_path), "DEEPTUTOR_DESKTOP_LAZY_ROUTERS": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(config.read_text(encoding="utf-8"))["enabled"] == {"knowledge": False}


def _enum_values(schema: dict, name: str) -> set[str]:
    definition = schema["$defs"][name]
    return set(definition["enum"])


def test_frontend_contract_export_is_deterministic(tmp_path) -> None:
    first = render_contracts()
    second = render_contracts()

    assert first == second
    write_contracts(tmp_path)
    written = {
        path.name: path.read_text(encoding="utf-8") for path in sorted(tmp_path.glob("*.json"))
    }
    assert written == first
    for content in written.values():
        assert content.endswith("\n")
        assert (
            json.dumps(json.loads(content), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            == content
        )


def test_turn_schema_contains_the_complete_v2_lifecycle() -> None:
    protocol = json.loads(render_contracts()["turn-protocol.json"])

    assert _enum_values(protocol, "TurnStatus") == {
        "queued",
        "running",
        "waiting_input",
        "completed",
        "failed",
        "cancelled",
    }
    assert "wait_for_input" in _enum_values(protocol, "StreamEventType")
    assert "worker_lost" in _enum_values(protocol, "TurnFailureCode")
    assert protocol["properties"]["protocol_version"]["default"] == "2.0"


def test_openapi_operation_ids_are_unique_for_type_generation() -> None:
    openapi = json.loads(render_contracts()["openapi.json"])
    operation_ids = [
        operation["operationId"]
        for path_item in openapi["paths"].values()
        for operation in path_item.values()
        if isinstance(operation, dict) and "operationId" in operation
    ]

    assert len(operation_ids) == len(set(operation_ids))


def test_exported_runtime_contract_contains_no_secret_defaults() -> None:
    rendered = render_contracts()
    combined = "\n".join(rendered.values()).lower()

    assert "redis://" not in combined
    protocol = json.loads(rendered["turn-protocol.json"])
    runtime = protocol["$defs"]["RuntimeStatus"]
    assert "redis_url" not in runtime["properties"]
    assert "password" not in runtime["properties"]
    assert "token" not in runtime["properties"]


def test_check_mode_reports_drift_without_writing(tmp_path) -> None:
    write_contracts(tmp_path)
    target = tmp_path / "turn-protocol.json"
    target.write_text("{}\n", encoding="utf-8")

    changed = write_contracts(tmp_path, check=True)

    assert changed == ["turn-protocol.json"]
    assert target.read_text(encoding="utf-8") == "{}\n"


def test_public_enum_orders_are_independent_of_first_model_import() -> None:
    from deeptutor.api.routers.mastery_path import StemPlacementAnswerRequest
    from deeptutor.api.routers.practice.ecosystem_routes import ReminderTestRequest
    from deeptutor.api.routers.practice.shared import ReviewRequest

    def choices(model, name):
        branches = model.model_json_schema()["properties"][name]["anyOf"]
        return next(branch["enum"] for branch in branches if "enum" in branch)

    assert choices(StemPlacementAnswerRequest, "confidence") == ["certain", "unsure", "guess"]
    assert choices(ReviewRequest, "confidence") == ["guess", "unsure", "certain"]
    assert choices(StemPlacementAnswerRequest, "language") == ["zh", "en"]
    assert choices(ReminderTestRequest, "language") == ["en", "zh"]
