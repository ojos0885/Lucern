import { apiFetch, apiUrl, requestJson } from "@/shared/api/client";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";

const ROOT = "/api/question-notebook/practice";

export type PracticeExportScope = "mistakes" | "due" | "all";
export type PracticeExportFormat = "apkg" | "markdown" | "csv" | "worksheet_json";

export interface PracticeExportRow {
  id: number;
  question: string;
  question_type: string;
  options: Record<string, string>;
  correct_answer: string;
  explanation: string;
  user_answer: string;
  kc_tag: string;
  citation: string;
  lapses: number;
  is_mistake: boolean;
}

export interface WorksheetExportResponse {
  total: number;
  items: PracticeExportRow[];
}

export interface AnkiConnectPushResponse {
  deck_name: string;
  added: number;
  duplicates_or_skipped: number;
  total: number;
}

export interface PracticeExportFilterMaterial {
  id: string;
  title: string;
  count: number;
}

export interface PracticeExportFilterKc {
  tag: string;
  count: number;
}

export interface PracticeExportFiltersResponse {
  materials: PracticeExportFilterMaterial[];
  kcs: PracticeExportFilterKc[];
}

export interface PocketLanCandidate {
  ip: string;
  label: string;
  recommended: boolean;
  is_virtual: boolean;
}

export interface PocketStatusResponse {
  running: boolean;
  paired: boolean;
  pair_url: string | null;
  qr_svg: string | null;
  lan_ip: string | null;
  available_ips?: PocketLanCandidate[];
  port: number | null;
  expires_at: number | null;
  pending_scratchpads: number;
}

export interface PocketScratchpadShot {
  shot_id: string;
  filename: string;
  data_url: string;
  created_at: number;
}

function practicePath(subpath: string, workspaceId?: string): string {
  const ws = workspaceId === "*" ? activeWorkspaceId() : workspaceId;
  return scopedUrl(`${ROOT}${subpath}`, ws);
}

export async function fetchPracticeExportFilters(
  workspaceId?: string,
): Promise<PracticeExportFiltersResponse> {
  return requestJson<PracticeExportFiltersResponse>(
    practicePath("/export/filters", workspaceId),
    { cache: "no-store" },
  );
}

export async function downloadPracticeExport(
  payload: {
    format: "apkg" | "markdown" | "csv";
    scope?: PracticeExportScope;
    entry_ids?: number[];
    material_id?: string;
    kc_tag?: string;
    subject_id?: string;
    module_id?: string;
    deck_name?: string;
    limit?: number;
  },
  workspaceId?: string,
): Promise<{ blob: Blob; filename: string }> {
  const response = await apiFetch(apiUrl(practicePath("/export", workspaceId)), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const err = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(err?.detail || `Export failed (${response.status})`);
  }
  const blob = await response.blob();
  const fallbackExt =
    payload.format === "apkg" ? "apkg" : payload.format === "csv" ? "csv" : "md";
  const disposition = response.headers.get("Content-Disposition") || "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1] || `lucern-review-export.${fallbackExt}`;
  return { blob, filename };
}

export async function fetchPracticeWorksheet(
  payload: {
    scope?: PracticeExportScope;
    entry_ids?: number[];
    material_id?: string;
    kc_tag?: string;
    subject_id?: string;
    module_id?: string;
    deck_name?: string;
    limit?: number;
  },
  workspaceId?: string,
): Promise<WorksheetExportResponse> {
  return requestJson<WorksheetExportResponse>(practicePath("/export", workspaceId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, format: "worksheet_json" }),
  });
}

export async function pushPracticeToAnkiConnect(
  payload: {
    scope?: PracticeExportScope;
    entry_ids?: number[];
    material_id?: string;
    kc_tag?: string;
    deck_name?: string;
    endpoint?: string;
    limit?: number;
  },
  workspaceId?: string,
): Promise<AnkiConnectPushResponse> {
  return requestJson<AnkiConnectPushResponse>(
    practicePath("/export/anki-connect", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function startPocketCompanion(
  language = "zh",
  workspaceId?: string,
  preferredIp = "",
  options?: { timezone?: string; partnerId?: string; forceTakeover?: boolean },
): Promise<PocketStatusResponse> {
  const tz =
    options?.timezone ||
    (typeof Intl !== "undefined" ? Intl.DateTimeFormat().resolvedOptions().timeZone : "UTC") ||
    "UTC";
  return requestJson<PocketStatusResponse>(practicePath("/pocket/start", workspaceId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      language,
      preferred_ip: preferredIp,
      timezone: tz,
      ...(options?.partnerId ? { partner_id: options.partnerId } : {}),
      ...(options?.forceTakeover ? { force_takeover: true } : {}),
    }),
  });
}

export async function stopPocketCompanion(
  workspaceId?: string,
): Promise<PocketStatusResponse> {
  return requestJson<PocketStatusResponse>(practicePath("/pocket/stop", workspaceId), {
    method: "POST",
  });
}

export async function getPocketCompanionStatus(
  workspaceId?: string,
  options?: { includeQr?: boolean },
): Promise<PocketStatusResponse> {
  const suffix = options?.includeQr === false ? "/pocket/status?include_qr=0" : "/pocket/status";
  return requestJson<PocketStatusResponse>(practicePath(suffix, workspaceId), {
    cache: "no-store",
  });
}

export async function pollPocketScratchpads(
  workspaceId?: string,
): Promise<{ items: PocketScratchpadShot[] }> {
  return requestJson<{ items: PocketScratchpadShot[] }>(
    practicePath("/pocket/scratchpad/poll", workspaceId),
    { cache: "no-store" },
  );
}

export type SamplePackId =
  | "stem_math"
  | "humanities_reading"
  | "exam_cert"
  | "kuttler-linalg-ch1-3"
  | "arxiv-ccby-dppo-2409-00588"
  | "favero-stats"
  | "llsoftsec-compiler-sec"
  | "microecon-theory-app"
  | "ods-python"
  | "rossi-inventory-stoch"
  | "shea-organic-synthesis"
  | "siklos-step-math"
  | "systems-approach-networks"
  | "trpl-zh-cn-ch1-6"
  | "xv6-riscv-ch1-4";

export interface SamplePackCatalogItem {
  pack_id: SamplePackId;
  domain: string;
  title: string;
  summary: string;
  page_count: number;
  question_count: number;
  installed: boolean;
  featured?: boolean;
  source?: string;
  license_spdx?: string;
}

export interface InstalledSamplePack {
  pack_id: SamplePackId;
  language?: "en" | "zh";
  title: string;
  material_id: string;
  workspace_id: string;
  question_count: number;
  read_href: string;
  practice_href: string;
  installed_at?: number;
}

export interface SamplePacksStatusResponse {
  packs: SamplePackCatalogItem[];
  installed: InstalledSamplePack[];
}

export async function getSamplePacksStatus(
  language = "zh",
  workspaceId?: string,
): Promise<SamplePacksStatusResponse> {
  const qs = new URLSearchParams({ language });
  return requestJson<SamplePacksStatusResponse>(
    practicePath(`/sample-packs/status?${qs.toString()}`, workspaceId),
    { cache: "no-store" },
  );
}

export async function installSamplePack(
  packId: SamplePackId,
  language = "zh",
  workspaceId?: string,
): Promise<InstalledSamplePack> {
  return requestJson<InstalledSamplePack>(
    practicePath("/sample-packs/install", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pack_id: packId, language }),
    },
  );
}

export async function removeSamplePacks(
  packId?: SamplePackId,
  workspaceId?: string,
): Promise<{
  removed_packs: string[];
  removed_questions: number;
  removed_materials: number;
}> {
  const suffix = packId
    ? `/sample-packs?pack_id=${encodeURIComponent(packId)}`
    : "/sample-packs";
  return requestJson(practicePath(suffix, workspaceId), {
    method: "DELETE",
  });
}

export interface ObsidianVaultOption {
  name: string;
  vault_path: string;
  exists: boolean;
}

export interface ObsidianSyncResponse {
  vault_path: string;
  tarn_folder: string;
  written_files: string[];
  mistakes_count: number;
  materials_count: number;
}

export async function listObsidianVaults(
  workspaceId?: string,
): Promise<{ vaults: ObsidianVaultOption[] }> {
  return requestJson<{ vaults: ObsidianVaultOption[] }>(
    practicePath("/ecosystem/obsidian/vaults", workspaceId),
    { cache: "no-store" },
  );
}

export async function syncToObsidianVault(
  params: {
    vault_path: string;
    scope?: PracticeExportScope;
    entry_ids?: number[];
    material_id?: string;
    kc_tag?: string;
    include_materials?: boolean;
  },
  workspaceId?: string,
): Promise<ObsidianSyncResponse> {
  return requestJson<ObsidianSyncResponse>(
    practicePath("/ecosystem/obsidian/sync", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    },
  );
}

export interface ObsidianImportResponse {
  preview?: Array<{ question: string; correct_answer: string }>;
  preview_only?: boolean;
  vault_path: string;
  subfolder: string;
  files_scanned: number;
  imported_count: number;
  skipped_duplicates: number;
  syntax_counts: {
    qa: number;
    card_block: number;
    cloze: number;
  };
  target_pool: string;
}

export async function importFromObsidianVault(
  params: {
    vault_path: string;
    subfolder?: string;
    include_highlights?: boolean;
    preview_only?: boolean;
    limit?: number;
  },
  workspaceId?: string,
): Promise<ObsidianImportResponse> {
  return requestJson<ObsidianImportResponse>(
    practicePath("/ecosystem/obsidian/import", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    },
  );
}

export interface BuiltinStudyPackMeta {
  pack_id: string;
  schema_version: string;
  title: string;
  description: string;
  domain: string;
  persona_name: string;
  kc_count: number;
  question_count: number;
  recommended_skills: string[];
  sprint_template: Record<string, unknown>;
  installed: boolean;
}

export interface StudyPackInstallResult {
  schema_version: string;
  pack_id: string;
  title: string;
  persona_applied: string;
  kc_count: number;
  kc_registered_count?: number;
  mastery_path_id?: string;
  mastery_href?: string;
  seeded_questions: number;
  daily_quota_applied?: number | null;
  recommended_new_cards_per_day?: number | null;
  target_pool: string;
}

export async function listStudyPackBuiltins(
  language = "zh",
  workspaceId?: string,
): Promise<{ builtins: BuiltinStudyPackMeta[]; installed: Array<Record<string, unknown>> }> {
  const qs = new URLSearchParams({ language });
  return requestJson(practicePath(`/study-packs/builtins?${qs.toString()}`, workspaceId), {
    cache: "no-store",
  });
}

export async function exportStudyPackBundle(
  params: {
    title?: string;
    description?: string;
    domain?: string;
    persona_name?: string;
    kc_tag?: string;
  },
  workspaceId?: string,
): Promise<Record<string, unknown>> {
  return requestJson(practicePath("/study-packs/export", workspaceId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

export async function importStudyPackBundle(
  params: {
    pack_id?: string;
    pack?: Record<string, unknown>;
    apply_daily_quota?: boolean;
  },
  workspaceId?: string,
): Promise<StudyPackInstallResult> {
  return requestJson<StudyPackInstallResult>(
    practicePath("/study-packs/import", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params),
    },
  );
}

export type MaintenanceMode = "standard" | "post_exam" | "frozen";

export interface RetentionContractStatus {
  min_cards: number;
  reviewed_today: number;
  reading_actions_today?: number;
  min_reading_actions?: number;
  remaining: number;
  completed: boolean;
  completed_via?: "reviews" | "reading" | "none";
  progress_pct: number;
  overdue_count: number;
  due_today_count: number;
  daily_budget?: number;
  today_target_cards?: number;
  backlog_pool_count?: number;
  total_cards: number;
  backlog_alert: boolean;
  recommended_spread_days: number;
  days_since_last_review?: number | null;
  comeback_gap_detected?: boolean;
  maintenance_mode?: MaintenanceMode;
  desired_retention?: number;
  frozen_count?: number;
}

export interface MaintenanceModeResult {
  ok: boolean;
  mode: MaintenanceMode;
  desired_retention: number;
  affected_cards: number;
}

export interface BacklogSmoothResult {
  ok: boolean;
  rescheduled_count: number;
  kept_today: number;
  spread_days: number;
  per_day_counts: Record<string, number>;
}

export interface CuratedStarterPackItem {
  pack_id: string;
  category: string;
  title: string;
  summary: string;
  card_count: number;
  installed: boolean;
  installed_count: number;
  source: "builtin" | "remote";
}

export async function getRetentionContract(
  minCards = 5,
  timezone = "Asia/Shanghai",
  workspaceId?: string,
): Promise<RetentionContractStatus> {
  const qs = new URLSearchParams({ min_cards: String(minCards), timezone });
  if (workspaceId === "*") {
    qs.set("all_workspaces", "true");
  }
  return requestJson<RetentionContractStatus>(
    practicePath(`/retention/contract?${qs.toString()}`, workspaceId),
    { cache: "no-store" },
  );
}

export async function smoothOverdueBacklog(
  params: { spread_days?: number; keep_today?: number; timezone?: string; all_workspaces?: boolean },
  workspaceId?: string,
): Promise<BacklogSmoothResult> {
  const payload = workspaceId === "*" ? { ...params, all_workspaces: true } : params;
  return requestJson<BacklogSmoothResult>(
    practicePath("/retention/smooth-backlog", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function setRetentionMaintenanceMode(
  params: { mode: MaintenanceMode; timezone?: string; all_workspaces?: boolean },
  workspaceId?: string,
): Promise<MaintenanceModeResult> {
  const payload = workspaceId === "*" ? { ...params, all_workspaces: true } : params;
  return requestJson<MaintenanceModeResult>(
    practicePath("/retention/maintenance-mode", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function listCuratedPacks(
  language: "en" | "zh" = "zh",
  remoteManifestUrl = "",
  workspaceId?: string,
): Promise<{ packs: CuratedStarterPackItem[]; total: number }> {
  const qs = new URLSearchParams({ language });
  if (remoteManifestUrl.trim()) qs.set("remote_manifest_url", remoteManifestUrl.trim());
  return requestJson<{ packs: CuratedStarterPackItem[]; total: number }>(
    practicePath(`/curated-packs?${qs.toString()}`, workspaceId),
    { cache: "no-store" },
  );
}

export async function installCuratedPack(
  packId: string,
  language: "en" | "zh" = "zh",
  remoteManifestUrl = "",
  workspaceId?: string,
): Promise<{ ok: boolean; pack_id: string; title: string; installed_count: number; practice_href: string }> {
  return requestJson(practicePath("/curated-packs/install", workspaceId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      pack_id: packId,
      language,
      remote_manifest_url: remoteManifestUrl,
    }),
  });
}

export async function removeCuratedPack(
  packId: string,
  workspaceId?: string,
): Promise<{ ok: boolean; pack_id: string; removed_count: number }> {
  return requestJson(practicePath(`/curated-packs/${encodeURIComponent(packId)}`, workspaceId), {
    method: "DELETE",
  });
}
