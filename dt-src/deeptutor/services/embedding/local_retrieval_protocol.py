"""Opt-in protocol for an explicitly advertised local textbook embedder.

The endpoint/model check only permits discovery. It never infers capability
from a port, and remote providers retain their historical request payloads.
"""
from __future__ import annotations

from ipaddress import ip_address
from urllib.parse import urlsplit, urlunsplit

PROTOCOL = "deeptutor-local-retrieval"
VERSION = 1
QUERY_INSTRUCTION_ID = "qwen3-textbook-query-v1"
QUERY_INSTRUCTION = "Given a question about a textbook, retrieve relevant passages that explain or answer the question."
QUERY_PROMPT = f"Instruct: {QUERY_INSTRUCTION}\nQuery:"
INPUT_TYPES = {"search_query", "search_document"}
MODELS = {
    "qwen3-embedding-0.6b",
    "qwen/qwen3-embedding-0.6b",
    "bge-m3",
    "baai/bge-m3",
    "bge-small-zh-v1.5",
    "baai/bge-small-zh-v1.5",
    "multilingual-e5-small",
    "intfloat/multilingual-e5-small",
    "snowflake-arctic-embed-m-v2.0",
    "snowflake/snowflake-arctic-embed-m-v2.0",
    "snowflake-arctic-embed-l-v2.0",
    "snowflake/snowflake-arctic-embed-l-v2.0",
    "gte-multilingual-base",
    "alibaba-nlp/gte-multilingual-base",
    "nomic-embed-text-v1.5",
    "nomic-ai/nomic-embed-text-v1.5",
}


def query_instruction_id_for_model(model: str) -> str:
    low = (model or "").strip().lower()
    if "qwen" in low:
        return QUERY_INSTRUCTION_ID
    if "bge-m3" in low:
        return "bge-m3-query-v1"
    if "bge-small-zh" in low:
        return "bge-small-zh-query-v1"
    if "e5-small" in low:
        return "e5-small-query-v1"
    if "snowflake-arctic-embed" in low:
        return "snowflake-arctic-query-v1"
    if "gte-multilingual" in low:
        return "gte-multilingual-query-v1"
    if "nomic-embed-text" in low:
        return "nomic-embed-query-v1"
    return QUERY_INSTRUCTION_ID


def accepted_instruction_ids(model: str) -> frozenset[str]:
    expected = query_instruction_id_for_model(model)
    if expected == QUERY_INSTRUCTION_ID:
        return frozenset({QUERY_INSTRUCTION_ID})
    # Non-Qwen local servers may advertise their model-specific instruction ID or the v1 generic ID.
    return frozenset({expected, QUERY_INSTRUCTION_ID})


def capability_url(endpoint: str | None, model: str | None) -> str | None:
    if (model or "").strip().lower() not in MODELS:
        return None
    return loopback_health_url(endpoint, expected_path="/v1/embeddings")


def loopback_health_url(endpoint, *, expected_path):
    try:
        parts = urlsplit(endpoint or "")
        if (
            parts.scheme not in {"http", "https"}
            or parts.path != expected_path
            or parts.query
            or parts.fragment
            or parts.username
            or parts.password
            or not ip_address(parts.hostname or "").is_loopback
        ):
            return None
        # Validate malformed ports too; any valid port may host the protocol.
        _ = parts.port
        return urlunsplit((parts.scheme, parts.netloc, "/health", "", ""))
    except ValueError:
        return None


def advertised_protocol(body: object, model: str) -> dict | None:
    if not isinstance(body, dict):
        return None
    capabilities = body.get("capabilities")
    if not isinstance(capabilities, dict):
        return None
    value = capabilities.get("local_retrieval")
    if not isinstance(value, dict) or value.get("protocol") != PROTOCOL:
        return None
    allowed_ids = accepted_instruction_ids(model)
    if (value.get("version") != VERSION or value.get("query_instruction_id") not in allowed_ids
            or str(value.get("model", "")).lower() != model.lower()
            or set(value.get("input_types") or []) != INPUT_TYPES):
        raise ValueError("Local retrieval protocol is incompatible with this client")
    return value


def validate_response(body: object, input_type: str, *, expected_instruction_id: str | None = None) -> None:
    value = body.get("local_retrieval") if isinstance(body, dict) else None
    target_id = expected_instruction_id or QUERY_INSTRUCTION_ID
    expected_instruction = target_id if input_type == "search_query" else None
    if (not isinstance(value, dict) or value.get("protocol") != PROTOCOL
            or value.get("version") != VERSION or value.get("input_type") != input_type
            or value.get("query_instruction_id") != expected_instruction):
        raise ValueError("Local retrieval response did not acknowledge the negotiated role/instruction")
