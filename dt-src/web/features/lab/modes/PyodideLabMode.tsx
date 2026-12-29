"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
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
  detectRequiredPyodidePackages,
  getPyodideIndexUrl,
  getPyodideKernelState,
  isLocalPyodideIndexUrl,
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
import Tooltip from "@/shared/ui/Tooltip";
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
  offlineAvailable?: boolean;
  onRefreshRuntime?: () => Promise<boolean>;
  onSwitchToMathMode?: () => void;
  result: PyodideRunResult | null;
  onResultChange: (result: PyodideRunResult | null) => void;
  /** Optional Phase 2 offline SymPy check hook rendered inline when available. */
  offlineSympySlot?: React.ReactNode;
}

export default function PyodideLabMode({
  code,
  onCodeChange,
  pressureLevel = "NORMAL",
  offlineAvailable,
  onRefreshRuntime,
  onSwitchToMathMode,
  result,
  onResultChange,
  offlineSympySlot,
}: PyodideLabModeProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");

  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [stageEvent, setStageEvent] = useState<PyodideStageEvent | null>(null);
  const [showColdChecklist, setShowColdChecklist] = useState(false);
  const [mirrorUrl, setMirrorUrl] = useState<string>(() => getPyodideIndexUrl());
  const [showMirrorDrawer, setShowMirrorDrawer] = useState(false);
  const [mirrorProbeStatus, setMirrorProbeStatus] = useState<string | null>(null);
  const [kernelState, setKernelState] = useState<PyodideKernelState>(() =>
    getPyodideKernelState(),
  );
  const abortControllerRef = useRef<AbortController | null>(null);
  const probeId = useRef(0);
  const releaseId = useRef(0);
  const [releaseStatus, setReleaseStatus] = useState<"checking" | "checked" | "unknown" | null>(null);
  const localSelected = isLocalPyodideIndexUrl(mirrorUrl);
  const missingLocal = localSelected && !offlineAvailable;
  useEffect(() => {
    if (showMirrorDrawer || localSelected) onRefreshRuntime?.();
  }, [showMirrorDrawer, localSelected, onRefreshRuntime]);

  useEffect(() => subscribePyodideKernelState(setKernelState), []);
  useLayoutEffect(() => () => {
    releaseId.current++;
    abortControllerRef.current?.abort();
  }, []);

  // The console, snapshot and tutor must agree on the last explicitly run script.
  // Only cancel this editor's job. The runtime may be shared by other activities.
  const cancelRun = useCallback(() => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setBusy(false);
    setStageEvent(null);
    setShowColdChecklist(false);
  }, []);

  function editScript(next: string) {
    if (next === code) return;
    cancelRun();
    setStopped(false);
    onResultChange(null);
    onCodeChange(next);
  }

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
    if (missingLocal) {
      setShowMirrorDrawer(true);
      return;
    }
    const prevKernel = getPyodideKernelState();
    const isCold =
      prevKernel.status !== "ready" ||
      detectedPackages.some((pkg) => !prevKernel.loadedPackages.includes(pkg));

    releaseId.current++;
    setReleaseStatus(null);
    setBusy(true);
    setStopped(false);
    onResultChange(null);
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
          if (controller.signal.aborted) return;
          if (isCold || ev.stage === "paused" || ev.stage === "error") {
            setShowColdChecklist(true);
            setStageEvent(ev);
          }
        },
      });
      if (!controller.signal.aborted) onResultChange(res);
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        setBusy(false);
      }
    }
  }, [busy, code, detectedPackages, mirrorUrl, missingLocal, onResultChange, pressureLevel]);

  const handleStop = useCallback(() => {
    cancelRun();
    setStopped(true);
  }, [cancelRun]);

  const handleResetMemory = useCallback(async () => {
    const id = ++releaseId.current;
    cancelRun();
    resetPyodideWorker();
    setReleaseStatus("checking");
    const measured = await onRefreshRuntime?.();
    if (releaseId.current === id) setReleaseStatus(measured ? "checked" : "unknown");
  }, [cancelRun, onRefreshRuntime]);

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
      const request = ++probeId.current;
      setMirrorProbeStatus(t("lab.pyodide.probingMirror"));
      const probe = await probePyodideIndexUrl(candidate, 2000);
      if (request !== probeId.current) return;
      if (probe.ok) {
        setMirrorUrl(setPyodideIndexUrl(candidate));
        setMirrorProbeStatus(t("lab.pyodide.mirrorReady"));
      } else {
        setMirrorProbeStatus(t("lab.pyodide.mirrorUnreachable"));
      }
    },
    [t],
  );

  const activeTemplateId =
    PYODIDE_LAB_PRESETS.find((tpl) => tpl.code.trim() === code.trim())?.id ?? "";

  const kernelDotClass =
    kernelState.status === "ready"
      ? "bg-[var(--success)]"
      : kernelState.status === "booting" || kernelState.status === "running"
        ? "bg-[var(--warning)] animate-pulse motion-reduce:animate-none"
        : "bg-muted-foreground/45";

  return (
    <div className="space-y-2.5" data-testid="lab-mode-pyodide">
      {/* Unified Single-Row Underline Preset Tabs + Quiet Kernel Utilities */}
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border)]">
        <div
          className="dt-lab-preset-tabs flex min-w-0 flex-1 items-center gap-1 overflow-x-auto"
          role="tablist"
          aria-label={t("lab.pyodide.title")}
        >
          {PYODIDE_LAB_PRESETS.map((tpl) => {
            const active = tpl.id === activeTemplateId;
            return (
              <button
                key={tpl.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => editScript(tpl.code)}
                className={`dt-lab-preset-tab dt-lab-pressable inline-flex min-h-[32px] items-center whitespace-nowrap px-2.5 pb-2 pt-0.5 text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                  active
                    ? "font-semibold text-[var(--foreground)]"
                    : "font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {t(tpl.labelKey)}
              </button>
            );
          })}
        </div>

        <div className="flex shrink-0 items-center gap-1.5 pb-1 text-xs">
          <span className="inline-flex items-center gap-1.5 px-1.5 text-xs text-[var(--muted-foreground)]">
            <span aria-hidden="true" className={`inline-block size-1.5 rounded-full ${kernelDotClass}`} />
            <span>
              {kernelState.status === "ready"
                ? t("lab.pyodide.statusReady")
                : kernelState.status === "running"
                  ? t("lab.pyodide.statusRunning")
                  : kernelState.status === "booting"
                    ? t("lab.pyodide.statusBooting")
                    : t("lab.pyodide.statusIdle")}
            </span>
          </span>
          {pressureLevel !== "NORMAL" && (
            <StatusChip tone={pressureLevel === "PRESSURE" ? "warning" : "danger"}>
              {t("lab.pyodide.pressureBadge", { level: pressureLevel })}
            </StatusChip>
          )}
          <button
            type="button"
            onClick={() => setShowMirrorDrawer((v) => !v)}
            aria-expanded={showMirrorDrawer}
            className={`dt-lab-pressable inline-flex min-h-[26px] items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ${
              showMirrorDrawer
                ? "bg-[var(--secondary)] text-[var(--primary)]"
                : "text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
            }`}
          >
            <Settings2 size={12} aria-hidden="true" />
            <span>{t("lab.pyodide.mirrorSettings")}</span>
          </button>
          <Tooltip label={t("lab.pyodide.releaseMemory")} side="bottom">
            <button
              type="button"
              onClick={handleResetMemory}
              aria-label={t("lab.pyodide.releaseMemory")}
              className="dt-lab-pressable inline-flex min-h-[26px] items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)] hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
            >
              <RotateCcw size={12} aria-hidden="true" />
              <span>{t("lab.pyodide.freeMemoryShort", { defaultValue: "Free memory" })}</span>
            </button>
          </Tooltip>
        </div>
      </div>

      {releaseStatus && (
        <p role="status" className="m-0 text-sm leading-relaxed text-[var(--foreground)]">
          {releaseStatus === "checking"
            ? t("lab.pyodide.checkingMemory")
            : releaseStatus === "unknown"
              ? t("lab.pyodide.memoryUnknown")
              : pressureLevel === "CRITICAL"
                ? t("lab.pyodide.lowMemory")
                : t("lab.pyodide.kernelReleased")}
        </p>
      )}

      {/* Mirror & Offline Asset Source Selector */}
      {showMirrorDrawer && (
        <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-xs">
          <p className="text-[var(--muted-foreground)]">{t("lab.pyodide.isolationNotice")}</p>
          <div className="flex flex-wrap gap-1.5">
            {[
              ...(offlineAvailable
                ? [{ label: t("lab.pyodide.mirrorLocal"), url: LOCAL_PYODIDE_INDEX_URL }]
                : []),
              { label: "jsDelivr CDN", url: DEFAULT_PYODIDE_INDEX_URL },
              { label: "Fastly jsDelivr", url: FASTLY_PYODIDE_INDEX_URL },
            ].map((opt) => (
              <button
                key={opt.url}
                type="button"
                onClick={() => void handleSelectMirror(opt.url)}
                className={`dt-lab-pressable min-h-[28px] rounded-md border px-2.5 py-1 font-medium ${
                  mirrorUrl === opt.url
                    ? "border-primary/40 bg-primary/10 text-[var(--primary)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          {(offlineAvailable === false || missingLocal) && (
            <p role="status" className="text-[var(--muted-foreground)]">
              {t("lab.pyodide.localMissing")}
            </p>
          )}
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={mirrorUrl}
              onChange={(e) => {
                probeId.current++;
                setMirrorProbeStatus(null);
                setMirrorUrl(e.target.value);
              }}
              onBlur={() => {
                if (!missingLocal) setMirrorUrl(setPyodideIndexUrl(mirrorUrl));
              }}
              aria-label={t("lab.pyodide.mirrorInputAria")}
              className="min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 font-mono text-xs text-[var(--foreground)]"
            />
            {mirrorProbeStatus && (
              <span className="shrink-0 text-xs text-[var(--muted-foreground)]">
                {mirrorProbeStatus}
              </span>
            )}
          </div>
        </div>
      )}

      {/* Unified Split Workbench: Left Editor | Right Output Console */}
      <div className="dt-lab-studio-frame grid min-h-[380px] grid-cols-1 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        {/* Python Code Editor Pane */}
        <div className="dt-lab-canvas-surface flex min-w-0 flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2 text-xs">
            <div className="flex min-w-0 items-center gap-2">
              <Terminal size={13} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
              <span className="font-semibold text-[var(--foreground)]">
                {t("lab.pyodide.editorLabel")}
              </span>
              <span className="truncate font-mono text-xs text-[var(--muted-foreground)]">
                {detectedPackages.length > 0
                  ? t("lab.pyodide.detectedPackages", { list: detectedPackages.join(", ") })
                  : t("lab.pyodide.stdlibOnly")}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              {busy && (
                <button
                  type="button"
                  data-testid="lab-pyodide-stop-btn"
                  onClick={handleStop}
                  className="dt-lab-pressable inline-flex min-h-[28px] items-center gap-1 rounded-md border border-[var(--danger-text)] px-2.5 py-1 text-xs font-semibold text-[var(--danger-text)] hover:bg-[var(--accent)]"
                >
                  <Square size={11} aria-hidden="true" />
                  <span>{t("lab.pyodide.stopBtn")}</span>
                </button>
              )}
              <button
                type="button"
                data-testid="lab-pyodide-run-btn"
                disabled={busy || !code.trim()}
                onClick={() => void handleRun()}
                className="dt-lab-pressable inline-flex min-h-[28px] items-center gap-1.5 rounded-md bg-[var(--foreground)] px-3 py-1 text-xs font-semibold text-[var(--background)] hover:opacity-90 disabled:opacity-50"
              >
                <Play size={11} fill="currentColor" aria-hidden="true" />
                <span>{busy ? t("lab.pyodide.running") : t("lab.pyodide.runBtn")}</span>
              </button>
            </div>
          </div>

          <textarea
            value={code}
            onChange={(e) => editScript(e.target.value)}
            rows={13}
            spellCheck={false}
            aria-label={t("lab.pyodide.editorLabel")}
            className="min-h-[300px] w-full flex-1 resize-none bg-transparent px-4 py-3 font-mono text-[12.5px] leading-relaxed text-[var(--foreground)] outline-none"
          />
        </div>

        {/* Rich Sanitized Output Console */}
        <div
          data-testid="lab-pyodide-output-surface"
          className="dt-lab-inspector-surface flex min-w-0 flex-col border-t border-[var(--border)] lg:border-l lg:border-t-0"
        >
          <div className="flex min-h-[45px] items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2 text-xs">
            <span className="font-semibold text-[var(--foreground)]">
              {t("lab.pyodide.outputHeading", { defaultValue: "Output" })}
            </span>
            {result ? (
              <div className="flex items-center gap-2">
                <StatusChip tone={result.ok ? "success" : "danger"}>
                  {result.ok ? t("lab.pyodide.runSucceeded") : t("lab.pyodide.runFailed")}
                </StatusChip>
                <span className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                  {`${Math.round(result.elapsedMs)} ms`}
                </span>
              </div>
            ) : null}
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4">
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

            {!result ? (
              <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                {busy
                  ? t("lab.pyodide.awaitingOutput")
                  : stopped
                    ? t("lab.pyodide.stoppedByUser")
                    : t("lab.pyodide.outputEmptyHint")}
              </p>
            ) : (
              <>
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
                  <pre className="max-h-64 overflow-auto rounded-lg bg-[var(--background)] p-3 font-mono text-xs leading-relaxed text-[var(--foreground)]">
                    <code>{result.stdout}</code>
                  </pre>
                )}

                {result.result && (
                  <div className="rounded-lg bg-[var(--secondary)] px-3 py-2 font-mono text-xs text-[var(--primary)]">
                    {`=> ${result.result}`}
                  </div>
                )}

                {result.stderr && (
                  <pre className="max-h-40 overflow-auto rounded-lg bg-[var(--background)] p-3 font-mono text-xs text-[var(--warning)]">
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
        </div>
      </div>

      {/* Optional Offline SymPy Verifier Slot (wired in Phase 2) */}
      {offlineSympySlot}
    </div>
  );
}
