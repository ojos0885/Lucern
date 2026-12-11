"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Cpu,
  Play,
  RotateCcw,
  Settings2,
  Square,
  Terminal,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  DEFAULT_PYODIDE_INDEX_URL,
  FASTLY_PYODIDE_INDEX_URL,
  LOCAL_PYODIDE_INDEX_URL,
  abortCurrentPyodideRun,
  detectRequiredPyodidePackages,
  getPyodideIndexUrl,
  getPyodideKernelState,
  probePyodideIndexUrl,
  resetPyodideWorker,
  runPyodideCode,
  setPyodideIndexUrl,
  subscribePyodideKernelState,
  type PyodideKernelState,
  type PyodideRunResult,
  type PyodideStageEvent,
} from "@/lib/pyodide-runtime";
import { LiveProgressChecklist } from "@/shared/ui/LiveProgressChecklist";
import { StatusChip } from "@/shared/ui/StatusChip";
import type { ProgressRecoveryActionKind } from "@/shared/ui/progress-checklist-types";
import type { LabRuntimePressureLevel } from "@/features/lab/model/lab-contracts";
import { PYODIDE_LAB_PRESETS } from "@/features/lab/model/lab-presets";
import { buildPyodideChecklist } from "@/features/lab/model/pyodide-checklist";
import { LabMathFormula } from "@/features/lab/components/LabMathFormula";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import "@/components/visualize/svg-theme.css";

function LatexOutputBlock({ tex }: { tex: string }) {
  return <LabMathFormula tex={tex} display />;
}

export interface PyodideLabModeProps {
  code: string;
  onCodeChange: (code: string) => void;
  pressureLevel?: LabRuntimePressureLevel;
  onSwitchToMathMode?: () => void;
  onResultChange?: (result: PyodideRunResult | null) => void;
  /** Optional Phase 2 offline SymPy check hook rendered inline when available. */
  offlineSympySlot?: React.ReactNode;
}

export default function PyodideLabMode({
  code,
  onCodeChange,
  pressureLevel = "NORMAL",
  onSwitchToMathMode,
  onResultChange,
  offlineSympySlot,
}: PyodideLabModeProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");

  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<PyodideRunResult | null>(null);
  const [stageEvent, setStageEvent] = useState<PyodideStageEvent | null>(null);
  const [showColdChecklist, setShowColdChecklist] = useState(false);
  const [mirrorUrl, setMirrorUrl] = useState<string>(() => getPyodideIndexUrl());
  const [showMirrorDrawer, setShowMirrorDrawer] = useState(false);
  const [mirrorProbeStatus, setMirrorProbeStatus] = useState<string | null>(null);
  const [kernelState, setKernelState] = useState<PyodideKernelState>(() =>
    getPyodideKernelState(),
  );
  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => subscribePyodideKernelState(setKernelState), []);

  const detectedPackages = useMemo(() => detectRequiredPyodidePackages(code), [code]);

  const checklist = useMemo(
    () =>
      buildPyodideChecklist({
        event: stageEvent,
        packages: detectedPackages,
        pressureLevel,
        errorMessage: result?.error,
        zh,
      }),
    [stageEvent, detectedPackages, pressureLevel, result?.error, zh],
  );

  // Security hardline: code is NEVER auto-executed on mount or prop update; user clicks Run.
  const handleRun = useCallback(async () => {
    if (busy || !code.trim()) return;
    const prevKernel = getPyodideKernelState();
    const isCold =
      prevKernel.status !== "ready" ||
      detectedPackages.some((pkg) => !prevKernel.loadedPackages.includes(pkg));

    setBusy(true);
    setResult(null);
    setShowColdChecklist(isCold);
    setStageEvent(
      isCold
        ? {
            stage: "probe_source",
            packages: detectedPackages,
            sourceKind: mirrorUrl.startsWith("/pyodide/") ? "local" : "cdn",
          }
        : null,
    );

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const res = await runPyodideCode(code, {
        indexUrl: mirrorUrl,
        pressureLevel,
        signal: controller.signal,
        onStage: (ev) => {
          if (isCold || ev.stage === "paused" || ev.stage === "error") {
            setShowColdChecklist(true);
            setStageEvent(ev);
          }
        },
      });
      setResult(res);
      onResultChange?.(res);
    } finally {
      abortControllerRef.current = null;
      setBusy(false);
    }
  }, [busy, code, detectedPackages, mirrorUrl, onResultChange, pressureLevel]);

  const handleStop = useCallback(() => {
    abortControllerRef.current?.abort();
    abortCurrentPyodideRun(t("lab.pyodide.stoppedByUser"));
    setBusy(false);
  }, [t]);

  const handleResetMemory = useCallback(() => {
    abortControllerRef.current?.abort();
    resetPyodideWorker();
    setBusy(false);
    setStageEvent(null);
    setShowColdChecklist(false);
  }, []);

  const handleChecklistAction = useCallback(
    (action: ProgressRecoveryActionKind) => {
      if (action === "cancel_job") {
        handleStop();
      } else if (action === "retry_step") {
        void handleRun();
      }
    },
    [handleRun, handleStop],
  );

  const handleSelectMirror = useCallback(
    async (candidate: string) => {
      setMirrorProbeStatus(t("lab.pyodide.probingMirror"));
      const probe = await probePyodideIndexUrl(candidate, 2000);
      const saved = setPyodideIndexUrl(candidate);
      setMirrorUrl(saved);
      if (probe.ok) {
        setMirrorProbeStatus(t("lab.pyodide.mirrorReady"));
      } else {
        setMirrorProbeStatus(t("lab.pyodide.mirrorUnreachable"));
      }
    },
    [t],
  );

  const kernelTone =
    kernelState.status === "ready"
      ? "success"
      : kernelState.status === "booting" || kernelState.status === "running"
        ? "warning"
        : "neutral";

  return (
    <div className="space-y-3.5" data-testid="lab-mode-pyodide">
      {/* Kernel Status & Mirror Governance Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
            <Cpu size={14} aria-hidden="true" className="text-[var(--primary)]" />
            <span>{t("lab.pyodide.title")}</span>
          </span>
          <StatusChip tone={kernelTone}>
            {kernelState.status === "ready"
              ? t("lab.pyodide.statusReady")
              : kernelState.status === "running"
                ? t("lab.pyodide.statusRunning")
                : kernelState.status === "booting"
                  ? t("lab.pyodide.statusBooting")
                  : t("lab.pyodide.statusIdle")}
          </StatusChip>
          {pressureLevel !== "NORMAL" && (
            <StatusChip tone={pressureLevel === "PRESSURE" ? "warning" : "danger"}>
              {t("lab.pyodide.pressureBadge", { level: pressureLevel })}
            </StatusChip>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowMirrorDrawer((v) => !v)}
            aria-expanded={showMirrorDrawer}
            className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            <Settings2 size={13} aria-hidden="true" />
            <span>{t("lab.pyodide.mirrorSettings")}</span>
          </button>
          <button
            type="button"
            onClick={handleResetMemory}
            className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            <RotateCcw size={13} aria-hidden="true" />
            <span>{t("lab.pyodide.releaseMemory")}</span>
          </button>
        </div>
      </div>

      {/* Mirror & Offline Asset Source Selector */}
      {showMirrorDrawer && (
        <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-3 text-xs">
          <p className="text-[var(--muted-foreground)]">{t("lab.pyodide.isolationNotice")}</p>
          <div className="flex flex-wrap gap-1.5">
            {[
              { label: t("lab.pyodide.mirrorLocal"), url: LOCAL_PYODIDE_INDEX_URL },
              { label: "jsDelivr CDN", url: DEFAULT_PYODIDE_INDEX_URL },
              { label: "Fastly jsDelivr", url: FASTLY_PYODIDE_INDEX_URL },
            ].map((opt) => (
              <button
                key={opt.url}
                type="button"
                onClick={() => void handleSelectMirror(opt.url)}
                className={`min-h-[32px] rounded-lg border px-2.5 py-1 font-medium ${
                  mirrorUrl === opt.url
                    ? "border-[var(--primary)] bg-[var(--card)] text-[var(--primary)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={mirrorUrl}
              onChange={(e) => setMirrorUrl(e.target.value)}
              onBlur={() => setMirrorUrl(setPyodideIndexUrl(mirrorUrl))}
              aria-label={t("lab.pyodide.mirrorInputAria")}
              className="min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 font-mono text-xs text-[var(--foreground)]"
            />
            {mirrorProbeStatus && (
              <span className="shrink-0 text-xs text-[var(--muted-foreground)]">
                {mirrorProbeStatus}
              </span>
            )}
          </div>
        </div>
      )}

      {/* Template Pills */}
      <div className="flex flex-wrap gap-1.5">
        {PYODIDE_LAB_PRESETS.map((tpl) => (
          <button
            key={tpl.id}
            type="button"
            onClick={() => onCodeChange(tpl.code)}
            className="min-h-[32px] rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
          >
            {t(tpl.labelKey)}
          </button>
        ))}
      </div>

      {/* Python Code Editor */}
      <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
          <span className="inline-flex items-center gap-1.5 font-medium text-[var(--foreground)]">
            <Terminal size={13} aria-hidden="true" />
            <span>{t("lab.pyodide.editorLabel")}</span>
          </span>
          <span className="font-mono">
            {detectedPackages.length > 0
              ? t("lab.pyodide.detectedPackages", { list: detectedPackages.join(", ") })
              : t("lab.pyodide.stdlibOnly")}
          </span>
        </div>

        <textarea
          value={code}
          onChange={(e) => onCodeChange(e.target.value)}
          rows={9}
          spellCheck={false}
          aria-label={t("lab.pyodide.editorLabel")}
          className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-3 font-mono text-xs leading-relaxed text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--primary)]"
        />

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              data-testid="lab-pyodide-run-btn"
              disabled={busy || !code.trim()}
              onClick={() => void handleRun()}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
            >
              <Play size={13} aria-hidden="true" />
              <span>{busy ? t("lab.pyodide.running") : t("lab.pyodide.runBtn")}</span>
            </button>
            {busy && (
              <button
                type="button"
                data-testid="lab-pyodide-stop-btn"
                onClick={handleStop}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-[var(--danger-text)] bg-[var(--card)] px-3 py-1.5 text-xs font-semibold text-[var(--danger-text)] hover:bg-[var(--accent)]"
              >
                <Square size={12} aria-hidden="true" />
                <span>{t("lab.pyodide.stopBtn")}</span>
              </button>
            )}
          </div>
          <span className="text-xs text-[var(--muted-foreground)]">
            {t("lab.pyodide.manualRunGuard")}
          </span>
        </div>
      </div>

      {/* Cold-Start Honest LiveProgressChecklist (hasDownstreamContent=true -> Δh=0, zero CLS) */}
      {showColdChecklist && checklist.visible && checklist.steps.length > 0 && (
        <LiveProgressChecklist
          mode="execution"
          variant="card-compact"
          hasDownstreamContent
          steps={checklist.steps}
          live={busy}
          onAction={handleChecklistAction}
          dataTestId="lab-pyodide-checklist"
        />
      )}

      {/* Rich Sanitized Output Surface */}
      <div
        data-testid="lab-pyodide-output-surface"
        className="min-h-[96px] space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3"
      >
        {!result ? (
          <p className="text-xs text-[var(--muted-foreground)]">
            {busy ? t("lab.pyodide.awaitingOutput") : t("lab.pyodide.outputEmptyHint")}
          </p>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2 text-xs">
              <StatusChip tone={result.ok ? "success" : "danger"}>
                {result.ok ? t("lab.pyodide.runSucceeded") : t("lab.pyodide.runFailed")}
              </StatusChip>
              <span className="font-mono tabular-nums text-[var(--muted-foreground)]">
                {`${Math.round(result.elapsedMs)} ms`}
              </span>
            </div>

            {result.error && (
              <div className="space-y-2 rounded-lg border border-[var(--danger-text)] bg-[var(--background)] p-3 text-xs text-[var(--danger-text)]">
                <div className="flex items-start gap-2">
                  <AlertTriangle size={15} aria-hidden="true" className="mt-0.5 shrink-0" />
                  <span className="whitespace-pre-wrap font-mono">{result.error}</span>
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  {onSwitchToMathMode && (
                    <button
                      type="button"
                      onClick={onSwitchToMathMode}
                      className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
                    >
                      {t("lab.pyodide.fallbackToMath")}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setShowMirrorDrawer(true)}
                    className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)]"
                  >
                    {t("lab.pyodide.fallbackMirror")}
                  </button>
                </div>
              </div>
            )}

            {result.stdout && (
              <pre className="max-h-64 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 font-mono text-xs leading-relaxed text-[var(--foreground)]">
                <code>{result.stdout}</code>
              </pre>
            )}

            {result.result && (
              <div className="rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 font-mono text-xs text-[var(--primary)]">
                {`=> ${result.result}`}
              </div>
            )}

            {result.stderr && (
              <pre className="max-h-40 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 font-mono text-xs text-[var(--warning)]">
                <code>{result.stderr}</code>
              </pre>
            )}

            {result.truncated && (
              <p className="text-xs text-[var(--muted-foreground)]">
                {t("lab.pyodide.outputTruncated")}
              </p>
            )}

            {/* KaTeX LaTeX Output */}
            {result.latexBlocks && result.latexBlocks.length > 0 && (
              <div className="space-y-2">
                {result.latexBlocks.map((tex, idx) => (
                  <LatexOutputBlock key={`tex-${idx}`} tex={tex} />
                ))}
              </div>
            )}

            {/* Sanitized Warm-Paper SVGs (lucern_plot / Matplotlib) */}
            {result.svgs && result.svgs.length > 0 && (
              <div className="space-y-2">
                {result.svgs.map((svg, idx) => (
                  <div
                    key={`svg-${idx}`}
                    className="dt-svg-root overflow-x-auto rounded-lg border border-[var(--border)] bg-[var(--background)] p-2"
                    dangerouslySetInnerHTML={{ __html: svg }}
                  />
                ))}
              </div>
            )}

            {/* Structured Tabular Outputs */}
            {result.tables && result.tables.length > 0 && (
              <div className="space-y-2">
                {result.tables.map((tbl, idx) => (
                  <div
                    key={`tbl-${idx}`}
                    className="overflow-x-auto rounded-lg border border-[var(--border)] bg-[var(--background)]"
                  >
                    {tbl.title && (
                      <div className="border-b border-[var(--border)] bg-[var(--secondary)] px-3 py-1.5 text-xs font-semibold text-[var(--foreground)]">
                        {tbl.title}
                      </div>
                    )}
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-[var(--border)] bg-[var(--secondary)]">
                          {tbl.headers.map((h, hIdx) => (
                            <th key={hIdx} className="px-3 py-1.5 font-semibold text-[var(--foreground)]">
                              <InlineMathText text={h} inlineDisplayMath />
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {tbl.rows.map((row, rIdx) => (
                          <tr key={rIdx} className="border-b border-[var(--border)] last:border-b-0">
                            {row.map((cell, cIdx) => (
                              <td
                                key={cIdx}
                                className="px-3 py-1.5 font-mono tabular-nums text-[var(--foreground)]"
                              >
                                <InlineMathText text={cell} inlineDisplayMath />
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>

      {/* Optional Offline SymPy Verifier Slot (wired in Phase 2) */}
      {offlineSympySlot}
    </div>
  );
}
