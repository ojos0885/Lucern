import type {
  NormBbox01,
  PdfPreciseAnchor,
  PdfPreciseAnchorSourceKind,
} from "@/shared/reading/pdf-precise-anchor";

export type WikiPageKind =
  | "index"
  | "log"
  | "errors_index"
  | "subject_kc"
  | "book_root"
  | "book_section";

export type WikiLintStatus =
  | "clean"
  | "needs_review"
  | "contradiction_warning"
  | "broken_link";

export type WikiLintRuleCode =
  | "fsrs_decay_pitfall"
  | "contradiction_detected"
  | "cross_subject_elevation"
  | "orphan_or_broken_link";

export type WikiLintFindingStatus =
  | "open"
  | "acknowledged"
  | "resolved"
  | "dismissed";

export interface WikiTreePageNode {
  page_key: string;
  page_kind: WikiPageKind | string;
  title: string;
  subject_id: string;
  atlas_kc_id: string;
  material_id: string;
  section_key: string;
  level?: number;
  locator_from?: number | null;
  locator_to?: number | null;
  compiled_rev: number;
  lint_status: WikiLintStatus | string;
  is_dirty: boolean;
  open_lint_count: number;
  pending_review_count: number;
  mastery_tier_readonly: string;
  m_live_readonly: number | null;
  retrievability_readonly: number | null;
  updated_at: number | null;
}

export interface WikiTreeSubjectNode {
  subject_id: string;
  title: string;
  kc_count: number;
  compiled_count: number;
  stale_count: number;
  open_lint_count: number;
  pages: WikiTreePageNode[];
}

export interface WikiTreeBookNode {
  material_id: string;
  title: string;
  book_root_key: string;
  section_count: number;
  open_lint_count: number;
  sections: WikiTreePageNode[];
}

export interface WikiTreeResponse {
  subjects: WikiTreeSubjectNode[];
  books: WikiTreeBookNode[];
  special_pages: WikiTreePageNode[];
  stale_count: number;
  open_lint_count: number;
}

export interface WikiPageMeta {
  page_key: string;
  page_kind: WikiPageKind | string;
  title: string;
  subject_id: string;
  atlas_kc_id: string;
  material_id: string;
  section_key: string;
  rel_path: string;
  compiled_rev: number;
  compiled_hash: string;
  user_section_hash: string;
  lint_status: WikiLintStatus | string;
  is_dirty: boolean;
  aliases: string[];
  tags: string[];
  last_compiled_at: number | null;
  updated_at: number | null;
}

export interface WikiPageBlock {
  block_id: string;
  title: string;
  markdown: string;
  readonly: boolean;
}

export interface WikiRevisionItem {
  revision_id: string;
  page_key: string;
  base_compiled_rev: number;
  author_kind:
    | "deterministic"
    | "llm_refine"
    | "user_edit"
    | "obsidian_import"
    | "rollback"
    | string;
  status: "applied" | "pending_review" | "rejected" | "superseded" | string;
  compiled_md: string;
  user_section_md: string;
  diff_summary: string;
  model_id: string;
  safety_checked: boolean;
  created_at: number;
  decided_at: number | null;
}

export interface WikiHonestMasteryReadonly {
  epistemic_tier: string;
  m_live: number | null;
  retrievability: number | null;
  verified_attempts: number;
  fsrs_consecutive_lapses: number;
  readonly_notice: string;
}

export interface WikiLintFindingItem {
  finding_id: string;
  page_key: string;
  atlas_kc_id: string;
  rule_code: WikiLintRuleCode | string;
  severity: "info" | "warning" | "critical" | string;
  status: WikiLintFindingStatus | string;
  summary: string;
  payload: Record<string, unknown>;
  dedup_key: string;
  created_at: number;
  updated_at: number;
}

export interface WikiPageDetailResponse {
  page_meta: WikiPageMeta;
  blocks: WikiPageBlock[];
  compiled_md: string;
  user_section_md: string;
  user_section_hash: string;
  anchors: PdfPreciseAnchor[];
  pending_revisions: WikiRevisionItem[];
  recent_revisions: WikiRevisionItem[];
  lint_findings: WikiLintFindingItem[];
  honest_mastery: WikiHonestMasteryReadonly;
}

export interface WikiCompileRequest {
  mode: "deterministic" | "llm_refine";
}

export interface WikiCompileResponse {
  page_key: string;
  mode: "deterministic" | "llm_refine";
  status: string;
  compiled_rev: number;
  compiled_hash: string;
  revision_id: string;
  job_id: string;
  message: string;
}

export interface WikiUserSectionUpdateRequest {
  markdown: string;
  expected_user_hash: string;
}

export interface WikiUserSectionUpdateResponse {
  page_key: string;
  user_section_md: string;
  user_section_hash: string;
  revision_id: string;
  updated_at: number;
}

export interface WikiRevisionDecisionRequest {
  action: "approve" | "reject" | "rollback";
}

export interface WikiRevisionDecisionResponse {
  revision_id: string;
  page_key: string;
  action: "approve" | "reject" | "rollback";
  status: string;
  compiled_rev: number;
  applied: boolean;
}

export type WikiIngestSourceKind =
  | "ocr_formula"
  | "umi_ocr"
  | "lecture_asr"
  | "web_ai_relay"
  | "notebook_clip"
  | "co_writer_import"
  | "manual_clip";

export interface WikiIngestRequest {
  source_kind: WikiIngestSourceKind | "offline_ocr" | "lecture_transcript";
  idempotency_key: string;
  target_kc_id?: string;
  material_id?: string;
  page_1based?: number;
  bbox_norm?: NormBbox01 | number[] | null;
  audio_timestamp_sec?: number;
  locator_or_timestamp_sec?: number;
  title?: string;
  excerpt_markdown?: string;
  markdown_body?: string;
  reading_collection_id?: string;
  content_workspace_id?: string;
  pdf_sha256?: string;
  fallback_quote?: string;
  metadata?: Record<string, unknown>;
}

export interface WikiIngestResponse {
  ingest_id: string;
  target_page_key: string;
  deduplicated: boolean;
  mutates_verified_mastered: false;
  mutates_fsrs: false;
}

export interface WikiLegacyImportRequest {
  source: "all" | "notebook" | "co_writer";
  notebook_ids?: string[];
  doc_ids?: string[];
}

export interface WikiLegacyImportResponse {
  imported_count: number;
  skipped_count: number;
  compiled_pages: string[];
  mutates_verified_mastered: false;
  mutates_fsrs: false;
}

export interface WikiLintListResponse {
  findings: WikiLintFindingItem[];
  total: number;
  open_count: number;
}

export interface WikiLintRunResponse {
  findings: WikiLintFindingItem[];
  new_count: number;
  open_count: number;
  scanned_pages: number;
}

export interface WikiLintUpdateResponse {
  finding: WikiLintFindingItem;
}

export interface WikiObsidianVaultInfo {
  name: string;
  vault_path: string;
  exists: boolean;
}

export interface WikiObsidianConflictItem {
  page_key: string;
  conflict_file_rel: string;
  conflict_status: string;
}

export interface WikiObsidianStatusResponse {
  vaults: WikiObsidianVaultInfo[];
  selected_vault_path: string;
  mirror_subdir: string;
  synced_pages: number;
  pending_conflicts: WikiObsidianConflictItem[];
  last_synced_at: number | null;
}

export interface WikiObsidianSyncRequest {
  vault_path: string;
  direction: "push" | "pull" | "bidirectional";
  dry_run?: boolean;
}

export interface WikiObsidianSyncResponse {
  vault_path: string;
  mirror_dir: string;
  direction: "push" | "pull" | "bidirectional";
  dry_run: boolean;
  pushed_files: string[];
  pulled_user_edits: string[];
  pending_reviews: string[];
  conflicts: WikiObsidianConflictItem[];
  ignored_frontmatter_keys: string[];
}

export interface PdfPreciseAnchorResolveResponse extends PdfPreciseAnchor {
  bbox_grid_1000: [number, number, number, number] | null;
  resolution_level:
    | "L1_bbox"
    | "L2_text_layer"
    | "L3_pdfium"
    | "L4_page_only";
  sha256_matched: boolean;
  source_kind: PdfPreciseAnchorSourceKind;
}
