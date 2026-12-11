"use client";

export type EngineMeta = {
  id: string;
  name: string;
  description: string;
  needs_local_models: boolean;
  available: boolean;
};

export type Readiness = { ready: boolean; reason: string; message: string };

export type DocumentParsingPayload = {
  engine: string;
  image_description_model?: { profile_id: string; model_id: string } | null;
  engines: Record<string, Record<string, unknown>>;
  available_engines: EngineMeta[];
  readiness: Record<string, Readiness>;
  installable: string[];
  mineru: { api_token_set: boolean; local_cli?: unknown };
  docling?: { api_token_set: boolean };
};

// Engine names and descriptions are returned by the backend so unknown or
// future engines can still render. Known descriptions use locale keys to keep
// the settings page translated without changing the API metadata contract.
export const ENGINE_NAME_KEYS: Record<string, string> = {
  text_only: "Text-only",
};

export const ENGINE_DESCRIPTION_KEYS: Record<string, string> = {
  text_only:
    "Built-in plain text extraction for PDF/Office/text files. No optional parser package, no model download, no layout structure.",
  mineru:
    "Highest-fidelity multimodal parsing (layout, tables, formulas). Local CLI downloads models, or use the hosted cloud API. Supports PDF, common images, DOCX, PPTX, and XLSX.",
  docling:
    "Structured document conversion (layout/tables). Runs the in-process docling package (downloads models on first run) or points at a remote Docling Serve server. PDF/Office/HTML/images.",
  markitdown:
    "Lightweight, no model downloads — broad format support, Markdown output. Works out of the box.",
  liteparse:
    "Fast, lightweight PDF parser with spatial text extraction. Markdown output, optional image extraction. No model downloads. Developed by LlamaIndex.",
  tika: "Remote Apache Tika server. Broad format support, no local install or model downloads. Point at an existing tika-server container.",
};

export type ScenarioPreset = {
  id: "stem_scan" | "fast_pdf" | "office_web";
  titleKey: string;
  descKey: string;
  preferredEngines: readonly string[];
  installHintKey: string;
};

export const PARSING_SCENARIOS: readonly ScenarioPreset[] = [
  {
    id: "stem_scan",
    titleKey: "parsing_scenario_stem_title",
    descKey: "parsing_scenario_stem_desc",
    preferredEngines: ["mineru", "docling"],
    installHintKey: "parsing_scenario_stem_hint",
  },
  {
    id: "fast_pdf",
    titleKey: "parsing_scenario_fast_title",
    descKey: "parsing_scenario_fast_desc",
    preferredEngines: ["liteparse"],
    installHintKey: "parsing_scenario_fast_hint",
  },
  {
    id: "office_web",
    titleKey: "parsing_scenario_office_title",
    descKey: "parsing_scenario_office_desc",
    preferredEngines: ["markitdown"],
    installHintKey: "parsing_scenario_office_hint",
  },
];
