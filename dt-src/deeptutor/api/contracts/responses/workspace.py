"""Response fields serialized by the workspace API."""

from __future__ import annotations

from typing import Literal

from . import ResponsePayload


class RenderStorageResponse(ResponsePayload):
    cache_bytes: int
    cache_files: int
    cache_path: str
    can_reveal: bool
    file_path: str


class RevealRenderFileResponse(ResponsePayload):
    revealed: bool


class ChatOutputFileStorageResponse(ResponsePayload):
    can_reveal: bool
    file_path: str


RevealChatOutputFileResponse = RevealRenderFileResponse


class ImportChatHistoryResponseSessionsItem(ResponsePayload):
    external_id: str
    imported: bool = None
    reason: str = None


class ImportChatHistoryResponse(ResponsePayload):
    imported: int
    sessions: list[ImportChatHistoryResponseSessionsItem]
    skipped: int


class GetCapabilitiesSettingsEndpointResponseChat(ResponsePayload):
    max_rounds: int
    temperature: int | float


class GetCapabilitiesSettingsEndpointResponse(ResponsePayload):
    chat: GetCapabilitiesSettingsEndpointResponseChat


PutCapabilitiesSettingsResponse = GetCapabilitiesSettingsEndpointResponse


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline(
    ResponsePayload
):
    title: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesDepth(
    ResponsePayload
):
    enum: list[str] = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesDifficulty(
    ResponsePayload
):
    default: str = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesEnableVisualReview(
    ResponsePayload
):
    default: bool = None
    description: str = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMaxContextChunks(
    ResponsePayload
):
    default: int = None
    maximum: int = None
    minimum: int = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMode(ResponsePayload):
    default: str = None
    enum: list[str] = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesPerTypeCountsAdditionalProperties(
    ResponsePayload
):
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesPerTypeCounts(
    ResponsePayload
):
    additionalProperties: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesPerTypeCountsAdditionalProperties = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesQuestionTypes(
    ResponsePayload
):
    items: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesPerTypeCountsAdditionalProperties = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesRenderMode(
    ResponsePayload
):
    default: str = None
    maxLength: int = None
    minLength: int = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesStyleHint(
    ResponsePayload
):
    default: str = None
    maxLength: int = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaProperties(ResponsePayload):
    confirmed_outline: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline = None
    depth: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesDepth = None
    difficulty: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesDifficulty = None
    enable_visual_review: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesEnableVisualReview = None
    expert_voice: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline = None
    host_voice: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline = None
    manual_max_iterations: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline = None
    manual_subtopics: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline = None
    max_context_chunks: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMaxContextChunks = None
    max_questions: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMaxContextChunks = None
    mode: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMode = None
    num_questions: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMaxContextChunks = None
    paper_path: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesDifficulty = None
    per_type_counts: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesPerTypeCounts = None
    quality: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMode = None
    question_types: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesQuestionTypes = None
    render_mode: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesRenderMode = None
    style_hint: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesStyleHint = None
    target_minutes: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesMaxContextChunks = None
    topic: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesStyleHint = None
    video_study_task: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaPropertiesConfirmedOutline = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchema(ResponsePayload):
    additionalProperties: bool = None
    properties: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchemaProperties = None
    required: list[str] = None
    title: str = None
    type: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemManifestConfigDefaults(ResponsePayload):
    enable_visual_review: bool = None
    max_context_chunks: int = None
    target_minutes: int = None
    topic: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemManifestDescriptionI18n(ResponsePayload):
    en: str = None
    zh: str = None


class ListRegisteredCapabilitiesResponseCapabilitiesItemManifest(ResponsePayload):
    cli_aliases: list[str] = None
    config_defaults: ListRegisteredCapabilitiesResponseCapabilitiesItemManifestConfigDefaults = None
    description: str = None
    description_i18n: ListRegisteredCapabilitiesResponseCapabilitiesItemManifestDescriptionI18n = (
        None
    )
    name: str = None
    stages: list[str] = None
    tools_used: list[str] = None


class ListRegisteredCapabilitiesResponseCapabilitiesItem(ResponsePayload):
    available: bool
    config_schema: ListRegisteredCapabilitiesResponseCapabilitiesItemConfigSchema = None
    id: str
    kind: str
    manifest: ListRegisteredCapabilitiesResponseCapabilitiesItemManifest = None


class ListRegisteredCapabilitiesResponse(ResponsePayload):
    capabilities: list[ListRegisteredCapabilitiesResponseCapabilitiesItem]


class GetPersonaResponse(ResponsePayload):
    content: str
    description: str
    name: str
    read_only: bool
    source: str


class GetSingleAgentConfigResponse(ResponsePayload):
    error: str


class GetCreationDraftResponseDraft(ResponsePayload):
    name: str = None


class GetCreationDraftResponse(ResponsePayload):
    approval: str
    draft: GetCreationDraftResponseDraft = None


class ApproveCreationDraftResponse(ResponsePayload):
    already_created: bool
    href: str = None
    replaced: bool = None
    saved_name: str = None


class QualityPagesResponsePagesItem(ResponsePayload):
    blocks: int
    chars: int
    controls: int
    flags: list[str]


class QualityPagesResponseReparseWholeDocument(ResponsePayload):
    available: bool
    method: str
    note: str
    path: str


class QualityPagesResponseReparse(ResponsePayload):
    available: bool
    reason: str
    todo: str
    whole_document: QualityPagesResponseReparseWholeDocument


class QualityPagesResponse(ResponsePayload):
    index_version: str
    page_count: int
    page_offset: int
    pages: list[QualityPagesResponsePagesItem]
    parse_engine: str
    parser_signature: str
    reparse: QualityPagesResponseReparse
    source_digest: str
    source_path: str
    text_source: str


class QualityPageResponseFlagsItem(ResponsePayload):
    block: int
    detail: str
    severity: str
    type: str


class QualityPageResponse(ResponsePayload):
    blocks: int
    chars: int
    controls: int
    flags: list[QualityPageResponseFlagsItem]
    page: int
    page_count: int
    page_offset: int
    parse_engine: str
    parser_signature: str
    printed_page: str
    text: str
    text_source: str


class QualitySampleResponse(ResponsePayload):
    explicit: list[int]
    page_count: int
    page_offset: int
    reparse: QualityPagesResponseReparse
    seed: str
    source_path: str
    text_source: str


class QualityRecordResponseRecordIssuesItem(ResponsePayload):
    note: str
    severity: str
    type: str


class QualityRecordResponseRecord(ResponsePayload):
    issues: list[QualityRecordResponseRecordIssuesItem]
    kb: str
    note: str
    page: int
    parser_signature: str
    reviewed_at: str
    reviewer: str
    source_digest: str
    source_path: str
    verdict: str


class QualityRecordResponseSummaryPagesItem(ResponsePayload):
    reviewed_at: str
    verdict: str


class QualityRecordResponseSummary(ResponsePayload):
    by_type_all: dict[str, int]
    coverage: int | float | None
    day: str | None = None
    issue_rate: int | float
    kb: str = None
    page_count: int | None
    pages: list[QualityRecordResponseSummaryPagesItem]
    pages_issue: int
    pages_judged: int
    pages_ok: int
    pages_reviewed: int
    pages_skipped: int
    path: str = None
    unreadable_rows: int


class QualityRecordResponse(ResponsePayload):
    path: str
    record: QualityRecordResponseRecord
    summary: QualityRecordResponseSummary


class QualityRecordsResponse(ResponsePayload):
    kb: str
    total: int


QualitySummaryResponse = QualityRecordResponseSummary


QualityReparsePlanResponse = QualityPagesResponseReparse


class ListModulesResponseModulesItem(ResponsePayload):
    issues: list[str] = None
    ready: bool = None
    source: bool = None


class ListModulesResponse(ResponsePayload):
    modules: list[ListModulesResponseModulesItem]


class CreateSessionResponse(ResponsePayload):
    backend_port: int
    expires_at: str
    frontend_port: int
    lan_addresses: list[str]
    pin: str
    session_id: str
    pairing_code: str | None = None
    ttl_seconds: int | None = None
    scope: Literal["companion", "family_proxy"] = "companion"
    proxy_port: int | None = None
    allowed_models: list[str] | None = None
    daily_req_limit: int | None = None
    daily_token_limit: int | None = None
    policy_expires_at: str | None = None


class ClaimSessionResponse(ResponsePayload):
    created_at: str
    device_id: str
    device_name: str
    scope: Literal["companion", "family_proxy"]
    token: str
    allowed_models: list[str] | None = None
    daily_req_limit: int | None = None
    daily_token_limit: int | None = None
    expires_at: str | None = None


class GetDevicesResponseDevicesItem(ResponsePayload):
    active: bool
    created_at: str
    device_id: str
    device_name: str
    last_seen_at: str
    revoked_at: str | None
    scope: Literal["companion", "family_proxy"]
    allowed_models: list[str] | None = None
    daily_req_limit: int | None = None
    daily_req_used: int | None = None
    daily_token_limit: int | None = None
    daily_token_used: int | None = None
    expires_at: str | None = None


class GetDevicesResponse(ResponsePayload):
    devices: list[GetDevicesResponseDevicesItem]


class DeleteDeviceResponse(ResponsePayload):
    device_id: str
    revoked: bool


class SetupShortcodeEncodeResponse(ResponsePayload):
    uri: str
    shortcode: str
    key_hint: str
    warnings: list[str]
    expires_at: str


class SetupShortcodePreviewResponse(ResponsePayload):
    valid: bool
    mode: Literal["key", "lan_proxy"]
    provider: str
    model: str
    base_url: str
    is_official_host: bool
    key_hint: str
    daily_soft_cap: int | None = None
    expires_at: str
    expired: bool
    allowed_models: list[str]
    warnings: list[str]


class SetupShortcodeApplyResponse(ResponsePayload):
    ok: bool
    mode: Literal["key", "lan_proxy"]
    provider: str
    model: str
    profile_id: str
    key_hint: str


class FamilyProxyModelItem(ResponsePayload):
    id: str
    object: Literal["model"] = "model"


class FamilyProxyModelsResponse(ResponsePayload):
    object: Literal["list"] = "list"
    data: list[FamilyProxyModelItem]


class FamilyProxyQuotaResponse(ResponsePayload):
    device_id: str
    daily_req_limit: int
    daily_req_used: int
    daily_req_remaining: int
    daily_token_limit: int
    daily_token_used: int
    daily_token_remaining: int
    expires_at: str | None = None
    allowed_models: list[str]


class FamilyProxyChatUsage(ResponsePayload):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class FamilyProxyChatChoiceMessage(ResponsePayload):
    role: Literal["assistant"] = "assistant"
    content: str


class FamilyProxyChatChoice(ResponsePayload):
    index: int = 0
    message: FamilyProxyChatChoiceMessage
    finish_reason: str = "stop"


class FamilyProxyChatCompletionResponse(ResponsePayload):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[FamilyProxyChatChoice]
    usage: FamilyProxyChatUsage


class CreateClipperTokenResponse(ResponsePayload):
    created_at: str
    label: str
    scope: str
    token: str
    token_id: str


class GetClipperTokensResponseTokensItem(ResponsePayload):
    created_at: str
    label: str
    last_used_at: str
    scope: str
    token_id: str


class GetClipperTokensResponse(ResponsePayload):
    tokens: list[GetClipperTokensResponseTokensItem]


class DeleteClipperTokenResponse(ResponsePayload):
    revoked: bool
    token_id: str


class ClipperIngestResponse(ResponsePayload):
    capture_id: str
    detected_academic_id: str
    ok: bool
