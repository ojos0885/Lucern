"""Response fields serialized by the settings API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict, Field, model_validator

from deeptutor.services.settings.cognitive_profile import (
    CognitiveBand,
    CognitiveSubBand,
    EffectiveLearningProfile,
    UiSurfacePreset,
    UnifiedLearningProfile,
    WorkspaceLearningOverride,
)
from deeptutor.services.settings.page_customization import PageCustomization

from . import ResponsePayload


class GetUiSettingsResponse(ResponsePayload):
    language: str = None
    response_language: str = None
    theme: str = None


class GetSettingsResponseCatalogServicesEmbeddingProfilesItem(ResponsePayload):
    api_key: str | list[str] | None = None
    api_version: str | None = None
    base_url: str | None = None
    binding: str | None = None
    id: str | None = None
    name: str | None = None


class GetSettingsResponseCatalogServicesEmbedding(ResponsePayload):
    active_model_id: str = None
    active_profile_id: str = None
    profiles: list[GetSettingsResponseCatalogServicesEmbeddingProfilesItem] = None

    @model_validator(mode="before")
    @classmethod
    def _omit_null_active_ids(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {
                k: v
                for k, v in data.items()
                if not (k in {"active_model_id", "active_profile_id"} and v is None)
            }
        return data


class GetSettingsResponseCatalogServices(ResponsePayload):
    embedding: GetSettingsResponseCatalogServicesEmbedding = None
    llm: GetSettingsResponseCatalogServicesEmbedding = None


class GetSettingsResponseCatalog(ResponsePayload):
    services: GetSettingsResponseCatalogServices = None
    version: int = None


class GetSettingsResponseConnectionTargetsItemServicesEmbedding(ResponsePayload):
    base_url: str = None
    default_dim: str = None
    default_model: str = None
    provider: str = None


class GetSettingsResponseConnectionTargetsItemServicesImagegen(ResponsePayload):
    base_url: str = None
    default_model: str = None
    provider: str = None


class GetSettingsResponseConnectionTargetsItemServicesLlm(ResponsePayload):
    base_url: str = None
    default_model: str
    provider: str = None


class GetSettingsResponseConnectionTargetsItemServicesTts(ResponsePayload):
    base_url: str = None
    default_model: str = None
    default_voice: str = None
    provider: str = None


class GetSettingsResponseConnectionTargetsItemServices(ResponsePayload):
    embedding: GetSettingsResponseConnectionTargetsItemServicesEmbedding = None
    imagegen: GetSettingsResponseConnectionTargetsItemServicesImagegen = None
    llm: GetSettingsResponseConnectionTargetsItemServicesLlm
    stt: GetSettingsResponseConnectionTargetsItemServicesImagegen = None
    tts: GetSettingsResponseConnectionTargetsItemServicesTts = None
    videogen: GetSettingsResponseConnectionTargetsItemServicesImagegen = None


class GetSettingsResponseConnectionTargetsItem(ResponsePayload):
    default_base_url: str = None
    label: str
    provider: str = None
    services: GetSettingsResponseConnectionTargetsItemServices


class GetSettingsResponseProvidersEmbeddingItem(ResponsePayload):
    base_url: str = None
    default_dim: str
    label: str = None
    value: str = None


class GetSettingsResponseProvidersImagegenItem(ResponsePayload):
    base_url: str = None
    default_model: str = None
    label: str = None
    value: str = None


class GetSettingsResponseProvidersLlmItemBaseUrls(ResponsePayload):
    anthropic: str = None
    auto: str = None
    openai_chat: str = None
    openai_responses: str = None


class GetSettingsResponseProvidersLlmItem(ResponsePayload):
    api_formats: list[str] = None
    auth_mode: str = None
    base_url: str = None
    base_urls: GetSettingsResponseProvidersLlmItemBaseUrls = None
    default_api_format: str = None
    label: str
    status: str
    supports_wire_api_selection: bool = None
    value: str = None


class GetSettingsResponseProvidersSearchItem(ResponsePayload):
    base_url: str
    label: str = None
    requires_api_key: bool = None
    requires_base_url: bool = None
    soft_fallback: bool = None
    status: str
    value: str = None


class GetSettingsResponseProvidersSttItemVoiceOptionsFallback(ResponsePayload):
    id: str
    label: str


class GetSettingsResponseProvidersSttItemVoiceOptionsModelsItem(ResponsePayload):
    id: str
    label: str


class GetSettingsResponseProvidersSttItemVoiceOptions(ResponsePayload):
    docs_url: str
    fallback: GetSettingsResponseProvidersSttItemVoiceOptionsFallback
    models: list[GetSettingsResponseProvidersSttItemVoiceOptionsModelsItem]


class GetSettingsResponseProvidersSttItem(ResponsePayload):
    base_url: str = None
    default_model: str = None
    label: str = None
    value: str = None
    voice_options: GetSettingsResponseProvidersSttItemVoiceOptions


class GetSettingsResponseProvidersTtsItemVoiceOptionsFallbackSpeed(ResponsePayload):
    max: int = None
    min: int | float = None
    step: int | float = None


class GetSettingsResponseProvidersTtsItemVoiceOptionsFallback(ResponsePayload):
    configuration_note: str = None
    formats: list[str] = None
    id: str
    instructions: bool = None
    label: str
    language_note: str = None
    sample_rates: list[int] = None
    speed: GetSettingsResponseProvidersTtsItemVoiceOptionsFallbackSpeed = None


class GetSettingsResponseProvidersTtsItemVoiceOptionsModelsItem(ResponsePayload):
    configuration_note: str = None
    docs_url: str = None
    id: str
    instructions: bool = None
    label: str
    language_note: str = None
    max_input_chars: int = None


class GetSettingsResponseProvidersTtsItemVoiceOptions(ResponsePayload):
    docs_url: str
    fallback: GetSettingsResponseProvidersTtsItemVoiceOptionsFallback
    models: list[GetSettingsResponseProvidersTtsItemVoiceOptionsModelsItem]


class GetSettingsResponseProvidersTtsItem(ResponsePayload):
    base_url: str = None
    default_model: str = None
    default_voice: str = None
    label: str = None
    value: str = None
    voice_options: GetSettingsResponseProvidersTtsItemVoiceOptions


class GetSettingsResponseProviders(ResponsePayload):
    embedding: list[GetSettingsResponseProvidersEmbeddingItem]
    imagegen: list[GetSettingsResponseProvidersImagegenItem] = None
    llm: list[GetSettingsResponseProvidersLlmItem]
    search: list[GetSettingsResponseProvidersSearchItem]
    stt: list[GetSettingsResponseProvidersSttItem]
    task: list[GetSettingsResponseProvidersLlmItem]
    tts: list[GetSettingsResponseProvidersTtsItem]
    videogen: list[GetSettingsResponseProvidersImagegenItem] = None


class GetSettingsResponseTaskKindsItem(ResponsePayload):
    group: str = None
    id: str = None


class GetSettingsResponseUiSidebarNavOrder(ResponsePayload):
    learnResearch: list[str] = None
    start: list[str] = None


class GetSettingsResponseUi(ResponsePayload):
    chat_response_timeout: int = None
    content_font_scale: int
    content_line_spacing: str
    default_knowledge_base: str = None
    enabled_optional_tools: list[str] = None
    language: str = None
    prose_font: str = None
    response_language: str = None
    sidebar_description: str = None
    sidebar_nav_order: GetSettingsResponseUiSidebarNavOrder = None
    system_dark_theme: str = None
    system_light_theme: str = None
    theme: str = None
    voice_autoplay: bool = None
    voice_math_speak: bool = None


class GetSettingsResponse(ResponsePayload):
    catalog: GetSettingsResponseCatalog = None
    connection_targets: list[GetSettingsResponseConnectionTargetsItem] = None
    providers: GetSettingsResponseProviders = None
    task_kinds: list[GetSettingsResponseTaskKindsItem] = None
    ui: GetSettingsResponseUi


class GetChatAttachmentSettingsResponseEffective(ResponsePayload):
    max_chars_per_doc: int
    max_file_bytes: int
    max_total_bytes: int
    ws_max_size: int


class GetChatAttachmentSettingsResponseSettings(ResponsePayload):
    max_chars_per_doc: int
    max_file_mb: int


class GetChatAttachmentSettingsResponse(ResponsePayload):
    effective: GetChatAttachmentSettingsResponseEffective
    restart_required_for_larger_uploads: bool
    settings: GetChatAttachmentSettingsResponseSettings


class GetChatStarterSettingsResponseSettings(ResponsePayload):
    ask_hint_enabled: bool
    chat_followup_auto_enqueue_fsrs: bool
    trace_count: int
    version: int


class GetChatStarterSettingsResponse(ResponsePayload):
    settings: GetChatStarterSettingsResponseSettings


UpdateChatStarterSettingsResponse = GetChatStarterSettingsResponse


UpdateChatAttachmentSettingsResponse = GetChatAttachmentSettingsResponse


class UpdateThemeResponse(ResponsePayload):
    theme: Literal["system", "light", "dark"]


class UpdateLanguageResponse(ResponsePayload):
    language: Literal["en", "zh"]


class UpdateVoiceAutoplayResponse(ResponsePayload):
    voice_autoplay: bool


class UpdateDefaultKnowledgeBaseResponse(ResponsePayload):
    default_knowledge_base: str


class UpdateVoiceMathSpeakResponse(ResponsePayload):
    voice_math_speak: bool


class UpdateChatResponseTimeoutResponse(ResponsePayload):
    chat_response_timeout: int


GetPageCustomizationResponse = PageCustomization


UpdateChatPageCustomizationResponse = PageCustomization


UpdateLearningPageCustomizationResponse = PageCustomization


class UpdateUiSettingsResponse(ResponsePayload):
    content_font_scale: int
    content_line_spacing: str
    enabled_optional_tools: list[str] = None


class GetThemesResponseThemesItem(ResponsePayload):
    id: str
    name: str


class GetThemesResponse(ResponsePayload):
    themes: list[GetThemesResponseThemesItem]


class UpdateSidebarDescriptionResponse(ResponsePayload):
    description: str


class SidebarNavOrder(ResponsePayload):
    learnResearch: list[str]
    start: list[str]


class UpdateSidebarNavOrderResponse(ResponsePayload):
    nav_order: SidebarNavOrder


class UpdateEnabledToolsResponse(ResponsePayload):
    enabled_optional_tools: list[str]


class UpdateCatalogResponseCatalogServicesLlmProfilesItem(ResponsePayload):
    api_format: str | None = None
    api_key: str | list[str] | None = None
    api_version: str | None = None
    base_url: str | None = None
    binding: str | None = None
    id: str | None = None
    name: str | None = None
    wire_api: str | None = None


class UpdateCatalogResponseCatalogServicesLlm(ResponsePayload):
    active_model_id: str = None
    active_profile_id: str = None
    profiles: list[UpdateCatalogResponseCatalogServicesLlmProfilesItem] = None

    @model_validator(mode="before")
    @classmethod
    def _omit_null_active_ids(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {
                k: v
                for k, v in data.items()
                if not (k in {"active_model_id", "active_profile_id"} and v is None)
            }
        return data


class UpdateCatalogResponseCatalogServices(ResponsePayload):
    embedding: GetSettingsResponseCatalogServicesEmbedding = None
    llm: UpdateCatalogResponseCatalogServicesLlm = None


class UpdateCatalogResponseCatalog(ResponsePayload):
    services: UpdateCatalogResponseCatalogServices = None
    version: int = None


class UpdateCatalogResponse(ResponsePayload):
    catalog: UpdateCatalogResponseCatalog = None


class ApplyRegistryEditResponse(ResponsePayload):
    catalog: UpdateCatalogResponseCatalog = None


class ApplyCatalogServiceResponse(ResponsePayload):
    message: str


ApplyCatalogResponse = ApplyCatalogServiceResponse


class TestProviderConnectionResponseCapabilitiesItem(ResponsePayload):
    category: str = None
    evidence: str


class TestProviderConnectionResponse(ResponsePayload):
    capabilities: list[TestProviderConnectionResponseCapabilitiesItem] | None = None
    http_status: int | None = None
    status: str
    warning: str | None = None


class FetchModelsFromProviderResponse(ResponsePayload):
    models: list[GetThemesResponseThemesItem]


class AutoDetectProviderForKeyResponse(ResponsePayload):
    base_url: str = None
    detected: bool
    method: str
    models: list[str] = None
    needs_provider_choice: bool
    probe_status: str
    provider_id: str | None
    verified: bool


class GetLiveProviderCatalogEndpointResponse(ResponsePayload):
    cached: bool
    source: str = None
    stale: bool = None
    updated_at: int = None


class ResolveModelCapabilitiesResponse(ResponsePayload):
    binding: str
    defaults: dict[str, bool]
    model: str


class GetMineruSettingsResponseLocalCli(ResponsePayload):
    command: str = None
    found: bool
    path: str = None
    source: str


class GetMineruSettingsResponse(ResponsePayload):
    api_token_set: bool
    local_cli: GetMineruSettingsResponseLocalCli


UpdateMineruSettingsResponse = GetMineruSettingsResponse


class GetDocumentParsingSettingsResponseAvailableEnginesItem(ResponsePayload):
    available: bool


class GetDocumentParsingSettingsResponseDocling(ResponsePayload):
    api_token_set: bool


class GetDocumentParsingSettingsResponse(ResponsePayload):
    available_engines: list[GetDocumentParsingSettingsResponseAvailableEnginesItem]
    docling: GetDocumentParsingSettingsResponseDocling
    extension_channel: Literal["lxp_v1"] | None = None
    image_caption: bool
    mineru: GetMineruSettingsResponse


UpdateDocumentParsingSettingsResponse = GetDocumentParsingSettingsResponse


class TestDocumentParsingResponse(ResponsePayload):
    message: str
    ok: bool = None


TestDoclingRemoteConnectionResponse = ApplyCatalogServiceResponse


TestTikaRemoteConnectionResponse = ApplyCatalogServiceResponse


class StartDocumentParsingInstallResponse(ResponsePayload):
    message: str
    ok: bool


class StartDocumentParsingModelDownloadResponse(ResponsePayload):
    message: str = None
    ok: bool


class DocumentParsingJobStatusResponse(ResponsePayload):
    next_cursor: int


CancelDocumentParsingJobResponse = StartDocumentParsingInstallResponse


StartMineruModelsDownloadResponse = StartDocumentParsingModelDownloadResponse


MineruModelsDownloadStatusResponse = DocumentParsingJobStatusResponse


CancelMineruModelsDownloadResponse = StartDocumentParsingInstallResponse


TestMineruConnectionResponse = StartDocumentParsingInstallResponse


class GetNetworkSettingsResponseAuth(ResponsePayload):
    cookie_samesite: str
    cookie_secure: bool
    cross_site_cookie_ready: bool
    enabled: bool


class GetNetworkSettingsResponseEffective(ResponsePayload):
    allow_remote_http_origins: bool
    api_base_source: str
    backend_url: str
    browser_api_base: str
    cors_mode: str
    cors_origins: list[str]
    frontend_url: str
    ssrf_allow_proxy_fake_ip: bool = False
    ssrf_lan_whitelist: list[str] = []


class GetNetworkSettingsResponseSettings(ResponsePayload):
    backend_port: int
    cors_origins: list[str]
    frontend_port: int
    public_api_base: str
    ssrf_allow_proxy_fake_ip: bool = False
    ssrf_lan_whitelist: list[str] = []


class GetNetworkSettingsResponse(ResponsePayload):
    auth: GetNetworkSettingsResponseAuth
    effective: GetNetworkSettingsResponseEffective
    restart_required: bool
    settings: GetNetworkSettingsResponseSettings


class DetectLocalProxiesResponse(ResponsePayload):
    checked_at: str
    scope: str
    status: str


class GatewayStatusResponse(ResponsePayload):
    local_proxy_url: str = None
    mode: str = None
    needs_setup: bool = None
    onboarding: str = None
    revision: str = None
    smart_domestic_direct: bool = None


class ChangeGatewayResponse(ResponsePayload):
    local_proxy_url: str = None
    mode: str = None
    onboarding: str = None
    revision: str = None
    smart_domestic_direct: bool = None


UpdateNetworkSettingsResponse = GetNetworkSettingsResponse


class GetSettingsReadinessResponseNoticesItem(ResponsePayload):
    code: str
    row_id: str
    section: str
    severity: Literal["warning"] | Literal["blocker"] | Literal["suggestion"] | None


class GetSettingsReadinessResponseRowsItem(ResponsePayload):
    available: bool
    configured: bool
    detail_code: str
    enabled: bool
    id: str
    label: str
    required: bool
    section: str
    state: (
        Literal["unavailable"]
        | Literal["enabled_verified"]
        | Literal["available_disabled"]
        | Literal["misconfigured"]
        | Literal["not_selected"]
    )
    verified: bool


class GetSettingsReadinessResponse(ResponsePayload):
    notices: list[GetSettingsReadinessResponseNoticesItem]
    ok: bool
    rows: list[GetSettingsReadinessResponseRowsItem]
    schema_version: Literal["deeptutor.settings-readiness/v2"]


CancelServiceTestResponse = ApplyCatalogServiceResponse


class PostBetaTelemetryEventResponseEvent(ResponsePayload):
    elapsed_ms: int | None
    event_name: str
    id: int
    occurred_at: int | float
    status_code: str | None


class PostBetaTelemetryEventResponse(ResponsePayload):
    event: PostBetaTelemetryEventResponseEvent
    ok: bool


class ExportBetaTelemetryHealthResponseEnvironment(ResponsePayload):
    active_provider: str
    app_version: str
    first_active_date_utc: str | None
    install_age_days: int
    os: str
    python_minor: str
    ui_language: Literal["zh"] | Literal["en"]


class ExportBetaTelemetryHealthResponseFunnelMilestones(ResponsePayload):
    d0_activated: bool = None
    first_card_created: bool
    first_grounded_qa_completed: bool = None
    first_material_imported: bool
    first_review_completed: bool
    grounded_qa_turns: int = None
    key_verified: bool
    launched: bool
    ollama_local_verified: bool = None
    onboarding_selected: bool
    pocket_synced: bool
    sample_pack_installed: bool
    seconds_to_first_review: int | float | None
    seconds_to_key_verified: int | float | None
    seconds_to_sample_pack: int | float | None


class ExportBetaTelemetryHealthResponseM4QualityMetrics(ResponsePayload):
    avg_turn_llm_calls: int | float | None
    estimated_monthly_cost_cny: int | float | None
    formula_self_healed_pages: int
    p50_ttft_ms: int | float | None
    socratic_sessions_completed: int


class ExportBetaTelemetryHealthResponsePrivacyAttestation(ResponsePayload):
    contains_api_keys: bool
    contains_chat_content: bool
    contains_document_content: bool
    contains_filenames: bool
    network_auto_upload: bool


class ExportBetaTelemetryHealthResponseRecentEventsItemMeta(ResponsePayload):
    all_in_one_bound: bool = None
    cards_reviewed: int | float = None
    due_count: int | float = None
    estimated_cost_cny_cents: int | float = None
    labs_enabled: bool = None
    mode: Literal["sample"] | Literal["byok"] | Literal["local_ollama"] = None
    pack_id: (
        Literal["stem_math"]
        | Literal["humanities_reading"]
        | Literal["exam_cert"]
        | Literal["calculus_core"]
        | Literal["linear_algebra_eigen"]
        | Literal["probability_traps"]
        | Literal["cs408_os_net"]
        | Literal["humanities_critical_arg"]
        | Literal["remote"]
    ) = None
    provider: (
        Literal["none"]
        | Literal["custom"]
        | Literal["groq"]
        | Literal["modelscope"]
        | Literal["siliconflow-global"]
        | Literal["siliconflow"]
        | Literal["zhipu"]
        | Literal["dashscope"]
        | Literal["deepseek"]
        | Literal["moonshot"]
        | Literal["volcengine"]
        | Literal["anthropic"]
        | Literal["openrouter"]
        | Literal["openai"]
        | Literal["gemini"]
        | Literal["ollama"]
        | Literal["lm_studio"]
    ) = None
    study_style: Literal["partner"] | Literal["pure"] = None
    surface: (
        Literal["mastery"]
        | Literal["chat"]
        | Literal["reading"]
        | Literal["settings"]
        | Literal["practice"]
        | Literal["partners"]
        | Literal["pocket"]
    ) = None
    sync_direction: Literal["push"] | Literal["pull"] | Literal["test"] | Literal["pair"] = None
    ttft_ms: int | float = None
    turn_llm_calls: int | float = None
    ui_language: Literal["zh"] | Literal["en"] = None


class ExportBetaTelemetryHealthResponseRecentEventsItem(ResponsePayload):
    day_offset: int
    elapsed_ms: int | float | None
    event_name: str
    meta: ExportBetaTelemetryHealthResponseRecentEventsItemMeta
    status_code: str | None
    utc_hour: str


class ExportBetaTelemetryHealthResponseRetentionSummary(ResponsePayload):
    active_days_count: int
    day_buckets_hit: list[str]
    retained_d14: bool
    retained_d7: bool
    total_events: int


class ExportBetaTelemetryHealthResponse(ResponsePayload):
    environment: ExportBetaTelemetryHealthResponseEnvironment
    event_counts: dict[str, int | float]
    funnel_milestones: ExportBetaTelemetryHealthResponseFunnelMilestones
    generated_at_utc: str
    m4_quality_metrics: ExportBetaTelemetryHealthResponseM4QualityMetrics = None
    privacy_attestation: ExportBetaTelemetryHealthResponsePrivacyAttestation
    recent_events: list[ExportBetaTelemetryHealthResponseRecentEventsItem]
    retention_summary: ExportBetaTelemetryHealthResponseRetentionSummary
    schema_version: str


class DeleteBetaTelemetryResponse(ResponsePayload):
    deleted: int
    ok: bool


class LocalRuntimeModelSnapshot(ResponsePayload):
    name: str
    runtime: Literal["ollama", "lmstudio"]
    slots: list[str]
    size_bytes: int
    parameter_size: str
    quantization: str
    effective_num_ctx: int
    model_max_ctx: int
    embedding_dimension: int | None
    loaded_in_vram: bool
    verified_16k: bool = None
    low_context_warning: bool
    ctx_upgrade_hint: str


class LocalRuntimeSnapshot(ResponsePayload):
    id: Literal["ollama", "lmstudio"]
    label: str
    base_url: str
    binding: str = None
    reachable: bool
    models: list[LocalRuntimeModelSnapshot]


class ProbeLocalModelRuntimesResponseRecommended(ResponsePayload):
    chat_model: str
    embed_model: str
    vision_model: str
    base_url: str
    binding: str
    ctx_upgrade_hint: str
    effective_num_ctx: int
    embed_dimension: int | None
    label: str
    low_context_warning: bool
    runtime: str
    verified_16k: bool


class ProbeLocalModelRuntimesResponseStepsItem(ResponsePayload):
    detail: str
    id: str
    status: str
    title: str


class SilentLocalDiscoveryRuntimeItem(ResponsePayload):
    id: Literal["ollama", "lmstudio", "jan"]
    label: str
    base_url: str
    binding: str
    reachable: bool
    models: list[str]


class SilentLocalDiscoveryResponse(ResponsePayload):
    probed: bool
    cached: bool
    detected_any: bool
    probed_at_ms: int
    runtimes: list[SilentLocalDiscoveryRuntimeItem]
    recommended_runtime: str = ""
    recommended_model: str = ""
    recommended_base_url: str = ""
    recommended_binding: str = ""


class ProbeLocalModelRuntimesResponse(ResponsePayload):
    detected_any: bool
    runtimes: list[LocalRuntimeSnapshot]
    extra_runtimes: list[SilentLocalDiscoveryRuntimeItem] | None = None
    recommended: ProbeLocalModelRuntimesResponseRecommended
    runtime_state: str
    steps: list[ProbeLocalModelRuntimesResponseStepsItem]


class ListServerFoldersResponseFoldersItem(ResponsePayload):
    name: str
    path: str


class ListServerFoldersResponse(ResponsePayload):
    folders: list[ListServerFoldersResponseFoldersItem]
    name: str
    parent: str | None
    path: str
    roots: list[ListServerFoldersResponseFoldersItem]
    truncated: bool


class PreviewKnowledgeMoveResponseAssignmentsItem(ResponsePayload):
    display_name: str
    workspace_id: str


class PreviewKnowledgeMoveResponse(ResponsePayload):
    assignments: list[PreviewKnowledgeMoveResponseAssignmentsItem]
    blockers: list[str]
    bytes: int | float
    cleanup_path: str = None
    files: int | float
    name: str
    source_id: str
    source_workspace_id: str
    status: str = None
    target_id: str
    target_workspace_id: str


MoveKnowledgeBaseResponse = PreviewKnowledgeMoveResponse


class DiscoverWorkspaceDataResponseFeaturesItem(ResponsePayload):
    bytes: int | float
    error: str
    feature: str
    files: int | float
    label: str
    path: str
    sessions: int | float = None


class DiscoverWorkspaceDataResponseHistoricalItem(ResponsePayload):
    path: str


class DiscoverWorkspaceDataResponse(ResponsePayload):
    features: list[DiscoverWorkspaceDataResponseFeaturesItem]
    historical: list[DiscoverWorkspaceDataResponseHistoricalItem]
    session_backend: str


class PreviewWorkspaceDataResponse(ResponsePayload):
    blockers: list[str]
    bytes: int | float
    dependencies: list[str]
    features: list[str]
    files: int | float
    sessions: int | float


class WorkspaceDataOperationsResponseOperationsItem(ResponsePayload):
    created_at: str
    download_url: str = None
    error: str = None
    id: str
    recovery_path: str = None
    status: str


class WorkspaceDataOperationsResponse(ResponsePayload):
    operations: list[WorkspaceDataOperationsResponseOperationsItem]


RecoverWorkspaceMigrationResponse = WorkspaceDataOperationsResponseOperationsItem


class ListWorkspacesResponseMigrationOption1(ResponsePayload):
    id: str


class ListWorkspacesResponseWorkspacesItemResources(ResponsePayload):
    knowledge_bases: list[str] | None
    mcp: list[str] | None
    skills: list[str] | None


class ListWorkspacesResponseWorkspacesItem(ResponsePayload):
    archived: bool
    created_at: str
    display_name: str
    error: str
    follows_root: bool
    instructions: str = None
    kind: Literal["system"] | Literal["general"] | Literal["workspace"]
    path: str
    resources: ListWorkspacesResponseWorkspacesItemResources = None
    status: Literal["ready"] | Literal["invalid"]
    workspace_id: str


class ListWorkspacesResponse(ResponsePayload):
    migration: ListWorkspacesResponseMigrationOption1 | None = None
    root: str = None
    workspaces: list[ListWorkspacesResponseWorkspacesItem]


class MigrateWorkspaceRootResponseMigration(ResponsePayload):
    host: str = None
    id: str = None
    pid: int = None


class MigrateWorkspaceRootResponseWorkspacesItem(ResponsePayload):
    archived: bool = None
    created_at: str = None
    display_name: str = None
    error: str = None
    follows_root: bool = None
    instructions: str = None
    kind: str = None
    path: str = None
    status: str = None
    workspace_id: str = None


class MigrateWorkspaceRootResponse(ResponsePayload):
    migration: MigrateWorkspaceRootResponseMigration = None
    root: str = None
    workspaces: list[MigrateWorkspaceRootResponseWorkspacesItem] = None


class MigrateRegisteredWorkspaceResponseMigrationOption1(ResponsePayload):
    host: str = None
    id: str
    pid: int = None


class MigrateRegisteredWorkspaceResponse(ResponsePayload):
    migration: MigrateRegisteredWorkspaceResponseMigrationOption1 | None = None
    root: str
    workspaces: list[ListWorkspacesResponseWorkspacesItem]


class SystemWorkspaceSnapshotResponse(ResponsePayload):
    generated_at: str = None
    read_only_snapshot: bool = None


class WorkspaceResourceUsageResponseWorkspacesItem(ResponsePayload):
    display_name: str


class WorkspaceResourceUsageResponse(ResponsePayload):
    workspaces: list[WorkspaceResourceUsageResponseWorkspacesItem]


class WorkspaceResourceCatalogResponseKnowledgeBasesItem(ResponsePayload):
    assigned: bool
    available: bool = None
    embedding_signature: str = None
    id: str
    name: str
    needs_admin_reindex: bool = None
    provenance_label: str
    read_only: bool
    source: str
    workspace_id: str


class WorkspaceResourceCatalogResponse(ResponsePayload):
    knowledge_bases: list[WorkspaceResourceCatalogResponseKnowledgeBasesItem]


class CreateWorkspaceResponse(ResponsePayload):
    workspace: MigrateWorkspaceRootResponseWorkspacesItem = None


class UpdateRegisteredWorkspaceResponseWorkspace(ResponsePayload):
    archived: bool = None
    created_at: str = None
    display_name: str = None
    error: str
    follows_root: bool = None
    instructions: str = None
    kind: str = None
    path: str = None
    status: str = None
    workspace_id: str = None


class UpdateRegisteredWorkspaceResponse(ResponsePayload):
    workspace: UpdateRegisteredWorkspaceResponseWorkspace


class DeleteRegisteredWorkspaceResponse(ResponsePayload):
    deleted: bool = None
    files_deleted: bool = None
    workspace_id: str = None


class GetWorkspaceSettingsResponse(ResponsePayload):
    error: str


ValidateWorkspaceResponse = GetWorkspaceSettingsResponse


class UpdateWorkspaceResponse(ResponsePayload):
    display_name: str = None
    error: str = None
    is_default: bool = None
    locked: bool = None
    path: str = None
    security_level: str = None
    status: str = None
    workspace_id: str = None


class GetVideoLearningSettingsResponseInvidious(ResponsePayload):
    api_base_url: str
    public_base_url: str


class GetVideoLearningSettingsResponseYoutube(ResponsePayload):
    transcript_provider: str


class GetVideoLearningSettingsResponse(ResponsePayload):
    default_provider: str
    invidious: GetVideoLearningSettingsResponseInvidious
    version: int
    youtube: GetVideoLearningSettingsResponseYoutube


UpdateVideoLearningSettingsResponse = GetVideoLearningSettingsResponse


TestInvidiousResponse = StartDocumentParsingInstallResponse


class GetHardwareSnapshotResponseBackendsItem(ResponsePayload):
    id: str
    package_version: str | None
    status: str


class GetHardwareSnapshotResponseCache(ResponsePayload):
    age_seconds: int | float
    hit: bool


class GetHardwareSnapshotResponseCpu(ResponsePayload):
    architecture: str | None
    name: str | None


class GetHardwareSnapshotResponseDisk(ResponsePayload):
    source: str


class GetHardwareSnapshotResponseGpusItem(ResponsePayload):
    available_bytes: int | None
    backend: str
    capacity_basis: str
    driver_version: str | None
    index: int | None
    memory_kind: str
    name: str | None
    source: str
    total_bytes: int | None
    vendor: str


class GetHardwareSnapshotResponseMemory(ResponsePayload):
    capacity_basis: str
    installed_bytes: int | None
    source: str


class GetHardwareSnapshotResponsePower(ResponsePayload):
    on_battery: bool | None
    source: str


class GetHardwareSnapshotResponsePrivacy(ResponsePayload):
    configuration_changed: bool
    documents_read: bool
    local_only: bool
    network_used: bool


class GetHardwareSnapshotResponseSystem(ResponsePayload):
    architecture: str | None


class GetHardwareSnapshotResponseWarningsItem(ResponsePayload):
    code: str


class GetHardwareSnapshotResponse(ResponsePayload):
    backends: list[GetHardwareSnapshotResponseBackendsItem] = None
    cache: GetHardwareSnapshotResponseCache = None
    cpu: GetHardwareSnapshotResponseCpu = None
    disk: GetHardwareSnapshotResponseDisk = None
    gpus: list[GetHardwareSnapshotResponseGpusItem] = None
    memory: GetHardwareSnapshotResponseMemory = None
    observed_at: str = None
    power: GetHardwareSnapshotResponsePower = None
    privacy: GetHardwareSnapshotResponsePrivacy = None
    schema_version: int = None
    status: str = None
    system: GetHardwareSnapshotResponseSystem = None
    warnings: list[GetHardwareSnapshotResponseWarningsItem] = None


class GetLocalModelRecommendationsResponseCapacity(ResponsePayload):
    capacity_basis: str
    gpu_capacity_basis: str
    gpu_tolerance_used: bool
    ram_boundary_requires_confirmation: bool
    ram_capacity_bytes: int | None
    unit: str


class GetLocalModelRecommendationsResponseCurrentConfigurationEmbeddingOption1(ResponsePayload):
    batch_size: int
    dimensions: int | None
    model: str
    provider_mode: str


class GetLocalModelRecommendationsResponseCurrentConfiguration(ResponsePayload):
    configuration_changed: bool
    embedding: GetLocalModelRecommendationsResponseCurrentConfigurationEmbeddingOption1 | None
    reason: str
    status: str


class GetLocalModelRegistryResponseProfilesItemDocumentContract(ResponsePayload):
    chunking: str = None


class GetLocalModelRegistryResponseProfilesItemEvidence(ResponsePayload):
    baseline_does_not_verify_this_revision_or_device: bool
    local_validation: str
    project_baseline: str | None
    quality_validation: str


class GetLocalModelRegistryResponseProfilesItemQueryPolicy(ResponsePayload):
    change_requires: list[str]
    id: str


class GetLocalModelRegistryResponseProfilesItemResourceEstimates(ResponsePayload):
    additional_ram_bytes: int
    additional_vram_bytes: int
    disk_working_bytes: int
    excludes: list[str]
    status: str


class GetLocalModelRegistryResponseProfilesItem(ResponsePayload):
    apply_supported: bool
    batch_status: str
    document_contract: GetLocalModelRegistryResponseProfilesItemDocumentContract
    download_size_status: str
    evidence: GetLocalModelRegistryResponseProfilesItemEvidence
    index_fingerprint_status: str
    query_policy: GetLocalModelRegistryResponseProfilesItemQueryPolicy
    resource_estimates: GetLocalModelRegistryResponseProfilesItemResourceEstimates
    verified: bool


class GetLocalModelRegistryResponse(ResponsePayload):
    automatic_configuration_change: bool
    automatic_download: bool
    capacity_unit: str
    profiles: list[GetLocalModelRegistryResponseProfilesItem]
    schema_version: int


class RecommendationResourceBudget(ResponsePayload):
    status: str
    ram_reserve_bytes: int
    gpu_reserve_bytes: int | None
    disk_reserve_bytes: int
    selected_gpu_index: int | None
    selected_gpu_name: str | None
    requires_document_and_index_budget: bool


class RecommendedRetrievalProfile(GetLocalModelRegistryResponseProfilesItem):
    readiness: str
    reasons: list[str]
    resource_budget: RecommendationResourceBudget


class GetLocalModelRecommendationsResponse(ResponsePayload):
    api_cost_tier: Literal["unspecified", "free", "value", "quality"]
    preference: Literal["balanced", "speed", "quality"]
    registry_version: str
    observed_at: str | None
    hardware: GetHardwareSnapshotResponse
    recommended: RecommendedRetrievalProfile | None
    alternatives: list[RecommendedRetrievalProfile]
    api_cost_tier_affects_hardware_selection: bool
    automatic_download: bool
    capacity: GetLocalModelRecommendationsResponseCapacity
    configuration_changed: bool
    current_configuration: GetLocalModelRecommendationsResponseCurrentConfiguration = None
    current_configuration_policy: str
    recommendation_scope: str
    schema_version: int
    status: str
    warnings: list[GetHardwareSnapshotResponseWarningsItem]


class GetUpdateStatusResponseRepository(ResponsePayload):
    checked: bool
    compare_url: str
    comparison: str
    current_revision: str
    dirty: bool
    latest_revision: str


class GetUpdateStatusResponse(ResponsePayload):
    cached: bool
    check_enabled: bool
    check_error: str
    checked_at: str
    launcher_managed: bool
    repository: GetUpdateStatusResponseRepository
    update_available: bool


CheckForUpdateResponse = GetUpdateStatusResponse


UpdateCheckSettingsResponse = GetUpdateStatusResponse


class GetUpdateJobResponseOption1(ResponsePayload):
    created_at: str
    current_version: str
    error: str | None
    finished_at: str | None
    id: str
    restart_count: int | float
    started_at: str | None
    status: (
        Literal["running"]
        | Literal["failed"]
        | Literal["pending"]
        | Literal["handoff"]
        | Literal["restarting"]
        | Literal["succeeded"]
    )
    target_version: str


class GetDesktopUpdateStatusResponse(ResponsePayload):
    status: (
        Literal["idle"]
        | Literal["downloading"]
        | Literal["verifying"]
        | Literal["staging"]
        | Literal["ready_to_restart"]
        | Literal["restarting"]
        | Literal["launching"]
        | Literal["launched"]
        | Literal["failed"]
    )
    strategy: Literal[""] | Literal["runtime"] | Literal["installer"] = ""
    version: str
    installer_name: str
    downloaded_bytes: int
    total_bytes: int
    percent: int
    installer_path: str
    manifest_path: str = ""
    manifest_sha256: str = ""
    delta_manifest_path: str = ""
    delta_base_path: str = ""
    archive_sha256: str = ""
    installer_sha256: str = ""
    runtime_id: str = ""
    operation_id: str = ""
    residual_files: tuple[str, ...] = ()
    failure_cause: str = ""
    error: str
    updated_at: str


GetUpdateJobResponse = GetUpdateJobResponseOption1 | None


class GetSystemStatusResponseBackend(ResponsePayload):
    status: str
    timestamp: str


class GetSystemStatusResponseEmbeddings(ResponsePayload):
    status: str
    testable: bool


class GetSystemStatusResponseSearch(ResponsePayload):
    status: str
    testable: bool


class GetSystemStatusResponse(ResponsePayload):
    backend: GetSystemStatusResponseBackend
    embeddings: GetSystemStatusResponseEmbeddings
    llm: GetSystemStatusResponseEmbeddings
    search: GetSystemStatusResponseSearch


class GetMemoryUsageResponseProcessesItem(ResponsePayload):
    label: str


class GetMemoryUsageResponse(ResponsePayload):
    available: bool
    processes: list[GetMemoryUsageResponseProcessesItem] = None
    pressure_level: str | None = None
    commit_available_bytes: int | None = None


class GetReportResponseGroupsItemSummaryCacheReadSavingsItem(ResponsePayload):
    currency: str
    lower: str
    upper: str


class GetReportResponseGroupsItemSummaryCurrenciesItem(ResponsePayload):
    currency: str
    lower: str
    priced_calls: int | float
    upper: str


class GetReportResponseGroupsItemSummary(ResponsePayload):
    cache_read_savings: list[GetReportResponseGroupsItemSummaryCacheReadSavingsItem] | None = None
    currencies: list[GetReportResponseGroupsItemSummaryCurrenciesItem]
    estimated_usage_calls: int | float
    pending_calls: int | float
    total_calls: int | float
    total_tokens: int | float
    unknown_cost_calls: int | float


class GetReportResponseGroupsItem(ResponsePayload):
    key: str | None
    summary: GetReportResponseGroupsItemSummary


class GetReportResponseRowsItemPriceSnapshotOption1(ResponsePayload):
    connection_revision: str | None = None
    currency: str
    expires_at: int | float
    model: str
    observed_at: int | float
    price_id: str
    provider_id: str | None = None
    source: str
    source_url: str | None = None
    valid_from: int | float


class GetReportResponseRowsItem(ResponsePayload):
    call_id: str
    cost: GetReportResponseGroupsItemSummaryCacheReadSavingsItem | None
    cost_reason: str | None
    cost_state: str
    material_id: str | None
    model: str | None
    operation_id: str | None
    price_snapshot: GetReportResponseRowsItemPriceSnapshotOption1 | None
    provider_id: str | None
    reported_model: str | None = None
    selected_model: str | None = None
    session_id: str | None
    started_at: int | float
    status: str
    task_kind: str
    tokens: dict[str, int | float | None] | None
    turn_id: str | None
    usage_basis: str


class GetReportResponse(ResponsePayload):
    filters: dict[str, list[str]]
    generated_at: int | float
    groups: list[GetReportResponseGroupsItem]
    has_more: bool
    ledger_scope: str
    limit: int
    month: str
    official_charges_available: bool
    offset: int | float
    rows: list[GetReportResponseRowsItem]
    schema_version: int
    summary: GetReportResponseGroupsItemSummary
    timezone: str


class PolicyResponseBudgetOption1(ResponsePayload):
    amount: str
    currency: str
    hard_stop: bool | None = None
    threshold_percent: int | float
    timezone: str


class PolicyResponse(ResponsePayload):
    budget: PolicyResponseBudgetOption1 | None = None
    builtin_prices: list[GetReportResponseRowsItemPriceSnapshotOption1] | None = None
    prices: list[GetReportResponseRowsItemPriceSnapshotOption1]
    version: int | float


SavePriceResponse = PolicyResponse


SaveBudgetResponse = PolicyResponse


class BudgetResponse(ResponsePayload):
    account_id: str | None = None
    automatic_stop: bool | None = None
    budget: PolicyResponseBudgetOption1 | None = None
    lower: str | None = None
    month: str | None = None
    pending_calls: int | float | None = None
    status: str
    unknown_cost_calls: int | float | None = None
    upper: str | None = None
    version: int | float


class GetForecastResponseBalanceOption1(ResponsePayload):
    amount: str
    currency: str
    expires_at: int | float
    observed_at: int | float
    source: str


class GetForecastResponseDefaultTargetOption1(ResponsePayload):
    field_model_id: str = Field(alias="model_id")
    profile_id: str


class GetForecastResponseEffectivePlan(ResponsePayload):
    capability: str
    confirmed_at: int | float | None = None
    currency: str
    funding_source: str
    material_id: str
    field_model_id: str | None = Field(default=None, alias="model_id")
    profile_id: str | None = None
    route_revision: str | None = None
    tasks_per_hour_max: str
    tasks_per_hour_min: str


class GetForecastResponseEstimateOption1(ResponsePayload):
    currency: str
    hourly_cost_lower: str
    hourly_cost_upper: str
    hours_lower: str
    hours_upper: str


class GetForecastResponsePaceAssumption(ResponsePayload):
    source: Literal["preset"]
    tasks_per_hour_max: str
    tasks_per_hour_min: str


class GetForecastResponsePolicy(ResponsePayload):
    plan: GetForecastResponseEffectivePlan | None
    version: int | float


class GetForecastResponseRemainingFundsOption1(ResponsePayload):
    lower: str
    priced_calls_since_observation: int | float
    spending_lower: str
    spending_upper: str
    upper: str


class GetForecastResponseSampleOption1(ResponsePayload):
    completed_tasks: int
    confidence: str | None = None
    cost_lower: str | None
    cost_upper: str | None
    failed_or_cancelled_tasks: int
    failed_or_interrupted_calls: int
    minimum_required: int | float


class GetForecastResponseTargetsItem(ResponsePayload):
    model: str
    field_model_id: str = Field(alias="model_id")
    name: str
    profile_id: str
    profile_name: str


class GetForecastResponse(ResponsePayload):
    account_id: str | None = None
    balance: GetForecastResponseBalanceOption1 | None = None
    capabilities: list[str]
    context_revision: str
    current_price: GetReportResponseRowsItemPriceSnapshotOption1 | None = None
    default_target: GetForecastResponseDefaultTargetOption1 | None = None
    effective_plan: GetForecastResponseEffectivePlan | None = None
    estimate: GetForecastResponseEstimateOption1 | None = None
    generated_at: int | float
    legacy_calls_excluded: int | float | None = None
    lookback_days: int | float
    minimum_samples: int | float
    pace_assumption: GetForecastResponsePaceAssumption | None = None
    policy: GetForecastResponsePolicy
    reasons: list[str]
    remaining_funds: GetForecastResponseRemainingFundsOption1 | None = None
    sample: GetForecastResponseSampleOption1 | None = None
    schema_version: Literal[1]
    status: str
    targets: list[GetForecastResponseTargetsItem]
    valid_until: int | float


SavePlanResponse = GetForecastResponsePolicy


class ListBackupsResponse(ResponsePayload):
    directory: str
    time_machine: dict[str, Any] | None = None


class ExportBackupResponseCountsDatabasesUserSettingsBetaFunnelTelemetrySqlite3(ResponsePayload):
    beta_funnel_events: int = None


class ExportBackupResponseCountsDatabases(ResponsePayload):
    field_user_settings_beta_funnel_telemetry_sqlite3: ExportBackupResponseCountsDatabasesUserSettingsBetaFunnelTelemetrySqlite3 = Field(
        default=None, alias="user/settings/beta_funnel_telemetry.sqlite3"
    )


class ExportBackupResponseCounts(ResponsePayload):
    databases: ExportBackupResponseCountsDatabases = None


class ExportBackupResponse(ResponsePayload):
    counts: ExportBackupResponseCounts = None
    file: str
    files: int | float
    learning_counts: dict[str, int | float]
    no_secrets: bool
    redacted: list[str]
    size_bytes: int | float
    total_bytes: int | float


class VerifyBackupResponse(ResponsePayload):
    detail: str = None
    file: str
    lines: list[str]
    ok: bool
    problems: list[str]
    skipped: list[str] = None


class RestoreBackupResponseVerificationOption1(ResponsePayload):
    source_version: str = None
    verified_databases: int | float
    verified_files: int | float


class RestoreBackupResponse(ResponsePayload):
    detail: str = None
    file: str
    lines: list[str]
    ok: bool
    problems: list[str]
    restored_to: str | None
    skipped: list[str] = None
    verification: RestoreBackupResponseVerificationOption1 | None = None


class OnboardingReadinessResponseBeginnerCloudProvidersItem(ResponsePayload):
    badge_en: str = ""
    badge_zh: str = ""
    base_url: str
    binding: str
    channel_priority: int = 50
    cn_direct: bool = False
    cost_hint_en: str
    cost_hint_zh: str
    free_tier: bool = True
    id: str
    model_url: str = ""
    name_en: str
    name_zh: str
    oauth_pkce_supported: bool = False
    portal_url: str
    pricing_url: str = None
    quota_summary_en: str = ""
    quota_summary_zh: str = ""
    recommended_model: str
    region: Literal["domestic"] | Literal["international"]
    requires_credit_card: bool = False
    setup_minutes: int = 2
    sources_verified_on: str = None
    tier_kind: (
        Literal["permanent_free_model"] | Literal["starter_credits"] | Literal["low_cost_paid"]
    )


class OnboardingReadinessResponseHostedTrial(ResponsePayload):
    available: bool
    field_model_label: str = Field(alias="model_label")
    provider_label: str
    quota_limit: int


class OnboardingReadinessResponseLanesItem(ResponsePayload):
    id: str
    ready_now: bool = None
    requires_api_key: bool
    requires_provider_choice: bool = None


class OnboardingReadinessResponseLocalAiHardware(ResponsePayload):
    cpu_cores: int
    disk_available_bytes: int | None = None
    disk_sufficient: bool = None
    estimated_download_bytes: int | float = None
    gpu_vram_gb: int | float
    has_discrete_gpu: bool
    memory_basis: Literal["system"] | Literal["apple_unified_70pct"] | Literal["dedicated"] = None
    ollama_download_url: str
    pull_command: str
    ram_gb: int | float
    ram_observed: bool
    recommended_model: str
    summary_en: str
    summary_zh: str
    tier: str


class OnboardingReadinessResponseLocalAi(ResponsePayload):
    hardware: OnboardingReadinessResponseLocalAiHardware
    ready_base_url: str
    ready_for_one_click: bool
    ready_model: str
    ready_runtime: str
    runtime_state: (
        Literal["not_installed"]
        | Literal["installed_stopped"]
        | Literal["running_empty"]
        | Literal["running_ready"]
        | None
    ) = None
    verified_16k: bool = None


class OnboardingReadinessResponseZeroKeyCapabilitiesItem(ResponsePayload):
    desc_en: str = None
    desc_zh: str = None
    href: str
    id: str
    title_en: str
    title_zh: str


class LearningProfileSummary(ResponsePayload):
    initialized: bool = False
    cognitive_band: CognitiveBand = "undergrad_exam"
    sub_band: CognitiveSubBand = "default"
    ui_surface_preset: UiSurfacePreset = "exam_prep"
    show_all_pro_tools: bool = False
    focus_spoiler_lock: bool = False
    auto_adapt_mastery: bool = True
    preferred_name: str = ""
    use_name_in_tutor: bool = True
    study_goal: str = ""
    local_avatar: str = ""
    source_scope: Literal["account", "workspace", "default"] = "default"
    has_workspace_override: bool = False


class LearningProfileResponse(ResponsePayload):
    scope: Literal["account", "workspace", "effective"] = "effective"
    account: UnifiedLearningProfile
    workspace: WorkspaceLearningOverride
    effective: EffectiveLearningProfile


class OnboardingReadinessResponse(ResponsePayload):
    beginner_cloud_providers: list[OnboardingReadinessResponseBeginnerCloudProvidersItem] = None
    cognitive_profile: LearningProfileSummary | None = None
    hosted_trial: OnboardingReadinessResponseHostedTrial = None
    lanes: list[OnboardingReadinessResponseLanesItem]
    llm_configured: bool
    local_ai: OnboardingReadinessResponseLocalAi
    sample_packs: list[str]
    zero_key_capabilities: list[OnboardingReadinessResponseZeroKeyCapabilitiesItem]
    zero_key_ready: bool


class ActivateHostedTrialResponse(ResponsePayload):
    model: str
    ok: bool
    provider_label: str
    quota_limit: int | float


class OnboardingSmartPasteResponse(ResponsePayload):
    base_url: str
    confidence: str
    detected: bool
    extracted_key: str
    hint_en: str
    hint_zh: str
    masked_key: str
    provider_id: str
    recommended_model: str
    requires_confirmation: bool = None
    url_only_detected: bool = None


class OnboardingTranslateErrorResponse(ResponsePayload):
    action: str
    category: str
    title: str


class OnboardingWebAiStageReplyResponse(ResponsePayload):
    staged_count: int
    unparsed_count: int = None
    unparsed_lines: list[str] = None


class GetParserPluginsResponsePluginsItem(ResponsePayload):
    best_for: str
    detected_module: str
    estimated_size_mb: int | float
    id: str
    installed: bool
    name: str
    required: bool
    version: str


class GetParserPluginsResponse(ResponsePayload):
    active_fallback_chain: list[str]
    colqwen_visual_ready: bool
    high_precision_ocr_ready: bool
    installed_ids: list[str]
    plugins: list[GetParserPluginsResponsePluginsItem]
    synergy_id: str


class PostDoctorSelfHealResponseCloudRerankHealth(ResponsePayload):
    state: str


class PostDoctorSelfHealResponseSqlite(ResponsePayload):
    healthy: bool
    journal_mode: str
    quick_check: str


class PostDoctorSelfHealResponse(ResponsePayload):
    cloud_rerank_health: PostDoctorSelfHealResponseCloudRerankHealth
    healed_actions: list[str]
    overall_status: str
    parser_plugins_installed: list[str]
    field_schema: str = Field(alias="schema")
    sqlite: PostDoctorSelfHealResponseSqlite
    synergy_id: str
    timestamp_utc: str
    zero_pii_verified: bool


GuidancePolicyMode = Literal["direct_walkthrough", "guided_flexible", "strict_lock"]


class GuidancePolicySettings(ResponsePayload):
    chat_default_mode: GuidancePolicyMode = "direct_walkthrough"
    practice_default_mode: GuidancePolicyMode = "guided_flexible"
    strict_lock_enabled: bool = False
    strict_lock_has_pin: bool = False
    pin_locked_until: float | None = None
    updated_at: float = 0.0


class GuidancePolicyUpdateRequest(ResponsePayload):
    model_config = ConfigDict(extra="forbid")
    chat_default_mode: GuidancePolicyMode | None = None
    practice_default_mode: GuidancePolicyMode | None = None
    strict_lock_enabled: bool | None = None
    current_pin: str | None = None
    new_pin: str | None = None
    clear_pin: bool = False


class GuidancePolicyActiveGuardrails(ResponsePayload):
    spoiler_firewall_v2: bool
    anti_offloading_v2: bool
    worked_example_button_visible: bool


class GuidancePolicyUpdateResponse(ResponsePayload):
    policy: GuidancePolicySettings
    updated_at: str
    active_guardrails: GuidancePolicyActiveGuardrails


class GuidancePolicyPinErrorDetail(ResponsePayload):
    error_code: Literal[
        "GUIDANCE_PIN_REQUIRED",
        "GUIDANCE_PIN_INVALID",
        "GUIDANCE_PIN_INVALID_FORMAT",
        "GUIDANCE_PIN_LOCKED_COOLDOWN",
    ]
    message_zh: str
    retry_after_seconds: int = 0


class GuidancePolicyPinError(ResponsePayload):
    detail: GuidancePolicyPinErrorDetail


class OpenRouterOAuthStartResponse(ResponsePayload):
    authorize_url: str
    state: str
    callback_url: str
    expires_in_seconds: int


class OpenRouterOAuthCompleteResponse(ResponsePayload):
    ok: bool
    provider_id: Literal["openrouter"]
    model_id: str


class OpenRouterOAuthStatusResponse(ResponsePayload):
    status: Literal["pending", "completed", "expired", "error"]
    provider_id: Literal["openrouter"] | None = None
    model_id: str | None = None
    error_code: str | None = None
