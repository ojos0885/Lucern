"""Response fields serialized by the identity API."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from . import ResponsePayload


class LoginResponse(ResponsePayload):
    is_admin: bool = None
    message: str = None
    must_change_password: bool = None
    ok: bool


class DeviceLoginResponse(ResponsePayload):
    is_admin: bool
    ok: bool


class CreateSessionHandoffResponse(ResponsePayload):
    handoff_url: str
    ok: bool


class ExchangeSessionHandoffResponse(ResponsePayload):
    ok: bool
    ticket: str


class CompleteSessionHandoffResponse(ResponsePayload):
    ok: bool


class DeviceHeartbeatResponse(ResponsePayload):
    limit_reached: bool = None
    ok: bool
    remaining_seconds: int = None


LogoutResponse = CompleteSessionHandoffResponse


class CheckIsFirstUserResponse(ResponsePayload):
    is_first_user: bool


ChangePasswordCompatResponse = CompleteSessionHandoffResponse


class UpdateProfileResponse(ResponsePayload):
    avatar: str
    ok: bool


class UploadAvatarResponse(ResponsePayload):
    avatar: str
    ok: bool


RemoveAvatarResponse = UploadAvatarResponse


ChangePasswordResponse = CompleteSessionHandoffResponse


class RevokeDeviceResponse(ResponsePayload):
    ok: bool


class GetCurrentLearnerProfileResponseLearnerProfileOption1Option2(ResponsePayload):
    schema_version: int


class GetCurrentLearnerProfileResponse(ResponsePayload):
    learner_profile: GetCurrentLearnerProfileResponseLearnerProfileOption1Option2 | None


PutCurrentLearnerProfileResponse = GetCurrentLearnerProfileResponse


PutLearnerProfileResponse = GetCurrentLearnerProfileResponse


class AdminImportUsersResponseResultsItemUser(ResponsePayload):
    is_admin: bool
    must_change_password: bool
    ok: bool
    preset: str
    role: str
    user_id: str
    username: str


class AdminImportUsersResponseResultsItem(ResponsePayload):
    error: str = None
    ok: bool
    user: AdminImportUsersResponseResultsItemUser = None
    username: str


class AdminImportUsersResponse(ResponsePayload):
    failed_count: int
    ok: bool
    results: list[AdminImportUsersResponseResultsItem]


RemoveUserResponse = CompleteSessionHandoffResponse


class BatchRemoveUsersResponseResultsItem(ResponsePayload):
    ok: bool
    username: str


class BatchRemoveUsersResponse(ResponsePayload):
    failed_count: int
    ok: bool
    results: list[BatchRemoveUsersResponseResultsItem]


class UpdateUserRoleResponse(ResponsePayload):
    ok: bool
    role: str
    username: str


class AdminResetPasswordResponse(ResponsePayload):
    ok: bool
    username: str


class AdminResourcesResponseKnowledgeBasesItem(ResponsePayload):
    name: str
    resource_id: str
    source: Literal["admin"]


class AdminResourcesResponseModelsLlmItemModelsItem(ResponsePayload):
    model: str = None
    field_model_id: str = Field(alias="model_id")
    name: str


class AdminResourcesResponseModelsLlmItem(ResponsePayload):
    models: list[AdminResourcesResponseModelsLlmItemModelsItem] = None
    name: str
    profile_id: str


class AdminResourcesResponseModels(ResponsePayload):
    llm: list[AdminResourcesResponseModelsLlmItem]


class AdminResourcesResponsePartnersItem(ResponsePayload):
    description: str = None
    name: str
    partner_id: str


class AdminResourcesResponseReadingExtensionsItem(ResponsePayload):
    id: str
    name: str
    version: str


class AdminResourcesResponseReadingMaterialsItem(ResponsePayload):
    filename: str
    material_id: str
    render_mode: str
    title: str


class AdminResourcesResponseSkillsItem(ResponsePayload):
    description: str = None
    name: str
    tags: list[str] = None


class AdminResourcesResponseToolsItem(ResponsePayload):
    description: str = None
    name: str


class AdminResourcesResponse(ResponsePayload):
    knowledge_bases: list[AdminResourcesResponseKnowledgeBasesItem]
    models: AdminResourcesResponseModels
    partners: list[AdminResourcesResponsePartnersItem]
    reading_extensions: list[AdminResourcesResponseReadingExtensionsItem]
    reading_materials: list[AdminResourcesResponseReadingMaterialsItem]
    skills: list[AdminResourcesResponseSkillsItem]
    tools: list[AdminResourcesResponseToolsItem]


class ListGuardianRelationshipsResponseRelationshipsItem(ResponsePayload):
    guardian_user_id: str
    guardian_username: str
    id: str
    learner_user_id: str
    learner_username: str
    permissions: list[str]
    revoked_at: str | None = None


class ListGuardianRelationshipsResponse(ResponsePayload):
    relationships: list[ListGuardianRelationshipsResponseRelationshipsItem]


class RevokeGuardianRelationshipResponseRelationship(ResponsePayload):
    guardian_username: str
    learner_username: str


class RevokeGuardianRelationshipResponse(ResponsePayload):
    ok: bool
    relationship: RevokeGuardianRelationshipResponseRelationship


MyGuardianshipsResponse = ListGuardianRelationshipsResponse


RevokeMyGuardianshipResponse = RevokeGuardianRelationshipResponse


class GuardianReportResponseAssignedMaterialsItem(ResponsePayload):
    assigned: bool
    book_id: str
    permission: str
    title: str = None


class GuardianReportResponseGrantSummary(ResponsePayload):
    enabled_tools: list[str] | None
    knowledge_base_count: int
    field_model_count: int = Field(alias="model_count")
    skill_count: int


class GuardianReportResponseLearner(ResponsePayload):
    disabled: bool
    id: str
    username: str


class GuardianReportResponse(ResponsePayload):
    assigned_materials: list[GuardianReportResponseAssignedMaterialsItem]
    grant_summary: GuardianReportResponseGrantSummary
    learner: GuardianReportResponseLearner


class GuardianMaterialCatalogResponse(ResponsePayload):
    materials: list[GuardianReportResponseAssignedMaterialsItem]


class GetGuardianRestrictionsResponseRestrictions(ResponsePayload):
    age_band: Literal["6-8"] | Literal["9-12"] | Literal["13-15"]
    allow_upload: bool
    allowed_surfaces: list[Literal["chat"] | Literal["reading"]]
    extensions: list[str]


class GetGuardianRestrictionsResponse(ResponsePayload):
    available_extensions: list[AdminResourcesResponseReadingExtensionsItem]
    restrictions: GetGuardianRestrictionsResponseRestrictions


class PutGuardianRestrictionsResponse(ResponsePayload):
    restrictions: GetGuardianRestrictionsResponseRestrictions


class ResetLearnerCredentialsResponse(ResponsePayload):
    device_credentials_revoked: int
    ok: bool


class GetUserGrantsResponseGrantLearningPolicyOption1Option2Reading(ResponsePayload):
    allow_upload: bool
    extensions: list[str] | None
    material_ids: list[str] | None


class GetUserGrantsResponseGrantLearningPolicyOption1Option2(ResponsePayload):
    age_band: str
    allowed_capabilities: list[str] | None
    allowed_surfaces: list[str] | None = None
    default_capability: str
    locked_persona: str
    reading: GetUserGrantsResponseGrantLearningPolicyOption1Option2Reading = None


class GetUserGrantsResponseGrant(ResponsePayload):
    enabled_tools: list[str] | None
    exec_enabled: bool | None
    learning_policy: GetUserGrantsResponseGrantLearningPolicyOption1Option2 | None
    user_id: str
    version: int


class GetUserGrantsResponse(ResponsePayload):
    grant: GetUserGrantsResponseGrant


class MultiUserListUsersResponseUsersItem(ResponsePayload):
    avatar: str
    created_at: str
    disabled: bool
    id: str
    must_change_password: bool
    preset: str
    role: str


class MultiUserListUsersResponse(ResponsePayload):
    users: list[MultiUserListUsersResponseUsersItem]


class UploadSyncBlobResponse(ResponsePayload):
    deduplicated: bool
    mime: str = None
    size_bytes: int


class ListPocketCapturesResponseBlobs(ResponsePayload):
    blob_count: int | float
    total_bytes: int | float


class ListPocketCapturesResponseCapturesItem(ResponsePayload):
    blob_mime: str
    blob_sha256: str
    content: str
    created_at: int | float
    deleted: bool = None
    device_id: str
    id: str
    kind: Literal["photo"] | Literal["web_clip"] | Literal["quick_note"]
    lamport_ts: int | float
    locator: int | float
    material_id: str
    source_url: str
    tags: list[str]
    title: str
    updated_at: int | float


class ListPocketCapturesResponse(ResponsePayload):
    blobs: ListPocketCapturesResponseBlobs
    captures: list[ListPocketCapturesResponseCapturesItem]
    lamport_hwm: int | float


class CreatePocketCaptureResponse(ResponsePayload):
    applied: int | float
    capture: ListPocketCapturesResponseCapturesItem | None
    lamport_hwm: int | float


class DeletePocketCaptureResponse(ResponsePayload):
    capture_id: str
    deleted: bool
    lamport_hwm: int | float


class UnifiedDeltaSyncResponseCaptures(ResponsePayload):
    acked_ids: list[str] = None
    applied: int | float
    deltas: list[ListPocketCapturesResponseCapturesItem]
    lamport_hwm: int | float


class UnifiedDeltaSyncResponseCognition(ResponsePayload):
    has_more: bool
    next_seq: int | float
    schema_version: int


class UnifiedDeltaSyncResponseDeletedSyncKeysItem(ResponsePayload):
    deleted_at: int | float
    material_id: str
    sync_key: str
    sync_seq: int | float


class UnifiedDeltaSyncResponseFsrsAndMeta(ResponsePayload):
    paper_meta_applied: int | float
    paper_meta_hwm: int | float
    revlog_acked_ids: list[str]
    revlog_applied: int | float
    revlog_hwm: int | float
    revlog_seq_hwm: int


class UnifiedDeltaSyncResponse(ResponsePayload):
    blobs: ListPocketCapturesResponseBlobs
    captures: UnifiedDeltaSyncResponseCaptures
    cognition: UnifiedDeltaSyncResponseCognition
    deleted_sync_keys: list[UnifiedDeltaSyncResponseDeletedSyncKeysItem]
    fsrs_and_meta: UnifiedDeltaSyncResponseFsrsAndMeta = None
    field_schema: Literal["lucern.sync.v2"] = Field(alias="schema")
    tombstone_hwm: int
    tombstones_has_more: bool


class ImportEncryptedSyncPackResponse(ResponsePayload):
    blobs_restored: int
    captures_applied: int = None
    cards_inserted: int
    cards_updated: int
    cognition_pages: int
    ok: bool
    paper_meta_applied: int = None


class FamilyProfileSummary(ResponsePayload):
    id: str
    name: str
    grade_band: str = ""
    avatar_color: str = "terracotta"
    is_default: bool = False
    created_at: str = ""


class ManageFamilyProfilesResponse(ResponsePayload):
    ok: bool
    active_profile_id: str
    profiles: list[FamilyProfileSummary]
    profile: FamilyProfileSummary | None = None
