"""Server-only session for a checked edition. No private model is an API response."""

from __future__ import annotations

import re
import time

from pydantic import Field

from deeptutor.learning.models import StepScaffoldSessionState

from .access import active_attempt, check_source, require_link
from .attempt_models import (
    AttemptArea,
    AttemptCheck,
    AttemptMode,
    AttemptPhase,
    AttemptSource,
    AttemptVariant,
    BeginStudyAttempt,
    StudyAttemptGiven,
    StudyAttemptQuestion,
    StudyAttemptResult,
    StudyWork,
)
from .comparisons import comparison
from .discrete import discrete_lesson
from .exercise import Exercise, Lesson
from .models import StudyLanguage, StudyModel
from .paper_models import PaperEdition, PaperItem, PaperRegion
from .papers import current_paper, paper_issues, paper_tree, problem_identity
from .store import StudyError, StudyRecords, StudyStore, check_version, digest, is_locked, uid
from .time_mapping import graph_lesson


class AttemptRecord(StudyModel):
    source: AttemptSource
    version: int = 1
    status: AttemptPhase = "working"
    mode: AttemptMode
    variant: AttemptVariant
    language: StudyLanguage
    session: StepScaffoldSessionState
    exercise: Exercise
    origin_identity: str
    question: StudyAttemptQuestion
    regions: dict[str, PaperRegion]
    work: StudyWork = Field(default_factory=StudyWork)
    latest: dict[str, AttemptCheck] = Field(default_factory=dict)
    result: StudyAttemptResult | None = None
    prior_result_id: str | None = None
    submitted_at: float | None = None

    @property
    def independent(self) -> bool:
        return self.status == "working" and self.mode == "independent"


def authorize(store: StudyStore, records: StudyRecords, source: AttemptSource):
    settings = records.settings()[1]
    link = require_link(settings, source)
    if link.role not in ("paper", "assignment"):
        raise StudyError("paper_role_required", 403)
    return check_source(store, settings, source)


def load_attempt(store: StudyStore, records: StudyRecords, attempt_id: str) -> AttemptRecord:
    if is_locked():
        raise StudyError("strict_lock", 403)
    active = active_attempt(records)
    if active and active != attempt_id:
        raise StudyError("independent_attempt", 409)
    record = records.require("attempt", AttemptRecord, attempt_id)
    if record.independent != bool(active):
        raise StudyError("attempt_changed", 409)
    authorize(store, records, record.source)
    return record


def source_item(edition: PaperEdition, item_id: str) -> PaperItem:
    for item in edition.items:
        if item.item_id == item_id:
            return item
    raise StudyError("record_not_found", 404)


def _carried(records: StudyRecords, req: BeginStudyAttempt, item: PaperItem) -> tuple[str, str]:
    if not req.prior_result_id:
        return "", ""
    previous = records.require("attempt", AttemptRecord, req.prior_result_id)
    prior = previous.source
    if (
        previous.status != "submitted"
        or previous.variant != "original"
        or (prior.material_id, prior.version, prior.revision)
        != (req.source.material_id, req.source.version, req.source.revision)
        or not any(
            edge.item_id == prior.item_id and edge.use == "result" for edge in item.dependencies
        )
    ):
        raise StudyError("invalid_prerequisite")
    answer = (
        previous.work.final.strip()
        or previous.work.responses.get(previous.exercise.final_step, "").strip()
    )
    if not answer:
        raise StudyError("invalid_prerequisite")
    return prior.item_id, answer


def _question(
    records: StudyRecords, req: BeginStudyAttempt, edition: PaperEdition, item: PaperItem, pdf: bool
) -> tuple[StudyAttemptQuestion, dict[str, PaperRegion]]:
    parent = source_item(edition, item.parent_id) if item.parent_id else None
    prior, answer = _carried(records, req, item)
    given = []
    extra = [(source_item(edition, dep.item_id), dep.use) for dep in item.dependencies]
    if parent:
        extra.insert(0, (parent, "shared"))
    for row, use in extra:
        given.append(
            StudyAttemptGiven(
                number=row.number,
                use=use,
                prompt=row.prompt,
                conditions=row.conditions,
                carried=answer if row.item_id == prior else None,
            )
        )
    regions = {}
    for row in [*(r for r, _ in extra), item]:
        for region in row.regions:
            if region.kind != "question":
                if not pdf:
                    raise StudyError("figure_unavailable", 409)
                regions.setdefault(digest([region.page, region.box])[:20], region)
    areas = [
        AttemptArea(area_id=key, page=region.page, kind=region.kind)
        for key, region in regions.items()
    ]
    question = StudyAttemptQuestion(
        number=f"{parent.number} ({item.number})" if parent else item.number,
        page=item.regions[0].page,
        prompt=item.prompt,
        conditions=item.conditions,
        given=given,
        areas=areas,
    )
    return question, regions


_ANSWER = re.compile(
    r"(?:参考答案|正确答案|答案[：:]|解答[：:]|解析[：:]|评分标准|(?:answer(?: key)?|solutions?|rubric)\s*[:：])",
    re.I,
)


def new_attempt(store: StudyStore, records: StudyRecords, req: BeginStudyAttempt) -> AttemptRecord:
    src = req.source
    manifest = authorize(store, records, src)
    edition = current_paper(records, src.material_id)
    check_version(src.version, edition.version)
    if src.revision != edition.revision:
        raise StudyError("source_changed", 409)
    tree = paper_tree(edition.items, manifest.unit_count)
    item = source_item(edition, src.item_id)
    if (
        not edition.reviewed_at
        or tree.get(item.item_id)
        or item.item_id in paper_issues(edition.items, tree)
    ):
        raise StudyError("question_on_hold", 409)
    question, regions = _question(records, req, edition, item, manifest.render_mode == "pdf")
    if req.mode == "independent" and any(
        _ANSWER.search(field)
        for row in [question, *question.given]
        for field in (row.prompt, row.conditions)
    ):
        raise StudyError("check_question_only", 409)
    identity = problem_identity(edition, item)
    now = time.time()
    lesson = Lesson(identity, item.prompt, req.language, req.variant, "comparison")
    shared = "\n".join(x.prompt for x in question.given if x.use == "shared")
    givens = "\n".join(x.prompt for x in question.given if x.use == "given")
    needs_result = any(x.use == "result" for x in question.given)
    exercise = None if needs_result else graph_lesson(lesson, day=int(now // 86400))
    if req.variant != "original":
        if not exercise or req.prior_result_id:
            raise StudyError("variant_unavailable")
        # Generated items never inherit a figure, reference answer or earlier draft.
        question = StudyAttemptQuestion(
            number=question.number,
            page=question.page,
            prompt=lesson.prompt,
            given=[],
            conditions="",
            areas=[],
            vertices=exercise.vertices,
        )
        regions = {}
        exercise.spec.problem_id = digest(
            [
                exercise.spec.angle,
                exercise.vertices,
                [step.expected_answer for step in exercise.spec.steps],
            ]
        )
    else:
        conditions = "\n".join([shared, item.conditions, *(x.conditions for x in question.given)])
        if not exercise and not needs_result:
            exercise = discrete_lesson(lesson, givens, conditions)
        if not exercise:
            exercise = comparison(lesson, shared)
    key = exercise.spec.problem_id
    first = records.row("seen", key) is None
    attempt_id = uid("try")
    mode, phase = {
        "example": ("L0", "p3_l0_demo"),
        "guided": ("L1", "p4_l1_scaffold"),
        "independent": ("L2", "p5_l2_transfer"),
    }[req.mode]
    session = StepScaffoldSessionState(
        session_id=attempt_id,
        path_id="",
        problem_id=key,
        atlas_kc_id=exercise.spec.atlas_kc_id,
        subject_id="course",
        mode=mode,
        phase=phase,
        unseen=first,
        explicit_worked_example_mode=req.mode == "example",
        worked_example_revealed=req.mode == "example",
        total_steps=len(exercise.spec.steps),
        created_at=now,
        updated_at=now,
    )
    if first:
        records.put("seen", src, key)
    return AttemptRecord(
        source=src,
        mode=req.mode,
        variant=req.variant,
        language=req.language,
        session=session,
        exercise=exercise,
        origin_identity=identity,
        question=question,
        regions=regions,
        prior_result_id=req.prior_result_id,
    )
