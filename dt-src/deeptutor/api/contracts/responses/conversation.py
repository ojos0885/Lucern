"""Response fields serialized by the conversation API."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from . import ResponsePayload


class ListSessionsResponseSessionsItem(ResponsePayload):
    content_workspace_id: str


class ListSessionsResponse(ResponsePayload):
    limit: int = None
    offset: int = None
    sessions: list[ListSessionsResponseSessionsItem] = None


class SearchSessionsResponse(ResponsePayload):
    limit: int
    offset: int
    sessions: list[ListSessionsResponseSessionsItem]


class GetSessionResponseMessagesItemMetadataRequestSnapshot(ResponsePayload):
    content: str = None


class GetSessionResponseMessagesItemMetadata(ResponsePayload):
    request_snapshot: GetSessionResponseMessagesItemMetadataRequestSnapshot = None


class GetSessionResponseMessagesItem(ResponsePayload):
    metadata: GetSessionResponseMessagesItemMetadata = None


class GetSessionResponse(ResponsePayload):
    messages: list[GetSessionResponseMessagesItem] = None
    status: str = None


class ListSessionThreadsResponseItemPreferencesLlmSelectionOption2(ResponsePayload):
    field_model_id: str = Field(alias="model_id")
    profile_id: str
    reasoning_effort: (
        Literal["none"]
        | Literal["minimal"]
        | Literal["low"]
        | Literal["medium"]
        | Literal["high"]
        | Literal["xhigh"]
        | Literal["max"]
        | Literal["adaptive"]
        | None
    ) = None


class ListSessionThreadsResponseItemPreferences(ResponsePayload):
    answer_by: str = None
    archived: bool = None
    book_id: str = None
    book_page_id: str = None
    capability: str = None
    course_id: str = None
    create_target: str = None
    knowledge_bases: list[str] = None
    language: str = None
    llm_selection: ListSessionThreadsResponseItemPreferencesLlmSelectionOption2 | None = None
    mastery_path_id: str = None
    mastery_session_mode: str = None
    mcp: list[str] = None
    note_document_id: str = None
    parent_session_id: str = None
    persona: str = None
    pinned: bool = None
    reading_material_id: str = None
    reading_workspace_id: str = None
    reply_language_override: str | None = None
    selected_branches: dict[str, int | float] = None
    session_kind: Literal["chat"] | Literal["immersive_reading"] | Literal["selection_tutor"] = None
    side_chat_group_id: str = None
    skills: list[str] = None
    timed_media_id: str = None
    tools: list[str] = None
    tutor_scope: Literal["selection"] | Literal["conversation"] = None
    tutor_selected_text: str = None
    tutor_source_backfill_attempted: bool = None
    tutor_source_message_id: str | int | float | None = None
    workspace_id: str | None = None
    workspace_mode: (
        Literal[""]
        | Literal["mastery_path"]
        | Literal["immersive_reading"]
        | Literal["immersive_watching"]
    ) = None


class ListSessionThreadsResponseItem(ResponsePayload):
    active_turn_id: str = None
    content_workspace_id: str = None
    created_at: int | float
    id: str
    last_message: str
    message_count: int | float
    preferences: ListSessionThreadsResponseItemPreferences = None
    session_id: str
    status: (
        Literal["idle"]
        | Literal["running"]
        | Literal["completed"]
        | Literal["failed"]
        | Literal["cancelled"]
        | Literal["rejected"]
    ) = None
    title: str
    updated_at: int | float


class ListSessionThreadsResponse(ResponsePayload):
    threads: list[ListSessionThreadsResponseItem] = Field(default_factory=list)


class GetMessageEventsResponseOption1Item(ResponsePayload):
    type: str = None


class GetMessageEventsResponseOption2EventsItem(ResponsePayload):
    content: str
    protocol_version: Literal["2.0"] = None
    seq: int | float = None
    session_id: str = None
    source: str
    stage: str
    timestamp: int | float
    turn_id: str = None
    type: (
        Literal["sources"]
        | Literal["progress"]
        | Literal["content"]
        | Literal["stage_start"]
        | Literal["stage_end"]
        | Literal["thinking"]
        | Literal["observation"]
        | Literal["tool_call"]
        | Literal["tool_result"]
        | Literal["result"]
        | Literal["error"]
        | Literal["session"]
        | Literal["session_meta"]
        | Literal["wait_for_input"]
        | Literal["done"]
    )


class GetMessageEventsResponseOption2(ResponsePayload):
    complete: bool
    events: list[GetMessageEventsResponseOption2EventsItem]
    last_seq: int | float
    message_id: int | float
    next_seq: int | float | None
    session_id: str
    total: int | float
    turn_id: str | None = None


GetMessageEventsResponse = (
    list[GetMessageEventsResponseOption1Item] | GetMessageEventsResponseOption2
)


class GetSessionAskHintResponse(ResponsePayload):
    generated_at: int | float
    hint: str
    session_id: str


class UpdateSessionReplyLanguageResponsePreferencesLlmSelectionOption1(ResponsePayload):
    field_model_id: str = Field(alias="model_id")
    profile_id: str
    reasoning_effort: (
        Literal["none"]
        | Literal["minimal"]
        | Literal["low"]
        | Literal["medium"]
        | Literal["high"]
        | Literal["xhigh"]
        | Literal["max"]
        | Literal["adaptive"]
        | None
    ) = None


class UpdateSessionReplyLanguageResponsePreferences(ResponsePayload):
    answer_by: str = None
    archived: bool = None
    book_id: str = None
    book_page_id: str = None
    capability: str = None
    course_id: str = None
    create_target: str = None
    knowledge_bases: list[str] = None
    language: str = None
    llm_selection: UpdateSessionReplyLanguageResponsePreferencesLlmSelectionOption1 | None = None
    mastery_path_id: str = None
    mastery_session_mode: str = None
    mcp: list[str] = None
    note_document_id: str = None
    parent_session_id: str = None
    persona: str = None
    pinned: bool = None
    reading_material_id: str = None
    reading_workspace_id: str = None
    reply_language_override: str | None = None
    selected_branches: dict[str, int | float] = None
    session_kind: Literal["chat"] | Literal["immersive_reading"] | Literal["selection_tutor"] = None
    side_chat_group_id: str = None
    skills: list[str] = None
    timed_media_id: str = None
    tools: list[str] = None
    tutor_scope: Literal["selection"] | Literal["conversation"] = None
    tutor_selected_text: str = None
    tutor_source_backfill_attempted: bool = None
    tutor_source_message_id: str | int | float | None = None
    workspace_id: str | None = None
    workspace_mode: (
        Literal[""]
        | Literal["mastery_path"]
        | Literal["immersive_reading"]
        | Literal["immersive_watching"]
    ) = None


class UpdateSessionReplyLanguageResponse(ResponsePayload):
    preferences: UpdateSessionReplyLanguageResponsePreferences = None


class DeleteSessionResponse(ResponsePayload):
    deleted: bool
    session_id: str


class BatchDeleteSessionsResponse(ResponsePayload):
    deleted: int
    failed: int
    failed_ids: list[str]
    missing: int


class RestoreSessionResponse(ResponsePayload):
    restored: bool


class PurgeSessionResponse(ResponsePayload):
    purged: bool
    session_id: str


class UpdateBranchSelectionResponse(ResponsePayload):
    selected_branches: dict[str, int]


class DeleteTurnByMessageResponse(ResponsePayload):
    deletedMessageIds: list[int | float]
    detachedThreadIds: list[str]


class RecordQuizResultsResponse(ResponsePayload):
    answer_count: int
    content: str
    notebook_count: int = None
    recorded: bool
    session_id: str
