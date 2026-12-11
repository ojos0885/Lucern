/**
 * Strongly-typed frontend transport client for `/api/lab/*` (ADR-LAB-2.0).
 *
 * Uses `apiRequest` from `@/shared/api/typed-client` against the generated
 * `learning.d.ts` OpenAPI contract (zero untyped `apiFetch` calls).
 */

import { apiRequest } from "@/shared/api/typed-client";
import type {
  LabMode,
  LabRuntimePressureLevel,
  LabSourceOrigin,
  LabSummaryMetric,
} from "@/features/lab/model/lab-contracts";

export interface CreateLabSnapshotInput {
  mode: LabMode;
  title: string;
  origin?: LabSourceOrigin;
  state_json: string;
  summary_metrics?: LabSummaryMetric[];
  stdout_excerpt?: string;
  svg_preview?: string;
}

export async function createLabSnapshot(input: CreateLabSnapshotInput) {
  return apiRequest("post", "/api/lab/snapshots", {
    body: {
      mode: input.mode,
      title: input.title,
      origin: input.origin ?? { source: "direct" },
      state_json: input.state_json,
      summary_metrics: input.summary_metrics ?? [],
      stdout_excerpt: input.stdout_excerpt ?? "",
      svg_preview: input.svg_preview ?? "",
    },
  });
}

export async function listLabSnapshots(params?: {
  mode?: LabMode;
  limit?: number;
  offset?: number;
}) {
  return apiRequest("get", "/api/lab/snapshots", {
    query: params,
  });
}

export async function getLabSnapshot(snapshotId: string) {
  return apiRequest("get", "/api/lab/snapshots/{snapshot_id}", {
    path: { snapshot_id: snapshotId },
  });
}

export async function deleteLabSnapshot(snapshotId: string) {
  return apiRequest("delete", "/api/lab/snapshots/{snapshot_id}", {
    path: { snapshot_id: snapshotId },
  });
}

export async function verifyLabEquation(exprA: string, exprB: string) {
  return apiRequest("post", "/api/lab/verify-equation", {
    body: {
      expr_a: exprA,
      expr_b: exprB,
    },
  });
}

export async function verifyLabSteps(input: {
  steps_text: string;
  expected_answer?: string;
  question?: string;
  language?: string;
}) {
  return apiRequest("post", "/api/lab/verify-steps", {
    body: {
      steps_text: input.steps_text,
      expected_answer: input.expected_answer ?? "",
      question: input.question ?? "",
      language: input.language ?? "zh",
    },
  });
}

export async function getLabRuntimeStatus(): Promise<{
  pressure_level: LabRuntimePressureLevel;
  sympy_available: boolean;
  local_pyodide_hint: boolean;
}> {
  return apiRequest("get", "/api/lab/runtime-status");
}
