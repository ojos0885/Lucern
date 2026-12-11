import { apiRequest } from "@/shared/api/typed-client";

export type OrbitPromptSource =
  | "atlas_bank"
  | "variant_spec"
  | "material_notebook"
  | "on_demand_llm";

export type OrbitAction = "answered" | "skipped" | "revealed";

export type OrbitVerdict =
  | "none"
  | "correct"
  | "partial"
  | "misconception"
  | "uncertain";

export interface OrbitPromptResponse {
  material_id: string;
  locator: number;
  has_prompt: boolean;
  needs_model_config: boolean;
  prompt_source: OrbitPromptSource | null;
  prompt_key: string;
  kc_id: string;
  kc_name_zh: string;
  question: string;
  expected_answer: string;
  explanation: string;
  source_excerpt: string;
  accepted_variants: string[];
  sympy_expr: string | null;
  must_include_any: string[][];
  trap_patterns: string[];
  material_kind: "general" | "paper";
  fsrs_polluted: false;
  mutates_verified_mastered: false;
}

export interface OrbitPromptSnapshot {
  prompt_source: OrbitPromptSource;
  kc_id: string;
  question: string;
  expected_answer: string;
  explanation: string;
  source_excerpt: string;
  accepted_variants: string[];
  sympy_expr: string | null;
  must_include_any: string[][];
  trap_patterns: string[];
}

export interface OrbitSubmitPayload {
  prompt_key: string;
  action: OrbitAction;
  user_answer?: string;
  opt_in_fsrs?: boolean;
  language?: "zh" | "en";
  prompt_snapshot?: OrbitPromptSnapshot | null;
}

export interface OrbitSubmitResponse {
  attempt_id: string;
  material_id: string;
  locator: number;
  action: OrbitAction;
  verdict: OrbitVerdict;
  tier_hit: string;
  feedback_zh: string;
  feedback_en: string;
  matched_misconception_code: string | null;
  fsrs_opted_in: boolean;
  staged_card_id: string;
  paper_guard_suppressed: boolean;
  paper_guard_reason: string;
  fsrs_polluted: false;
  mutates_verified_mastered: false;
}

export interface FetchOrbitPromptOptions {
  allowLlmGenerate?: boolean;
  language?: "zh" | "en";
  signal?: AbortSignal;
  workspaceId?: string;
}

export interface SubmitOrbitAttemptOptions {
  signal?: AbortSignal;
  workspaceId?: string;
}

type UntypedOrbitRequest = <T = unknown>(
  method: "get" | "post",
  route: string,
  options?: {
    path?: Record<string, string | number>;
    query?: Record<string, unknown>;
    body?: unknown;
    signal?: AbortSignal;
    workspaceId?: string;
  },
) => Promise<T>;

const requestOrbitApi = apiRequest as unknown as UntypedOrbitRequest;

export function buildOrbitPromptSnapshot(
  prompt: OrbitPromptResponse,
): OrbitPromptSnapshot | undefined {
  if (!prompt.has_prompt || !prompt.prompt_source) {
    return undefined;
  }
  return {
    prompt_source: prompt.prompt_source,
    kc_id: prompt.kc_id ?? "",
    question: prompt.question ?? "",
    expected_answer: prompt.expected_answer ?? "",
    explanation: prompt.explanation ?? "",
    source_excerpt: prompt.source_excerpt ?? "",
    accepted_variants: Array.isArray(prompt.accepted_variants)
      ? prompt.accepted_variants
      : [],
    sympy_expr: prompt.sympy_expr ?? null,
    must_include_any: Array.isArray(prompt.must_include_any)
      ? prompt.must_include_any
      : [],
    trap_patterns: Array.isArray(prompt.trap_patterns)
      ? prompt.trap_patterns
      : [],
  };
}

export async function fetchOrbitPrompt(
  materialId: string,
  locator: number,
  options?: FetchOrbitPromptOptions,
): Promise<OrbitPromptResponse> {
  const safeLocator = Math.max(1, Math.floor(locator));
  return requestOrbitApi<OrbitPromptResponse>(
    "get",
    "/api/reading/materials/{material_id}/pages/{locator}/orbit-prompt",
    {
      path: { material_id: materialId, locator: safeLocator },
      query: {
        allow_llm_generate: Boolean(options?.allowLlmGenerate),
        language: options?.language ?? "zh",
      },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}

export async function submitOrbitAttempt(
  materialId: string,
  locator: number,
  payload: OrbitSubmitPayload,
  options?: SubmitOrbitAttemptOptions,
): Promise<OrbitSubmitResponse> {
  const safeLocator = Math.max(1, Math.floor(locator));
  return requestOrbitApi<OrbitSubmitResponse>(
    "post",
    "/api/reading/materials/{material_id}/pages/{locator}/orbit-submit",
    {
      path: { material_id: materialId, locator: safeLocator },
      body: payload,
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
}
