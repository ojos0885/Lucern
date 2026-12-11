"""Durable, reviewable edits with per-block conflict detection."""

from __future__ import annotations

import copy
import difflib
import time
from typing import Any, Literal
import uuid

from deeptutor.notes.doc_store import RevisionConflict, _atomic_write_json, _read_json
from deeptutor.notes.blocks import LEAF_BLOCK_TYPES, blocks_to_markdown, validate_blocks, walk_blocks

_UNSET = object()
_VALID_ORIGINS = frozenset({"chat", "cmd_k", "polish", "double_blind", "rebuttal", "rigor_audit"})


def list_proposals(storage, doc_id):
    return _read_json(storage.doc_root(doc_id) / "suggestions.json") or []


def review_anchors(blocks, block_id):
    """Keep nearby, stable anchors if the reviewed block is later removed."""
    for index, block in enumerate(blocks):
        nested = None
        if block["id"] != block_id:
            nested = review_anchors(block.get("children", []), block_id)
            if nested is None:
                continue
        neighbors = [
            *({"id": b["id"], "side": "before"} for b in blocks[index + 1 :]),
            *({"id": b["id"], "side": "after"} for b in reversed(blocks[:index])),
        ]
        if block["id"] == block_id:
            return neighbors
        if nested is not None:
            return nested + [{"id": block["id"], "side": "after"}] + neighbors
    return None


def refresh_review_anchors(storage, doc_id, blocks, previous_blocks):
    proposals = list_proposals(storage, doc_id)
    changed = False
    for proposal in proposals:
        if proposal["status"] != "pending" or not proposal["block_id"]:
            continue
        anchors = review_anchors(blocks, proposal["block_id"])
        if anchors is None:
            anchors = review_anchors(previous_blocks, proposal["block_id"])
        if anchors is not None and anchors != proposal.get("anchors"):
            proposal["anchors"] = anchors
            changed = True
    if changed:
        _atomic_write_json(storage.doc_root(doc_id) / "suggestions.json", proposals)


def preserves_children(operation, original, blocks):
    """A text-only parent edit must not implicitly delete its subtree."""
    return bool(
        operation == "replace"
        and original
        and original.get("children")
        and (blocks is None or (blocks and not blocks[0].get("children")))
    )


def _assert_academic_asset_preserved(
    operation: str,
    target: dict[str, Any] | None,
    blocks: list[dict[str, Any]] | None,
) -> None:
    if operation != "replace" or target is None:
        return
    if target.get("type") not in LEAF_BLOCK_TYPES:
        return
    if target.get("type") != "academicAsset":
        return
    if blocks is None:
        raise ValueError("Cannot overwrite or strip academicAsset assetId")
    target_asset_id = (target.get("props") or {}).get("assetId")
    if (
        len(blocks) != 1
        or blocks[0].get("type") != "academicAsset"
        or (blocks[0].get("props") or {}).get("assetId") != target_asset_id
    ):
        raise ValueError("Cannot overwrite or strip academicAsset assetId")


def _compute_summary_diff_ratio(
    operation: str,
    target: dict[str, Any] | None,
    markdown: str,
    blocks: list[dict[str, Any]] | None,
    override: float | None,
) -> float:
    if override is not None:
        return float(override)
    if operation in {"insert", "comment"}:
        return 0.0
    target_md = blocks_to_markdown([{**target, "children": []}]) if target is not None else ""
    proposed_md = (
        ""
        if operation == "delete"
        else (markdown or (blocks_to_markdown(blocks) if blocks else ""))
    )
    if not target_md and not proposed_md:
        return 0.0
    ratio = difflib.SequenceMatcher(None, target_md, proposed_md).ratio()
    return round(max(0.0, min(1.0, 1.0 - ratio)), 4)


def _block_tree_positions(blocks: list[dict[str, Any]] | None) -> dict[str, tuple[int, int]]:
    """Map block_id -> (depth, preorder_index) across doc.blocks."""
    positions: dict[str, tuple[int, int]] = {}
    counter = 0

    def visit(items: list[dict[str, Any]] | None, depth: int) -> None:
        nonlocal counter
        for blk in items or []:
            bid = blk.get("id")
            if isinstance(bid, str) and bid:
                positions[bid] = (depth, counter)
            counter += 1
            visit(blk.get("children", []), depth + 1)

    visit(blocks or [], 0)
    return positions


def _apply_block_operation(
    items: list[dict[str, Any]],
    block_id: str,
    operation: str,
    replacement: list[dict[str, Any]],
) -> bool:
    for index, block in enumerate(items):
        if block["id"] == block_id:
            if operation == "insert":
                items[index + 1 : index + 1] = replacement
            else:
                items[index : index + 1] = replacement
            return True
        if _apply_block_operation(block.get("children", []), block_id, operation, replacement):
            return True
    return False


def propose(
    storage,
    doc_id,
    *,
    operation,
    block_id="",
    markdown="",
    explanation="",
    blocks=None,
    expected_original=_UNSET,
    workspace_id="",
    source_turn_id="",
    diff_group_id: str = "",
    origin: Literal["chat", "cmd_k", "polish", "double_blind", "rebuttal", "rigor_audit"] = "chat",
    metadata: dict[str, Any] | None = None,
    summary_diff_ratio: float | None = None,
):
    if operation not in {"insert", "replace", "delete", "comment"}:
        raise ValueError("Unknown note operation")
    if origin not in _VALID_ORIGINS:
        raise ValueError(f"Unknown proposal origin: {origin}")
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("Proposal metadata must be a dictionary")
    if len(markdown) > 200000 or len(explanation) > 10000:
        raise ValueError("Suggestion is too long")
    from deeptutor.notes.resources import normalize_note_resources

    with storage.locked():
        doc = storage.load_document(doc_id)
        if doc is None:
            raise ValueError("Page not found")
        if doc.blocks is None:
            raise ValueError("Open this page in the block editor before suggesting changes")
        proposals = list_proposals(storage, doc_id)
        if source_turn_id:
            existing = next(
                (
                    p
                    for p in proposals
                    if p.get("source_turn_id") == source_turn_id and p["block_id"] == block_id
                ),
                None,
            )
            if existing is not None:
                return existing
        target = next((b for b in walk_blocks(doc.blocks) if b["id"] == block_id), None)
        if (block_id or operation in {"replace", "delete"}) and target is None:
            raise ValueError("Block no longer exists; read the page again")
        if expected_original is not _UNSET and not same_block(target, expected_original):
            raise RevisionConflict(
                "The block changed after it was read. Read it again before suggesting an edit."
            )
        if operation == "comment" and not (explanation.strip() or markdown.strip()):
            raise ValueError("A comment needs feedback text")
        markdown, blocks = normalize_note_resources(markdown, blocks, workspace_id=workspace_id)
        _assert_academic_asset_preserved(operation, target, blocks)
        if blocks is not None:
            validate_blocks(blocks)
        diff_ratio = _compute_summary_diff_ratio(
            operation, target, markdown, blocks, summary_diff_ratio
        )
        proposal = dict(
            id=uuid.uuid4().hex,
            operation=operation,
            block_id=block_id,
            markdown=markdown,
            blocks=blocks,
            explanation=explanation,
            original=copy.deepcopy(target),
            preserve_children=preserves_children(operation, target, blocks),
            anchors=review_anchors(doc.blocks, block_id) or [],
            status="pending",
            source_turn_id=source_turn_id,
            diff_group_id=str(diff_group_id or ""),
            origin=origin,
            metadata=dict(metadata or {}),
            summary_diff_ratio=diff_ratio,
            created_at=time.time(),
        )
        if sum(p["status"] == "pending" for p in proposals) >= 100:
            raise ValueError("Review pending suggestions before creating more")
        proposals.append(proposal)
        _atomic_write_json(storage.doc_root(doc_id) / "suggestions.json", proposals[-500:])
        return proposal


def review(storage, doc_id, proposal_id, *, accept, blocks=None):
    with storage.locked():
        doc = storage.load_document(doc_id)
        if doc is None:
            raise ValueError("Page not found")
        proposals = list_proposals(storage, doc_id)
        proposal = next((p for p in proposals if p["id"] == proposal_id), None)
        if proposal is None:
            raise ValueError("Suggestion not found")
        if proposal["status"] != "pending":
            return doc
        if (
            accept
            and proposal["operation"] != "comment"
            and proposal_id not in doc.applied_suggestion_ids
        ):
            current = next(
                (b for b in walk_blocks(doc.blocks) if b["id"] == proposal["block_id"]), None
            )
            keep_children = preserves_children(
                proposal["operation"], proposal["original"], proposal.get("blocks")
            )
            before, after = proposal["original"], current
            if keep_children:
                before = {**before, "children": []} if before else None
                after = {**after, "children": []} if after else None
            if not same_block(after, before):
                raise RevisionConflict(
                    "The suggested block changed. Ask Lucern to revise the suggestion."
                )
            replacement = blocks if blocks is not None else proposal.get("blocks")
            if proposal["operation"] != "delete" and replacement is None:
                raise ValueError("Convert the suggestion to blocks before accepting")
            _assert_academic_asset_preserved(proposal["operation"], current, replacement)
            replacement = copy.deepcopy(replacement or [])
            if keep_children:
                if not replacement:
                    raise ValueError("A replacement must contain at least one block")
                # Compose independent parent/child edits in either review order.
                replacement[0]["children"] = copy.deepcopy(current.get("children", []))
            if proposal["operation"] == "replace" and replacement:
                # Keep the anchor stable for links and other reviews at this position.
                replacement[0]["id"] = proposal["block_id"]

            if proposal["block_id"]:
                _apply_block_operation(
                    doc.blocks, proposal["block_id"], proposal["operation"], replacement
                )
            else:
                doc.blocks.extend(replacement)
            validate_blocks(doc.blocks)
            doc.content = blocks_to_markdown(doc.blocks)
            doc.revision += 1
            doc.updated_at = time.time()
            doc.applied_suggestion_ids = (doc.applied_suggestion_ids + [proposal_id])[-1000:]
            storage._write(doc)
        proposal["status"] = "accepted" if accept else "dismissed"
        _atomic_write_json(storage.doc_root(doc_id) / "suggestions.json", proposals)
        return doc


def review_group(
    storage,
    doc_id: str,
    diff_group_id: str,
    *,
    accept: bool,
    blocks_by_id: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    if not diff_group_id:
        raise ValueError("Suggestion group not found")

    with storage.locked():
        doc = storage.load_document(doc_id)
        if doc is None:
            raise ValueError("Page not found")
        proposals = list_proposals(storage, doc_id)
        matching = [
            p
            for p in proposals
            if p.get("status") == "pending" and p.get("diff_group_id") == diff_group_id
        ]
        if not matching:
            raise ValueError("No pending suggestions found for group")

        if not accept:
            for proposal in matching:
                proposal["status"] = "dismissed"
            _atomic_write_json(storage.doc_root(doc_id) / "suggestions.json", proposals)
            return {"document": doc, "applied_ids": [], "conflicted_ids": []}

        positions = _block_tree_positions(doc.blocks)
        op_priority = {"replace": 0, "insert": 1, "delete": 2, "comment": 3}

        def _sort_key(item: tuple[int, dict[str, Any]]) -> tuple[int, int, int, int]:
            orig_idx, prop = item
            bid = prop.get("block_id") or ""
            depth, preorder_idx = positions.get(bid, (0, 10**9))
            return (
                -depth,
                op_priority.get(prop.get("operation", ""), 9),
                -preorder_idx,
                orig_idx,
            )

        ordered = [prop for _, prop in sorted(enumerate(matching), key=_sort_key)]
        applied_ids: list[str] = []
        newly_applied_ids: list[str] = []
        conflicted_ids: list[str] = []

        for proposal in ordered:
            pid = proposal["id"]
            op = proposal["operation"]
            if op == "comment":
                proposal["status"] = "accepted"
                applied_ids.append(pid)
                continue
            if pid in doc.applied_suggestion_ids:
                proposal["status"] = "accepted"
                applied_ids.append(pid)
                continue

            bid = proposal.get("block_id") or ""
            current = (
                next((b for b in walk_blocks(doc.blocks) if b["id"] == bid), None) if bid else None
            )

            override_blocks = None
            if blocks_by_id is not None:
                if pid in blocks_by_id:
                    override_blocks = blocks_by_id[pid]
                elif bid and bid in blocks_by_id:
                    override_blocks = blocks_by_id[bid]
            replacement_raw = override_blocks if override_blocks is not None else proposal.get("blocks")

            keep_children = preserves_children(op, proposal.get("original"), replacement_raw)
            before, after = proposal.get("original"), current
            if keep_children:
                before = {**before, "children": []} if before else None
                after = {**after, "children": []} if after else None
            if not same_block(after, before):
                conflicted_ids.append(pid)
                continue

            if op != "delete" and replacement_raw is None:
                raise ValueError("Convert the suggestion to blocks before accepting")
            _assert_academic_asset_preserved(op, current, replacement_raw)
            replacement = copy.deepcopy(replacement_raw or [])
            if keep_children:
                if not replacement:
                    raise ValueError("A replacement must contain at least one block")
                replacement[0]["children"] = copy.deepcopy(current.get("children", []))
            if op == "replace" and replacement:
                replacement[0]["id"] = bid

            if bid:
                applied_tree = _apply_block_operation(doc.blocks, bid, op, replacement)
                if not applied_tree:
                    conflicted_ids.append(pid)
                    continue
            else:
                doc.blocks.extend(replacement)

            proposal["status"] = "accepted"
            applied_ids.append(pid)
            newly_applied_ids.append(pid)

        if applied_ids:
            validate_blocks(doc.blocks)
            doc.content = blocks_to_markdown(doc.blocks)
            doc.revision += 1
            doc.updated_at = time.time()
            if newly_applied_ids:
                doc.applied_suggestion_ids = (doc.applied_suggestion_ids + newly_applied_ids)[-1000:]
            storage._write(doc)
            _atomic_write_json(storage.doc_root(doc_id) / "suggestions.json", proposals)

        return {"document": doc, "applied_ids": applied_ids, "conflicted_ids": conflicted_ids}


def same_block(left, right):
    """Ignore editor-added defaults while still rejecting real content/format edits."""

    def canonical(block):
        if block is None:
            return None
        result = copy.deepcopy(block)
        props = result.setdefault("props", {})
        for key, default in (
            ("backgroundColor", "default"),
            ("textColor", "default"),
            ("textAlignment", "left"),
        ):
            if props.get(key) == default:
                props.pop(key)
        children = result.get("children") or []
        result["children"] = [canonical(child) for child in children]
        if result.get("content") == []:
            result.pop("content")
        return result

    return canonical(left) == canonical(right)
