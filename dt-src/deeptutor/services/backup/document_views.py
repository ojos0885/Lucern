"""Reconstruct the owned document's raw views in the private restore image."""

import json
import os
from pathlib import PurePosixPath
import re
from uuid import uuid4

from deeptutor.services.storage.store_registry import read_database


def _collection(parts):
    if len(parts) >= 4 and parts[0] == "knowledge_bases" and parts[2] == "raw":
        return "kb", parts[1]
    for prefix in (("user", "workspace", "reading"), ("user", "reading")):
        size = len(prefix)
        if len(parts) == size + 3 and parts[:size] == prefix and parts[-2] == "raw":
            return "reading", parts[size]
    return None


def structured_blob_names(selected):
    """Retain the parser type of structured source bytes stored under their SHA-256."""
    names = {}
    for relative, catalog in selected.items():
        path = PurePosixPath(relative)
        if path.parts[-3:] != ("user", "doc_hub", "doc_catalog.sqlite3"):
            continue
        with read_database(catalog, offline=True) as db:
            for digest, name in db.execute(
                "SELECT sha256,filename FROM documents WHERE external_path IS NULL"
            ):
                if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                    raise ValueError("Invalid source digest in document catalog")
                if PurePosixPath(name).suffix.casefold() in {
                    ".json",
                    ".jsonl",
                    ".ndjson",
                    ".yaml",
                    ".yml",
                }:
                    names[(path.parent / "blobs" / digest).as_posix()] = name
    return names


def published_documents(root, name):
    """Read the native receipt without importing an optional retrieval provider."""
    if (
        not isinstance(name, str)
        or not name
        or name in {".", ".."}
        or any(c in name for c in "/\\:")
    ):
        raise ValueError("Invalid knowledge base name in backup")
    receipt = root / "knowledge_bases" / name / "doc-ir-index.json"
    if not receipt.is_file():
        return None
    values = json.loads(receipt.read_text(encoding="utf8"))
    if (
        not isinstance(values, dict)
        or values.get("schema") != "lucern.doc-ir.v1"
        or values.get("ready") is not True
    ):
        return None
    documents = values.get("documents")
    if not isinstance(documents, list) or not all(
        isinstance(d, str) and len(d) == 16 and all(c in "0123456789abcdef" for c in d)
        for d in documents
    ):
        raise ValueError(f"Invalid published documents for {name}")
    return set(documents)


def document_views(data, files):
    """Match verified archive entries to a registered collection in the same owner."""
    payload = {PurePosixPath(f["path"]).relative_to("data"): f["sha256"] for f in files}
    memberships = {}
    for path in payload:
        if path.parts[-3:] != ("user", "doc_hub", "doc_catalog.sqlite3"):
            continue
        owner = path.parents[2]
        with read_database(data / path, offline=True) as db:
            rows = db.execute(
                """SELECT d.sha256,c.collection_kind,c.collection_id
                   FROM documents d JOIN collection_documents c ON c.doc_id=d.doc_id
                   WHERE d.external_path IS NULL"""
            )
            for digest, kind, collection in rows:
                blob = path.parent / "blobs" / digest
                if payload.get(blob) == digest:
                    memberships[owner, kind, collection, digest] = blob.as_posix()
    if not memberships:
        return {}
    views = {}
    for path, digest in payload.items():
        parts = path.parts
        if "raw" not in parts:
            continue
        for index, component in enumerate(parts):
            if component not in {"knowledge_bases", "user"}:
                continue
            collection = _collection(parts[index:])
            if collection:
                owner = PurePosixPath(*parts[:index])
                blob = memberships.get((owner, *collection, digest))
                if blob is not None:
                    views[path.as_posix()] = blob
                break
    return views


def relink_views(root, views):
    for view, blob in views.items():
        destination = root / view
        source = root / blob
        temporary = destination.with_name(".restore-link-" + uuid4().hex)
        try:
            os.link(source, temporary)
        except OSError:
            # The verified independent file is usable on filesystems without hardlinks.
            continue
        try:
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
