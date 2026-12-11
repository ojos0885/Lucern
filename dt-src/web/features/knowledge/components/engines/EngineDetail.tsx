"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  Boxes,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleSlash,
  Database,
  ExternalLink,
  Loader2,
  RefreshCw,
  Settings2,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import {
  getEngineModelOptions,
  getEnginePreflight,
  getLlamaIndexConfig,
  setEngineActiveModel,
  testLlamaIndexRerank,
  updateLlamaIndexConfig,
  type EnginePreflight,
  type LlamaIndexConfig,
  type LlamaIndexRerankTestResult,
  type ModelOptionsByKind,
  type RagProviderSummary,
} from "@/features/knowledge/api/engines";
import {
  kbDocCount,
  kbProvider,
  providerConnectionStatus,
  resolveKbStatus,
  type KnowledgeBase,
  type ProviderConnectionStatus,
} from "@/lib/knowledge-helpers";
import KnowledgeEngineIcon from "@/components/knowledge/KnowledgeEngineIcon";

export interface EngineDetailProps {
  provider: RagProviderSummary;
  kbs: KnowledgeBase[];
  onBack: () => void;
  onOpenKb: (name: string) => void;
  onSelectMode: (providerId: string, mode: string) => Promise<void> | void;
  /** Called after a config change so the parent can refresh provider state. */
  onChanged: () => void;
  onError: (message: string) => void;
}

const ENGINE_MODEL_KINDS: Record<string, ("llm" | "embedding")[]> = {
  native: ["embedding"],
  llamaindex: ["embedding"],
  "pageindex-oss": ["llm"],
};

const MODEL_KIND_LABEL: Record<string, string> = {
  llm: "Chat model",
  embedding: "Embedding model",
};

const ENGINE_PREREQUISITES: Record<string, string> = {
  native:
    "Native zero-dependency vector + SQLite FTS5 hybrid retrieval — works out of the box with your selected embedding model.",
  llamaindex:
    "Native zero-dependency vector + SQLite FTS5 hybrid retrieval — works out of the box with your selected embedding model.",
  "pageindex-oss":
    "Local chunkless and vectorless indexing. Accepts PDF files and uses the globally active chat model credential for indexing; the index remains readable after model changes.",
};

function StatusBadge({ status }: { status: ProviderConnectionStatus }) {
  const { t } = useTranslation();
  if (status === "ready") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10.5px] font-medium text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-300">
        <Check className="h-3 w-3" />
        {t("Ready")}
      </span>
    );
  }
  if (status === "needs_key") {
    return (
      <span className="inline-flex items-center rounded-full bg-amber-100 px-2 py-0.5 text-[10.5px] font-medium text-amber-700 dark:bg-amber-950/30 dark:text-amber-300">
        {t("Needs key")}
      </span>
    );
  }
  if (status === "needs_setup") {
    return (
      <span className="inline-flex items-center rounded-full bg-sky-100 px-2 py-0.5 text-[10.5px] font-medium text-sky-700 dark:bg-sky-950/30 dark:text-sky-300">
        {t("Needs setup")}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--muted-foreground)]">
      {t("Not installed")}
    </span>
  );
}

function Section({
  label,
  icon: Icon,
  children,
}: {
  label: string;
  icon: LucideIcon;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-7">
      <h2 className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-wide text-[var(--muted-foreground)]">
        <Icon className="h-3.5 w-3.5" />
        {label}
      </h2>
      {children}
    </section>
  );
}

function NumberField({
  label,
  hint,
  value,
  min,
  max,
  onChange,
  disabled,
}: {
  label: string;
  hint?: string;
  value: number;
  min: number;
  max: number;
  onChange: (next: number) => void;
  disabled?: boolean;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[12px] font-medium text-[var(--foreground)]">
        {label}
      </span>
      <input
        type="number"
        min={min}
        max={max}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[13px] text-[var(--foreground)] outline-none transition-colors focus:border-foreground/25 disabled:opacity-50"
      />
      {hint && (
        <span className="text-[11px] text-[var(--muted-foreground)]">
          {hint}
        </span>
      )}
    </label>
  );
}

function TextField({
  label,
  hint,
  value,
  maxLength,
  onChange,
}: {
  label: string;
  hint?: string;
  value: string;
  maxLength: number;
  onChange: (next: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[12px] font-medium text-[var(--foreground)]">
        {label}
      </span>
      <input
        type="text"
        value={value}
        maxLength={maxLength}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[13px] text-[var(--foreground)] outline-none transition-colors focus:border-foreground/25"
      />
      {hint && (
        <span className="text-[11px] text-[var(--muted-foreground)]">
          {hint}
        </span>
      )}
    </label>
  );
}

function FormSkeleton() {
  return (
    <div className="flex items-center justify-center rounded-2xl border border-[var(--border)] py-10">
      <Loader2 className="h-4 w-4 animate-spin text-[var(--muted-foreground)]" />
    </div>
  );
}

const CLOUD_RERANK_PRESETS: readonly {
  id: string;
  label: string;
  url: string;
  model: string;
}[] = [
  {
    id: "siliconflow",
    label: "SiliconFlow",
    url: "https://api.siliconflow.cn/v1/rerank",
    model: "BAAI/bge-reranker-v2-m3",
  },
  {
    id: "jina",
    label: "Jina",
    url: "https://api.jina.ai/v1/rerank",
    model: "jina-reranker-v2-base-multilingual",
  },
  {
    id: "cohere",
    label: "Cohere",
    url: "https://api.cohere.com/v2/rerank",
    model: "rerank-v3.5",
  },
  {
    id: "dashscope",
    label: "DashScope",
    url: [
      "https://dashscope.aliyuncs.com",
      "api",
      "v1",
      "services/rerank/text-rerank/text-rerank",
    ].join("/"),
    model: "gte-rerank-v2",
  },
  {
    id: "voyage",
    label: "Voyage",
    url: "https://api.voyageai.com/v1/rerank",
    model: "rerank-2",
  },
];

/* -------------------------- LlamaIndex config form ------------------------ */

export function LlamaIndexForm({
  onChanged,
  onError,
}: {
  onChanged: () => void;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  const [loaded, setLoaded] = useState<LlamaIndexConfig | null>(null);
  const [form, setForm] = useState<LlamaIndexConfig | null>(null);
  const [rerankerApiKeyDraft, setRerankerApiKeyDraft] = useState("");
  const [clearRerankerApiKey, setClearRerankerApiKey] = useState(false);
  const [testingRerank, setTestingRerank] = useState(false);
  const [rerankTestResult, setRerankTestResult] =
    useState<LlamaIndexRerankTestResult | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getLlamaIndexConfig({ force: true })
      .then((cfg) => {
        if (cancelled) return;
        setLoaded(cfg);
        setForm(cfg);
        setRerankerApiKeyDraft("");
        setClearRerankerApiKey(false);
        setRerankTestResult(null);
      })
      .catch((err) =>
        onError(err instanceof Error ? err.message : String(err)),
      );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const dirty = useMemo(
    () =>
      (!!form && !!loaded && JSON.stringify(form) !== JSON.stringify(loaded)) ||
      rerankerApiKeyDraft.trim().length > 0 ||
      clearRerankerApiKey,
    [form, loaded, rerankerApiKeyDraft, clearRerankerApiKey],
  );

  if (!form) {
    return <FormSkeleton />;
  }

  const set = (patch: Partial<LlamaIndexConfig>) => {
    if (
      "reranker_model" in patch ||
      "reranker_api_url" in patch
    ) {
      setRerankTestResult(null);
    }
    setForm((prev) => (prev ? { ...prev, ...patch } : prev));
  };

  const canTestCloudRerank = Boolean(
    (form.reranker_api_url ?? "").trim() && (form.reranker_model ?? "").trim(),
  );

  const handleTestRerank = async () => {
    if (!canTestCloudRerank || testingRerank) return;
    setTestingRerank(true);
    setRerankTestResult(null);
    try {
      const result = await testLlamaIndexRerank({
        reranker_api_url: (form.reranker_api_url ?? "").trim(),
        reranker_model: (form.reranker_model ?? "").trim(),
        ...(rerankerApiKeyDraft.trim()
          ? { reranker_api_key: rerankerApiKeyDraft.trim() }
          : {}),
      });
      setRerankTestResult(result);
    } catch (err) {
      setRerankTestResult({
        ok: false,
        latency_ms: 0,
        wire_format: "",
        status_code: null,
        error_code: "request_error",
        message: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setTestingRerank(false);
    }
  };

  const save = async () => {
    if (!form) return;
    setSaving(true);
    try {
      const next = await updateLlamaIndexConfig({
        retrieval_profile: form.retrieval_profile,
        top_k: form.top_k,
        vector_top_k_multiplier: form.vector_top_k_multiplier,
        bm25_top_k_multiplier: form.bm25_top_k_multiplier,
        reranker_model: form.reranker_model,
        reranker_api_url: form.reranker_api_url ?? "",
        ...(clearRerankerApiKey
          ? { clear_reranker_api_key: true }
          : rerankerApiKeyDraft.trim()
            ? { reranker_api_key: rerankerApiKeyDraft.trim() }
            : {}),
        rerank_top_k: form.rerank_top_k,
        visual_on_hit: form.visual_on_hit ?? "auto",
        vector_index_type: form.vector_index_type,
        hnsw_m: form.hnsw_m,
        hnsw_ef_construction: form.hnsw_ef_construction,
        hnsw_ef_search: form.hnsw_ef_search,
        chunk_size: form.chunk_size,
        chunk_overlap: form.chunk_overlap,
        image_description_concurrency: form.image_description_concurrency,
        image_description_timeout_seconds:
          form.image_description_timeout_seconds,
      });
      setLoaded(next);
      setForm(next);
      setRerankerApiKeyDraft("");
      setClearRerankerApiKey(false);
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const isHybrid = form.retrieval_profile === "hybrid";
  const isHnsw = form.vector_index_type === "hnsw";
  const profiles: {
    id: LlamaIndexConfig["retrieval_profile"];
    desc: string;
  }[] = [
    {
      id: "hybrid",
      desc: "BM25 keyword + vector semantic retrieval, fused and re-ranked. More robust recall.",
    },
    {
      id: "vector",
      desc: "Vector semantic retrieval only. Faster, but leans entirely on embedding quality.",
    },
  ];

  const vectorIndexes: {
    id: LlamaIndexConfig["vector_index_type"];
    desc: string;
  }[] = [
    {
      id: "flat",
      desc: "Exact nearest-neighbor search. Best for small and medium knowledge bases.",
    },
    {
      id: "hnsw",
      desc: "Approximate graph search for large knowledge bases. Faster at scale with a small recall trade-off.",
    },
  ];

  return (
    <div className="space-y-6 rounded-2xl border border-[var(--border)] p-4">
      <div>
        <div className="mb-2 text-[12px] font-medium text-[var(--foreground)]">
          {t("Retrieval profile")}
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {profiles.map((p) => {
            const active = form.retrieval_profile === p.id;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => set({ retrieval_profile: p.id })}
                className={`flex flex-col gap-1 rounded-xl border p-3 text-left transition-colors ${
                  active
                    ? "border-[var(--primary)] bg-primary/5"
                    : "border-[var(--border)] hover:border-[var(--ring)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12.5px] font-medium text-[var(--foreground)]">
                    {p.id}
                  </span>
                  {active && (
                    <Check className="h-3.5 w-3.5 text-[var(--primary)]" />
                  )}
                </div>
                <span className="text-[11.5px] leading-snug text-[var(--muted-foreground)]">
                  {t(p.desc)}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <NumberField
          label={t("Results per query")}
          value={form.top_k}
          min={1}
          max={50}
          onChange={(v) => set({ top_k: v })}
        />
        <NumberField
          label={t("Vector candidate ×")}
          hint={isHybrid ? undefined : t("Used by hybrid only")}
          value={form.vector_top_k_multiplier}
          min={1}
          max={10}
          disabled={!isHybrid}
          onChange={(v) => set({ vector_top_k_multiplier: v })}
        />
        <NumberField
          label={t("Keyword candidate ×")}
          hint={isHybrid ? undefined : t("Used by hybrid only")}
          value={form.bm25_top_k_multiplier}
          min={1}
          max={10}
          disabled={!isHybrid}
          onChange={(v) => set({ bm25_top_k_multiplier: v })}
        />
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <span className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Reranking")}
          </span>
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("Applies on the next query")}
          </span>
        </div>
        {(form.rerank_health?.consecutive_failures ?? 0) >= 2 &&
          Boolean((form.reranker_api_url ?? "").trim()) && (
            <div
              role="status"
              data-testid="llamaindex-rerank-degraded-banner"
              className="mb-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300/60 bg-amber-50/80 px-3 py-2 text-[11.5px] text-amber-900 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-200"
            >
              <span>
                {t(
                  "Cloud rerank failed {{count}} times in a row ({{error}}) and fell back to hybrid retrieval.",
                  {
                    count: form.rerank_health?.consecutive_failures ?? 2,
                    error: form.rerank_health?.last_error || "error",
                  },
                )}
              </span>
              <button
                type="button"
                disabled={!canTestCloudRerank || testingRerank}
                onClick={() => void handleTestRerank()}
                className="font-medium underline underline-offset-2 hover:opacity-80 disabled:opacity-45"
              >
                {t("Test Rerank connection")}
              </button>
            </div>
          )}
        <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("Cloud presets:")}
          </span>
          {CLOUD_RERANK_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              data-testid={`llamaindex-rerank-preset-${preset.id}`}
              onClick={() =>
                set({
                  reranker_api_url: preset.url,
                  reranker_model: preset.model,
                })
              }
              className="rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
            >
              {preset.label}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[2fr_1fr]">
          <TextField
            label={t("Reranker model")}
            hint={t(
              "Leave empty to disable. Supports cloud rerank APIs (e.g. BAAI/bge-reranker-v2-m3, rerank-v3.5) or local cross-encoders.",
            )}
            value={form.reranker_model}
            maxLength={200}
            onChange={(v) => set({ reranker_model: v })}
          />
          <NumberField
            label={t("Rerank candidates")}
            value={form.rerank_top_k}
            min={1}
            max={100}
            onChange={(v) => set({ rerank_top_k: v })}
          />
        </div>
        <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1">
            <span className="text-[12px] font-medium text-[var(--foreground)]">
              {t("Cloud Rerank API URL")}
            </span>
            <input
              type="url"
              data-testid="llamaindex-reranker-api-url"
              value={form.reranker_api_url ?? ""}
              maxLength={500}
              placeholder="https://api.siliconflow.cn/v1/rerank"
              onChange={(e) => set({ reranker_api_url: e.target.value })}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[13px] text-[var(--foreground)] outline-none transition-colors focus:border-foreground/25"
            />
            <span className="text-[11px] text-[var(--muted-foreground)]">
              {t(
                "Optional HTTP(S) endpoint. Compatible with SiliconFlow, Jina, Cohere, DashScope, and Voyage. Leave empty for local rerank.",
              )}
            </span>
          </label>
          <label className="flex flex-col gap-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-medium text-[var(--foreground)]">
                {t("Cloud Rerank API Key")}
              </span>
              {form.reranker_api_key_set && !clearRerankerApiKey && (
                <div className="flex items-center gap-2">
                  <span
                    data-testid="llamaindex-reranker-api-key-saved"
                    className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300"
                  >
                    {t("Key saved")}
                  </span>
                  <button
                    type="button"
                    data-testid="llamaindex-reranker-api-key-clear"
                    onClick={() => {
                      setClearRerankerApiKey(true);
                      setRerankerApiKeyDraft("");
                    }}
                    className="text-[11px] text-[var(--muted-foreground)] underline underline-offset-2 hover:text-[var(--foreground)]"
                  >
                    {t("Clear")}
                  </button>
                </div>
              )}
            </div>
            <input
              type="password"
              data-testid="llamaindex-reranker-api-key"
              value={rerankerApiKeyDraft}
              maxLength={400}
              autoComplete="off"
              placeholder={
                form.reranker_api_key_set && !clearRerankerApiKey
                  ? t("Leave blank to keep saved key")
                  : "sk-..."
              }
              onChange={(e) => {
                setRerankerApiKeyDraft(e.target.value);
                setRerankTestResult(null);
                if (clearRerankerApiKey) setClearRerankerApiKey(false);
              }}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[13px] text-[var(--foreground)] outline-none transition-colors focus:border-foreground/25"
            />
            <span className="text-[11px] text-[var(--muted-foreground)]">
              {t("Stored write-only on the server and never sent back to the browser.")}
            </span>
          </label>
        </div>
        <div className="mt-2.5 flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            data-testid="llamaindex-rerank-test-btn"
            disabled={!canTestCloudRerank || testingRerank}
            onClick={() => void handleTestRerank()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-45"
          >
            {testingRerank ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ShieldCheck className="h-3.5 w-3.5" />
            )}
            <span>
              {testingRerank ? t("Testing…") : t("Test Rerank connection")}
            </span>
          </button>
          {rerankTestResult && (
            <span
              role="status"
              data-testid="llamaindex-rerank-test-status"
              className={`inline-flex items-center gap-1.5 text-[11.5px] ${
                rerankTestResult.ok
                  ? "text-emerald-700 dark:text-emerald-300"
                  : "text-red-600 dark:text-red-400"
              }`}
            >
              {rerankTestResult.ok ? (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  <span>
                    {t("Connected ({{ms}} ms · {{style}})", {
                      ms: rerankTestResult.latency_ms,
                      style: rerankTestResult.wire_format || "standard",
                    })}
                  </span>
                </>
              ) : (
                <>
                  <XCircle className="h-3.5 w-3.5 shrink-0" />
                  <span>{rerankTestResult.message}</span>
                </>
              )}
            </span>
          )}
        </div>
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <span className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Visual-on-Hit PDF inspection")}
          </span>
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("Vision-capable chat models only")}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {(
            [
              {
                id: "auto",
                label: t("Auto (Recommended)"),
                desc: t(
                  "Render up to 2 hit PDF pages when figures, tables, scans, or visual intent are detected.",
                ),
              },
              {
                id: "always",
                label: t("Always"),
                desc: t("Always pass top hit PDF page renders to vision models."),
              },
              {
                id: "off",
                label: t("Off"),
                desc: t("Use retrieved text passages only without rendering PDF pages."),
              },
            ] as const
          ).map((opt) => {
            const active = (form.visual_on_hit ?? "auto") === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                data-testid={`llamaindex-visual-on-hit-${opt.id}`}
                onClick={() => set({ visual_on_hit: opt.id })}
                className={`flex flex-col gap-1 rounded-xl border p-3 text-left transition-colors ${
                  active
                    ? "border-[var(--primary)] bg-primary/5"
                    : "border-[var(--border)] hover:border-[var(--ring)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12.5px] font-medium text-[var(--foreground)]">
                    {opt.label}
                  </span>
                  {active && <Check className="h-3.5 w-3.5 text-[var(--primary)]" />}
                </div>
                <span className="text-[11.5px] leading-snug text-[var(--muted-foreground)]">
                  {opt.desc}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <span className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Vector index")}
          </span>
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("Applies on the next full re-index")}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {vectorIndexes.map((indexType) => {
            const active = form.vector_index_type === indexType.id;
            return (
              <button
                key={indexType.id}
                type="button"
                onClick={() => set({ vector_index_type: indexType.id })}
                className={`flex flex-col gap-1 rounded-xl border p-3 text-left transition-colors ${
                  active
                    ? "border-[var(--primary)] bg-primary/5"
                    : "border-[var(--border)] hover:border-[var(--ring)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12.5px] font-medium text-[var(--foreground)]">
                    {indexType.id}
                  </span>
                  {active && (
                    <Check className="h-3.5 w-3.5 text-[var(--primary)]" />
                  )}
                </div>
                <span className="text-[11.5px] leading-snug text-[var(--muted-foreground)]">
                  {t(indexType.desc)}
                </span>
              </button>
            );
          })}
        </div>
        {isHnsw && (
          <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <NumberField
              label={t("HNSW graph degree")}
              value={form.hnsw_m}
              min={4}
              max={64}
              onChange={(v) => set({ hnsw_m: v })}
            />
            <NumberField
              label={t("HNSW construction candidates")}
              value={form.hnsw_ef_construction}
              min={16}
              max={512}
              onChange={(v) => set({ hnsw_ef_construction: v })}
            />
            <NumberField
              label={t("HNSW search candidates")}
              value={form.hnsw_ef_search}
              min={1}
              max={512}
              onChange={(v) => set({ hnsw_ef_search: v })}
            />
          </div>
        )}
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <span className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Chunking")}
          </span>
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("Applies on the next re-index")}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <NumberField
            label={t("Chunk size")}
            value={form.chunk_size}
            min={64}
            max={8192}
            onChange={(v) => set({ chunk_size: v })}
          />
          <NumberField
            label={t("Chunk overlap")}
            value={form.chunk_overlap}
            min={0}
            max={Math.max(0, form.chunk_size - 1)}
            onChange={(v) => set({ chunk_overlap: v })}
          />
        </div>
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <span className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Image descriptions")}
          </span>
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("Applies on the next image indexing run")}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <NumberField
            label={t("Concurrent image descriptions")}
            value={form.image_description_concurrency}
            min={1}
            max={16}
            onChange={(v) => set({ image_description_concurrency: v })}
          />
          <NumberField
            label={t("Per-image timeout (seconds)")}
            value={form.image_description_timeout_seconds}
            min={5}
            max={600}
            onChange={(v) => set({ image_description_timeout_seconds: v })}
          />
        </div>
      </div>

      <div className="flex justify-end">
        <button
          type="button"
          onClick={() => void save()}
          disabled={!dirty || saving}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {t("Save changes")}
        </button>
      </div>
    </div>
  );
}

/* ----------------------------- Models section ----------------------------- */

function ModelsSection({
  providerId,
  onError,
}: {
  providerId: string;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  const kinds = useMemo(
    () => ENGINE_MODEL_KINDS[providerId] ?? [],
    [providerId],
  );
  const [data, setData] = useState<ModelOptionsByKind | null>(null);
  const [failed, setFailed] = useState(false);
  const [busyKind, setBusyKind] = useState<string | null>(null);

  useEffect(() => {
    if (kinds.length === 0) return;
    let cancelled = false;
    setData(null);
    setFailed(false);
    getEngineModelOptions(kinds)
      .then((d) => !cancelled && setData(d))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [kinds]);

  const select = useCallback(
    async (kind: string, profileId: string, modelId: string) => {
      setBusyKind(kind);
      try {
        const updated = await setEngineActiveModel(kind, profileId, modelId);
        setData((prev) => (prev ? { ...prev, [kind]: updated } : prev));
      } catch (err) {
        onError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusyKind(null);
      }
    },
    [onError],
  );

  if (kinds.length === 0) return null;

  return (
    <Section label={t("Models")} icon={Boxes}>
      {failed ? (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-[var(--border)] p-4">
          <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {t(
              "This engine uses your active chat and embedding models. Manage them in the model catalog.",
            )}
          </p>
          <Link
            href="/settings"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)]"
          >
            {t("Open catalog")}
            <ExternalLink className="h-3 w-3" />
          </Link>
        </div>
      ) : !data ? (
        <FormSkeleton />
      ) : (
        <div className="space-y-4 rounded-2xl border border-[var(--border)] p-4">
          {kinds.map((kind) => {
            const entry = data[kind];
            const activeKey = `${entry?.active.profile_id ?? ""}::${entry?.active.model_id ?? ""}`;
            const hasOptions = (entry?.options.length ?? 0) > 0;
            return (
              <div key={kind} className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-medium text-[var(--foreground)]">
                    {t(MODEL_KIND_LABEL[kind] ?? kind)}
                  </span>
                  {busyKind === kind && (
                    <Loader2 className="h-3 w-3 animate-spin text-[var(--muted-foreground)]" />
                  )}
                </div>
                {hasOptions ? (
                  <select
                    value={activeKey}
                    disabled={busyKind === kind}
                    onChange={(e) => {
                      const [pid, mid] = e.target.value.split("::");
                      void select(kind, pid, mid);
                    }}
                    className="w-full cursor-pointer rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[13px] text-[var(--foreground)] outline-none transition-colors focus:border-foreground/25 disabled:opacity-50"
                  >
                    {entry!.options.map((o) => (
                      <option
                        key={`${o.profile_id}::${o.model_id}`}
                        value={`${o.profile_id}::${o.model_id}`}
                      >
                        {o.label}
                        {o.detail ? ` · ${o.detail}` : ""}
                      </option>
                    ))}
                  </select>
                ) : (
                  <Link
                    href="/settings"
                    className="inline-flex w-fit items-center gap-1.5 rounded-lg border border-dashed border-[var(--border)] px-3 py-1.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                  >
                    {t("No models configured — open catalog")}
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                )}
              </div>
            );
          })}
        </div>
      )}
    </Section>
  );
}

/* ----------------------- Requirements & environment ----------------------- */

function CheckRow({
  ok,
  optional,
  label,
  detail,
}: {
  ok: boolean;
  optional: boolean;
  label: string;
  detail: string;
}) {
  const { t } = useTranslation();
  const Icon = ok ? CheckCircle2 : optional ? CircleSlash : XCircle;
  const tone = ok
    ? "text-emerald-600 dark:text-emerald-400"
    : optional
      ? "text-[var(--muted-foreground)]"
      : "text-red-600 dark:text-red-400";
  return (
    <li className="flex items-start gap-2">
      <Icon className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${tone}`} />
      <div className="min-w-0">
        <span className="text-[12px] text-[var(--foreground)]">{t(label)}</span>
        {optional && (
          <span className="ml-1.5 text-[10px] text-[var(--muted-foreground)]">
            ({t("optional")})
          </span>
        )}
        {detail && (
          <div className="text-[11px] leading-snug text-[var(--muted-foreground)]">
            {t(detail)}
          </div>
        )}
      </div>
    </li>
  );
}

function EnvRequirements({
  providerId,
  defaultOpen,
  onError,
}: {
  providerId: string;
  defaultOpen: boolean;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(defaultOpen);
  const [report, setReport] = useState<EnginePreflight | null>(null);
  const [checking, setChecking] = useState(false);
  const prereq = ENGINE_PREREQUISITES[providerId];

  const runCheck = async () => {
    setChecking(true);
    try {
      setReport(await getEnginePreflight(providerId));
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setChecking(false);
    }
  };

  return (
    <section className="mt-7">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between rounded-lg py-1 text-left"
        aria-expanded={open}
      >
        <span className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wide text-[var(--muted-foreground)]">
          <ShieldCheck className="h-3.5 w-3.5" />
          {t("Requirements & environment")}
        </span>
        <ChevronDown
          className={`h-4 w-4 text-[var(--muted-foreground)] transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>
      {open && (
        <div className="mt-3 space-y-3 rounded-2xl border border-[var(--border)] p-4">
          {prereq && (
            <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
              {t(prereq)}
            </p>
          )}
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => void runCheck()}
              disabled={checking}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] disabled:opacity-50"
            >
              {checking ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              {t("Check environment")}
            </button>
            {report && (
              <span
                className={`inline-flex items-center gap-1 text-[11.5px] font-medium ${
                  report.ok
                    ? "text-emerald-600 dark:text-emerald-400"
                    : "text-amber-600 dark:text-amber-400"
                }`}
              >
                {report.ok ? t("Ready to use") : t("Not ready")}
              </span>
            )}
          </div>
          {report && (
            <ul className="space-y-1.5 border-t border-[var(--border)] pt-3">
              {report.checks.map((c) => (
                <CheckRow
                  key={c.key}
                  ok={c.ok}
                  optional={c.optional}
                  label={c.label}
                  detail={c.detail}
                />
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

/* ------------------------------ Main component ---------------------------- */

export default function EngineDetail({
  provider,
  kbs,
  onBack,
  onOpenKb,
  onChanged,
  onError,
}: EngineDetailProps) {
  const { t } = useTranslation();
  const status = providerConnectionStatus(provider);

  const engineKbs = useMemo(
    () =>
      kbs.filter((kb) => {
        const p = kbProvider(kb);
        if (p === provider.id) return true;
        return (
          (provider.id === "native" || provider.id === "llamaindex") &&
          (p === "native" || p === "llamaindex")
        );
      }),
    [kbs, provider.id],
  );

  return (
    <div className="flex-1 overflow-y-auto bg-[var(--background)]">
      <div className="mx-auto max-w-3xl px-6 py-8">
        <button
          type="button"
          onClick={onBack}
          className="mb-3 inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          {t("materialsLibrary.backToParsingSettings")}
        </button>

        <div className="flex items-start gap-3">
          <KnowledgeEngineIcon
            engine={provider.id}
            size={38}
            className="mt-0.5"
          />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-serif text-[20px] font-semibold tracking-tight text-[var(--foreground)]">
                {provider.name}
              </h1>
              <StatusBadge status={status} />
            </div>
            <p className="mt-1 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
              {provider.description}
            </p>
          </div>
        </div>

        <EnvRequirements
          providerId={provider.id}
          defaultOpen={status !== "ready"}
          onError={onError}
        />

        {(provider.id === "native" || provider.id === "llamaindex") && (
          <Section label={t("Retrieval & chunking")} icon={Settings2}>
            <LlamaIndexForm onChanged={onChanged} onError={onError} />
          </Section>
        )}

        <ModelsSection providerId={provider.id} onError={onError} />

        <Section
          label={`${t("materialsLibrary.title")} · ${engineKbs.length}`}
          icon={Database}
        >
          {engineKbs.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-[var(--border)] px-4 py-8 text-center text-[12px] text-[var(--muted-foreground)]">
              {t("No knowledge bases use this engine yet.")}
            </div>
          ) : (
            <div className="overflow-hidden rounded-2xl border border-[var(--border)]">
              {engineKbs.map((kb, i) => {
                const docs = kbDocCount(kb);
                const ready = resolveKbStatus(kb) === "ready";
                return (
                  <button
                    key={kb.name}
                    type="button"
                    onClick={() => onOpenKb(kb.name)}
                    className={`flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors hover:bg-muted/40 ${
                      i > 0 ? "border-t border-[var(--border)]" : ""
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <KnowledgeEngineIcon engine={provider.id} size={24} />
                      <span
                        className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
                          ready
                            ? "bg-emerald-500"
                            : "bg-[var(--muted-foreground)]"
                        }`}
                      />
                      <span className="truncate text-[13px] font-medium text-[var(--foreground)]">
                        {kb.name}
                      </span>
                    </div>
                    {docs !== null && (
                      <span className="shrink-0 text-[11px] text-[var(--muted-foreground)]">
                        {docs} {t("docs")}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </Section>
      </div>
    </div>
  );
}
