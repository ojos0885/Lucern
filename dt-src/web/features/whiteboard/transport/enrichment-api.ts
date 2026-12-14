import { apiRequest } from "@/shared/api/typed-client";
import type { WhiteboardLessonDeck } from "./whiteboard-api";

export interface KaoyanDistractorItem {
  expr: string;
  misconception_code: string;
  trap_diagnosis_zh: string;
}

export interface KaoyanTrapItem {
  item_id: string;
  sub_kc_id: string;
  subject_id: string;
  unit_id: string;
  name_zh: string;
  kaoyan_tracks: string[];
  stem_zh: string;
  answer_expr: string;
  distractors: KaoyanDistractorItem[];
  socratic_hint_zh: string;
  solution_zh: string;
  trap_takeaway_zh: string;
}

export interface KaoyanStep0BranchItem {
  route_name_zh: string;
  trigger_condition_zh?: string;
  is_optimal?: boolean;
  outcome_zh?: string;
}

export interface KaoyanStep0TreeItem {
  item_id: string;
  sub_kc_id: string;
  subject_id: string;
  unit_id: string;
  name_zh: string;
  routing_family_id: string;
  kaoyan_tracks: string[];
  stem_zh: string;
  step0_visual_signal_zh: string;
  decision_branches: KaoyanStep0BranchItem[];
  chosen_route_zh: string;
  primary_misconception_code: string;
  solution_steps_zh: string[];
  final_answer_zh: string;
}

export interface KaoyanMultiMethodCard {
  card_id: string;
  sub_kc_id: string;
  subject_id: string;
  unit_id: string;
  name_zh: string;
  kaoyan_tracks: string[];
  mini_example_stem_zh: string;
  standard_method_zh: string;
  fast_shortcut_zh: string;
  counterexample_elimination_zh: string;
  applicability_boundary_zh: string;
}

export interface KaoyanBilingualPayload {
  has_enrichment: boolean;
  traps: KaoyanTrapItem[];
  step0_trees: KaoyanStep0TreeItem[];
  multi_method_cards: KaoyanMultiMethodCard[];
  variant_items: Array<Record<string, unknown>>;
}

export interface SourceSliceRefItem {
  sub_kc_id: string;
  book_id: string;
  book_title: string;
  page_num: number;
  chunk_id: string;
  confidence: number;
}

export interface MasteryKpEnrichmentResponse {
  kp_id: string;
  subject_id: string;
  kaoyan_bilingual: KaoyanBilingualPayload;
  source_slice_refs: SourceSliceRefItem[];
  variant_count: number;
  has_opus_audio: boolean;
}

export interface UnitBossProblemItem {
  boss_id: string;
  unit_id: string;
  fused_sub_kc_ids: string[];
  kaoyan_track: string;
  stem_zh: string;
  title_zh: string;
}

export interface MasteryUnitEnrichmentResponse {
  subject_id: string;
  unit_id: string;
  boss_count: number;
  unit_boss_problems: UnitBossProblemItem[];
  source_slice_refs: SourceSliceRefItem[];
}

export interface MasteryBridgeEnrichmentResponse {
  edge_id: string;
  local_subject_id: string;
  local_sub_kc_id: string;
  local_name_zh: string;
  target_subject_id: string;
  target_sub_kc_ids: string[];
  target_names_zh: string[];
  relation: string;
  bridge_hook_zh: string;
  common_transfer_trap_zh: string;
  target_pack_installed?: boolean;
  target_pack_size_bytes?: number;
  download_hint_zh?: string;
}

export interface InternationalKcCatalogItem {
  kc_id: string;
  unit_id: string;
  unit_en: string;
  unit_zh: string;
  kc_en: string;
  kc_zh: string;
  license: string;
  has_whiteboard: boolean;
  has_diagram: boolean;
  has_feynman: boolean;
  has_problem: boolean;
}

export interface InternationalCourseCatalogItem {
  course_id: string;
  course_en: string;
  course_zh: string;
  license: string;
  kc_count: number;
  whiteboard_count?: number;
  total_kcs?: number;
  units?: Array<{
    unit_id: string;
    unit_en: string;
    unit_zh: string;
    kcs: InternationalKcCatalogItem[];
  }>;
  kcs?: InternationalKcCatalogItem[];
}

export interface InternationalCatalogResponse {
  total_courses: number;
  total_kcs: number;
  total_rows?: number;
  courses: InternationalCourseCatalogItem[];
}

export function fetchKpEnrichment(
  kpId: string,
  workspaceId?: string,
): Promise<MasteryKpEnrichmentResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/enrichment/kp/{kp_id}" as never,
    {
      path: { kp_id: kpId },
      fallbackMessage: "Failed to load knowledge point enrichment",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<MasteryKpEnrichmentResponse>;
}

export function fetchUnitEnrichment(
  subjectId: string,
  unitId: string,
  workspaceId?: string,
): Promise<MasteryUnitEnrichmentResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/enrichment/unit/{subject_id}/{unit_id}" as never,
    {
      path: { subject_id: subjectId, unit_id: unitId },
      fallbackMessage: "Failed to load unit enrichment",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<MasteryUnitEnrichmentResponse>;
}

export function fetchBridgeEnrichment(
  srcKc: string,
  dstKc: string,
  workspaceId?: string,
): Promise<MasteryBridgeEnrichmentResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/enrichment/bridge/{src_kc}/{dst_kc}" as never,
    {
      path: { src_kc: srcKc, dst_kc: dstKc },
      fallbackMessage: "Failed to load cross-subject bridge micro-lesson",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<MasteryBridgeEnrichmentResponse>;
}

export function fetchInternationalCatalog(
  workspaceId?: string,
): Promise<InternationalCatalogResponse> {
  return apiRequest(
    "get",
    "/api/mastery-paths/international/catalog" as never,
    {
      fallbackMessage: "Failed to load international open-core catalog",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<InternationalCatalogResponse>;
}

export function fetchInternationalWhiteboard(
  kcId: string,
  workspaceId?: string,
): Promise<WhiteboardLessonDeck> {
  return apiRequest(
    "get",
    "/api/mastery-paths/international/whiteboard/{kc_id}" as never,
    {
      path: { kc_id: kcId },
      fallbackMessage: "Failed to load international whiteboard lesson deck",
      ...(workspaceId !== undefined ? { workspaceId } : {}),
    } as never,
  ) as unknown as Promise<WhiteboardLessonDeck>;
}

export function whiteboardAudioUrl(subjectId: string, filename: string): string {
  return `/api/mastery-paths/whiteboard-audio/${encodeURIComponent(subjectId)}/${encodeURIComponent(filename)}`;
}
