"use client";

import dynamic from "next/dynamic";
import QuietLoading from "@/components/common/QuietLoading";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useStagedSettings } from "@/features/settings/store/useStagedSettings";
import { useCallback, useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileText, Loader2, Sigma, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SettingsPageHeader } from "@/components/settings/shared";
import { MinerUEngineSettings } from "@/components/settings/MinerUEngineSettings";
import { apiFetch, apiUrl } from "@/lib/api";
import { ImageDescriptionModelSetting } from "./ImageDescriptionModelSetting";
import { type EngineMeta, type DocumentParsingPayload, ENGINE_NAME_KEYS, ENGINE_DESCRIPTION_KEYS, type ScenarioPreset, PARSING_SCENARIOS } from "./parsing/engine-options";
import { TextOnlyPanel } from "./parsing/ParsingReadiness";
import { DoclingPanel } from "./parsing/DoclingPanel";
import { TikaPanel, MarkItDownPanel, LiteParsePanel } from "./parsing/LightweightEnginePanels";

const RetrievalEnginesAdvancedFold = dynamic(
  () => import("./parsing/RetrievalEnginesAdvancedFold"),
  { ssr: false },
);

function shouldAutoOpenEnginesFold(): boolean {
  if (typeof window === "undefined") return false;
  const params = new URLSearchParams(window.location.search);
  return (
    params.get("engines") === "1" ||
    params.get("advanced") === "engines" ||
    window.location.hash === "#retrieval-engines"
  );
}

export default function DocumentParsingSettingsPage() {
  const { t } = useTranslation();
  const [liveData, setLiveData] = useState<DocumentParsingPayload | null>(null);
  const [data, setData] = useStagedSettings("document-parsing", liveData, setLiveData);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [scenarioNotice, setScenarioNotice] = useState<{
    scenarioId: ScenarioPreset["id"];
    tone: "switched" | "uninstalled";
    message: string;
    installEngineId?: string;
  } | null>(null);
  const [quickInstallingEngine, setQuickInstallingEngine] = useState<string | null>(null);
  const [enginesFoldOpen, setEnginesFoldOpen] = useState<boolean>(
    shouldAutoOpenEnginesFold,
  );
  const { applying: busy, draftRevision } = useSettings();

  useEffect(() => {
    const syncFromUrl = () => {
      if (shouldAutoOpenEnginesFold()) {
        setEnginesFoldOpen(true);
      }
    };
    syncFromUrl();
    window.addEventListener("hashchange", syncFromUrl);
    window.addEventListener("popstate", syncFromUrl);
    return () => {
      window.removeEventListener("hashchange", syncFromUrl);
      window.removeEventListener("popstate", syncFromUrl);
    };
  }, []);

  const load = useCallback(async () => {
    setError(null);
    try {
      const response = await apiFetch(apiUrl("/api/settings/document-parsing"));
      const payload = (await response.json().catch(() => ({}))) as
        | DocumentParsingPayload
        | { detail?: string };
      if (!response.ok) {
        throw new Error(
          "detail" in payload && payload.detail
            ? payload.detail
            : t("Failed to load document parsing settings."),
        );
      }
      setLiveData(payload as DocumentParsingPayload);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return false;
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load, draftRevision]);

  // Availability is live metadata, even when the editable settings are a draft.
  const availableEngines = liveData?.available_engines ?? data?.available_engines ?? [];
  const readiness = liveData?.readiness ?? data?.readiness ?? {};

  const putDocumentParsing = async (body: Record<string, unknown>) => {
    setData((current) => {
      if (!current) return current;
      const engines = { ...current.engines };
      for (const [name, patch] of Object.entries((body.engines ?? {}) as Record<string, Record<string, unknown>>)) {
        engines[name] = { ...engines[name], ...patch };
      }
      return { ...current, ...body, engines } as DocumentParsingPayload;
    });
    return true;
  };

  return (
    <div>
      <SettingsPageHeader
        title={t("Document Parsing")}
        description={t(
          "How uploaded documents are converted into text for knowledge bases and question generation. Pick an engine and its options. Local model downloads are off by default — they only happen when you explicitly allow them.",
        )}
      />

      {loading && (
        <QuietLoading />
      )}

      {!loading && error && (
        <div role="alert" className="mb-5 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-[13px] text-red-600 dark:text-red-300">
          {error}
        </div>
      )}

      {!loading && data && (
        <>
          <div
            data-testid="parsing-builtin-reassurance"
            className="mb-6 rounded-xl border border-emerald-500/30 bg-emerald-500/8 px-4 py-3 text-[12.5px] leading-relaxed text-[var(--foreground)]"
          >
            <p className="font-medium text-emerald-700 dark:text-emerald-300">
              {t("parsing_builtin_ready_title", {
                defaultValue: "日常学习开箱即用：内置 PDF 提取 + 视觉模型已覆盖绝大多数教材与扫描卷",
              })}
            </p>
            <p className="mt-1 text-[12px] text-[var(--muted-foreground)]">
              {t("parsing_builtin_ready_desc", {
                defaultValue:
                  "无需下载动辄数 GB 的重型解析包即可正常读书与刷题；仅在批量解析复杂多栏论文或 Office 课件时，再按需一键选用下方轻量引擎。",
              })}
            </p>
          </div>
          <ImageDescriptionModelSetting
            value={data.image_description_model ?? null}
            disabled={busy}
            onChange={(selection) => putDocumentParsing({ image_description_model: selection })}
          />
          <section className="mb-8" data-testid="parsing-scenario-cards">
            <header className="mb-3">
              <div className="flex items-center gap-1.5">
                <Sparkles className="h-4 w-4 text-[var(--primary)]" aria-hidden="true" />
                <h2 className="text-[15px] font-semibold tracking-tight text-[var(--foreground)]">
                  {t("parsing_scenario_heading", { defaultValue: "按学习场景速选引擎" })}
                </h2>
              </div>
              <p className="mt-1 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
                {t("parsing_scenario_subtitle", {
                  defaultValue:
                    "不用逐个研究引擎参数：根据资料类型一键切换到本机已就绪的最佳解析器；未安装时仅提示安装指引，不会误切。",
                })}
              </p>
            </header>
            <div className="grid gap-2.5 sm:grid-cols-3">
              {PARSING_SCENARIOS.map((preset) => {
                const installedMatch = preset.preferredEngines
                  .map((id) => availableEngines.find((e) => e.id === id))
                  .find((e): e is EngineMeta => Boolean(e && e.available));
                const isSelected = Boolean(
                  installedMatch && data.engine === installedMatch.id,
                );
                const Icon =
                  preset.id === "stem_scan"
                    ? Sigma
                    : preset.id === "fast_pdf"
                      ? FileText
                      : FileSpreadsheet;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    data-testid={`parsing-scenario-${preset.id}`}
                    disabled={busy}
                    onClick={() => {
                      if (installedMatch) {
                        void putDocumentParsing({ engine: installedMatch.id });
                        setScenarioNotice({
                          scenarioId: preset.id,
                          tone: "switched",
                          message: t("parsing_scenario_switched", {
                            engine: installedMatch.name,
                            defaultValue: `已切换至已安装的推荐引擎：${installedMatch.name}（记得点击底部保存生效）`,
                          }),
                        });
                      } else {
                        const firstInstallable = preset.preferredEngines.find((id) =>
                          (data.installable ?? []).includes(id),
                        );
                        setScenarioNotice({
                          scenarioId: preset.id,
                          tone: "uninstalled",
                          message: t(preset.installHintKey),
                          installEngineId: firstInstallable,
                        });
                      }
                    }}
                    className={`flex flex-col items-start gap-1.5 rounded-xl border p-3.5 text-left transition-colors disabled:opacity-60 ${
                      isSelected
                        ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_7%,var(--card))]"
                        : "border-[var(--border)] bg-card/70 hover:border-[color-mix(in_srgb,var(--foreground)_28%,var(--border))]"
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]">
                        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          installedMatch
                            ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
                            : "border border-[var(--border)] text-[var(--muted-foreground)]"
                        }`}
                      >
                        {installedMatch
                          ? installedMatch.name
                          : t("Not installed")}
                      </span>
                    </div>
                    <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
                      {t(preset.titleKey)}
                    </span>
                    <span className="text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
                      {t(preset.descKey)}
                    </span>
                  </button>
                );
              })}
            </div>
            {scenarioNotice && (
              <div
                role="status"
                data-testid={
                  scenarioNotice.tone === "uninstalled"
                    ? "parsing-scenario-install-guide"
                    : "parsing-scenario-switched-banner"
                }
                className={`mt-3 rounded-xl border px-3.5 py-2.5 text-[12px] leading-relaxed ${
                  scenarioNotice.tone === "uninstalled"
                    ? "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-200"
                    : "border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{scenarioNotice.message}</span>
                  {scenarioNotice.tone === "uninstalled" && scenarioNotice.installEngineId && (
                    <button
                      type="button"
                      disabled={busy || quickInstallingEngine !== null}
                      onClick={async () => {
                        const targetEngine = scenarioNotice.installEngineId!;
                        setQuickInstallingEngine(targetEngine);
                        try {
                          const res = await apiFetch(
                            apiUrl("/api/settings/document-parsing/install"),
                            {
                              method: "POST",
                              headers: { "Content-Type": "application/json" },
                              body: JSON.stringify({ engine: targetEngine }),
                            },
                          );
                          const payload = (await res.json().catch(() => ({}))) as {
                            ok?: boolean;
                            message?: string;
                            detail?: string;
                          };
                          if (res.ok && payload.ok) {
                            setScenarioNotice({
                              scenarioId: scenarioNotice.scenarioId,
                              tone: "switched",
                              message: t("parsing_quick_install_started", {
                                engine: targetEngine,
                                defaultValue: `已启动 ${targetEngine} 一键安装，完成后可直接在当前卡片启用。`,
                              }),
                            });
                            void load();
                          } else {
                            setError(
                              payload.message ||
                                payload.detail ||
                                t("Failed to start installation."),
                            );
                          }
                        } catch (err) {
                          setError(err instanceof Error ? err.message : String(err));
                        } finally {
                          setQuickInstallingEngine(null);
                        }
                      }}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[var(--foreground)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--background)] transition-opacity hover:opacity-90 disabled:opacity-50"
                    >
                      {quickInstallingEngine === scenarioNotice.installEngineId ? (
                        <Loader2 className="h-3 w-3 animate-spin motion-reduce:animate-none" aria-hidden="true" />
                      ) : (
                        <Download className="h-3 w-3" aria-hidden="true" />
                      )}
                      {t("parsing_quick_install_btn", {
                        engine: scenarioNotice.installEngineId,
                        defaultValue: `一键安装 ${scenarioNotice.installEngineId}`,
                      })}
                    </button>
                  )}
                </div>
              </div>
            )}
          </section>
          <section className="mb-10">
            <header className="mb-3">
              <h2 className="text-[15px] font-semibold tracking-tight text-[var(--foreground)]">
                {t("Engine")}
              </h2>
              <p className="mt-1 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
                {t(
                  "Text-only handles daily reading and PDF text extraction with zero extra downloads; MinerU adds high-fidelity layout, table, and formula parsing. Optional legacy or specialized engines stay available under Advanced.",
                )}
              </p>
            </header>
            {(() => {
              const primaryIds = new Set(["text_only", "mineru"]);
              const primaryEngines = availableEngines.filter((e) => primaryIds.has(e.id));
              const advancedEngines = availableEngines.filter((e) => !primaryIds.has(e.id));
              const advancedActive = advancedEngines.some((e) => e.id === data.engine);
              const renderEngineButton = (engine: EngineMeta) => {
                const active = engine.id === data.engine;
                const nameKey = ENGINE_NAME_KEYS[engine.id];
                const descriptionKey = ENGINE_DESCRIPTION_KEYS[engine.id];
                return (
                  <button
                    key={engine.id}
                    type="button"
                    data-testid={`parsing-engine-${engine.id}`}
                    disabled={busy}
                    onClick={() =>
                      !active && putDocumentParsing({ engine: engine.id })
                    }
                    className={`flex items-start justify-between gap-4 rounded-xl border px-4 py-3 text-left transition-colors disabled:opacity-60 ${
                      active
                        ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_6%,var(--card))]"
                        : "border-[var(--border)] bg-card/60 hover:border-[color-mix(in_srgb,var(--foreground)_28%,var(--border))]"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-[13px] font-medium text-[var(--foreground)]">
                          {nameKey ? t(nameKey) : engine.name}
                        </span>
                        {active && (
                          <span className="rounded-full bg-[var(--primary)] px-2 py-0.5 text-[10px] font-medium text-[var(--primary-foreground)]">
                            {t("Active")}
                          </span>
                        )}
                        {!engine.available && (
                          <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-[10px] text-[var(--muted-foreground)]">
                            {t("Not installed")}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-[12px] text-[var(--muted-foreground)]">
                        {descriptionKey
                          ? t(descriptionKey)
                          : engine.description}
                      </p>
                    </div>
                  </button>
                );
              };
              return (
                <div className="flex flex-col gap-2">
                  {primaryEngines.map(renderEngineButton)}
                  {advancedEngines.length > 0 && (
                    <details
                      data-testid="parsing-advanced-engines"
                      open={advancedActive || undefined}
                      className="mt-2 rounded-xl border border-[var(--border)] bg-card/40 px-3.5 py-2.5"
                    >
                      <summary
                        data-testid="parsing-advanced-engines-toggle"
                        className="cursor-pointer select-none text-[12.5px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      >
                        {t("More parsing engines (Advanced · {{count}})", {
                          count: advancedEngines.length,
                        })}
                      </summary>
                      <div className="mt-2.5 flex flex-col gap-2">
                        {advancedEngines.map(renderEngineButton)}
                      </div>
                    </details>
                  )}
                </div>
              );
            })()}
          </section>

          {data.engine === "text_only" && <TextOnlyPanel />}

          {data.engine !== "text_only" &&
            (() => {
              const activeMeta = availableEngines.find((e) => e.id === data.engine);
              const needsInstallAttention = Boolean(activeMeta && !activeMeta.available);
              const engineTitle = ENGINE_NAME_KEYS[data.engine]
                ? t(ENGINE_NAME_KEYS[data.engine])
                : (activeMeta?.name ?? data.engine);
              return (
                <details
                  data-testid="parsing-engine-params-fold"
                  open={enginesFoldOpen || needsInstallAttention || undefined}
                  className="mb-8 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3"
                >
                  <summary
                    data-testid="parsing-engine-params-summary"
                    className="cursor-pointer select-none text-[13px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                  >
                    {`${t("Advanced")} · ${engineTitle}`}
                  </summary>
                  <div className="mt-4">
                    {data.engine === "mineru" && <MinerUEngineSettings />}

                    {data.engine === "docling" && (
                      <DoclingPanel
                        slice={data.engines.docling || {}}
                        readiness={readiness.docling}
                        available={activeMeta?.available ?? false}
                        busy={busy}
                        onInstalled={load}
                        tokenSet={data.docling?.api_token_set ?? false}
                        onSave={(patch) =>
                          putDocumentParsing({ engines: { docling: patch } })
                        }
                      />
                    )}

                    {data.engine === "markitdown" && (
                      <MarkItDownPanel
                        slice={data.engines.markitdown || {}}
                        available={activeMeta?.available ?? false}
                        busy={busy}
                        onInstalled={load}
                        onSave={(patch) =>
                          putDocumentParsing({ engines: { markitdown: patch } })
                        }
                      />
                    )}

                    {data.engine === "liteparse" && (
                      <LiteParsePanel
                        slice={data.engines.liteparse || {}}
                        available={activeMeta?.available ?? false}
                        busy={busy}
                        onInstalled={load}
                        onSave={(patch) =>
                          putDocumentParsing({ engines: { liteparse: patch } })
                        }
                      />
                    )}

                    {data.engine === "tika" && (
                      <TikaPanel
                        slice={data.engines.tika || {}}
                        readiness={readiness.tika}
                        busy={busy}
                        onSave={(patch) =>
                          putDocumentParsing({ engines: { tika: patch } })
                        }
                      />
                    )}
                  </div>
                </details>
              );
            })()}
        </>
      )}

      <details
        id="retrieval-engines"
        data-testid="settings-knowledge-engines-fold"
        open={enginesFoldOpen || undefined}
        onToggle={(event) => setEnginesFoldOpen(event.currentTarget.open)}
        className="mt-8 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3"
      >
        <summary
          data-testid="settings-knowledge-engines-summary"
          className="cursor-pointer select-none text-[13px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          {t("materialsLibrary.settingsEnginesFold", {
            count: 3,
            defaultValue: "Advanced: Retrieval & indexing engines ({{count}})",
          })}
        </summary>
        {enginesFoldOpen && <RetrievalEnginesAdvancedFold />}
      </details>
    </div>
  );
}
