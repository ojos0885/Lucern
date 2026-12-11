/**
 * Import-quality spot check (task T10) — typed access to
 * ``/api/quality-review``.
 *
 * The rule candidates, sampling and problem-rate math all live in the backend
 * service (``deeptutor/quality/review.py``), which the headless tool
 * ``tools/dt-quality-review.py`` uses too. This module only names the shapes,
 * so the panel cannot invent a verdict the log will reject.
 */

import { apiFetch } from "@/shared/api/client";

export type QualityIssueType =
  | "formula_lost"
  | "table_broken"
  | "caption_missing"
  | "page_offset"
  | "other";

export type QualitySeverity = "low" | "medium" | "high";

export type QualityVerdict = "ok" | "issue" | "skipped";

export interface QualityFlag {
  type: QualityIssueType;
  detail: string;
  block: number;
  severity: QualitySeverity;
}

export interface QualityPageRow {
  page: number;
  chars: number;
  blocks: number;
  equations: number;
  tables: number;
  figures: number;
  controls: number;
  /** Candidate defect types on this page; hints, never counts as issues. */
  flags: QualityIssueType[];
}

export interface QualityReparsePlan {
  available: boolean;
  reason: string;
  todo: string;
  whole_document: {
    available: boolean;
    method: string;
    path: string;
    note: string;
  };
}

export interface QualityCatalog {
  source_path: string;
  page_count: number;
  parse_engine: string;
  parser_signature: string;
  source_digest: string;
  index_version: string;
  text_source: string;
  /** ``printed page − physical page`` for the whole document. */
  page_offset: number;
  pages: QualityPageRow[];
  reparse: QualityReparsePlan;
}

export interface QualityPageDetail {
  page: number;
  page_count: number;
  printed_page: string;
  page_offset: number;
  text: string;
  chars: number;
  controls: number;
  blocks: number;
  text_source: string;
  parse_engine: string;
  parser_signature: string;
  flags: QualityFlag[];
}

export interface QualitySample {
  source_path: string;
  page_count: number;
  seed: string;
  explicit: number[];
  sampled: number[];
  pages: number[];
  text_source: string;
  page_offset: number;
  reparse: QualityReparsePlan;
}

export interface QualitySummaryRow {
  source_path: string;
  page: number;
  verdict: QualityVerdict;
  issues: QualityIssueType[];
  reviewed_at: string;
}

export interface QualitySummary {
  kb: string;
  day: string;
  path: string;
  pages_reviewed: number;
  pages_judged: number;
  pages_ok: number;
  pages_issue: number;
  pages_skipped: number;
  issue_rate: number;
  by_type: Partial<Record<QualityIssueType, number>>;
  by_type_all: Record<QualityIssueType, number>;
  by_severity: Partial<Record<QualitySeverity, number>>;
  unreadable_rows: number;
  page_count: number | null;
  coverage: number | null;
  pages: QualitySummaryRow[];
}

export interface QualityRecordInput {
  source_path: string;
  page: number;
  verdict: QualityVerdict;
  issues: { type: QualityIssueType; note?: string; severity?: QualitySeverity }[];
  rule_flags?: QualityFlag[];
  note?: string;
  reviewer?: string;
  parser_signature?: string;
  source_digest?: string;
}

export interface QualityRecordResult {
  record: QualityRecordInput & { reviewed_at: string };
  path: string;
  summary: QualitySummary;
}

const base = (kbName: string) =>
  `/api/quality-review/knowledge-bases/${encodeURIComponent(kbName)}`;

async function getJson<T>(path: string): Promise<T> {
  const response = await apiFetch(path, { cache: "no-store" });
  if (!response.ok) {
    // The server's detail is the only explanation the reviewer gets for "why
    // can't this page be reviewed" (no catalog, unreadable cache, out of
    // range), so surface it instead of a bare status code.
    const detail = await response.text().catch(() => "");
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function fetchQualityCatalog(
  kbName: string,
  sourcePath: string,
): Promise<QualityCatalog> {
  const query = new URLSearchParams({ source_path: sourcePath });
  return getJson<QualityCatalog>(`${base(kbName)}/pages?${query.toString()}`);
}

export async function fetchQualityPage(
  kbName: string,
  sourcePath: string,
  page: number,
): Promise<QualityPageDetail> {
  const query = new URLSearchParams({ source_path: sourcePath });
  return getJson<QualityPageDetail>(
    `${base(kbName)}/pages/${page}?${query.toString()}`,
  );
}

export async function fetchQualitySample(
  kbName: string,
  sourcePath: string,
  options: { count?: number; pages?: string; seed?: string } = {},
): Promise<QualitySample> {
  const query = new URLSearchParams({ source_path: sourcePath });
  query.set("count", String(options.count ?? 5));
  if (options.pages) query.set("pages", options.pages);
  if (options.seed) query.set("seed", options.seed);
  return getJson<QualitySample>(`${base(kbName)}/sample?${query.toString()}`);
}

export async function fetchQualitySummary(
  kbName: string,
  sourcePath: string,
): Promise<QualitySummary> {
  const query = new URLSearchParams({ source_path: sourcePath });
  return getJson<QualitySummary>(`${base(kbName)}/summary?${query.toString()}`);
}

export async function saveQualityRecord(
  kbName: string,
  payload: QualityRecordInput,
): Promise<QualityRecordResult> {
  const response = await apiFetch(`${base(kbName)}/records`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return (await response.json()) as QualityRecordResult;
}

/** Authenticated original-page image URL (the KB's own raw copy). */
export function sourcePageImagePath(
  kbName: string,
  sourcePath: string,
  page: number,
): string {
  const query = new URLSearchParams({ source_path: sourcePath, page: String(page) });
  return `/api/knowledge-bases/${encodeURIComponent(kbName)}/source-page?${query.toString()}`;
}

/** The four categories the reviewer can pick, in the order the UI shows them. */
export const QUALITY_ISSUE_TYPES: QualityIssueType[] = [
  "formula_lost",
  "table_broken",
  "caption_missing",
  "page_offset",
  "other",
];
