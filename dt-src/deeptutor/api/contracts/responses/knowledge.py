"""Response fields serialized by the knowledge API."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from deeptutor.services.rag.linked_kb import EmbeddingCompat

from . import ResponsePayload


class HealthCheckResponse(ResponsePayload):
    base_dir: str = None
    base_dir_exists: bool = None
    config_exists: bool = None
    config_file: str = None
    error: str = None
    knowledge_bases_count: int = None
    status: str


class GetRagProvidersResponseProvidersItem(ResponsePayload):
    configured: bool = None
    description: str = None
    id: str = None
    linkable: bool = None
    name: str = None
    readiness_reason: str = None
    requires_api_key: bool = None


class GetRagProvidersResponse(ResponsePayload):
    providers: list[GetRagProvidersResponseProvidersItem]


class SetRagProviderModeResponse(ResponsePayload):
    mode: str
    provider: str


class GetLlamaindexPipelineConfigResponseRerankHealth(ResponsePayload):
    consecutive_failures: int | float
    last_error: str
    wire_format: str


class GetLlamaindexPipelineConfigResponse(ResponsePayload):
    bm25_top_k_multiplier: int | float
    chunk_overlap: int | float
    chunk_size: int | float
    effective_retrieval_profile: str = None
    hnsw_ef_construction: int | float
    hnsw_ef_search: int | float
    hnsw_m: int | float
    image_description_batch_size: int = None
    image_description_concurrency: int | float
    image_description_timeout_seconds: int | float
    rerank_health: GetLlamaindexPipelineConfigResponseRerankHealth = None
    rerank_top_k: int | float
    reranker_api_key_set: bool = None
    reranker_api_url: str = None
    reranker_model: str
    retrieval_profile: Literal["hybrid"] | Literal["vector"]
    top_k: int | float
    vector_index_type: Literal["flat"] | Literal["hnsw"]
    vector_top_k_multiplier: int | float
    version: int | float
    visual_on_hit: Literal["auto"] | Literal["always"] | Literal["off"] = None


UpdateLlamaindexPipelineConfigResponse = GetLlamaindexPipelineConfigResponse


class TestLlamaindexRerankResponse(ResponsePayload):
    error_code: str
    key_reused: bool = None
    latency_ms: int
    message: str
    ok: bool
    status_code: int | None
    wire_format: str


class GetRagModelOptionsResponseValueActive(ResponsePayload):
    field_model_id: str | None = Field(alias="model_id")
    profile_id: str | None


class GetRagModelOptionsResponseValueOptionsItem(ResponsePayload):
    detail: str
    label: str
    model: str
    field_model_id: str = Field(alias="model_id")
    profile_id: str
    profile_name: str


class GetRagModelOptionsResponseValue(ResponsePayload):
    active: GetRagModelOptionsResponseValueActive
    options: list[GetRagModelOptionsResponseValueOptionsItem]


GetRagModelOptionsResponse = dict[str, GetRagModelOptionsResponseValue]


class GetEmbeddingUsageResponseKnowledgeBasesItem(ResponsePayload):
    field_model_id: str = Field(alias="model_id")
    name: str
    profile_id: str
    workspace_name: str


class GetEmbeddingUsageResponse(ResponsePayload):
    knowledge_bases: list[GetEmbeddingUsageResponseKnowledgeBasesItem]


class SetRagActiveModelResponseActive(ResponsePayload):
    field_model_id: str | None = Field(alias="model_id")
    profile_id: str | None


class SetRagActiveModelResponseOptionsItem(ResponsePayload):
    detail: str
    label: str
    model: str
    field_model_id: str = Field(alias="model_id")
    profile_id: str
    profile_name: str


class SetRagActiveModelResponse(ResponsePayload):
    active: SetRagActiveModelResponseActive
    options: list[SetRagActiveModelResponseOptionsItem]


class GetKbConfigResponse(ResponsePayload):
    kb_name: str


class UpdateKbConfigResponseConfigProgress(ResponsePayload):
    message: str = None
    percent: int = None
    stage: str = None
    timestamp: str = None


class UpdateKbConfigResponseConfig(ResponsePayload):
    needs_reindex: bool = None
    progress: UpdateKbConfigResponseConfigProgress = None
    rag_provider: str = None
    status: str = None


class UpdateKbConfigResponse(ResponsePayload):
    config: UpdateKbConfigResponseConfig = None
    kb_name: str
    status: str


class SyncConfigsFromMetadataResponse(ResponsePayload):
    message: str
    status: str


class SetDefaultKbResponse(ResponsePayload):
    default_kb: str
    status: str


class ConnectObsidianVaultResponse(ResponsePayload):
    name: str
    status: str


class ProbeLinkedFolderRouteResponse(ResponsePayload):
    doc_count: int | None
    embedding: EmbeddingCompat
    error: str | None
    external_path: str
    ok: bool
    provider: str
    version: str | None
    warnings: list[str]


class ConnectLinkedFolderRouteResponse(ResponsePayload):
    name: str
    status: str
    warnings: list[str]


class KbPoolCounts(ResponsePayload):
    past_exam: int = 0
    slides: int = 0
    syllabus: int = 0
    textbook: int = 0


class KbPoolSummary(ResponsePayload):
    counts: KbPoolCounts = Field(default_factory=KbPoolCounts)
    dual_pool_active: bool = False
    exam_target_count: int = 0
    reference_count: int = 0
    total_files: int = 0


class ListKbRawFilesResponseFilesItem(ResponsePayload):
    doc_role: Literal["syllabus", "past_exam", "slides", "textbook"] | None = None
    doc_role_source: Literal["manual", "auto"] | None = None
    mime_type: str = None
    modified: int | float = None
    name: str = None
    size: int = None
    type: str


class ListKbRawFilesResponse(ResponsePayload):
    files: list[ListKbRawFilesResponseFilesItem]
    pool_summary: KbPoolSummary | None = None


class UpdateKbFileRoleResponse(ResponsePayload):
    doc_role: Literal["syllabus", "past_exam", "slides", "textbook"]
    doc_role_source: Literal["manual", "auto"]
    filename: str
    hub_synced_docs: int = 0
    pool_summary: KbPoolSummary
    status: str


class CreateKbFolderResponse(ResponsePayload):
    path: str
    status: str


class MoveKbFileResponse(ResponsePayload):
    path: str = None
    status: str


class KbVisualCoverageResponseDocumentsItemIssuesItem(ResponsePayload):
    reason: str
    status: str


class KbVisualCoverageResponseDocumentsItem(ResponsePayload):
    indexing_status: str
    issues: list[KbVisualCoverageResponseDocumentsItemIssuesItem]
    page_fallback: bool
    retained_count: int
    source_document_id: str
    whole_document_verified: bool


class KbVisualCoverageResponse(ResponsePayload):
    documents: list[KbVisualCoverageResponseDocumentsItem]
    limit: int
    field_model_image_limit: int = Field(alias="model_image_limit")
    offset: int
    total_assets: int


class DeleteKbFileResponse(ResponsePayload):
    path: str = None
    status: str
    was_indexed: bool = None


class DeleteKnowledgeBaseByNameResponse(ResponsePayload):
    message: str = None


DeleteKnowledgeBaseResponse = dict[str, str]


class UploadFilesResponse(ResponsePayload):
    files: list[str] = None
    message: str
    task_id: str


class CreateKnowledgeBaseResponse(ResponsePayload):
    files: list[str] = None
    id: str = None
    message: str = None
    name: str
    noop: bool = None
    task_id: str | None = None


class ReindexKnowledgeBaseResponse(ResponsePayload):
    message: str
    noop: bool
    signature: str = None
    task_id: str | None


RetryKnowledgeBaseResponse = ReindexKnowledgeBaseResponse


class GetIndexingRunResponseRunOption1Option2(ResponsePayload):
    cancel_requested: bool = None


class GetIndexingRunResponseRunOption2(ResponsePayload):
    state: str


class GetIndexingRunResponse(ResponsePayload):
    run: GetIndexingRunResponseRunOption1Option2 | GetIndexingRunResponseRunOption2 | None


class CancelIndexingRunResponse(ResponsePayload):
    cancel_requested: bool
    message: str


class ResumeIndexingRunResponse(ResponsePayload):
    message: str = None
    reason: str = None
    remaining: int
    resumed: bool
    task_id: str = None


class GetIndexingReadinessResponse(ResponsePayload):
    embedding_configured: bool
    embedding_model: str
    note: str
    source_count: int


GetProgressResponse = SyncConfigsFromMetadataResponse | None


ClearProgressResponse = SyncConfigsFromMetadataResponse


class UnlinkFolderResponse(ResponsePayload):
    folder_id: str
    message: str


class RemoveGithubSourceResponse(ResponsePayload):
    message: str
    source_id: str


class SyncGithubSourcesResponse(ResponsePayload):
    message: str


RemoveWebSourceResponse = RemoveGithubSourceResponse


CancelWebSourceSyncResponse = RemoveGithubSourceResponse


RetryWebSourceSyncResponse = RemoveGithubSourceResponse


class SyncWebSourcesResponseResultsItem(ResponsePayload):
    error: str | None
    ok: bool
    pages_added: int
    pages_removed: int
    pages_unchanged: int
    pages_updated: int


class SyncWebSourcesResponse(ResponsePayload):
    message: str
    results: list[SyncWebSourcesResponseResultsItem] = None


MaterialSubjectId = Literal[
    "j_math",
    "h_math",
    "u_calc",
    "u_linalg",
    "u_prob",
    "j_phys",
    "h_phys",
    "physics_general",
    "j_chem",
    "h_chem",
    "chemistry_general",
    "h_bio",
    "biology_general",
    "math_general",
    "general",
]


class UpdateKbSubjectResponse(ResponsePayload):
    kb_id: str
    kb_name: str
    subject_id: MaterialSubjectId
    subject_source: Literal["user_override"]
    rag_provider: Literal["native", "pageindex-oss"]
    provenance_label: str = ""
