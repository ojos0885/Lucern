"use client";

import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
} from "@/components/settings/shared";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useSettingsRequests } from "@/features/settings/store/settings-state";

// ── Shape mirrors deeptutor/services/config/capabilities_settings.py ──────

interface SimpleLLMBlock {
  temperature: number;
  max_tokens: number;
}

interface ChatBlock {
  temperature: number;
  max_rounds: number;
  stage_budgets: {
    exploring: number;
    responding: number;
  };
}

interface ResearchExtras {
  researching: {
    note_agent_mode: string;
    tool_timeout: number;
    tool_max_retries: number;
    paper_search_years_limit: number;
  };
}

interface QuestionExtras {
  exploring: {
    max_iterations: number;
    tool_summarizer: {
      enabled: boolean;
      max_tokens: number;
    };
  };
}

interface SolveExtras {
  max_rounds: number;
  max_replans: number;
}

interface CapabilitiesSettingsDTO {
  chat: ChatBlock;
  solve: SimpleLLMBlock & SolveExtras;
  research: SimpleLLMBlock & ResearchExtras;
  question: SimpleLLMBlock & QuestionExtras;
  co_writer: SimpleLLMBlock;
  vision_solver: SimpleLLMBlock;
  visualize: SimpleLLMBlock;
}

function isValidCapabilitiesDTO(
  value: unknown,
): value is CapabilitiesSettingsDTO {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  const chat = v.chat as Record<string, unknown> | undefined;
  const solve = v.solve as Record<string, unknown> | undefined;
  return (
    !!chat &&
    typeof chat.temperature === "number" &&
    typeof chat.max_rounds === "number" &&
    !!chat.stage_budgets &&
    !!solve &&
    typeof solve.max_rounds === "number" &&
    typeof solve.max_replans === "number" &&
    !!v.research &&
    !!v.question &&
    !!v.visualize
  );
}

export default function CapabilitiesSettingsPage() {
  const { t, i18n } = useTranslation();
  const { registerExtension, pendingExtensionPayload, draftRevision, applying } = useSettings();
  const { startRead, cancelRead, startWrite, owner } = useSettingsRequests<CapabilitiesSettingsDTO>("capabilities");
  const [form, setForm] = useState<{
    draft: CapabilitiesSettingsDTO;
    baseline: CapabilitiesSettingsDTO;
    revision: number;
    owner: number;
  } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  const load = useEffectEvent(async () => {
    const { response, isCurrent } = startRead();
    try {
      const res = await response;
      if (!isCurrent()) return;
      if (!res.ok) {
        throw new Error(t(
          "Failed to load capability settings (HTTP {{status}}). Make sure the backend is running the latest build — the /api/capabilities/settings endpoint was added in this release.",
          { status: res.status },
        ));
      }
      const data: unknown = await res.json();
      if (!isCurrent()) return;
      if (!isValidCapabilitiesDTO(data)) {
        throw new Error(t(
          "The backend returned an unexpected payload for /api/capabilities/settings. Restart the backend to pick up the latest schema.",
        ));
      }
      const pending = pendingExtensionPayload("capabilities");
      setForm({
        draft: isValidCapabilitiesDTO(pending) ? pending : data,
        baseline: data,
        revision: draftRevision,
        owner,
      });
      setLoadError(null);
    } catch (err) {
      if (isCurrent()) {
        setLoadError(err instanceof Error ? err.message : t("Failed to load capability settings."));
      }
    }
  });

  useEffect(() => {
    void load();
    return cancelRead;
  }, [attempt, cancelRead, draftRevision, i18n.language, owner]);

  const settings = form?.owner === owner ? form.draft : null;
  const setSettings = (draft: CapabilitiesSettingsDTO) => {
    setForm((current) => current && { ...current, draft, revision: draftRevision });
  };
  // All edits replace the DTO. Its reference is the version registered with
  // Apply, which may run this callback after saving several other sections.
  const save = useCallback(async () => {
    const submitted = settings;
    if (!submitted) return;
    const { response, isCurrent } = startWrite(submitted);
    const res = await response;
    if (!res.ok) {
      throw new Error(t("Failed to save capability settings (HTTP {{status}})", {
        status: res.status,
      }));
    }
    const data: unknown = await res.json();
    if (!isValidCapabilitiesDTO(data)) {
      throw new Error(t("Backend returned an unexpected payload after save."));
    }
    if (!isCurrent()) return;
    cancelRead();
    setLoadError(null);
    setForm((current) => current && {
      ...current,
      baseline: data,
      draft: current.draft === submitted ? data : current.draft,
    });
  }, [cancelRead, settings, startWrite, t]);

  // Reverting to the old baseline while a different value is being applied
  // is also a new edit. Keep it in the provider if this page unmounts.
  const dirty = !!settings && !!form && settings !== form.baseline && (
    applying || form.revision !== draftRevision ||
    JSON.stringify(settings) !== JSON.stringify(form.baseline)
  );
  useLayoutEffect(() => {
    if (form?.revision !== draftRevision && pendingExtensionPayload("capabilities") !== settings) {
      return;
    }
    registerExtension("capabilities", { dirty, save, payload: settings });
    return () => registerExtension("capabilities", null);
  }, [dirty, draftRevision, form?.revision, pendingExtensionPayload, registerExtension, save, settings]);

  function patchChat<K extends keyof ChatBlock>(key: K, value: ChatBlock[K]) {
    if (!settings) return;
    setSettings({ ...settings, chat: { ...settings.chat, [key]: value } });
  }

  function patchStageBudget(
    stage: keyof ChatBlock["stage_budgets"],
    value: number,
  ) {
    if (!settings) return;
    setSettings({
      ...settings,
      chat: {
        ...settings.chat,
        stage_budgets: { ...settings.chat.stage_budgets, [stage]: value },
      },
    });
  }

  function patchSimple(
    cap:
      | "solve"
      | "co_writer"
      | "vision_solver"
      | "visualize",
    value: Partial<SimpleLLMBlock>,
  ) {
    if (!settings) return;
    setSettings({ ...settings, [cap]: { ...settings[cap], ...value } });
  }

  function patchSolveExtras(value: Partial<SolveExtras>) {
    if (!settings) return;
    setSettings({ ...settings, solve: { ...settings.solve, ...value } });
  }

  function patchResearch(value: Partial<SimpleLLMBlock>) {
    if (!settings) return;
    setSettings({ ...settings, research: { ...settings.research, ...value } });
  }

  function patchResearching(value: Partial<ResearchExtras["researching"]>) {
    if (!settings) return;
    setSettings({
      ...settings,
      research: {
        ...settings.research,
        researching: { ...settings.research.researching, ...value },
      },
    });
  }

  function patchQuestion(value: Partial<SimpleLLMBlock>) {
    if (!settings) return;
    setSettings({ ...settings, question: { ...settings.question, ...value } });
  }

  function patchExploring(value: Partial<QuestionExtras["exploring"]>) {
    if (!settings) return;
    setSettings({
      ...settings,
      question: {
        ...settings.question,
        exploring: { ...settings.question.exploring, ...value },
      },
    });
  }

  function patchExploringSummarizer(
    value: Partial<QuestionExtras["exploring"]["tool_summarizer"]>,
  ) {
    if (!settings) return;
    setSettings({
      ...settings,
      question: {
        ...settings.question,
        exploring: {
          ...settings.question.exploring,
          tool_summarizer: {
            ...settings.question.exploring.tool_summarizer,
            ...value,
          },
        },
      },
    });
  }

  if (loadError) {
    return (
      <div className="grid h-[60vh] place-items-center px-6">
        <div className="max-w-xl rounded-lg border border-[var(--border)] bg-[var(--background)] p-4 text-[13px] text-[var(--muted-foreground)]">
          <div className="mb-2 font-medium text-[var(--foreground)]">
            {t("Couldn't load capability settings")}
          </div>
          <div>{loadError}</div>
          <button
            type="button"
            onClick={() => setAttempt((value) => value + 1)}
            className="mt-3 rounded-md border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-[12px] hover:bg-[var(--muted)]"
          >
            {t("Retry")}
          </button>
        </div>
      </div>
    );
  }

  if (!settings) {
    return (
      <div className="grid h-[60vh] place-items-center text-[13px] text-[var(--muted-foreground)]">
        <Loader2 className="h-4 w-4 animate-spin" />
      </div>
    );
  }

  return (
    <div data-tour="tour-capabilities">
      <SettingsPageHeader
        title={t("Capabilities")}
        description={t("Per-capability LLM parameters and runtime knobs.")}
      />

      <SettingSection
        title={t("Chat")}
        description={t(
          "Exploring agent loop followed by a respond stage. Stage budgets cap max_tokens per LLM round.",
        )}
      >
        <NumberRow
          label={t("Temperature")}
          help={t("Sampling temperature shared across every chat stage.")}
          value={settings.chat.temperature}
          onChange={(n) => patchChat("temperature", n)}
          min={0}
          max={2}
          step={0.05}
          isFloat
        />
        <NumberRow
          label={t("Max rounds")}
          help={t(
            "Hard cap on exploring-loop LLM rounds per turn. A round without tool calls ends the loop early.",
          )}
          value={settings.chat.max_rounds}
          onChange={(n) => patchChat("max_rounds", n)}
          min={1}
          max={50}
        />
        <NumberRow
          label={t("Exploring (max tokens)")}
          help={t("Budget per exploring-loop round (notes + tool calls).")}
          value={settings.chat.stage_budgets.exploring}
          onChange={(n) => patchStageBudget("exploring", n)}
          min={256}
          max={200000}
          step={100}
        />
        <NumberRow
          label={t("Responding (max tokens)")}
          help={t("Budget for the final user-facing response.")}
          value={settings.chat.stage_budgets.responding}
          onChange={(n) => patchStageBudget("responding", n)}
          min={256}
          max={200000}
          step={100}
        />
      </SettingSection>

      <SettingSection
        title={t("Solve")}
        description={t(
          "Deep solve runs as one agent loop with a plan / finish-step / replan spine.",
        )}
      >
        <NumberRow
          label={t("Temperature")}
          value={settings.solve.temperature}
          onChange={(n) => patchSimple("solve", { temperature: n })}
          min={0}
          max={2}
          step={0.05}
          isFloat
        />
        <NumberRow
          label={t("Max tokens")}
          value={settings.solve.max_tokens}
          onChange={(n) => patchSimple("solve", { max_tokens: n })}
          min={256}
          max={200000}
          step={100}
        />
        <NumberRow
          label={t("Max rounds")}
          help={t(
            "Total LLM-round budget for one solve turn (plan, tool calls and finishing all count).",
          )}
          value={settings.solve.max_rounds}
          onChange={(n) => patchSolveExtras({ max_rounds: n })}
          min={1}
          max={50}
        />
        <NumberRow
          label={t("Max replans")}
          help={t(
            "How many times the planner may revise the plan within one turn.",
          )}
          value={settings.solve.max_replans}
          onChange={(n) => patchSolveExtras({ max_replans: n })}
          min={0}
          max={10}
        />
      </SettingSection>

      <div className="space-y-3">
        <div className="mb-1 px-0.5 text-xs font-medium text-[var(--muted-foreground)]">
          {t("Specialized agent pipelines")}
        </div>

        <CapabilityAccordion
          title={t("Question")}
          description={t("Deep question (quiz) generation pipeline.")}
          summaryBadge={`T=${settings.question.temperature} · ${settings.question.max_tokens} tok`}
        >
          <NumberRow
            label={t("Temperature")}
            value={settings.question.temperature}
            onChange={(n) => patchQuestion({ temperature: n })}
            min={0}
            max={2}
            step={0.05}
            isFloat
          />
          <NumberRow
            label={t("Max tokens")}
            value={settings.question.max_tokens}
            onChange={(n) => patchQuestion({ max_tokens: n })}
            min={256}
            max={200000}
            step={100}
          />
          <NumberRow
            label={t("Explore max iterations")}
            help={t("Cap on the explore loop before planning.")}
            value={settings.question.exploring.max_iterations}
            onChange={(n) => patchExploring({ max_iterations: n })}
            min={1}
            max={50}
          />
          <ToggleRow
            label={t("Tool summarizer enabled")}
            help={t("Summarize long tool outputs to keep the prompt budget low.")}
            value={settings.question.exploring.tool_summarizer.enabled}
            onChange={(v) => patchExploringSummarizer({ enabled: v })}
          />
          <NumberRow
            label={t("Tool summarizer (max tokens)")}
            value={settings.question.exploring.tool_summarizer.max_tokens}
            onChange={(n) => patchExploringSummarizer({ max_tokens: n })}
            min={128}
            max={200000}
            step={100}
          />
        </CapabilityAccordion>

        <CapabilityAccordion
          title={t("Research")}
          description={t(
            "Deep research pipeline. Iteration count is controlled per request via the depth selector (quick / standard / deep / manual) in the chat input, not here.",
          )}
          summaryBadge={`T=${settings.research.temperature} · ${settings.research.max_tokens} tok`}
        >
          <NumberRow
            label={t("Temperature")}
            value={settings.research.temperature}
            onChange={(n) => patchResearch({ temperature: n })}
            min={0}
            max={2}
            step={0.05}
            isFloat
          />
          <NumberRow
            label={t("Max tokens")}
            value={settings.research.max_tokens}
            onChange={(n) => patchResearch({ max_tokens: n })}
            min={256}
            max={200000}
            step={100}
          />
          <NumberRow
            label={t("Tool timeout (s)")}
            help={t("Per-tool wall-clock timeout for the researching phase.")}
            value={settings.research.researching.tool_timeout}
            onChange={(n) => patchResearching({ tool_timeout: n })}
            min={1}
            max={600}
          />
          <NumberRow
            label={t("Tool max retries")}
            value={settings.research.researching.tool_max_retries}
            onChange={(n) => patchResearching({ tool_max_retries: n })}
            min={0}
            max={10}
          />
          <NumberRow
            label={t("Paper search years limit")}
            help={t("How far back paper search will scan.")}
            value={settings.research.researching.paper_search_years_limit}
            onChange={(n) => patchResearching({ paper_search_years_limit: n })}
            min={1}
            max={50}
          />
        </CapabilityAccordion>

        <CapabilityAccordion
          title={t("Visualize")}
          description={t("SVG / chart / diagram generation loop.")}
          summaryBadge={`T=${settings.visualize.temperature} · ${settings.visualize.max_tokens} tok`}
        >
          <NumberRow
            label={t("Temperature")}
            value={settings.visualize.temperature}
            onChange={(n) => patchSimple("visualize", { temperature: n })}
            min={0}
            max={2}
            step={0.05}
            isFloat
          />
          <NumberRow
            label={t("Max tokens")}
            help={t(
              "A reasoning model can spend most of this on internal reasoning; raise it if a canvas comes back empty.",
            )}
            value={settings.visualize.max_tokens}
            onChange={(n) => patchSimple("visualize", { max_tokens: n })}
            min={256}
            max={200000}
            step={100}
          />
        </CapabilityAccordion>
      </div>
    </div>
  );
}

function CapabilityAccordion({
  title,
  description,
  summaryBadge,
  children,
}: {
  title: string;
  description: string;
  summaryBadge: string;
  children: React.ReactNode;
}) {
  return (
    <details className="rounded-2xl border border-border/75 bg-card/75 px-5 py-3.5">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-1">
        <div className="min-w-0">
          <div className="text-[14px] font-semibold text-[var(--foreground)]">
            {title}
          </div>
          <p className="mt-0.5 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
            {description}
          </p>
        </div>
        <span className="shrink-0 rounded-full border border-border/70 bg-background/70 px-2.5 py-1 font-mono text-[11px] tabular-nums text-[var(--muted-foreground)]">
          {summaryBadge}
        </span>
      </summary>
      <div className="mt-3 border-t border-[color-mix(in_srgb,var(--border)_60%,transparent)]">
        {children}
      </div>
    </details>
  );
}

// ── Field components (mirrors memory page) ─────────────────────────────

interface NumberRowProps {
  label: string;
  help?: string;
  value: number;
  onChange: (n: number) => void;
  min?: number;
  max?: number;
  step?: number;
  isFloat?: boolean;
}

function NumberRow({
  label,
  help,
  value,
  onChange,
  min,
  max,
  step = 1,
  isFloat = false,
}: NumberRowProps) {
  return (
    <SettingRow
      title={label}
      description={help}
      control={
        <input
          type="number"
          value={value}
          min={min}
          max={max}
          step={step}
          onChange={(e) => {
            const raw = e.target.value;
            if (raw === "") return;
            const n = isFloat ? parseFloat(raw) : parseInt(raw, 10);
            if (!Number.isNaN(n)) onChange(n);
          }}
          className="w-28 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-right text-[12px] outline-none focus:border-[var(--primary)]"
        />
      }
    />
  );
}

interface ToggleRowProps {
  label: string;
  help?: string;
  value: boolean;
  onChange: (v: boolean) => void;
}

function ToggleRow({ label, help, value, onChange }: ToggleRowProps) {
  return (
    <SettingRow
      title={label}
      description={help}
      control={
        <button
          type="button"
          role="switch"
          aria-checked={value}
          onClick={() => onChange(!value)}
          className={
            "relative inline-flex h-5 w-9 items-center rounded-full transition " +
            (value ? "bg-[var(--primary)]" : "bg-[var(--muted)]")
          }
        >
          <span
            className={
              "inline-block h-4 w-4 transform rounded-full bg-white shadow transition " +
              (value ? "translate-x-4" : "translate-x-0.5")
            }
          />
        </button>
      }
    />
  );
}
