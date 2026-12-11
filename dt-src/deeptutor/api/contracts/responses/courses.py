"""Response fields serialized by the courses API."""

from __future__ import annotations

from typing import Literal

from . import ResponsePayload


class ListCoursesResponseCoursesItemResourcesItem(ResponsePayload):
    added_at: int | float = None
    id: str = None
    kind: str = None
    label: str = None
    position: int = None
    ref_id: str = None


class ListCoursesResponseCoursesItem(ResponsePayload):
    agent_notes: str = None
    archived_at: int | float = None
    color: str = None
    created_at: int | float = None
    default_capability: str = None
    default_persona: str = None
    description: str = None
    id: str = None
    instructions: str = None
    name: str = None
    resources: list[ListCoursesResponseCoursesItemResourcesItem] = None
    status: str = None
    updated_at: int | float = None


class ListCoursesResponse(ResponsePayload):
    colors: list[str] = None
    courses: list[ListCoursesResponseCoursesItem] = None


class CreateCourseResponseCourse(ResponsePayload):
    agent_notes: str = None
    archived_at: int | float = None
    color: str = None
    created_at: int | float = None
    default_capability: str = None
    default_persona: str = None
    description: str = None
    id: str = None
    instructions: str = None
    name: str = None
    status: str = None
    updated_at: int | float = None


class CreateCourseResponse(ResponsePayload):
    course: CreateCourseResponseCourse = None


UpdateCourseResponse = CreateCourseResponse


class SetCourseSyllabusResponseCourseSyllabusItem(ResponsePayload):
    covered: bool = None
    id: str = None
    position: int = None
    title: str = None
    topics: list[str] = None


class SetCourseSyllabusResponseCourse(ResponsePayload):
    agent_notes: str = None
    archived_at: int | float = None
    color: str = None
    created_at: int | float = None
    default_capability: str = None
    default_persona: str = None
    description: str = None
    id: str = None
    instructions: str = None
    name: str = None
    status: str = None
    syllabus: list[SetCourseSyllabusResponseCourseSyllabusItem] = None
    updated_at: int | float = None


class SetCourseSyllabusResponseResourcesItem(ResponsePayload):
    added_at: int | float
    id: str
    kind: (
        Literal["knowledge_base"]
        | Literal["book"]
        | Literal["notebook"]
        | Literal["mastery_path"]
        | Literal["reading_workspace"]
        | Literal["partner"]
        | Literal["partner_group"]
    )
    label: str
    position: int | float
    ref_id: str


class SetCourseSyllabusResponseSyllabusItem(ResponsePayload):
    covered: bool
    id: str
    position: int | float
    title: str
    topics: list[str]


class SetCourseSyllabusResponse(ResponsePayload):
    agent_notes: str = None
    archived_at: int | float = None
    color: str = None
    course: SetCourseSyllabusResponseCourse = None
    created_at: int | float = None
    default_capability: str = None
    default_persona: str = None
    description: str = None
    id: str = None
    instructions: str = None
    name: str = None
    resources: list[SetCourseSyllabusResponseResourcesItem] = None
    status: Literal["active"] | Literal["archived"] = None
    syllabus: list[SetCourseSyllabusResponseSyllabusItem] = None
    updated_at: int | float = None


class UpdateSyllabusUnitResponse(ResponsePayload):
    covered: bool = None
    id: str = None
    position: int | float = None
    title: str = None
    topics: list[str] = None
    unit: SetCourseSyllabusResponseCourseSyllabusItem = None


class AttachCourseResourceResponse(ResponsePayload):
    added_at: int | float = None
    id: str = None
    kind: (
        Literal["knowledge_base"]
        | Literal["book"]
        | Literal["notebook"]
        | Literal["mastery_path"]
        | Literal["reading_workspace"]
        | Literal["partner"]
        | Literal["partner_group"]
    ) = None
    label: str = None
    position: int | float = None
    ref_id: str = None
    resource: ListCoursesResponseCoursesItemResourcesItem = None


class DetachCourseResourceResponse(ResponsePayload):
    deleted: bool


class GetCourseStateResponseCourse(ResponsePayload):
    agent_notes: str = None
    archived_at: int | float = None
    color: str = None
    created_at: int | float = None
    default_capability: str = None
    default_persona: str = None
    description: str = None
    id: str = None
    instructions: str = None
    name: str = None
    resources: list[ListCoursesResponseCoursesItemResourcesItem] = None
    status: str = None
    syllabus: list[SetCourseSyllabusResponseCourseSyllabusItem] = None
    updated_at: int | float = None


class GetCourseStateResponseQuestionBankWeakCategoriesItem(ResponsePayload):
    name: str
    wrong: int = None


class GetCourseStateResponseQuestionBank(ResponsePayload):
    total: int
    weak_categories: list[GetCourseStateResponseQuestionBankWeakCategoriesItem] = None
    wrong: int


class GetCourseStateResponseResourcesItem(ResponsePayload):
    added_at: int | float = None
    available: bool
    id: str = None
    kind: str = None
    label: str = None
    position: int = None
    ref_id: str = None


class GetCourseStateResponseSessions(ResponsePayload):
    active: int = None
    archived: int = None


class GetCourseStateResponseSyllabusNextOption1(ResponsePayload):
    id: str = None
    position: int = None
    title: str = None


class GetCourseStateResponseSyllabusUnitsItem(ResponsePayload):
    covered: bool = None
    id: str = None
    position: int = None
    title: str = None
    topics: list[str] = None
    wrong_questions: int = None


class GetCourseStateResponseSyllabus(ResponsePayload):
    covered: int = None
    next: GetCourseStateResponseSyllabusNextOption1 | None = None
    total: int
    units: list[GetCourseStateResponseSyllabusUnitsItem] = None


class GetCourseStateResponse(ResponsePayload):
    course: GetCourseStateResponseCourse = None
    question_bank: GetCourseStateResponseQuestionBank
    resources: list[GetCourseStateResponseResourcesItem]
    sessions: GetCourseStateResponseSessions = None
    syllabus: GetCourseStateResponseSyllabus


class DeleteCourseResponse(ResponsePayload):
    course_id: str
    deleted: bool
