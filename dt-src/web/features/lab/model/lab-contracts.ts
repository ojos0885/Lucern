/**
 * Frozen domain contracts for Interactive Learning Lab 2.0 (ADR-LAB-2.0).
 *
 * Pure TypeScript domain module (zero React/UI imports) so lightweight callers
 * across Reading, Chat, Practice, and Notes can construct `LabLaunchIntent`
 * payloads without increasing route bundles or violating dependency boundaries.
 */

import type { MathLabPayloadV2 } from "@/lib/math-lab-eval";
import type { ReactiveNotebookPayloadV2 } from "@/lib/reactive-notebook-runtime";
import { defineStorageKey } from "@/shared/storage/keys";

export type LabMode = "math" | "reactive" | "pyodide";

export type LabEntrySource =
  | "reading_formula"
  | "chat_formula"
  | "chat_code"
  | "chat_visualization"
  | "practice_remediation"
  | "practice_step_audit"
  | "paper_pass3"
  | "note_snapshot"
  | "direct";

export type LabPyodidePackage = "numpy" | "sympy" | "scipy" | "matplotlib";

export type LabRuntimePressureLevel =
  | "NORMAL"
  | "PRESSURE"
  | "CRITICAL"
  | "SUSPENDED";

export interface LabSourceOrigin {
  source: LabEntrySource;
  workspaceId?: string;
  materialId?: string;
  materialTitle?: string;
  locator?: number;
  sessionId?: string;
  entryId?: number;
  noteDocId?: string;
  conceptHint?: string;
}

export interface LabLaunchIntent {
  version: 1;
  mode: LabMode;
  displayTarget?: "page" | "drawer";
  title?: string;
  origin: LabSourceOrigin;
  mathPayload?: MathLabPayloadV2;
  rawLatexExpr?: string;
  reactivePayload?: ReactiveNotebookPayloadV2;
  pyodide?: {
    code: string;
    packages?: LabPyodidePackage[];
    /** Security invariant: external/AI code MUST never auto-execute. */
    autoRun?: false;
    verifyPair?: { exprA: string; exprB: string };
  };
  snapshotId?: string;
}

export interface LabSummaryMetric {
  label: string;
  value: string;
  unit?: string;
}

export interface LabSnapshotPayload {
  schema_version: "lucern.lab_snapshot/v1";
  lab_snapshot_id?: string;
  mode: LabMode;
  title: string;
  origin: LabSourceOrigin;
  state_json: string;
  summary_metrics: LabSummaryMetric[];
  stdout_excerpt?: string;
  svg_preview?: string;
}

export interface LabSocraticFollowupPacket {
  mode: LabMode;
  title: string;
  summaryLines: string[];
  origin?: LabSourceOrigin;
  snapshotId?: string;
  /** Default true (D-LAB-3); locked true for practice_remediation / practice_step_audit. */
  socraticAntiSpoiler?: boolean;
  /** Current host route hint for deterministic 3-way dispatch. */
  hostSurface?: "chat" | "reading" | "lab" | "practice";
}

export const LAB_OPEN_EVENT = "dt:lab-open";
export const LAB_VISUALIZE_PROMPT_EVENT = "dt:visualize-prompt";

export interface VisualizePromptEventDetail {
  text: string;
  handled: boolean;
  snapshotId?: string;
}

export function isLabMode(value: unknown): value is LabMode {
  return value === "math" || value === "reactive" || value === "pyodide";
}

export function isValidLabLaunchIntent(value: unknown): value is LabLaunchIntent {
  if (!value || typeof value !== "object") return false;
  const candidate = value as Partial<LabLaunchIntent>;
  return (
    candidate.version === 1 &&
    isLabMode(candidate.mode) &&
    Boolean(candidate.origin && typeof candidate.origin === "object" && typeof candidate.origin.source === "string")
  );
}

/** One-shot sessionStorage handoff slot for large LaunchIntents (>1500 chars). */
export const LAB_LAUNCH_INTENT_KEY = defineStorageKey<LabLaunchIntent | null>({
  name: "lab.launchIntent",
  scope: "session",
  version: 1,
  fallback: null,
  validate: (v): v is LabLaunchIntent | null =>
    v === null || isValidLabLaunchIntent(v),
});

export interface LabDraftState {
  version: 1;
  mode: LabMode;
  title: string;
  mathPayload?: MathLabPayloadV2;
  reactivePayload?: ReactiveNotebookPayloadV2;
  pyodideCode?: string;
  updatedAt: number;
}

/** Lightweight sessionStorage draft persistence across mode switches & refreshes (D-LAB-3). */
export const LAB_DRAFT_STATE_KEY = defineStorageKey<LabDraftState | null>({
  name: "lab.draftState",
  scope: "session",
  version: 1,
  fallback: null,
  validate: (v): v is LabDraftState | null => {
    if (v === null) return true;
    if (!v || typeof v !== "object") return false;
    const d = v as Partial<LabDraftState>;
    return d.version === 1 && isLabMode(d.mode) && typeof d.updatedAt === "number";
  },
});
