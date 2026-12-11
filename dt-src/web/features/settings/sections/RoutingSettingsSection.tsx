"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { SettingsPageHeader, selectClass, subPanelClass } from "@/components/settings/shared";
import { registryButton, registryPrimary } from "@/components/settings/RegistryControls";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useModelSetupAccess } from "@/hooks/useModelSetupAccess";
import { formatConfiguredProviderName } from "@/lib/provider-branding";
import { modelProvider, providerRegistry } from "@/lib/provider-registry";
import { requestJson } from "@/shared/api/client";

const STRATEGY_ITEMS = [
  {
    id: "single",
    titleKey: "routing.strategy.singleTitle",
    titleDefault: "Single model",
    descKey: "routing.strategy.singleDesc",
    descDefault: "Use your default main model for every chat, reading, and quiz task.",
  },
  {
    id: "smart_saver",
    titleKey: "routing.strategy.smartSaverTitle",
    titleDefault: "Smart saver",
    descKey: "routing.strategy.smartSaverDesc",
    descDefault: "Use deep reasoning for tutoring and fast lightweight models for side tasks.",
  },
  {
    id: "custom",
    titleKey: "routing.strategy.customTitle",
    titleDefault: "Custom allocation",
    descKey: "routing.strategy.customDesc",
    descDefault: "Choose which model tier handles each study scenario.",
  },
] as const;

const TIER_LABELS = {
  T0_LOCAL: { key: "routing.tier.local", defaultValue: "Local offline model" },
  T1_FAST: { key: "routing.tier.fast", defaultValue: "Fast & lightweight" },
  T2_BALANCED: { key: "routing.tier.balanced", defaultValue: "Balanced everyday" },
  T3_REASONING: { key: "routing.tier.reasoning", defaultValue: "Deep reasoning" },
  T4_VISION: { key: "routing.tier.vision", defaultValue: "Vision & diagrams" },
  M_EMBED: { key: "routing.tier.embed", defaultValue: "Document indexing & retrieval" },
  M_RERANK: { key: "routing.tier.rerank", defaultValue: "Search result reranking" },
  M_MEDIA: { key: "routing.tier.media", defaultValue: "Voice & media generation" },
} as const;

type Tier = keyof typeof TIER_LABELS;
type Strategy = (typeof STRATEGY_ITEMS)[number]["id"];

type Policy = {
  version: number;
  strategy: Strategy;
  tasks: Record<string, Tier>;
  models: { profile_id: string; model_id: string; tier: Tier }[];
};
type Health = {
  providers: { provider_id: string; retry_after_seconds: number; failures: number }[];
};

const SCENARIO_GROUPS: ReadonlyArray<{
  id: string;
  titleKey: string;
  titleDefault: string;
  descKey: string;
  descDefault: string;
  tasks: readonly string[];
}> = [
  {
    id: "chatExplain",
    titleKey: "routing.scenario.chatExplain",
    titleDefault: "Main chat & deep tutoring",
    descKey: "routing.scenario.chatExplainDesc",
    descDefault: "Primary Q&A, step-by-step explanations, goal naming, and diagrams.",
    tasks: [
      "chat",
      "session_title",
      "chat_starters",
      "chat_ask_hint",
      "mastery_goal_name",
      "mastery_ask_hint",
      "visualize_analysis",
    ],
  },
  {
    id: "readingNotes",
    titleKey: "routing.scenario.readingNotes",
    titleDefault: "Reading & note light assists",
    descKey: "routing.scenario.readingNotesDesc",
    descDefault: "In-text hints, vocabulary lookups, translations, and note summaries.",
    tasks: [
      "reading_ask_hint",
      "reading_vocabulary",
      "reading_translation",
      "reading_guidance",
      "notebook_analysis",
      "notebook_summary",
      "memory_consolidation",
    ],
  },
  {
    id: "retrievalRerank",
    titleKey: "routing.scenario.retrievalRerank",
    titleDefault: "Document retrieval & rerank",
    descKey: "routing.scenario.retrievalRerankDesc",
    descDefault: "Textbook passage lookup, query rewriting, and citation checks.",
    tasks: [
      "explore_context",
      "grounded_fast_check",
      "document_tree_plan",
      "query_rewrite",
      "research_note_summarizer",
    ],
  },
  {
    id: "practiceDiagnosis",
    titleKey: "routing.scenario.practiceDiagnosis",
    titleDefault: "Quizzes, diagnosis & mistake book",
    descKey: "routing.scenario.practiceDiagnosisDesc",
    descDefault: "Reading quizzes, problem checking, and exercise formatting.",
    tasks: [
      "reading_quiz",
      "question_tool_summarizer",
      "quiz_content_repair",
      "quiz_format_repair",
      "practice_closed_loop_helper",
    ],
  },
];

const TASK_LABEL_MAP: Record<string, { key: string; defaultValue: string }> = {
  chat: { key: "routing.task.chat", defaultValue: "Main tutor chat" },
  session_title: { key: "routing.task.sessionTitle", defaultValue: "Session title naming" },
  chat_starters: { key: "routing.task.chatStarters", defaultValue: "Suggested study starters" },
  chat_ask_hint: { key: "routing.task.chatAskHint", defaultValue: "Chat hint prompts" },
  grounded_fast_check: { key: "routing.task.groundedFastCheck", defaultValue: "Citation fact check" },
  mastery_goal_name: { key: "routing.task.masteryGoalName", defaultValue: "Learning goal naming" },
  mastery_ask_hint: { key: "routing.task.masteryAskHint", defaultValue: "Mastery step hints" },
  reading_ask_hint: { key: "routing.task.readingAskHint", defaultValue: "Reading inline hints" },
  reading_vocabulary: { key: "routing.task.readingVocabulary", defaultValue: "Vocabulary explanations" },
  reading_translation: { key: "routing.task.readingTranslation", defaultValue: "Passage translation" },
  reading_guidance: { key: "routing.task.readingGuidance", defaultValue: "Guided reading prompts" },
  reading_quiz: { key: "routing.task.readingQuiz", defaultValue: "Reading check quizzes" },
  question_tool_summarizer: { key: "routing.task.questionToolSummarizer", defaultValue: "Question search summary" },
  quiz_content_repair: { key: "routing.task.quizContentRepair", defaultValue: "Quiz content repair" },
  quiz_format_repair: { key: "routing.task.quizFormatRepair", defaultValue: "Quiz format repair" },
  research_note_summarizer: { key: "routing.task.researchNoteSummarizer", defaultValue: "Reference note summary" },
  explore_context: { key: "routing.task.exploreContext", defaultValue: "Material context scan" },
  document_tree_plan: { key: "routing.task.documentTreePlan", defaultValue: "Textbook outline plan" },
  query_rewrite: { key: "routing.task.queryRewrite", defaultValue: "Search query rewrite" },
  memory_consolidation: { key: "routing.task.memoryConsolidation", defaultValue: "Study memory summary" },
  notebook_analysis: { key: "routing.task.notebookAnalysis", defaultValue: "Mistake book analysis" },
  notebook_summary: { key: "routing.task.notebookSummary", defaultValue: "Notebook summary" },
  visualize_analysis: { key: "routing.task.visualizeAnalysis", defaultValue: "Visual diagram generation" },
  practice_closed_loop_helper: { key: "routing.task.practiceClosedLoopHelper", defaultValue: "Practice feedback assist" },
};

function humanizeFallbackTask(taskId: string): string {
  const words = taskId.split(/[_-]+/).filter(Boolean);
  if (!words.length) return taskId;
  return words
    .map((word, idx) =>
      idx === 0 ? word.charAt(0).toUpperCase() + word.slice(1) : word,
    )
    .join(" ");
}

const modelKey = (profile: string, model: string) => JSON.stringify([profile, model]);

export default function RoutingSettingsSection() {
  const access = useModelSetupAccess();
  return access ? (
    <RoutingEditor key={access.owner + ":" + access.admin} admin={access.admin} />
  ) : null;
}

function RoutingEditor({ admin }: { admin: boolean }) {
  const { t, i18n } = useTranslation();
  const uiLanguage = i18n?.resolvedLanguage ?? i18n?.language ?? "en";
  const radioName = useId();
  const { catalog, taskKinds } = useSettings();
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [draft, setDraft] = useState<Policy | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [revision, setRevision] = useState(0);
  const saveController = useRef<AbortController | null>(null);

  useEffect(() => {
    const read = new AbortController();
    setError("");
    requestJson<Policy>("/api/routing/policy", { signal: read.signal, scope: "settings" })
      .then((value) => {
        if (read.signal.aborted) return;
        setPolicy(value);
        setDraft(value);
        setError("");
        setSaved(false);
      })
      .catch((failure) => {
        if (!read.signal.aborted) setError(String(failure));
      });
    requestJson<Health>("/api/routing/health", { signal: read.signal, scope: "settings" })
      .then((value) => {
        if (!read.signal.aborted) setHealth(value);
      })
      .catch(() => {
        if (!read.signal.aborted) setHealth(null);
      });
    return () => {
      read.abort();
      saveController.current?.abort();
    };
  }, [revision]);

  const models = useMemo(() => {
    const rows = new Map<string, { profile: string; model: string; name: string }>();
    const profileNameById = new Map<string, string>();
    for (const service of Object.values(catalog.services)) {
      for (const profile of service.profiles) {
        if (profile.name) profileNameById.set(profile.id, profile.name);
        for (const model of profile.models) {
          rows.set(modelKey(profile.id, model.id), {
            profile: profile.id,
            model: model.id,
            name: [profile.name, model.name || model.model || model.id]
              .filter(Boolean)
              .join(" · "),
          });
        }
      }
    }
    for (const item of draft?.models ?? []) {
      const key = modelKey(item.profile_id, item.model_id);
      if (!rows.has(key)) {
        const knownProfile = profileNameById.get(item.profile_id);
        const fallbackModel = t("routing.unknownModel", {
          defaultValue: "Configured model",
        });
        rows.set(key, {
          profile: item.profile_id,
          model: item.model_id,
          name: knownProfile
            ? `${knownProfile} · ${fallbackModel}`
            : fallbackModel,
        });
      }
    }
    return Array.from(rows.values());
  }, [catalog.services, draft?.models, t]);

  const activeChatModelSummary = useMemo(() => {
    const llmBucket = catalog.services.llm;
    const activeProfile = llmBucket.profiles.find(
      (p) => p.id === llmBucket.active_profile_id,
    );
    const activeModel = activeProfile?.models.find(
      (m) => m.id === llmBucket.active_model_id,
    );
    if (!activeProfile || !activeModel) return t("No models configured yet.");
    const provider = modelProvider(catalog, "llm", activeProfile, activeModel);
    const providerName = provider
      ? formatConfiguredProviderName(provider.provider, provider.name, uiLanguage)
      : activeProfile.name;
    const modelName = activeModel.name || activeModel.model || activeModel.id;
    return [providerName, modelName].filter(Boolean).join(" · ");
  }, [catalog, t, uiLanguage]);

  const providerNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const src of providerRegistry(catalog)) {
      map.set(
        src.id,
        formatConfiguredProviderName(src.provider, src.name, uiLanguage),
      );
      if ("id" in src.source && src.source.id) {
        map.set(
          src.source.id,
          formatConfiguredProviderName(src.provider, src.name, uiLanguage),
        );
      }
    }
    return map;
  }, [catalog, uiLanguage]);

  const allTaskIds = useMemo(
    () =>
      Array.from(
        new Set([
          ...taskKinds.map((item) => item.id),
          ...Object.keys(draft?.tasks ?? {}),
        ]),
      ).sort(),
    [draft?.tasks, taskKinds],
  );

  function taskLabel(taskId: string): string {
    const entry = TASK_LABEL_MAP[taskId];
    return entry
      ? t(entry.key, { defaultValue: entry.defaultValue })
      : humanizeFallbackTask(taskId);
  }

  function update(next: Policy) {
    setSaved(false);
    setDraft(next);
  }

  async function save() {
    if (!admin || !policy || !draft || busy) return;
    const pending = new AbortController();
    saveController.current = pending;
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      const value = await requestJson<Policy>("/api/routing/policy", {
        method: "PUT",
        signal: pending.signal,
        scope: "settings",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_version: policy.version,
          strategy: draft.strategy,
          tasks: draft.tasks,
          models: draft.models,
        }),
      });
      if (!pending.signal.aborted) {
        setPolicy(value);
        setDraft(value);
        setSaved(true);
      }
    } catch (failure) {
      if (!pending.signal.aborted) setError(String(failure));
    } finally {
      if (!pending.signal.aborted) setBusy(false);
    }
  }

  function tierSelect(
    label: string,
    value: Tier | undefined,
    change: (tier: Tier | "") => void,
    mixed = false,
  ) {
    return (
      <label className="grid gap-2 text-sm sm:grid-cols-2 sm:items-center" key={label}>
        <span className="break-words text-[13px] font-medium text-[var(--foreground)]">
          {label}
        </span>
        <select
          aria-label={label}
          className={selectClass}
          value={mixed ? "__mixed__" : (value ?? "")}
          onChange={(event) => change(event.target.value as Tier | "")}
        >
          {mixed && (
            <option value="__mixed__" disabled>
              {t("routing.scenario.mixed", { defaultValue: "Mixed (custom items)" })}
            </option>
          )}
          <option value="">{t("Use strategy default")}</option>
          {(Object.entries(TIER_LABELS) as Array<[Tier, { key: string; defaultValue: string }]>).map(
            ([key, meta]) => (
              <option key={key} value={key}>
                {t(meta.key, { defaultValue: meta.defaultValue })}
              </option>
            ),
          )}
        </select>
      </label>
    );
  }

  const allTaskSet = new Set(allTaskIds);

  return (
    <div className="space-y-5" data-testid="routing-settings-section">
      <SettingsPageHeader title={t("Model routing")} />
      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-[var(--danger-text)]">
          <span>{error}</span>
          <button
            type="button"
            className={registryButton}
            onClick={() => setRevision((value) => value + 1)}
          >
            {t("Reload saved settings")}
          </button>
        </div>
      )}
      {!draft && !error && (
        <p role="status" className="text-sm text-[var(--muted-foreground)]">
          {t("Loading routing policy…")}
        </p>
      )}
      {draft && (
        <fieldset disabled={busy || !admin} className="min-w-0 space-y-5">
          <div
            role="radiogroup"
            aria-label={t("routing.strategyGroupLabel", {
              defaultValue: "Routing strategy",
            })}
            data-testid="routing-strategy-radiogroup"
            className="grid gap-3 md:grid-cols-3"
          >
            {STRATEGY_ITEMS.map((item) => {
              const checked = draft.strategy === item.id;
              return (
                <label
                  key={item.id}
                  data-testid={`routing-strategy-card-${item.id}`}
                  className={`flex min-h-[44px] cursor-pointer flex-col gap-1.5 rounded-2xl border p-4 transition-colors has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[var(--ring)] ${
                    checked
                      ? "border-[var(--primary)] bg-[var(--accent)]"
                      : "border-[var(--border)] bg-[var(--card)] hover:bg-[var(--muted)]"
                  }`}
                >
                  <input
                    type="radio"
                    name={radioName}
                    value={item.id}
                    checked={checked}
                    onChange={() => update({ ...draft, strategy: item.id })}
                    className="sr-only"
                  />
                  <span className="text-sm font-semibold text-[var(--foreground)]">
                    {t(item.titleKey, { defaultValue: item.titleDefault })}
                  </span>
                  <span className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                    {t(item.descKey, { defaultValue: item.descDefault })}
                  </span>
                </label>
              );
            })}
          </div>

          {draft.strategy === "single" ? (
            <section
              data-testid="routing-single-summary"
              className={`space-y-1.5 p-4 ${subPanelClass}`}
            >
              <h2 className="text-sm font-semibold text-[var(--foreground)]">
                {t("routing.singleSummaryTitle", {
                  defaultValue: "Active primary model",
                })}
              </h2>
              <p className="text-sm font-medium text-[var(--primary)]">
                {activeChatModelSummary}
              </p>
              <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                {t("routing.singleSummaryBody", {
                  defaultValue:
                    "All tutoring, reading, and quiz tasks currently run on this default model. Switch to Smart saver or Custom allocation above when you want different models for different scenarios.",
                })}
              </p>
            </section>
          ) : (
            <>
              <section
                data-testid="routing-scenarios-grid"
                className={`space-y-4 p-4 sm:p-5 ${subPanelClass}`}
              >
                <h2 className="text-sm font-semibold text-[var(--foreground)]">
                  {t("routing.scenarioHeading", {
                    defaultValue: "Assign by study scenario",
                  })}
                </h2>
                <div className="space-y-3">
                  {SCENARIO_GROUPS.map((scenario) => {
                    const targetTasks = scenario.tasks.filter((id) =>
                      allTaskSet.has(id),
                    );
                    const effectiveTasks =
                      targetTasks.length > 0 ? targetTasks : scenario.tasks;
                    const distinct = new Set(
                      effectiveTasks.map((id) => draft.tasks[id] ?? ""),
                    );
                    const mixed = distinct.size > 1;
                    const sharedValue = mixed
                      ? undefined
                      : ((distinct.values().next().value as Tier | "") || undefined);

                    return (
                      <div
                        key={scenario.id}
                        data-testid={`routing-scenario-${scenario.id}`}
                        className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-3.5"
                      >
                        {tierSelect(
                          t(scenario.titleKey, {
                            defaultValue: scenario.titleDefault,
                          }),
                          sharedValue,
                          (tier) => {
                            const nextTasks = { ...draft.tasks };
                            for (const id of effectiveTasks) {
                              if (tier) nextTasks[id] = tier;
                              else delete nextTasks[id];
                            }
                            update({ ...draft, tasks: nextTasks });
                          },
                          mixed,
                        )}
                        <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
                          {t(scenario.descKey, {
                            defaultValue: scenario.descDefault,
                          })}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </section>

              <details
                data-testid="routing-advanced-drawer"
                className={`p-4 ${subPanelClass}`}
              >
                <summary className="cursor-pointer select-none text-sm font-medium text-[var(--foreground)]">
                  {t("routing.advancedCustomize", {
                    defaultValue: "Customize by item (Advanced)",
                  })}
                </summary>
                <div className="mt-4 space-y-6">
                  <div className="space-y-3">
                    <h3 className="text-xs font-semibold text-[var(--muted-foreground)]">
                      {t("routing.advancedTasksHeading", {
                        defaultValue: "Fine-grained study tasks",
                      })}
                    </h3>
                    {allTaskIds.map((task) =>
                      tierSelect(taskLabel(task), draft.tasks[task], (tier) => {
                        const tasks = { ...draft.tasks };
                        if (tier) tasks[task] = tier;
                        else delete tasks[task];
                        update({ ...draft, tasks });
                      }),
                    )}
                  </div>

                  <div className="space-y-3 border-t border-[var(--border)] pt-4">
                    <h3 className="text-xs font-semibold text-[var(--muted-foreground)]">
                      {t("routing.advancedModelsHeading", {
                        defaultValue: "Configured model tier labels",
                      })}
                    </h3>
                    {models.length === 0 ? (
                      <p className="text-sm text-[var(--muted-foreground)]">
                        {t("Add a model in Models to assign a tier.")}
                      </p>
                    ) : (
                      models.map((row) => {
                        const matches = (item: Policy["models"][number]) =>
                          item.profile_id === row.profile &&
                          item.model_id === row.model;
                        return (
                          <div key={modelKey(row.profile, row.model)}>
                            {tierSelect(
                              row.name,
                              draft.models.find(matches)?.tier,
                              (tier) => {
                                const remaining = draft.models.filter(
                                  (item) => !matches(item),
                                );
                                if (tier)
                                  remaining.push({
                                    profile_id: row.profile,
                                    model_id: row.model,
                                    tier,
                                  });
                                update({ ...draft, models: remaining });
                              },
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              </details>
            </>
          )}

          {admin && (
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                className={registryPrimary}
                disabled={busy || JSON.stringify(policy) === JSON.stringify(draft)}
                onClick={save}
              >
                {t("Save routing policy")}
              </button>
              {saved && (
                <p role="status" className="text-sm text-[var(--success)]">
                  {t("Routing policy saved.")}
                </p>
              )}
            </div>
          )}
        </fieldset>
      )}

      {health && health.providers.length > 0 && (
        <section
          data-testid="routing-provider-health"
          className={`space-y-2 p-4 ${subPanelClass}`}
        >
          <h2 className="text-sm font-medium text-[var(--foreground)]">
            {t("Provider health")}
          </h2>
          {health.providers.map((provider) => (
            <p className="break-words text-sm text-[var(--muted-foreground)]" key={provider.provider_id}>
              {providerNameById.get(provider.provider_id) ??
                t("routing.unknownProvider", { defaultValue: "Configured provider" })}{" "}
              · {t("Failures")} {provider.failures} · {t("Retry after")}{" "}
              {provider.retry_after_seconds} s
            </p>
          ))}
        </section>
      )}
    </div>
  );
}
