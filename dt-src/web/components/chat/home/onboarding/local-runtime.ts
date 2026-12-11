import type { TaskStepItem } from "@/components/activity";
import { apiFetch, apiUrl } from "@/lib/api";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";

export interface LocalProbedModel {
  name: string;
  runtime: "ollama" | "lmstudio" | string;
  slots: string[];
  size_bytes: number;
  parameter_size: string;
  quantization: string;
  effective_num_ctx: number;
  model_max_ctx: number;
  embedding_dimension?: number | null;
  loaded_in_vram: boolean;
  verified_16k?: boolean;
  low_context_warning: boolean;
  ctx_upgrade_hint: string;
}

export interface LocalRuntimeProbeResponse {
  runtime_state?: "not_installed" | "installed_stopped" | "running_empty" | "running_ready";
  detected_any: boolean;
  runtimes: Array<{
    id: string;
    label: string;
    base_url: string;
    binding: string;
    reachable: boolean;
    models: LocalProbedModel[];
  }>;
  recommended: {
    runtime: string;
    label: string;
    base_url: string;
    binding: string;
    chat_model: string;
    embed_model: string;
    embed_dimension?: number | null;
    vision_model: string;
    effective_num_ctx: number;
    verified_16k?: boolean;
    low_context_warning: boolean;
    ctx_upgrade_hint: string;
  };
  steps: TaskStepItem[];
}

/** Resolve true embedding dimension from probe metadata or known families; returns undefined if unknown instead of hardcoding 1024. */
export function resolveLocalEmbeddingDimension(
  modelName: string,
  probe: LocalRuntimeProbeResponse | null,
): number | undefined {
  const clean = modelName.trim();
  if (!clean) return undefined;
  if (probe?.runtimes) {
    for (const rt of probe.runtimes) {
      const hit = rt.models.find((m) => m.name === clean);
      if (hit && typeof hit.embedding_dimension === "number" && hit.embedding_dimension > 0) {
        return hit.embedding_dimension;
      }
    }
  }
  if (
    probe?.recommended?.embed_model === clean &&
    typeof probe.recommended.embed_dimension === "number" &&
    probe.recommended.embed_dimension > 0
  ) {
    return probe.recommended.embed_dimension;
  }
  if (/qwen3[-_]?embedding[:/-]?8b/i.test(clean)) return 4096;
  if (/qwen3[-_]?embedding[:/-]?4b/i.test(clean)) return 2560;
  if (/qwen3[-_]?embedding[:/-]?0\.6b/i.test(clean)) return 1024;
  if (/text-embedding-3-large/i.test(clean)) return 3072;
  if (/text-embedding-3-small|text-embedding-ada-002/i.test(clean)) return 1536;
  if (/bge[-_]?m3|bge[-_]?large|mxbai[-_]?embed[-_]?large|e5[-_]?large|snowflake-arctic-embed/i.test(clean)) {
    return 1024;
  }
  if (/nomic[-_]?embed|bge[-_]?base|e5[-_]?base|gte[-_]?base|jina-embeddings-v2-base/i.test(clean)) {
    return 768;
  }
  if (/all[-_]?minilm|bge[-_]?small|e5[-_]?small|gte[-_]?small/i.test(clean)) {
    return 384;
  }
  return undefined;
}

export type ManualLocalPresetId = "ollama" | "lmstudio" | "vllm";

export const MANUAL_LOCAL_PRESETS: ReadonlyArray<{
  id: ManualLocalPresetId;
  label: string;
  baseUrl: string;
  binding: "ollama" | "openai";
  defaultKey: string;
  placeholderModel: string;
}> = [
  {
    id: "ollama",
    label: "Ollama (:11434)",
    baseUrl: "http://127.0.0.1:11434/v1",
    binding: "ollama",
    defaultKey: "ollama",
    placeholderModel: "qwen2.5:7b",
  },
  {
    id: "lmstudio",
    label: "LM Studio (:1234)",
    baseUrl: "http://127.0.0.1:1234/v1",
    binding: "openai",
    defaultKey: "lm-studio",
    placeholderModel: "qwen2.5-7b-instruct",
  },
  {
    id: "vllm",
    label: "vLLM / llama.cpp (:8000)",
    baseUrl: "http://127.0.0.1:8000/v1",
    binding: "openai",
    defaultKey: "local",
    placeholderModel: "Qwen/Qwen2.5-7B-Instruct",
  },
];

export function normalizeManualLocalUrl(raw: string, preset: ManualLocalPresetId): string {
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed) {
    return MANUAL_LOCAL_PRESETS.find((p) => p.id === preset)?.baseUrl ?? "http://127.0.0.1:11434/v1";
  }
  const withScheme = /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
  if (/\/v1$/i.test(withScheme)) return withScheme;
  return `${withScheme}/v1`;
}


export type LocalSelections = { chat: string; embedding: string; vision: string };

export async function probeLocalRuntime(signal?: AbortSignal): Promise<LocalRuntimeProbeResponse> {
  const response = await apiFetch(apiUrl("/api/settings/local-runtimes/probe"), { signal });
  if (!response.ok) throw new Error("Cannot probe local runtimes");
  const result = await response.json() as LocalRuntimeProbeResponse;
  return {
    ...result,
    runtimes: Array.isArray(result.runtimes) ? result.runtimes : [],
    recommended: result.recommended ?? {
      runtime: "", label: "", base_url: "", binding: "", chat_model: "", embed_model: "",
      vision_model: "", effective_num_ctx: 0, low_context_warning: false, ctx_upgrade_hint: "",
    },
  };
}

export async function bindLocalModels(probe: LocalRuntimeProbeResponse, selected: LocalSelections, signal?: AbortSignal) {
  const rec = probe.recommended;
  const available = probe.runtimes.find(runtime => runtime.id === rec.runtime)?.models ?? [];
  for (const [slot, name] of Object.entries(selected)) {
    if (!name && slot !== "chat") continue;
    if (!available.some(model => model.name === name && model.slots.includes(slot))) {
      throw new Error("The selected model does not support the requested role.");
    }
  }
  const runtimeId = rec.runtime || "ollama";
  const profileId = "wizard-local-" + runtimeId;
  const post = async (path: string, data: object, method = "POST") => {
    const response = await apiFetch(apiUrl(path), { method, signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    if (!response.ok) throw new Error(String((await response.json().catch(() => ({}))).detail || response.status));
  };
  const profile = { id: profileId, name: rec.label || runtimeId, binding: rec.binding, provider: rec.binding,
    base_url: rec.base_url, api_key: runtimeId === "ollama" ? "ollama" : "lm-studio", api_version: "" };
  const models: Array<Record<string, unknown>> = [{ id: "wizard-local-chat", name: selected.chat, model: selected.chat }];
  if (selected.vision) models.push({ id: "wizard-local-vision", name: selected.vision, model: selected.vision, capabilities: { vision: true } });
  await post("/api/settings/apply/provider", { service: "llm", activate: true, active_model_id: "wizard-local-chat", profile: { ...profile, models } });
  invalidateLLMOptionsCache();
  if (selected.vision) {
    try {
      await post("/api/settings/document-parsing", { image_description_model: { profile_id: profileId, model_id: "wizard-local-vision" } }, "PUT");
    } catch { throw new Error("wizard.localVisionSaveFailed"); }
  }
  if (selected.embedding) {
    const model = { id: "wizard-local-embed", name: selected.embedding, model: selected.embedding,
      dimension: resolveLocalEmbeddingDimension(selected.embedding, probe) };
    await post("/api/settings/apply/provider", { service: "embedding", activate: true, active_model_id: model.id,
      profile: { ...profile, id: "wizard-local-embed-" + runtimeId, name: profile.name + " Embedding", models: [model] } });
  }
}

export interface PullUpdate {
  status?: string;
  total?: number;
  completed?: number;
  model?: string;
  activated?: boolean;
  verified_16k?: boolean;
  effective_num_ctx?: number;
}

export async function pullLocalModel(model: string, signal: AbortSignal, report: (kind: string, data: PullUpdate) => void) {
  const response = await apiFetch(apiUrl("/api/settings/local-runtimes/pull"), {
    method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model }),
  });
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "onboarding.localPullFailed");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let terminal: PullUpdate | undefined;
  try {
    while (!terminal) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const records = buffer.split(/\r?\n\r?\n/);
      buffer = records.pop() || "";
      for (const record of records) {
        const lines = record.split(/\r?\n/);
        const kind = lines.find(line => line.startsWith("event:"))?.slice(6).trim();
        const raw = lines.filter(line => line.startsWith("data:")).map(line => line.slice(5).trimStart()).join("\n");
        if (!kind || !raw) continue;
        const payload: PullUpdate = JSON.parse(raw);
        if (kind === "error") throw new Error("onboarding.localPullFailed");
        report(kind, payload);
        if (kind === "done") terminal = payload;
      }
      if (done && !terminal) throw new Error("onboarding.localPullInterrupted");
    }
    return terminal;
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
