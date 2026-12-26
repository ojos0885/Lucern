"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BookmarkPlus,
  Cpu,
  FunctionSquare,
  GitBranch,
  MessageSquarePlus,
  RotateCcw,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type { MathLabPayloadV2 } from "@/lib/math-lab-eval";
import type { ReactiveNotebookPayloadV2 } from "@/lib/reactive-notebook-runtime";
import type { PyodideRunResult } from "@/lib/pyodide-runtime";
import { browserStorage } from "@/shared/storage";
import {
  LAB_DRAFT_STATE_KEY,
  type LabLaunchIntent,
  type LabMode,
  type LabRuntimePressureLevel,
  type LabSourceOrigin,
} from "@/features/lab/model/lab-contracts";
import {
  MATH_LAB_PRESETS,
  PYODIDE_LAB_PRESETS,
  REACTIVE_LAB_PRESETS,
  getReactiveLabPresetPayload,
  matchBuiltinReactivePresetId,
} from "@/features/lab/model/lab-presets";
import { LabSamplerContext, type LabSampler } from "@/features/lab/model/lab-live-store";
import { notify } from "@/lib/notifications";
import Tooltip from "@/shared/ui/Tooltip";
import { exportStaticLabSvg } from "@/features/lab/model/export-lab-svg";

function snapshotSvg(svg: SVGSVGElement | null): string {
  if (!svg) return "";
  const copy = svg.cloneNode(true) as SVGSVGElement;
  // Plot labels use an inline numeric font style. The snapshot service
  // accepts presentation attributes, and rejects all inline CSS.
  copy.querySelectorAll<SVGElement>("[style]").forEach(node => {
    const numeric = node.style.getPropertyValue("font-variant-numeric");
    if (numeric) node.setAttribute("font-variant-numeric", numeric);
    node.removeAttribute("style");
  });
  return exportStaticLabSvg(copy);
}

function ModeSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="min-h-[420px] rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="h-6 w-48 rounded bg-[var(--secondary)]" />
      <div className="mt-4 h-[320px] rounded-xl bg-[var(--secondary)]" />
    </div>
  );
}

const MathLabMode = dynamic(() => import("@/features/lab/modes/MathLabMode"), {
  ssr: false,
  loading: ModeSkeleton,
});

const ReactiveStemMode = dynamic(
  () => import("@/features/lab/modes/ReactiveStemMode"),
  { ssr: false, loading: ModeSkeleton },
);

const PyodideLabMode = dynamic(
  () => import("@/features/lab/modes/PyodideLabMode"),
  { ssr: false, loading: ModeSkeleton },
);

export interface LabWorkspaceShellProps {
  initialIntent?: LabLaunchIntent | null;
  compact?: boolean;
  pressureLevel?: LabRuntimePressureLevel;
  offlineSympySlot?: React.ReactNode;
  onSaveSnapshot?: (snapshot: {
    mode: LabMode;
    title: string;
    origin: LabSourceOrigin;
    stateJson: string;
    summaryMetrics: Array<{ label: string; value: string }>;
    stdoutExcerpt: string;
    svgPreview: string;
  }) => Promise<string | null> | void;
  onAskTutor?: (packet: {
    mode: LabMode;
    title: string;
    summaryLines: string[];
    socraticAntiSpoiler: boolean;
    origin: LabSourceOrigin;
    promptText: string;
  }) => void;
  extraHeaderAction?: React.ReactNode;
}

export function LabWorkspaceShell({
  initialIntent,
  compact = false,
  pressureLevel = "NORMAL",
  offlineSympySlot,
  onSaveSnapshot,
  onAskTutor,
  extraHeaderAction,
}: LabWorkspaceShellProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.resolvedLanguage || i18n?.language || "zh")
    .toLowerCase()
    .startsWith("zh");
  const sampler = useRef<LabSampler | null>(null);

  const lockedAntiSpoiler =
    initialIntent?.origin.source === "practice_remediation" ||
    initialIntent?.origin.source === "practice_step_audit";

  const [mode, setMode] = useState<LabMode>(() => {
    if (initialIntent?.mode) return initialIntent.mode;
    const draft = browserStorage.read(LAB_DRAFT_STATE_KEY);
    return draft?.mode ?? "math";
  });

  const [mathPresetId, setMathPresetId] = useState<string>(
    initialIntent?.mathPayload ? "" : MATH_LAB_PRESETS[0].id,
  );
  const [mathPayload, setMathPayload] = useState<MathLabPayloadV2>(() => {
    if (initialIntent?.mathPayload) return initialIntent.mathPayload;
    const draft = browserStorage.read(LAB_DRAFT_STATE_KEY);
    if (!initialIntent && draft?.mathPayload) return draft.mathPayload;
    return MATH_LAB_PRESETS[0].payload;
  });

  const [reactivePresetId, setReactivePresetId] = useState<string>(() => {
    if (initialIntent?.reactivePayload) return "";
    const draft = !initialIntent ? browserStorage.read(LAB_DRAFT_STATE_KEY) : null;
    const matched = matchBuiltinReactivePresetId(draft?.reactivePayload);
    return matched ?? REACTIVE_LAB_PRESETS[0].id;
  });
  const [reactivePayload, setReactivePayload] = useState<ReactiveNotebookPayloadV2>(() => {
    if (initialIntent?.reactivePayload) return initialIntent.reactivePayload;
    const draft = browserStorage.read(LAB_DRAFT_STATE_KEY);
    if (!initialIntent && draft?.reactivePayload) {
      const matched = matchBuiltinReactivePresetId(draft.reactivePayload);
      if (matched) return getReactiveLabPresetPayload(matched, zh);
      return draft.reactivePayload;
    }
    return getReactiveLabPresetPayload(REACTIVE_LAB_PRESETS[0].id, zh);
  });

  // Keep built-in reactive preset prose synchronized if the user switches UI language
  useEffect(() => {
    if (!reactivePresetId) return;
    const matched = matchBuiltinReactivePresetId(reactivePayload);
    if (!matched) return;
    const localized = getReactiveLabPresetPayload(matched, zh);
    if (reactivePayload.title !== localized.title) {
      setReactivePayload(localized);
    }
  }, [zh, reactivePayload, reactivePresetId]);

  const [pyodideCode, setPyodideCode] = useState<string>(() => {
    if (typeof initialIntent?.pyodide?.code === "string") return initialIntent.pyodide.code;
    const draft = browserStorage.read(LAB_DRAFT_STATE_KEY);
    if (!initialIntent && draft?.pyodideCode) return draft.pyodideCode;
    return PYODIDE_LAB_PRESETS[0].code;
  });

  const [lastPyResult, setLastPyResult] = useState<PyodideRunResult | null>(null);
  const [resetNonce, setResetNonce] = useState(0);
  const [socraticAntiSpoiler, setSocraticAntiSpoiler] = useState<boolean>(true);
  const [savingSnapshot, setSavingSnapshot] = useState(false);

  const origin: LabSourceOrigin = useMemo(
    () => initialIntent?.origin ?? { source: "direct" },
    [initialIntent?.origin],
  );

  const activeMathPreset =
    MATH_LAB_PRESETS.find((p) => p.id === mathPresetId) ?? MATH_LAB_PRESETS[0];
  const activeTitle =
    initialIntent?.title ||
    (mode === "math"
      ? t(activeMathPreset.titleKey)
      : mode === "reactive"
        ? reactivePayload.title || t("lab.modes.reactive")
        : t("lab.modes.pyodide"));

  // Persist lightweight draft to sessionStorage across mode switches & refreshes (D-LAB-3)
  useEffect(() => {
    if (compact) return;
    browserStorage.write(LAB_DRAFT_STATE_KEY, {
      version: 1,
      mode,
      title: activeTitle,
      mathPayload,
      reactivePayload,
      pyodideCode,
      updatedAt: Date.now(),
    });
  }, [activeTitle, compact, mathPayload, mode, pyodideCode, reactivePayload]);

  const handleSelectMathPreset = useCallback((id: string) => {
    const found = MATH_LAB_PRESETS.find((p) => p.id === id);
    if (!found) return;
    setMathPresetId(found.id);
    setMathPayload(found.payload);
  }, []);

  const handleSelectReactivePreset = useCallback(
    (id: string) => {
      const found = REACTIVE_LAB_PRESETS.find((p) => p.id === id);
      if (!found) return;
      setReactivePresetId(found.id);
      setReactivePayload(getReactiveLabPresetPayload(found.id, zh));
    },
    [zh],
  );

  const handleResetActiveMode = useCallback(() => {
    if (mode === "math") {
      setMathPayload((!mathPresetId && initialIntent?.mathPayload) || activeMathPreset.payload);
    } else if (mode === "reactive") {
      setReactivePayload((!reactivePresetId && initialIntent?.reactivePayload) ||
        getReactiveLabPresetPayload(reactivePresetId, zh));
    } else {
      setPyodideCode(PYODIDE_LAB_PRESETS[0].code);
      setLastPyResult(null);
    }
    setResetNonce((n) => n + 1);
  }, [activeMathPreset.payload, initialIntent, mathPresetId, mode, reactivePresetId, zh]);

  const handleSave = useCallback(async () => {
    if (!onSaveSnapshot || savingSnapshot) return;
    const sample = mode === "pyodide" ? null : sampler.current?.();
    if (mode !== "pyodide" && !sample) {
      notify(t("lab.snapshot.saveFailedToast"), { tone: "error" });
      return;
    }
    setSavingSnapshot(true);
    try {
      const stateObj = sample?.state ?? { code: pyodideCode };
      const svgPreview = sample
        ? snapshotSvg(sample.svg)
        : (lastPyResult?.svgs?.[0] ?? "").slice(0, 65_536);
      const summaryMetrics = sample?.metrics ?? [
        { label: "status", value: lastPyResult ? (lastPyResult.ok ? "ok" : "error") : "draft" },
      ];
      await onSaveSnapshot({
        mode,
        title: activeTitle,
        origin,
        stateJson: JSON.stringify(stateObj),
        summaryMetrics,
        stdoutExcerpt: mode === "pyodide" ? (lastPyResult?.stdout ?? "").slice(0, 4000) : "",
        svgPreview,
      });
    } finally {
      setSavingSnapshot(false);
    }
  }, [
    activeTitle,
    lastPyResult,
    mode,
    onSaveSnapshot,
    origin,
    pyodideCode,
    t,
    savingSnapshot,
  ]);

  const handleModeFollowup = useCallback(
    (summaryLines: string[], promptText: string) => {
      const effectiveSocratic = lockedAntiSpoiler ? true : socraticAntiSpoiler;
      if (onAskTutor) {
        onAskTutor({
          mode,
          title: activeTitle,
          summaryLines,
          socraticAntiSpoiler: effectiveSocratic,
          origin,
          promptText,
        });
        return;
      }
      window.dispatchEvent(
        new CustomEvent("dt:visualize-prompt", {
          detail: { text: promptText, handled: false },
        }),
      );
    },
    [activeTitle, lockedAntiSpoiler, mode, onAskTutor, origin, socraticAntiSpoiler],
  );

  const handleHeaderAsk = useCallback(() => {
    const lines =
      mode === "math"
        ? (mathPayload.functions ?? []).map((f) => f.expr)
        : mode === "reactive"
          ? reactivePayload.cells.map((c) => `${c.outputVar} = ${c.expr}`)
          : [
              pyodideCode.split("\n").slice(0, 3).join(" | "),
              ...(lastPyResult?.stdout ? [`stdout: ${lastPyResult.stdout.slice(0, 240)}`] : []),
            ];
    const effectiveSocratic = lockedAntiSpoiler ? true : socraticAntiSpoiler;
    const basePrompt = effectiveSocratic
      ? t("lab.followup.socraticTemplate", {
          title: activeTitle,
          summary: lines.join("; "),
        })
      : t("lab.followup.directTemplate", {
          title: activeTitle,
          summary: lines.join("; "),
        });
    handleModeFollowup(lines, basePrompt);
  }, [
    activeTitle,
    handleModeFollowup,
    lastPyResult?.stdout,
    lockedAntiSpoiler,
    mathPayload.functions,
    mode,
    pyodideCode,
    reactivePayload.cells,
    socraticAntiSpoiler,
    t,
  ]);

  const modeTabs: Array<{ id: LabMode; label: string; icon: typeof FunctionSquare }> = [
    { id: "math", label: t("lab.modes.math"), icon: FunctionSquare },
    { id: "reactive", label: t("lab.modes.reactive"), icon: GitBranch },
    { id: "pyodide", label: t("lab.modes.pyodide"), icon: Cpu },
  ];

  return (
    <div data-testid="lab-workspace-shell" data-lab-shell="" className="min-w-0 space-y-1.5">
      {/* Unified Studio Instrument Control Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          role="tablist"
          aria-label={t("lab.modes.switcherAria")}
          className="inline-flex flex-wrap gap-0.5 rounded-lg bg-[var(--secondary)] p-0.5"
        >
          {modeTabs.map((tab) => {
            const Icon = tab.icon;
            const active = mode === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                data-testid={`lab-tab-${tab.id}`}
                aria-selected={active}
                onClick={() => setMode(tab.id)}
                className={`dt-lab-pressable inline-flex min-h-[30px] items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                  active
                    ? "bg-[var(--card)] font-semibold text-[var(--foreground)] shadow-sm"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <Icon
                  size={13}
                  aria-hidden="true"
                  className={active ? "text-[var(--primary)]" : undefined}
                />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        <div
          role="toolbar"
          aria-label={t("studio.learningLab")}
          className="flex flex-wrap items-center gap-1"
        >
          {onSaveSnapshot && (
            <Tooltip label={t("lab.actions.saveSnapshot")} side="bottom">
              <button
                type="button"
                data-testid="lab-save-snapshot-btn"
                disabled={savingSnapshot}
                onClick={() => void handleSave()}
                className="dt-lab-pressable inline-flex min-h-[30px] items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] disabled:opacity-50"
              >
                <BookmarkPlus size={13} aria-hidden="true" />
                <span>{t("lab.actions.saveSnapshot")}</span>
              </button>
            </Tooltip>
          )}

          <Tooltip label={t("lab.actions.reset")} side="bottom">
            <button
              type="button"
              onClick={handleResetActiveMode}
              className="dt-lab-pressable inline-flex min-h-[30px] items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)]"
            >
              <RotateCcw size={13} aria-hidden="true" />
              <span>{t("lab.actions.reset")}</span>
            </button>
          </Tooltip>

          <span
            role="separator"
            aria-orientation="vertical"
            className="mx-1 hidden h-4 border-l border-[var(--border)] sm:inline-block"
          />

          {/* Cohesive Tutor Intent Group: single status-dot toggle paired directly beside the primary CTA */}
          <div className="inline-flex items-center gap-1">
            <Tooltip
              label={
                lockedAntiSpoiler || socraticAntiSpoiler
                  ? t("lab.followup.socraticOn")
                  : t("lab.followup.directOn")
              }
              side="bottom"
            >
              <button
                type="button"
                disabled={lockedAntiSpoiler}
                onClick={() => setSocraticAntiSpoiler((v) => !v)}
                aria-pressed={lockedAntiSpoiler ? true : socraticAntiSpoiler}
                className={`dt-lab-pressable inline-flex min-h-[30px] items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                  lockedAntiSpoiler || socraticAntiSpoiler
                    ? "text-[var(--foreground)] hover:bg-[var(--secondary)]"
                    : "text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
                } disabled:opacity-75`}
              >
                <span
                  aria-hidden="true"
                  className={`inline-block size-2 rounded-full transition-colors ${
                    lockedAntiSpoiler || socraticAntiSpoiler
                      ? "bg-[var(--primary)]"
                      : "border border-muted-foreground/60 bg-transparent"
                  }`}
                />
                <span>
                  {lockedAntiSpoiler || socraticAntiSpoiler
                    ? t("lab.followup.socraticOn")
                    : t("lab.followup.directOn")}
                </span>
              </button>
            </Tooltip>

            <button
              type="button"
              data-testid="lab-shell-ask-btn"
              onClick={handleHeaderAsk}
              className="dt-lab-pressable inline-flex min-h-[30px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)]"
            >
              <MessageSquarePlus size={13} aria-hidden="true" />
              <span>{t("lab.actions.askTutor")}</span>
            </button>
          </div>

          {extraHeaderAction}
        </div>
      </div>

      {/* Active Mode Kernel (lazy-loaded per mode, zero upfront WASM) */}
      <LabSamplerContext.Provider value={sampler}>
        {mode === "math" && (
          <MathLabMode
            payload={mathPayload}
            title={activeTitle}
            presetId={mathPresetId}
            compact={compact}
            embeddedInShell
            hideFollowupButton
            hideResetButton
            resetNonce={resetNonce}
            onSelectPreset={handleSelectMathPreset}
            onPayloadChange={setMathPayload}
            onFollowup={handleModeFollowup}
          />
        )}

        {mode === "reactive" && (
          <ReactiveStemMode
            payload={reactivePayload}
            presetId={reactivePresetId}
            embeddedInShell
            hideFollowupButton
            hideResetButton
            resetNonce={resetNonce}
            onSelectPreset={handleSelectReactivePreset}
            onPayloadChange={setReactivePayload}
            onFollowup={handleModeFollowup}
          />
        )}
      </LabSamplerContext.Provider>

      {mode === "pyodide" && (
        <PyodideLabMode
          key={resetNonce}
          result={lastPyResult}
          code={pyodideCode}
          onCodeChange={setPyodideCode}
          pressureLevel={pressureLevel}
          onSwitchToMathMode={() => setMode("math")}
          onResultChange={setLastPyResult}
          offlineSympySlot={offlineSympySlot}
        />
      )}
    </div>
  );
}
