"""Bind quiz answers to their historical reading request, never the current page."""

from __future__ import annotations

import asyncio
from typing import Any


class NotebookSourceError(ValueError):
    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


def _positive_integer(value: Any) -> int | None:
    return value if type(value) is int and value > 0 else None


def reading_source(snapshot: dict[str, Any]) -> tuple[str, int, int | None] | None:
    """Only an explicit viewport or a unique recorded reference is a page anchor."""
    # An open reader is incidental to a quiz explicitly driven by another
    # topic, knowledge base, or reference. Do not relabel those questions.
    config = snapshot.get("config")
    if isinstance(config, dict) and any(
        config.get(key) for key in ("topic", "topics", "custom_topic")
    ):
        return None
    if any(
        snapshot.get(key)
        for key in (
            "knowledgeBases",
            "bookReferences",
            "questionNotebookReferences",
            "notebookReferences",
            "historyReferences",
            "partnerGroupReferences",
        )
    ):
        return None
    material = snapshot.get("readingMaterialId") or snapshot.get("reading_material_id")
    material = material.strip() if isinstance(material, str) else ""
    raw_revision = snapshot.get(
        "readingMaterialRevision", snapshot.get("reading_material_revision")
    )
    revision = _positive_integer(raw_revision)
    if raw_revision is not None and revision is None:
        return None
    viewport = snapshot.get("readingViewport", snapshot.get("reading_viewport"))
    selection = snapshot.get("readingSelection")
    locator = _positive_integer(viewport.get("locator")) if isinstance(viewport, dict) else None
    if locator is None and isinstance(selection, dict):
        locator = _positive_integer(selection.get("locator"))
    if material and locator is not None:
        references = snapshot.get("readingReferences", snapshot.get("reading_references"))
        if references:
            if not isinstance(references, list):
                return None
            for ref in references:
                if not isinstance(ref, dict) or ref.get("material_id") != material:
                    return None
                pages = ref.get("locators")
                ref_revision = _positive_integer(ref.get("revision"))
                if (
                    not isinstance(pages, list)
                    or len(pages) != 1
                    or _positive_integer(pages[0]) != locator
                    or ref_revision is None
                    or (revision is not None and ref_revision != revision)
                ):
                    return None
                revision = ref_revision
        return material, locator, revision

    references = snapshot.get("readingReferences", snapshot.get("reading_references"))
    if not isinstance(references, list):
        return None
    candidates: set[tuple[str, int, int | None]] = set()
    for reference in references:
        if not isinstance(reference, dict):
            return None
        reference_material = reference.get("material_id")
        if not isinstance(reference_material, str) or not reference_material:
            return None
        if material and reference_material != material:
            return None
        locators = reference.get("locators")
        if not isinstance(locators, list) or not locators:
            return None
        reference_revision = _positive_integer(reference.get("revision"))
        if reference_revision is None:
            return None
        if revision is not None and reference_revision not in (None, revision):
            return None
        for value in locators:
            page = _positive_integer(value)
            if page is None:
                return None
            candidates.add((reference_material, page, revision or reference_revision))
    return next(iter(candidates)) if len(candidates) == 1 else None


async def _readable_material(material_id: str):
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading.models import ReadingError
    from deeptutor.reading.store import ReadingStore

    try:
        assert_learning_material(material_id)
    except PermissionError as exc:
        raise NotebookSourceError(
            "Historical reading material is not accessible.", status_code=403
        ) from exc
    try:
        return await asyncio.to_thread(ReadingStore().manifest, material_id)
    except ReadingError as exc:
        raise NotebookSourceError(
            "Historical reading material is unavailable.", status_code=404
        ) from exc


def _apply_paper_fsrs_guard(
    items: list[dict[str, Any]],
    *,
    previous_entries: list[dict[str, Any] | None] | None = None,
    manifest: Any | None = None,
    bound_material_id: str = "",
    explicit_opt_in: bool = False,
    skip_paper_fsrs: bool = False,
    source: str = "notebook_source",
) -> list[dict[str, Any]]:
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    decisions: dict[tuple[str, str], Any] = {}
    guarded: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        prev = previous_entries[idx] if previous_entries and idx < len(previous_entries) else None
        mat_id = str(
            item.get("material_id")
            or (prev.get("material_id") if isinstance(prev, dict) else "")
            or ""
        ).strip()
        if not mat_id:
            guarded.append(item)
            continue
        raw_kind = (
            getattr(manifest, "material_kind", None)
            if (manifest is not None and bound_material_id and mat_id == bound_material_id)
            else None
        )
        mat_kind = str(raw_kind).strip().lower() if raw_kind is not None else ""
        cache_key = (mat_id, mat_kind)
        if cache_key not in decisions:
            decisions[cache_key] = enforce_paper_fsrs_guard(
                mat_id,
                material_kind=mat_kind or None,
                explicit_opt_in=explicit_opt_in,
                source=source,
            )
        decision = decisions[cache_key]
        if not decision.allowed:
            if skip_paper_fsrs:
                continue
            guarded.append(
                {
                    **item,
                    "_paper_fsrs_suppressed": True,
                    "_fsrs_suppressed_reason": decision.suppressed_reason,
                }
            )
        else:
            guarded.append(item)
    return guarded


async def bind_notebook_source(
    store: Any,
    session_id: str,
    turn_id: str,
    items: list[dict[str, Any]],
    *,
    explicit_opt_in: bool = False,
    skip_paper_fsrs: bool = False,
) -> list[dict[str, Any]]:
    """Validate one turn's ownership and enrich all answers before any write."""
    if not session_id or await store.get_session(session_id) is None:
        raise NotebookSourceError("Conversation not found.", status_code=404)
    if not turn_id:
        # Legacy independent/turnless entries have no historical request to infer.
        return _apply_paper_fsrs_guard(
            items, explicit_opt_in=explicit_opt_in, skip_paper_fsrs=skip_paper_fsrs
        )
    turn = await store.get_turn(turn_id)
    if turn is not None and turn.get("session_id") != session_id:
        raise NotebookSourceError("Quiz turn not found in this conversation.", status_code=404)
    if turn is None and not await store.has_legacy_notebook_turn(session_id, turn_id):
        raise NotebookSourceError("Quiz turn not found in this conversation.", status_code=404)
    previous = []
    effective_items = []
    for item in items:
        entry = await store.find_notebook_entry(
            session_id, str(item.get("question_id") or ""), turn_id
        )
        if entry and entry.get("material_id"):
            if item.get("material_id") and item["material_id"] != entry["material_id"]:
                raise NotebookSourceError(
                    "Submitted material conflicts with the saved question source."
                )
            if (
                item.get("section_id")
                and entry.get("section_id")
                and str(item["section_id"]) != entry["section_id"]
            ):
                raise NotebookSourceError(
                    "Submitted page conflicts with the saved question source."
                )
        previous.append(entry)
        effective_items.append(
            {**item, "source": entry["source"]} if entry and not item.get("source") else item
        )
    items = effective_items
    if not any(
        (item.get("source") or "deep_question") in {"deep_question", "immersive_reading"}
        for item in items
    ):
        return _apply_paper_fsrs_guard(
            items,
            previous_entries=previous,
            explicit_opt_in=explicit_opt_in,
            skip_paper_fsrs=skip_paper_fsrs,
        )
    try:
        snapshot = await store.get_turn_request_snapshot(session_id, turn_id) if turn else None
    except ValueError as exc:
        raise NotebookSourceError("Quiz turn no longer exists.", status_code=404) from exc
    source = reading_source(snapshot) if isinstance(snapshot, dict) else None
    if turn is not None and turn.get("capability") != "deep_question":
        source = None
    if source is None:
        # Old records remain compatible and unlinked; explicit claims must not
        # manufacture a reading source that the historical request cannot prove.
        if any(
            (item.get("source") or "deep_question") in {"deep_question", "immersive_reading"}
            and (item.get("material_id") or item.get("section_id"))
            and not (entry and entry.get("material_id"))
            for item, entry in zip(items, previous, strict=True)
        ):
            raise NotebookSourceError("Historical reading source is unavailable.")
        return _apply_paper_fsrs_guard(
            items,
            previous_entries=previous,
            explicit_opt_in=explicit_opt_in,
            skip_paper_fsrs=skip_paper_fsrs,
        )
    material_id, locator, revision = source
    manifest = await _readable_material(material_id)
    if locator > manifest.unit_count:
        raise NotebookSourceError("Historical reading page is unavailable.")
    if revision is not None and revision != manifest.revision:
        raise NotebookSourceError("Historical reading material revision has changed.")
    if revision is None and manifest.revision != 1:
        raise NotebookSourceError("Historical reading material revision is unknown.")
    result = []
    for item, entry in zip(items, previous, strict=True):
        if (item.get("source") or "deep_question") not in {"deep_question", "immersive_reading"}:
            result.append(item)
            continue
        explicit_material = item.get("material_id")
        explicit_section = item.get("section_id")
        if explicit_material and explicit_material != material_id:
            raise NotebookSourceError("Submitted material conflicts with the quiz source.")
        if explicit_section and str(explicit_section) != str(locator):
            raise NotebookSourceError("Submitted page conflicts with the quiz source.")
        if (
            entry
            and entry.get("material_id")
            and (
                entry["material_id"] != material_id
                or (entry.get("section_id") and entry["section_id"] != str(locator))
            )
        ):
            raise NotebookSourceError("Historical source conflicts with the saved question source.")
        result.append(
            {
                **item,
                "material_id": material_id,
                "material_title": manifest.title,
                "section_id": str(locator),
                "section_title": f"PDF page {locator}"
                if manifest.render_mode == "pdf"
                else f"Section {locator}",
            }
        )
    return _apply_paper_fsrs_guard(
        result,
        previous_entries=previous,
        manifest=manifest,
        bound_material_id=material_id,
        explicit_opt_in=explicit_opt_in,
        skip_paper_fsrs=skip_paper_fsrs,
    )
