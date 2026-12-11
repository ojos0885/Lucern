import importlib.util
import json
from pathlib import Path


def load_script(name):
    path = Path(__file__).resolve().parents[2] / "scripts" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def contract(*, output, input_schema=None, surface="browser"):
    operation = {
        "operationId": "publish_item",
        "x-contract-surface": surface,
        "responses": {"200": {"content": {"application/json": {"schema": output}}}},
    }
    if input_schema is not None:
        operation["requestBody"] = {"content": {"application/json": {"schema": input_schema}}}
    return {"paths": {"/api/items": {"post": operation}}, "components": {"schemas": {}}}


def test_input_widens_and_response_narrows_compatibly():
    breaking = load_script("check_openapi_breaking").breaking
    number = {"type": "number"}
    integer = {"type": "integer"}
    nullable = {"anyOf": [number, {"type": "null"}]}
    assert not breaking(
        contract(input_schema=integer, output=nullable),
        contract(input_schema=number, output=integer),
    )
    violations = breaking(
        contract(input_schema=number, output=integer),
        contract(input_schema=integer, output=nullable),
    )
    assert any("request" in violation for violation in violations)
    assert any("200" in violation for violation in violations)


def test_nullable_nested_fields_and_contract_surface_remain_checked():
    breaking = load_script("check_openapi_breaking").breaking

    def nullable_item(required):
        return {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "required": required,
                    "properties": {"label": {"type": "string"}},
                },
            ]
        }

    assert breaking(contract(output=nullable_item(["label"])), contract(output=nullable_item([])))
    assert breaking(
        contract(output=nullable_item([])), contract(output=nullable_item([]), surface="internal")
    )
    assert not breaking(contract(output=nullable_item([]), surface="internal"), contract(output={}))


def test_quality_rejects_opaque_envelopes_even_with_typed_metadata():
    quality = load_script("check_response_contract_delta").quality

    def state(items):
        output = {
            "type": "object",
            "properties": {
                "ok": {"type": "boolean"},
                "items": {"type": "array", "items": items},
            },
        }
        return quality(contract(output=output))[("post", "/api/items")][0]

    assert not state({})
    assert not state({"type": "object", "additionalProperties": True})
    assert state({"type": "object", "properties": {"id": {"type": "integer"}}})
    assert state({"type": "object", "additionalProperties": {"type": "number"}})


def test_documented_binary_transition_is_limited_to_the_original_untyped_export():
    from copy import deepcopy

    module = load_script("check_openapi_breaking")
    endpoint = "/api/file-preview/pdf"
    key = "GET " + endpoint
    rule = module._documented_media_corrections({}, {"info": {"x-lucern-contract-version": 2}})[key]
    operation = {
        "operationId": rule["operation_id"],
        "responses": {"200": {"content": {"application/json": {"schema": {}}}}},
    }
    old = {"paths": {endpoint: {"get": operation}}}
    new = deepcopy(old)
    new["info"] = {"x-lucern-contract-version": 2}
    new["paths"][endpoint]["get"]["responses"]["200"]["content"] = {
        "application/pdf": {"schema": {"type": "string", "format": "binary"}}
    }
    assert not module.breaking(old, new)
    narrower = deepcopy(new)
    narrower["paths"][endpoint]["get"]["responses"]["200"]["content"] = {}
    assert module.breaking(new, narrower)
    assert module.breaking(old, narrower)
    old["paths"][endpoint]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = {
        "type": "object"
    }
    assert module.breaking(old, new)


def test_published_vault_operations_are_typed_admin_contracts_and_internal_handoff_is_hidden():
    root = Path(__file__).resolve().parents[2]
    document = json.loads((root / "web/contracts/schema/openapi.json").read_text(encoding="utf-8"))
    prefix = "/api/settings/vault/"
    methods = {"status": "get", "unlock": "post", "passphrase": "post", "reset": "post"}
    published = {path: ops for path, ops in document["paths"].items() if path.startswith(prefix)}
    assert set(published) == {prefix + name for name in methods}
    for name, method in methods.items():
        operation = published[prefix + name][method]
        assert operation["x-contract-surface"] == "admin"
        reply = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert reply == {"$ref": "#/components/schemas/VaultStatus"}

    schemas = document["components"]["schemas"]
    assert set(schemas["VaultStatus"]["properties"]) == {
        "status",
        "kid",
        "slots",
        "reason",
        "issues",
    }
    assert set(schemas["VaultIssue"]["properties"]) == {"file", "field", "reason"}
    assert "DesktopUnlock" not in schemas
    assert not any(path.startswith("/internal/maintenance/") for path in document["paths"])
