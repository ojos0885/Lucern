import { requestJson } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";

export interface FormulaSpan {
  start: number;
  end: number;
}

export interface FormulaSymbolItem {
  id: string;
  token_latex: string;
  display_name: string;
  role: "operator" | "variable" | "parameter" | "constant" | "function" | "bound" | "relation";
  intuition: string;
  dimension_or_scope: string;
  common_misconception: string;
  match_spans: FormulaSpan[];
}

export interface FormulaQuadrantAnalogy {
  mode: "analogy" | "geometric_intuition";
  domain_label: string;
  content: string;
  breakdown_boundary: string;
  analogy_gate_reason: string;
}

export interface FormulaCrossPageOrigin {
  symbol_latex: string;
  plain_symbol: string;
  first_page: number;
  snippet: string;
  occurrences: number[];
  source: "glossary" | "regex_scan";
}

export interface FormulaQuadrants {
  essence: string;
  analogy_or_intuition: FormulaQuadrantAnalogy;
  preconditions_and_counterexample: string;
  cross_page_origins: FormulaCrossPageOrigin[];
}

export interface FormulaDerivationStep {
  step_index: number;
  title: string;
  latex: string;
  explanation: string;
  is_key_transform: boolean;
  hint: string;
}

export interface SympyCheckDetail {
  kind: "identity" | "numerical_probe" | "dimensional" | "parse" | "simplify";
  passed: boolean;
  label: string;
  detail: string;
}

export interface FormulaSympyVerification {
  sympy_verified: boolean;
  status: "verified" | "partial" | "flagged" | "unparseable" | "degraded";
  summary: string;
  parsed_symbols: string[];
  simplified_form: string;
  checks: SympyCheckDetail[];
  elapsed_ms: number;
}

export interface FormulaAnatomyRequest {
  latex: string;
  context?: string;
  material_id?: string | null;
  current_page?: number | null;
  locale?: "zh" | "en";
  material_kind?: "general" | "paper";
  explicit_pure_math?: boolean;
  bypass_cache?: boolean;
  workspace_id?: string | null;
}

export interface FormulaAnatomyResponse {
  normalized_latex: string;
  domain_signature: string;
  locale: "zh" | "en";
  title: string;
  source_mode: "llm_enriched" | "sympy_offline";
  cache_hit: boolean;
  sympy_verified: boolean;
  verification: FormulaSympyVerification;
  symbols: FormulaSymbolItem[];
  quadrants: FormulaQuadrants;
  derivation_steps: FormulaDerivationStep[];
  latency_ms: number;
  degraded_reason: string;
}

export function analyzeFormulaAnatomy(
  payload: FormulaAnatomyRequest,
  workspaceId?: string,
  signal?: AbortSignal,
): Promise<FormulaAnatomyResponse> {
  return requestJson<FormulaAnatomyResponse>(
    scopedUrl("/api/formula-anatomy/analyze", workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      timeoutMs: 25_000,
      signal,
    },
  );
}
