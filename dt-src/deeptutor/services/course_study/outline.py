"""Course outline preview and explicit reconciliation with the existing syllabus."""

from __future__ import annotations

from collections import Counter
import re

from deeptutor.reading.models import ReadingError
from deeptutor.services.courses import StudyCourse, SyllabusConflictError

from .access import (
    active_attempt,
    check_excerpt,
    check_path,
    describe_source,
    read_unit,
    require_link,
    require_study_aids,
)
from .models import (
    ConfirmStudyOutline,
    CourseStudyView,
    ProposeStudyOutline,
    StudyLanguage,
    StudyLesson,
    StudyNote,
    StudyOutline,
    StudyReceipt,
    StudySettings,
)
from .recall import visible_note
from .store import StudyError, StudyRecords, StudyStore, check_version, digest, is_locked, uid


def _revision(course: StudyCourse) -> str:
    return digest([unit.to_dict() for unit in course.syllabus])


def _current_outline(
    store: StudyStore, records: StudyRecords, settings: StudySettings
) -> StudyOutline:
    course = store.course
    current = records.get("outline", StudyOutline) or StudyOutline()
    linked = {lesson.id: lesson.source for lesson in current.lessons if lesson.source}
    lessons = []
    for unit in course.syllabus:
        source = linked.get(unit.id)
        if source:
            try:
                check_excerpt(store, settings, source)
            except StudyError:
                # A heading could itself have been taken from a revoked document.
                continue
        lessons.append(
            StudyLesson(
                id=unit.id,
                title=unit.title,
                topics=unit.topics,
                covered=unit.covered,
                source=source,
            )
        )
    return StudyOutline(
        version=current.version,
        lessons=lessons,
        held=len(course.syllabus) - len(lessons),
        syllabus_version=_revision(course),
    )


def current_outline_for_playbook(
    store: StudyStore, records: StudyRecords, settings: StudySettings
) -> StudyOutline:
    """Expose the current access-checked course syllabus for chapter-weight alignment."""
    return _current_outline(store, records, settings)


def view(store: StudyStore, *, overview: bool = False) -> CourseStudyView:
    with store.transaction() as records:
        version, settings = records.settings()
        attempt = active_attempt(records)
        strict = is_locked()
        hidden = bool(attempt) or strict
        path_id = settings.path_id
        if path_id:
            try:
                check_path(store, path_id)
            except (StudyError, PermissionError):
                path_id = None
        materials = [] if hidden else [describe_source(store, link) for link in settings.materials]
        notes = (
            []
            if hidden or overview
            else [
                visible_note(store, records, settings, note)
                for note in records.items("note", StudyNote, limit=50)
            ]
        )
        course = store.course
        return CourseStudyView(
            course_id=course.id,
            name=course.name,
            archived=course.status == "archived",
            version=version,
            materials=materials,
            path_id=path_id,
            outline=StudyOutline()
            if hidden or overview
            else _current_outline(store, records, settings),
            strict=strict,
            active_attempt_id=attempt or None,
            receipts=list(records.items("usage", StudyReceipt, limit=30))
            if not hidden and not overview
            else [],
            notes=notes,
        )


_PAGE_MARK = re.compile(
    r"^(?:(?:p(?:age)?|slide|section)\.?\s*|第\s*)?\d+\s*(?:[页节张]|(?:/|of)\s*\d+)?$", re.I
)


def page_titles(texts: list[str], *, first: int, unit: str, language: StudyLanguage) -> list[str]:
    """Take a short line verbatim or label the unit. Never shift an empty page."""
    rows: list[list[str]] = []
    for text in texts:
        candidates = []
        for raw in text[:1200].splitlines()[:12]:
            line = raw.strip().lstrip("#").strip()
            if (
                2 <= len(line) <= 88
                and not _PAGE_MARK.fullmatch(line)
                and any(c.isalpha() for c in line)
                and not any(char in line for char in "$\\{}<>")
            ):
                candidates.append(line)
        rows.append(candidates)
    running = Counter(line for candidates in rows for line in set(candidates[:2]))
    labels = {"slide": ("张", "Slide"), "page": ("页", "Page")}
    zh, en = labels.get(unit, ("节", "Section"))
    result = []
    for locator, candidates in enumerate(rows, first):
        fallback = f"第 {locator} {zh}" if language == "zh" else f"{en} {locator}"
        title = next((line for line in candidates if running[line] < 2), fallback)
        result.append(title)
    return result


def propose_outline(store: StudyStore, body: ProposeStudyOutline) -> StudyOutline:
    """Return editable headings only. No model call, queue or course-index writes."""
    if not (body.goal or body.sources):
        raise StudyError("goal_or_source_required")
    with store.transaction() as records:
        require_study_aids(records)
        _, settings = records.settings()
        previous = _current_outline(store, records, settings)
        if previous.held:
            raise StudyError("outline_unavailable", 409)
    lessons = []
    if body.goal:
        goals = (
            ["辨认条件", "对照一个例题", "独立检验"]
            if body.language == "zh"
            else ["Identify the conditions", "Work through an example", "Test yourself"]
        )
        for label in goals:
            lessons.append(
                StudyLesson(
                    id=uid("lesson"),
                    title=f"{label} · {body.goal}"[:160],
                    topics=[body.goal[:80]],
                )
            )
    seen: set[tuple[str, int | None, str | None]] = set()
    for source in body.sources:
        manifest = check_excerpt(store, settings, source)
        if span := body.page_range:
            link = require_link(settings, source)
            if link.role not in {"lecture", "textbook"}:
                raise StudyError("wrong_reference_role")
            if span.last > manifest.unit_count or len(lessons) + span.last - span.first + 1 > 100:
                raise StudyError("invalid_locator")
            locators = range(span.first, span.last + 1)
            titles = page_titles(
                [read_unit(store, source, n)[:1200] for n in locators],
                first=span.first,
                unit=manifest.unit,
                language=body.language,
            )
            for n, title in zip(locators, titles, strict=True):
                lessons.append(
                    StudyLesson(
                        id=uid("lesson"),
                        title=title,
                        source=source.model_copy(update={"locator": n}),
                    )
                )
            continue
        try:
            rows = [
                (e.locator, e.title)
                for e in store.reader.outline(source.material_id)
                if e.level <= 2 and (not source.locator or source.locator == e.locator)
            ]
        except (OSError, ReadingError) as exc:
            raise StudyError("outline_unavailable", 409) from exc
        fallback = manifest.title or manifest.filename
        # A file without headings is a whole-file reference. The reader may
        # open at its beginning, but this is not evidence for page one.
        for locator, title in rows or [(source.locator, fallback)]:
            key = (source.material_id, locator, source.quote)
            if key in seen or (locator is not None and not 1 <= locator <= manifest.unit_count):
                continue
            seen.add(key)
            anchor = source.model_copy(update={"locator": locator})
            lessons.append(
                StudyLesson(
                    id=uid("lesson"),
                    title=(title.strip() or fallback)[:160],
                    source=anchor,
                )
            )
            if len(lessons) >= 100:
                break
        if len(lessons) >= 100:
            break
    # Reading the selected pages must not hold the course write lock. Re-check
    # ownership, source editions and the independent-work lock before returning.
    with store.transaction() as records:
        require_study_aids(records)
        _, current_settings = records.settings()
        for source in body.sources:
            check_excerpt(store, current_settings, source)
        if current_settings != settings:
            raise StudyError("version_conflict", 409)
    return previous.model_copy(update={"lessons": lessons})


def confirm_outline(store: StudyStore, body: ConfirmStudyOutline) -> StudyOutline:
    ids = [lesson.id for lesson in body.lessons]
    if len(set(ids)) != len(ids):
        raise StudyError("duplicate_lesson")
    with store.transaction(write=True) as records:
        require_study_aids(records)
        _, settings = records.settings()
        current = _current_outline(store, records, settings)
        if records.receipt("outline", body, body.request_id):
            return current
        check_version(body.base_version, current.version)
        course = store.course
        if len(current.lessons) != len(course.syllabus):
            raise StudyError("outline_unavailable", 409)
        if body.syllabus_version != _revision(course):
            raise StudyError("version_conflict", 409)
        old = {lesson.id: lesson for lesson in current.lessons}
        units = []
        for index, lesson in enumerate(body.lessons):
            if lesson.source:
                check_excerpt(store, settings, lesson.source)
            previous = old.get(lesson.id)
            units.append(
                {
                    "position": index,
                    "id": lesson.id,
                    "title": lesson.title,
                    "topics": lesson.topics,
                    "covered": bool(
                        previous
                        and previous.covered
                        and previous.source == lesson.source
                        and previous.topics == lesson.topics
                    ),
                }
            )
        try:
            updated = store.courses.set_syllabus(
                course.id,
                units,
                expected_units=course.syllabus,
            )
        except SyllabusConflictError as exc:
            raise StudyError("version_conflict", 409) from exc
        result = StudyOutline(
            version=current.version + 1,
            syllabus_version=_revision(updated),
            lessons=[
                lesson.model_copy(update={"covered": unit.covered, "title": unit.title})
                for lesson, unit in zip(body.lessons, updated.syllabus, strict=True)
            ],
        )
        records.put("outline", result)
        records.record("outline", body, body.request_id)
        return result
