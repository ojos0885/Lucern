"""Publish equivalent multipart declarations and a self-contained PDF reader."""

import json
from pathlib import Path

from deeptutor.api.contracts.export import render_contracts
from deeptutor.modules.catalog import dependency_order, module_for_path


def test_pdf_extractor_dependencies_ship_in_knowledge_and_not_only_in_reading():
    from build_support import owner

    enabled = set(dependency_order(["knowledge"]))
    assert "reading" not in enabled
    for module in (
        "extract",
        "models",
        "headings",
        "cached_ocr",
        "ocr_evidence",
        "ocr_bucket_calibrator",
        "formula_repair",
        "vision_ocr",
        "page_snapshots",
    ):
        path = f"deeptutor/reading/{module}.py"
        assert (Path(__file__).resolve().parents[2] / path).is_file()
        assert owner(path) == module_for_path(path) == "knowledge"


def test_each_exported_multipart_upload_keeps_binary_and_octet_stream():
    spec = json.loads(render_contracts()["openapi.json"])
    files = []

    def inspect(schema):
        if isinstance(schema, list):
            for item in schema:
                inspect(item)
        elif isinstance(schema, dict):
            if schema.get("contentMediaType") == "application/octet-stream":
                files.append(schema)
            for nested in schema.values():
                inspect(nested)

    for entry in spec["paths"].values():
        for operation in entry.values():
            if not isinstance(operation, dict):
                continue
            media = operation.get("requestBody", {}).get("content", {})
            if "multipart/form-data" not in media:
                continue
            schema = media["multipart/form-data"]["schema"]
            if "$ref" in schema:
                schema = spec["components"]["schemas"][schema["$ref"].split("/")[-1]]
            inspect(schema)
    assert files
    for upload in files:
        assert upload["type"] == "string" and upload.get("format") == "binary", upload


def test_upload_export_preserves_other_formats_constraints_and_examples():
    from deeptutor.api.contracts.export import _complete_binary_uploads

    raw = {"type": "string", "contentMediaType": "application/octet-stream"}
    example = dict(raw)
    encoded = dict(raw, contentEncoding="base64")
    custom = dict(raw, format="signed-file", maxLength=42)
    schema = {
        "type": "object",
        "properties": {
            "items": {"anyOf": [{"type": "array", "items": raw}, {"type": "null"}]},
            "encoded": encoded,
            "custom": custom,
        },
        "example": example,
    }
    _complete_binary_uploads(schema)
    _complete_binary_uploads(schema)
    assert raw["format"] == "binary"
    assert "format" not in example and "format" not in encoded
    assert custom["format"] == "signed-file" and custom["maxLength"] == 42
