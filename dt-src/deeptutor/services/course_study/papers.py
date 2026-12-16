"""Source review, independent edition history, and transparent paper denominators."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
import hashlib
import re
import time
import unicodedata

from .access import (
    check_excerpt,
    check_source,
    read_unit,
    require_link,
    require_study_aids,
    source_display_title,
)
from .models import StudyLanguage, StudySettings, StudySource
from .outline import current_outline_for_playbook
from .paper_models import (
    ConfirmPaper,
    PaperCount,
    PaperEdition,
    PaperIndex,
    PaperItem,
    PaperOrigin,
    PaperView,
    PreviewPaper,
)
from .paper_parser import segment_paper
from .playbook import build_exam_playbook_bundle, sanitize_display_text
from .playbook_models import PlanAdjustmentState
from .progress_models import CourseReviewBudget
from .store import StudyError, StudyRecords, StudyStore, check_version, digest


def _inspect(store: StudyStore, settings: StudySettings, source: StudySource):
    link = require_link(settings, source)
    if link.role not in {"paper", "assignment"}:
        raise StudyError("paper_role_required")
    manifest = check_source(store, settings, source)
    if manifest.render_mode not in {"text", "pdf"}:
        raise StudyError("paper_format")
    return link, manifest


def _fingerprint(store: StudyStore, source: StudySource, pages: int, pdf: bool) -> str:
    if pdf:
        path = store.reader.raw_path(source.material_id)
        if not path:
            raise StudyError("material_unavailable", 403)
        try:
            with path.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as exc:
            raise StudyError("material_unavailable", 403) from exc
    data = hashlib.sha256()
    for page in range(1, pages + 1):
        data.update(digest(read_unit(store, source, page)).encode("ascii"))
    return data.hexdigest()


def paper_tree(
    items: list[PaperItem], pages: int, *, preview: bool = False
) -> dict[str, list[PaperItem]]:
    """Parents and prerequisites must precede dependents. Never trust visual row numbers."""
    tree: dict[str, list[PaperItem]] = {}
    labels = set()
    seen: set[str] = set()
    for item in items:
        if item.item_id in seen or (
            not preview and (item.parent_id, item.number.casefold()) in labels
        ):
            raise StudyError("duplicate_question")
        if any(region.page > pages for region in item.regions):
            raise StudyError("invalid_locator")
        if item.parent_id:
            if item.parent_id not in tree:
                raise StudyError("invalid_parent")
            tree[item.parent_id].append(item)
        tree[item.item_id] = []
        dependencies = {edge.item_id for edge in item.dependencies}
        if len(dependencies) != len(item.dependencies) or not dependencies.issubset(seen):
            raise StudyError("invalid_prerequisite")
        labels.add((item.parent_id, item.number.casefold()))
        seen.add(item.item_id)
    return tree


def lineage(items: dict[str, PaperItem], leaf: PaperItem) -> list[PaperItem]:
    """The complete original heading path, including the selected part."""
    path = [leaf]
    while parent := path[-1].parent_id:
        if len(path) >= len(items) or parent not in items:
            raise StudyError("invalid_parent")
        path.append(items[parent])
    return path[::-1]


def part_number(path: list[PaperItem]) -> str:
    return path[0].number + "".join(f" ({row.number})" for row in path[1:])


def _scores(
    items: list[PaperItem], tree: dict[str, list[PaperItem]], *, checked: bool
) -> dict[str, float]:
    # Parent always precedes child. Count a known subtotal once, even
    # when the score is printed only against its grandchildren.
    scores = {}
    for item in reversed(items):
        if checked and not item.checked:
            continue
        children = tree.get(item.item_id, [])
        if item.marks is not None:
            scores[item.item_id] = item.marks
        elif children and all(c.item_id in scores for c in children):
            scores[item.item_id] = sum(scores[c.item_id] for c in children)
    return scores


def paper_issues(items: list[PaperItem], tree: dict[str, list[PaperItem]]) -> dict[str, list[str]]:
    issues: dict[str, list[str]] = {}
    scores = _scores(items, tree, checked=False)
    letters = Counter((i.parent_id, i.number.casefold()) for i in items)
    for row in items:
        reasons = []
        if letters[(row.parent_id, row.number.casefold())] > 1:
            reasons.append("duplicate")
        if not row.checked:
            reasons.append("unchecked")
        if not row.prompt:
            reasons.append("missing_text")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", row.prompt):
            reasons.append("unclear_text")
        if row.needs_figure and not any(r.kind in {"figure", "table"} for r in row.regions):
            reasons.append("missing_figure")
        if row.parent_id and issues.get(row.parent_id):
            reasons.append("shared")
        if any(issues.get(edge.item_id) for edge in row.dependencies):
            reasons.append("prerequisite")
        if not tree.get(row.item_id) and not row.method:
            reasons.append("method")
        children = tree.get(row.item_id, [])
        if children and row.marks is not None:
            values = [scores[c.item_id] for c in children if c.item_id in scores]
            subtotal = sum(values)
            if subtotal > row.marks + 1e-6 or (
                len(values) == len(children) and abs(subtotal - row.marks) > 1e-6
            ):
                reasons.append("marks")
        if reasons:
            issues[row.item_id] = reasons
    return issues


def validate_references(
    store: StudyStore, settings: StudySettings, items: list[PaperItem], strict: bool
) -> int:
    hidden = 0
    for row in items:
        for role in ("solution", "rubric"):
            target = getattr(row, role)
            if not target:
                continue
            try:
                if require_link(settings, target).role != role:
                    raise StudyError("wrong_reference_role")
                check_excerpt(store, settings, target)
            except StudyError:
                if strict:
                    raise
                setattr(row, role, None)
                hidden += 1
    return hidden


def edition_key(material_id: str, version: int) -> str:
    return f"{material_id}:{version}"


def current_paper(
    records: StudyRecords, material_id: str, version: int | None = None
) -> PaperEdition:
    if version is not None:
        return records.require("edition", PaperEdition, edition_key(material_id, version))
    return records.require("paper", PaperEdition, material_id)


def _describe(store: StudyStore, settings: StudySettings, edition: PaperEdition) -> PaperView:
    link, manifest = _inspect(store, settings, edition)
    tree = paper_tree(edition.items, manifest.unit_count, preview=edition.reviewed_at is None)
    issues = paper_issues(edition.items, tree)
    used = {region.page for item in edition.items for region in item.regions}
    hidden = validate_references(store, settings, edition.items, False)
    return PaperView(
        **edition.model_dump(),
        title=source_display_title(manifest),
        pages=manifest.unit_count,
        year=link.year,
        role=link.role,
        issues=issues,
        unattached_pages=[p for p in range(1, manifest.unit_count + 1) if p not in used],
        ready_count=sum(
            not tree.get(row.item_id) and row.item_id not in issues for row in edition.items
        ),
        unlinked_references=hidden,
    )


def preview_paper(store: StudyStore, body: PreviewPaper) -> PaperView:
    with store.transaction() as records:
        require_study_aids(records)
        _, settings = records.settings()
        _, manifest = _inspect(store, settings, body)
        prior = records.get("paper", PaperEdition, body.material_id)
        version = prior.version if prior else 0
    pdf = manifest.render_mode == "pdf"
    fingerprint = _fingerprint(store, body, manifest.unit_count, pdf)
    items = segment_paper(store, body, manifest.unit_count, pdf, fingerprint, body.language)
    candidate = PaperEdition(
        material_id=body.material_id,
        revision=body.revision,
        version=version,
        fingerprint=fingerprint,
        items=items,
    )
    with store.transaction() as records:
        require_study_aids(records)
        return _describe(store, records.settings()[1], candidate)


def read_paper(store: StudyStore, material_id: str, version: int | None = None) -> PaperView:
    with store.transaction() as records:
        require_study_aids(records)
        edition = current_paper(records, material_id, version)
        return _describe(store, records.settings()[1], edition)


def confirm_paper(store: StudyStore, material_id: str, body: ConfirmPaper) -> PaperView:
    source = StudySource(material_id=material_id, revision=body.revision)
    with store.transaction() as records:
        require_study_aids(records)
        _, manifest = _inspect(store, records.settings()[1], source)
    actual = _fingerprint(store, source, manifest.unit_count, manifest.render_mode == "pdf")
    if actual != body.fingerprint:
        raise StudyError("source_changed", 409)
    with store.transaction(write=True) as records:
        require_study_aids(records)
        _, settings = records.settings()
        _inspect(store, settings, source)
        operation = f"paper.{material_id}"
        previous = records.receipt(operation, body, body.request_id)
        if previous:
            return _describe(store, settings, current_paper(records, material_id, int(previous)))
        prior = records.get("paper", PaperEdition, material_id)
        check_version(body.base_version, prior.version if prior else 0)
        paper_tree(body.items, manifest.unit_count)
        validate_references(store, settings, body.items, True)
        edition = PaperEdition(
            **source.model_dump(),
            items=body.items,
            version=body.base_version + 1,
            reviewed_at=time.time(),
            change=body.change,
            fingerprint=actual,
        )
        result = _describe(store, settings, edition)
        records.put("edition", edition, edition_key(material_id, edition.version))
        records.put("paper", edition, material_id)
        records.record(operation, body, body.request_id, str(edition.version))
        return result


def _canonical_text(text: str) -> str:
    # Retain signs, case, decimals, punctuation and math. A shared identity
    # only removes practice duplication; every actual source stays visible.
    text = re.sub(
        r"^\s*(?:question\s+|problem\s+|part\s+)?(?:\d+|[a-h]|[ivx]+)[.)、]\s+",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"[\[(（]\s*\d+(?:\.\d+)?\s*(?:分|marks?|points?)\s*[\])）]", "", text, flags=re.I
    )
    return " ".join(unicodedata.normalize("NFC", text).split())


def problem_identity(edition: PaperEdition, item: PaperItem) -> str:
    by_id = {row.item_id: row for row in edition.items}
    related = [by_id[edge.item_id] for edge in item.dependencies]
    sources = [*lineage(by_id, item)[:-1], *related, item]
    identity = [[_canonical_text(row.prompt), row.conditions] for row in sources]
    # Two diagrams with identical captions need not be identical problems.
    if any(
        row.needs_figure or any(region.kind != "question" for region in row.regions)
        for row in sources
    ):
        identity.append([edition.fingerprint, item.item_id])
    return digest(identity)


def _count(edition: PaperEdition, row: PaperCount, pages: int) -> None:
    tree = paper_tree(edition.items, pages)
    issues = paper_issues(edition.items, tree)
    by_id = {item.item_id: item for item in edition.items}
    scores = []
    totals = _scores(edition.items, tree, checked=True)
    for item in edition.items:
        children = tree.get(item.item_id)
        if not item.parent_id:
            if not item.checked or "marks" in issues.get(item.item_id, []):
                scores.append(None)
            else:
                scores.append(totals.get(item.item_id))
        if children:
            continue
        label = part_number(lineage(by_id, item))
        row.origins.append(
            PaperOrigin(
                material_id=row.material_id,
                revision=row.revision,
                version=edition.version,
                item_id=item.item_id,
                number=label,
                page=item.regions[0].page,
                method=item.method,
                concepts=item.concepts,
                identity=problem_identity(edition, item),
                ready=item.item_id not in issues,
                issues=issues.get(item.item_id, []),
                result_items=[edge.item_id for edge in item.dependencies if edge.use == "result"],
                marks=item.marks if item.checked else None,
                prompt_excerpt=sanitize_display_text(item.prompt, max_len=200),
                region_box=list(item.regions[0].box) if item.regions else None,
            )
        )
    known = [value for value in scores if value is not None]
    row.total_marks = sum(known) if known else None
    row.complete_marks = bool(known) and len(known) == len(scores)


def paper_index(store: StudyStore, *, language: StudyLanguage = "zh") -> PaperIndex:
    with store.transaction() as records:
        require_study_aids(records)
        return study_papers(store, records, language=language)


def study_papers(
    store: StudyStore,
    records: StudyRecords,
    *,
    language: StudyLanguage = "zh",
    include_playbook: bool = True,
) -> PaperIndex:
    """Reuse the exact paper and edition checks inside a progress transaction."""
    _, settings = records.settings()
    rows = []
    groups = defaultdict(list)
    editions: dict[str, PaperEdition] = {}
    for link in settings.materials:
        if link.role not in {"paper", "assignment"}:
            continue
        row = PaperCount(**link.model_dump(), title="")
        rows.append(row)
        try:
            _, manifest = _inspect(store, settings, link)
        except StudyError:
            row.available = False
            continue
        row.title = source_display_title(manifest)
        edition = records.get("paper", PaperEdition, link.material_id)
        if not edition or edition.revision != link.revision:
            continue
        row.version = edition.version
        editions[link.material_id] = edition
        _count(edition, row, manifest.unit_count)
        groups[edition.fingerprint].append(row)
    for matches in groups.values():
        # A dated, reviewed exam takes precedence over an undated
        # duplicate. Assignment links never inflate exam coverage.
        ordered = sorted(
            matches,
            key=lambda entry: (
                entry.role != "paper",
                not any(o.ready for o in entry.origins),
                entry.year is None,
            ),
        )
        for duplicate in ordered[1:]:
            duplicate.duplicate_of = ordered[0].material_id
    papers = [row for row in rows if row.role == "paper" and row.version and not row.duplicate_of]
    reviewed = [row for row in papers if any(o.ready for o in row.origins)]
    dated = [row for row in reviewed if row.year is not None]
    origins = [o for row in papers for o in row.origins]
    ready = [o for o in origins if o.ready]

    chapter_weights = []
    diagnostic = None
    playbook = None
    if include_playbook and editions:
        outline = current_outline_for_playbook(store, records, settings)
        adjustment = records.get("plan-adjustment", PlanAdjustmentState)
        if adjustment and not adjustment.instruction:
            adjustment = None
        budget = records.get("budget", CourseReviewBudget)
        days_left = (
            (budget.exam_on - date.fromtimestamp(time.time())).days
            if budget and budget.exam_on
            else None
        )
        chapter_weights, diagnostic, playbook = build_exam_playbook_bundle(
            course_title=store.course.name,
            papers=rows,
            editions=editions,
            outline=outline,
            adjustment=adjustment,
            default_daily_minutes=budget.minutes if budget else None,
            days_left=days_left,
            language=language,
        )

    return PaperIndex(
        papers=rows,
        paper_count=len(reviewed),
        dated_count=len(dated),
        years=sorted({row.year for row in dated if row.year is not None}),
        ready_count=len(ready),
        unique_count=len({o.identity for o in ready}),
        held_count=len(origins) - len(ready),
        chapter_weights=chapter_weights,
        diagnostic=diagnostic,
        playbook=playbook,
    )
