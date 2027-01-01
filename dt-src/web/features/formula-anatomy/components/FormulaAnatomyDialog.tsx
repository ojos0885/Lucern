"use client";

import { ApiError } from "@/shared/api/errors";
import { memo, type ReactElement, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Atom,
  BookOpen,
  Check,
  Compass,
  Cpu,
  Eye,
  EyeOff,
  Layers,
  Lightbulb,
  Loader2,
  MessageSquarePlus,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SkipBack,
  SkipForward,
  Sparkles,
  Zap,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText, renderKatexTex } from "@/shared/ui/InlineMathText";
import {
  createKatexOptions,
  katex,
  normalizeChemLatexInMath,
  normalizeExtendedLatex,
} from "@/lib/katex-config";
import { notify } from "@/lib/notifications";
import { READER_ACTION_EVENT } from "@/lib/reading-reader-action";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { readCachedFormulaAnatomy, writeCachedFormulaAnatomy } from "../model/cache";
import { dispatchDrillFormulaStep, type OpenFormulaAnatomyDetail } from "../model/events";
import {
  buildHighlightedHeroLatex,
  normalizeClientLatex,
  matchesWrittenStep,
  type FormulaHighlightPalette,
} from "../model/formula-detect";
import {
  analyzeFormulaAnatomy,
  type FormulaAnatomyResponse,
  type FormulaDerivationStep,
  type FormulaSymbolItem,
} from "../transport/formula-anatomy-client";

const PLAYBACK_SPEEDS = [0.75, 1, 1.5] as const;
type PlaybackSpeed = (typeof PLAYBACK_SPEEDS)[number];
const BASE_STEP_INTERVAL_MS = 2800;

function isDocumentDark(): boolean {
  if (typeof document === "undefined") return false;
  const root = document.documentElement;
  return root.classList.contains("dark") || root.getAttribute("data-theme") === "dark";
}

function resolveHighlightPalette(isDark: boolean): FormulaHighlightPalette {
  if (isDark) {
    return { border: "#e08b4f", bg: "#3a2515", ink: "#ffd5b0" };
  }
  return { border: "#a84b18", bg: "#fce7d2", ink: "#7c320d" };
}

function renderHeroFormulaHtml(
  normalizedLatex: string,
  activeSymbol: FormulaSymbolItem | null,
  isDark: boolean,
): { html: string; highlightedLatex: string; highlightApplied: boolean } {
  const cleanBase = normalizeChemLatexInMath(normalizeExtendedLatex(normalizedLatex));
  if (!cleanBase) {
    return { html: "", highlightedLatex: "", highlightApplied: false };
  }
  if (activeSymbol && activeSymbol.match_spans.length > 0) {
    const palette = resolveHighlightPalette(isDark);
    const candidate = buildHighlightedHeroLatex(normalizedLatex, activeSymbol.match_spans, palette);
    if (candidate !== normalizedLatex) {
      try {
        const html = katex.renderToString(
          normalizeChemLatexInMath(normalizeExtendedLatex(candidate)),
          createKatexOptions({ displayMode: true, throwOnError: true }),
        );
        return { html, highlightedLatex: candidate, highlightApplied: true };
      } catch {
        // Fall through to unhighlighted render to guarantee zero .katex-error
      }
    }
  }
  return {
    html: renderKatexTex(cleanBase, true),
    highlightedLatex: normalizedLatex,
    highlightApplied: false,
  };
}

type PreviewReason = "rate_limited" | "timeout" | "network";

export interface FormulaAnatomyDialogProps {
  open: boolean;
  request: OpenFormulaAnatomyDetail | null;
  onClose: () => void;
}

// The parent clears its request as soon as the learner dismisses the card.
// Keep the last frame through Dialog's exit animation instead of flashing
// the manual input and tearing down all the typeset math. Dialog owns unmount.
const FormulaBody = memo(
  function FormulaBody({ children }: { open: boolean; children: ReactElement }) {
    return children;
  },
  (_previous, next) => !next.open,
);

export function FormulaAnatomyDialog({ open, request, onClose }: FormulaAnatomyDialogProps) {
  const { t, i18n } = useTranslation();
  const locale: "zh" | "en" = (i18n?.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";

  const [manualInputState, setManualInputState] = useState<{
    forReq: OpenFormulaAnatomyDetail | null;
    value: string;
  }>({ forReq: null, value: "" });
  const [manualSubmitted, setManualSubmitted] = useState<{
    forReq: OpenFormulaAnatomyDetail | null;
    latex: string;
  }>({ forReq: null, latex: "" });
  const [pureState, setPureState] = useState<{
    forReq: OpenFormulaAnatomyDetail | null;
    pure: boolean;
  }>({ forReq: null, pure: false });
  const [bypassState, setBypassState] = useState<{
    forReq: OpenFormulaAnatomyDetail | null;
    seq: number;
  }>({ forReq: null, seq: 0 });

  const requestNormalizedLatex = normalizeClientLatex(request?.latex || "");
  const manualLatex =
    manualInputState.forReq === request ? manualInputState.value : requestNormalizedLatex;
  const activeLatex =
    manualSubmitted.forReq === request ? manualSubmitted.latex : requestNormalizedLatex;
  const pureMathOverride =
    pureState.forReq === request ? pureState.pure : Boolean(request?.explicitPureMath);
  const bypassSeq = bypassState.forReq === request ? bypassState.seq : 0;

  const [isDarkTheme, setIsDarkTheme] = useState<boolean>(() => isDocumentDark());
  useEffect(() => {
    if (!open || typeof document === "undefined") return;
    const syncTheme = () => setIsDarkTheme(isDocumentDark());
    syncTheme();
    if (typeof MutationObserver === "undefined") return;
    const obs = new MutationObserver(syncTheme);
    obs.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme"],
    });
    return () => obs.disconnect();
  }, [open]);

  const workspaceId = activeWorkspaceId() || "";
  const queryKey =
    open && activeLatex
      ? `${locale}::${pureMathOverride ? "1" : "0"}::${workspaceId}::${request?.materialId || ""}::${request?.currentPage || 0}::${request?.materialKind || "general"}::${bypassSeq}::${activeLatex}`
      : "";

  // Synchronous < 5ms local cache hydration during render so reopening a cached card
  // needs ZERO extra render cycles, ZERO loading flicker, and ZERO network requests.
  const syncCache = useMemo(() => {
    if (!open || !activeLatex || !queryKey || bypassSeq > 0) return null;
    const hit = readCachedFormulaAnatomy({
      latex: activeLatex,
      locale,
      explicitPureMath: pureMathOverride,
      materialId: request?.materialId,
      currentPage: request?.currentPage,
      workspaceId: workspaceId || undefined,
    });
    if (!hit) return null;
    return { key: queryKey, response: hit };
  }, [
    open,
    activeLatex,
    queryKey,
    bypassSeq,
    locale,
    pureMathOverride,
    request?.materialId,
    request?.currentPage,
    workspaceId,
  ]);

  const [fetchedState, setFetchedState] = useState<
    | { key: string; response: FormulaAnatomyResponse; preview?: never }
    | { key: string; response: null; preview: PreviewReason }
    | null
  >(null);

  const localCacheHit = Boolean(syncCache && syncCache.key === queryKey && bypassSeq === 0);
  const current = fetchedState?.key === queryKey ? fetchedState : null;
  const data = localCacheHit ? syncCache!.response : current?.response;
  const preview = !data && current?.preview;
  const loading = Boolean(open && activeLatex && queryKey && !data && !preview);

  // Symbol highlight selection scoped to current queryKey (defaults to first symbol synchronously)
  const [symbolSelection, setSymbolSelection] = useState<{
    forKey: string;
    id: string | null;
  }>({ forKey: "", id: null });
  const selectedSymbolId =
    symbolSelection.forKey === queryKey ? symbolSelection.id : (data?.symbols[0]?.id ?? null);

  // Derivation player & self-derive state scoped cleanly per queryKey
  const [playerState, setPlayerState] = useState<{
    forKey: string;
    activeStepIdx: number;
    isPlaying: boolean;
    selfDeriveMode: boolean;
    revealedSteps: Record<number, boolean>;
    stepAttempts: Record<number, string>;
    stepCheckFeedback: Record<number, "matched" | "retry">;
  }>({
    forKey: "",
    activeStepIdx: 0,
    isPlaying: false,
    selfDeriveMode: false,
    revealedSteps: {},
    stepAttempts: {},
    stepCheckFeedback: {},
  });
  const [speed, setSpeed] = useState<PlaybackSpeed>(1);

  const scopedPlayer =
    playerState.forKey === queryKey
      ? playerState
      : {
          forKey: queryKey,
          activeStepIdx: 0,
          isPlaying: false,
          selfDeriveMode: false,
          revealedSteps: {} as Record<number, boolean>,
          stepAttempts: {} as Record<number, string>,
          stepCheckFeedback: {} as Record<number, "matched" | "retry">,
        };
  const {
    activeStepIdx,
    isPlaying,
    selfDeriveMode,
    revealedSteps,
    stepAttempts,
    stepCheckFeedback,
  } = scopedPlayer;

  const updatePlayer = useCallback(
    (updater: (prev: typeof scopedPlayer) => Partial<typeof scopedPlayer>) => {
      setPlayerState((prev) => {
        const base =
          prev.forKey === queryKey
            ? prev
            : {
                forKey: queryKey,
                activeStepIdx: 0,
                isPlaying: false,
                selfDeriveMode: false,
                revealedSteps: {},
                stepAttempts: {},
                stepCheckFeedback: {},
              };
        return { ...base, ...updater(base), forKey: queryKey };
      });
    },
    [queryKey],
  );

  const abortRef = useRef<AbortController | null>(null);

  // Network fetch ONLY when synchronous local cache missed (or Refresh bypassed cache)
  useEffect(() => {
    if (!open || !activeLatex || !queryKey) {
      abortRef.current?.abort();
      return;
    }
    if (syncCache && syncCache.key === queryKey) {
      return;
    }
    if (fetchedState && fetchedState.key === queryKey) {
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const reqContext = request?.context || "";
    const reqMaterialId = request?.materialId || null;
    const reqPage = request?.currentPage || null;
    const reqMaterialKind = request?.materialKind || "general";
    const reqBypass = bypassSeq > 0;

    void analyzeFormulaAnatomy(
      {
        latex: activeLatex,
        context: reqContext,
        material_id: reqMaterialId,
        current_page: reqPage,
        locale,
        material_kind: reqMaterialKind,
        explicit_pure_math: pureMathOverride,
        bypass_cache: reqBypass,
        workspace_id: workspaceId || null,
      },
      workspaceId || undefined,
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        writeCachedFormulaAnatomy(res, {
          explicitPureMath: pureMathOverride,
          materialId: reqMaterialId || undefined,
          currentPage: reqPage || undefined,
          workspaceId: workspaceId || undefined,
        });
        setFetchedState({ key: queryKey, response: res });
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        const msg = err instanceof Error ? err.message : String(err);
        const status = err instanceof ApiError ? err.status : undefined;
        setFetchedState({
          key: queryKey,
          response: null,
          preview:
            status === 429 || msg.includes("429")
              ? "rate_limited"
              : status === 408
                ? "timeout"
                : "network",
        });
      });

    return () => {
      controller.abort();
    };
  }, [
    open,
    activeLatex,
    queryKey,
    syncCache,
    fetchedState,
    bypassSeq,
    locale,
    pureMathOverride,
    workspaceId,
    request?.context,
    request?.materialId,
    request?.currentPage,
    request?.materialKind,
  ]);

  // Derivation auto-play timer respecting playback speed (0.75x / 1x / 1.5x)
  const totalSteps = data?.derivation_steps.length ?? 0;
  useEffect(() => {
    if (!open || !isPlaying || totalSteps <= 1) return;
    const intervalMs = Math.round(BASE_STEP_INTERVAL_MS / speed);
    const id = window.setInterval(() => {
      updatePlayer((prev) => {
        if (prev.activeStepIdx + 1 >= totalSteps) {
          return { isPlaying: false };
        }
        return { activeStepIdx: prev.activeStepIdx + 1 };
      });
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [open, isPlaying, speed, totalSteps, updatePlayer]);

  const activeSymbol = useMemo(
    () => data?.symbols.find((s) => s.id === selectedSymbolId) ?? null,
    [data?.symbols, selectedSymbolId],
  );

  const heroLatex = data?.normalized_latex || activeLatex;
  const heroRender = useMemo(
    () =>
      heroLatex
        ? renderHeroFormulaHtml(heroLatex, activeSymbol, isDarkTheme)
        : { html: "", highlightedLatex: "", highlightApplied: false },
    [heroLatex, activeSymbol, isDarkTheme],
  );

  // Keep later equations out of the DOM until the current exercise is done.
  const steps = data?.derivation_steps ?? [];
  const hasKeyStep = steps.some((step) => step.is_key_transform);
  const maskedIndex = selfDeriveMode
    ? steps.findIndex(
        (step, index) =>
          !revealedSteps[step.step_index] &&
          (hasKeyStep ? step.is_key_transform : index > 0 || steps.length === 1),
      )
    : -1;
  const lastVisibleIndex = selfDeriveMode
    ? maskedIndex < 0
      ? steps.length - 1
      : maskedIndex
    : activeStepIdx;

  const handleTogglePureMath = () => {
    setPureState({ forReq: request, pure: !pureMathOverride });
    setBypassState({ forReq: request, seq: 0 });
  };

  const handleManualSubmit = () => {
    const clean = normalizeClientLatex(manualLatex);
    if (!clean) return;
    setManualSubmitted({ forReq: request, latex: clean });
    setBypassState({ forReq: request, seq: 0 });
  };

  const handleCheckAttempt = (step: FormulaDerivationStep) => {
    const attempt = stepAttempts[step.step_index] ?? "";
    if (!attempt.trim()) return;
    if (matchesWrittenStep(attempt, step.latex)) {
      updatePlayer((prev) => ({
        stepCheckFeedback: { ...prev.stepCheckFeedback, [step.step_index]: "matched" },
        revealedSteps: { ...prev.revealedSteps, [step.step_index]: true },
      }));
    } else {
      updatePlayer((prev) => ({
        stepCheckFeedback: { ...prev.stepCheckFeedback, [step.step_index]: "retry" },
      }));
    }
  };

  const handleDrillStep = (step: FormulaDerivationStep) => {
    if (!data) return;
    const fallbackPrompt = t("v130Formula.drillFallbackPrompt", {
      step: step.step_index,
      stepLatex: step.latex,
      formula: data.normalized_latex,
    });
    const handledExternally = dispatchDrillFormulaStep(
      {
        formula: data.normalized_latex,
        stepIndex: step.step_index,
        stepLatex: step.latex,
        context: step.explanation,
      },
      {
        fallbackPrompt,
        locator: request?.currentPage,
      },
    );
    notify(
      handledExternally ? t("v130Formula.drillDispatched") : t("v130Formula.drillFallbackToast"),
      { tone: "info" },
    );
    onClose();
  };

  const handleJumpOriginPage = (page: number, snippet: string) => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: {
            reader_action: "goto",
            material_id: request?.materialId,
            locator: page,
            quote: snippet,
          },
        }),
      );
    }
    notify(t("v130Formula.jumpedToPage", { page }), { tone: "success" });
    onClose();
  };

  const dialogTitle =
    data?.title || (preview ? t("v130Formula.offline.title") : t("v130Formula.dialogTitle"));
  const refresh = () => setBypassState({ forReq: request, seq: bypassSeq + 1 });

  return (
    <Dialog
      open={open}
      size="xl"
      title={dialogTitle}
      closeLabel={t("Dismiss")}
      onClose={onClose}
      bodyClassName="space-y-4 px-5 py-4"
    >
      <FormulaBody open={open}>
        <div
          data-testid="formula-anatomy-card"
          data-source-mode={data?.source_mode ?? (preview ? "preview" : "")}
          data-local-cache-hit={localCacheHit ? "true" : "false"}
          className="space-y-4"
        >
          {/* Empty / manual entry fallback when OCR yielded no LaTeX */}
          {!activeLatex && !loading ? (
            <div
              data-testid="formula-manual-entry"
              className="space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--background)] p-4"
            >
              <p className="text-sm text-[var(--foreground-secondary)]">
                {t("v130Formula.manualEntryHint")}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  aria-label={t("Formula")}
                  type="text"
                  data-testid="formula-manual-input"
                  value={manualLatex}
                  onChange={(e) => setManualInputState({ forReq: request, value: e.target.value })}
                  onKeyDown={(e) => {
                    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                    if (e.key === "Enter") {
                      e.preventDefault();
                      handleManualSubmit();
                    }
                  }}
                  placeholder={t("v130Formula.manualInputPlaceholder")}
                  className="min-h-[38px] min-w-[220px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-3 font-mono text-xs text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                />
                <button
                  type="button"
                  data-testid="formula-manual-submit"
                  disabled={!manualLatex.trim()}
                  onClick={handleManualSubmit}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  <Atom size={14} aria-hidden="true" />
                  <span>{t("v130Formula.analyzeBtn")}</span>
                </button>
              </div>
            </div>
          ) : null}

          {/* Keep the expression readable while waiting or retrying. */}
          {loading || preview ? (
            <section
              aria-label={t("v130Formula.heroRegionAria")}
              data-testid={loading ? "formula-anatomy-loading" : "formula-preview"}
              className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--background)] p-4 sm:p-5"
            >
              <div
                data-testid={preview ? "formula-hero-display" : undefined}
                className="overflow-x-auto py-5 text-center text-[18px] text-[var(--foreground)]"
                dangerouslySetInnerHTML={{ __html: heroRender.html }}
              />
              <div
                role="status"
                className="mt-2 flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-4 text-sm text-[var(--foreground-secondary)]"
              >
                {loading ? (
                  <>
                    <Loader2
                      size={16}
                      className="animate-spin text-[var(--primary)] motion-reduce:animate-none"
                      aria-hidden="true"
                    />
                    <span>{t("v130Formula.loadingLabel")}</span>
                  </>
                ) : (
                  <>
                    <span
                      data-testid="formula-sympy-badge"
                      data-sympy-status="degraded"
                      className="rounded-full bg-[var(--dt-bridge-ochre-wash)] px-2.5 py-1 text-xs font-semibold text-[var(--dt-bridge-ochre-ink)]"
                    >
                      {t("v130Formula.notVerified")}
                    </span>
                    <span className="min-w-0 flex-1">
                      {preview === "rate_limited"
                        ? t("v130Formula.offline.rateLimit")
                        : preview === "timeout"
                          ? t("v130Formula.offline.timeout")
                          : t("v130Formula.offline.summary")}
                    </span>
                    <button
                      type="button"
                      data-testid="formula-refresh-btn"
                      onClick={refresh}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 font-medium text-[var(--primary-foreground)]"
                    >
                      <RefreshCw size={14} aria-hidden="true" />
                      {t("Retry")}
                    </button>
                  </>
                )}
              </div>
            </section>
          ) : null}

          {data ? (
            <>
              {/* Top Status & Verification Strip */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  {/* SymPy Verification Badge */}
                  <span
                    data-testid="formula-sympy-badge"
                    data-sympy-status={data.verification.status}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${
                      data.sympy_verified
                        ? "border-[var(--dt-state-verified-ink)] bg-[var(--dt-state-verified-wash)] text-[var(--dt-state-verified-ink)]"
                        : data.verification.status === "flagged"
                          ? "border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] text-[var(--destructive)]"
                          : "border-[var(--dt-bridge-ochre-ink)] bg-[var(--dt-bridge-ochre-wash)] text-[var(--dt-bridge-ochre-ink)]"
                    }`}
                  >
                    {data.sympy_verified ? (
                      <ShieldCheck size={14} aria-hidden="true" />
                    ) : data.verification.status === "flagged" ? (
                      <AlertTriangle size={14} aria-hidden="true" />
                    ) : (
                      <Cpu size={14} aria-hidden="true" />
                    )}
                    <span>
                      {data.sympy_verified
                        ? t("v130Formula.sympyVerified")
                        : data.verification.status === "flagged"
                          ? t("v130Formula.sympyFlagged")
                          : data.verification.status === "partial"
                            ? t("v130Formula.sympyPartial")
                            : t("v130Formula.notVerified")}
                    </span>
                  </span>

                  {/* Source Mode & Cache Pill */}
                  {localCacheHit ? (
                    <span
                      data-testid="formula-cache-badge"
                      className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1 text-xs font-medium text-[var(--foreground-secondary)] tabular-nums"
                    >
                      <Zap size={12} className="text-[var(--primary)]" aria-hidden="true" />
                      <span>{t("v130Formula.cacheHitBadge")}</span>
                    </span>
                  ) : data.source_mode === "sympy_offline" ? (
                    <span
                      data-testid="formula-offline-badge"
                      className="inline-flex items-center gap-1 rounded-full border border-[var(--dt-bridge-ochre-ink)] bg-[var(--dt-bridge-ochre-wash)] px-2.5 py-1 text-xs font-medium text-[var(--dt-bridge-ochre-ink)]"
                    >
                      <Cpu size={12} aria-hidden="true" />
                      <span>{t("v130Formula.offlineModeBadge")}</span>
                    </span>
                  ) : (
                    <span
                      data-testid="formula-llm-badge"
                      className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground-secondary)] tabular-nums"
                    >
                      <Sparkles size={12} className="text-[var(--primary)]" aria-hidden="true" />
                      <span>{t("v130Formula.llmEnrichedBadge")}</span>
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    data-testid="formula-pure-math-toggle"
                    aria-pressed={pureMathOverride}
                    disabled={loading}
                    onClick={handleTogglePureMath}
                    className={`inline-flex min-h-[30px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 text-xs font-medium transition-colors disabled:opacity-50 ${
                      pureMathOverride
                        ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--primary)]"
                        : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:bg-[var(--secondary)]"
                    }`}
                  >
                    <Compass size={13} aria-hidden="true" />
                    <span>{t("v130Formula.pureMathToggle")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="formula-refresh-btn"
                    disabled={loading}
                    onClick={refresh}
                    aria-label={t("v130Formula.refreshAria")}
                    className="inline-flex min-h-[30px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--secondary)] disabled:opacity-50"
                  >
                    <RefreshCw
                      size={12}
                      className={loading ? "animate-spin motion-reduce:animate-none" : ""}
                      aria-hidden="true"
                    />
                    <span>{t("v130Formula.refreshBtn")}</span>
                  </button>
                </div>
              </div>

              {/* Hero Interactive Formula Stage + Clickable Symbol Tokens */}
              <section
                aria-label={t("v130Formula.heroRegionAria")}
                className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--background)] p-4 sm:p-5"
              >
                <div
                  data-testid="formula-hero-display"
                  data-highlighted-symbol={activeSymbol?.id ?? ""}
                  data-highlighted-token={activeSymbol?.token_latex ?? ""}
                  data-highlight-applied={heroRender.highlightApplied ? "true" : "false"}
                  className="overflow-x-auto py-2 text-center text-[18px] text-[var(--foreground)]"
                  dangerouslySetInnerHTML={{ __html: heroRender.html }}
                />

                {data.symbols.length > 0 ? (
                  <div className="mt-3 border-t border-[var(--border)] pt-3">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-[var(--muted-foreground)]">
                        {t("v130Formula.clickSymbolPrompt")}
                      </span>
                      {activeSymbol ? (
                        <button
                          type="button"
                          onClick={() => setSymbolSelection({ forKey: queryKey, id: null })}
                          className="text-xs font-medium text-[var(--primary)] hover:underline"
                        >
                          {t("v130Formula.clearHighlight")}
                        </button>
                      ) : null}
                    </div>

                    <div
                      role="group"
                      aria-label={t("v130Formula.symbolListAria")}
                      data-testid="formula-symbol-tokens"
                      className="flex flex-wrap items-center gap-1.5"
                    >
                      {data.symbols.map((sym, idx) => {
                        const selected = sym.id === selectedSymbolId;
                        return (
                          <button
                            key={sym.id}
                            type="button"
                            aria-pressed={selected}
                            data-testid={`formula-symbol-token-${idx}`}
                            data-token-latex={sym.token_latex}
                            onClick={() =>
                              setSymbolSelection({
                                forKey: queryKey,
                                id: selected ? null : sym.id,
                              })
                            }
                            className={`inline-flex min-h-[32px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
                              selected
                                ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--primary)]"
                                : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--primary)]"
                            }`}
                          >
                            <InlineMathText text={`$${sym.token_latex}$`} inlineDisplayMath />
                          </button>
                        );
                      })}
                    </div>

                    {activeSymbol ? (
                      <div
                        data-testid="formula-symbol-inspector"
                        className="mt-3 grid grid-cols-1 gap-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--primary)] bg-[var(--card)] p-3.5 sm:grid-cols-3"
                      >
                        <div className="space-y-1">
                          <div className="text-xs font-semibold text-[var(--primary)]">
                            {t("v130Formula.symbolIntuitionLabel")}
                          </div>
                          <div className="text-xs font-semibold text-[var(--foreground)]">
                            <InlineMathText text={activeSymbol.display_name} inlineDisplayMath />
                          </div>
                          <p className="m-0 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
                            <InlineMathText text={activeSymbol.intuition} inlineDisplayMath />
                          </p>
                        </div>
                        <div className="space-y-1 border-t border-[var(--border)] pt-2 sm:border-l sm:border-t-0 sm:pl-3 sm:pt-0">
                          <div className="text-xs font-semibold text-[var(--info)]">
                            {t("v130Formula.symbolScopeLabel")}
                          </div>
                          <p className="m-0 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
                            <InlineMathText
                              text={activeSymbol.dimension_or_scope}
                              inlineDisplayMath
                            />
                          </p>
                        </div>
                        <div className="space-y-1 border-t border-[var(--border)] pt-2 sm:border-l sm:border-t-0 sm:pl-3 sm:pt-0">
                          <div className="text-xs font-semibold text-[var(--destructive)]">
                            {t("v130Formula.symbolMisconceptionLabel")}
                          </div>
                          <p className="m-0 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
                            <InlineMathText
                              text={activeSymbol.common_misconception}
                              inlineDisplayMath
                            />
                          </p>
                        </div>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {/* SymPy Checks Summary Row */}
                {data.verification.checks.length > 0 ? (
                  <div
                    data-testid="formula-sympy-checks"
                    className="mt-3 flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-2.5 text-xs"
                  >
                    {data.verification.checks.map((chk, idx) => (
                      <span
                        key={`${chk.kind}-${idx}`}
                        className={`inline-flex max-w-full flex-wrap items-center gap-1 break-words rounded-[var(--dt-radius-sm)] border px-2 py-0.5 ${
                          chk.passed
                            ? "border-[var(--dt-state-verified-ink)] bg-[var(--dt-state-verified-wash)] text-[var(--dt-state-verified-ink)]"
                            : data.verification.status === "flagged"
                              ? "border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] text-[var(--destructive)]"
                              : "border-[var(--border)] bg-[var(--secondary)] text-[var(--foreground)]"
                        }`}
                      >
                        {chk.passed ? (
                          <Check size={12} className="shrink-0" aria-hidden="true" />
                        ) : (
                          <AlertTriangle size={12} className="shrink-0" aria-hidden="true" />
                        )}
                        <span className="font-semibold">{chk.label}:</span>
                        <span className="break-words">{chk.detail}</span>
                      </span>
                    ))}
                  </div>
                ) : null}
              </section>

              {/* Four-Quadrant Structural Card (2x2 Grid) */}
              <section
                aria-label={t("v130Formula.quadrantsRegionAria")}
                data-testid="formula-quadrants-grid"
                className="grid grid-cols-1 gap-3 md:grid-cols-2"
              >
                {/* Q1: One-sentence essence */}
                <article
                  data-testid="formula-quadrant-essence"
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5"
                >
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[var(--primary)]">
                    <Lightbulb size={14} aria-hidden="true" />
                    <span>{t("v130Formula.q1Title")}</span>
                  </div>
                  <p className="m-0 text-[13.5px] leading-[21px] text-[var(--foreground)]">
                    <InlineMathText text={data.quadrants.essence} inlineDisplayMath />
                  </p>
                </article>

                {/* Q2: Familiar-domain structural analogy + breakdown boundary OR Geometric intuition */}
                <article
                  data-testid="formula-quadrant-analogy"
                  data-mode={data.quadrants.analogy_or_intuition.mode}
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5"
                >
                  <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--info)]">
                      <Compass size={14} aria-hidden="true" />
                      <span>
                        {data.quadrants.analogy_or_intuition.mode === "analogy"
                          ? t("v130Formula.q2TitleAnalogy")
                          : t("v130Formula.q2TitleGeometric")}
                      </span>
                    </div>
                    {data.quadrants.analogy_or_intuition.mode === "analogy" &&
                    data.quadrants.analogy_or_intuition.domain_label ? (
                      <span
                        data-testid="formula-analogy-domain-badge"
                        className="rounded-full border border-[var(--info)] bg-[var(--info-surface)] px-2 py-0.5 text-xs font-medium text-[var(--info)]"
                      >
                        {data.quadrants.analogy_or_intuition.domain_label}
                      </span>
                    ) : null}
                  </div>
                  <p className="m-0 text-[13.5px] leading-[21px] text-[var(--foreground)]">
                    <InlineMathText
                      text={data.quadrants.analogy_or_intuition.content}
                      inlineDisplayMath
                    />
                  </p>
                  {data.quadrants.analogy_or_intuition.breakdown_boundary ? (
                    <div
                      data-testid="formula-analogy-boundary"
                      className="mt-2 rounded-[var(--dt-radius-sm)] border border-[var(--dt-bridge-ochre-ink)] bg-[var(--dt-bridge-ochre-wash)] px-2.5 py-1.5 text-xs leading-[18px] text-[var(--dt-bridge-ochre-ink)]"
                    >
                      <span className="font-semibold">
                        {t("v130Formula.breakdownBoundaryLabel")}:{" "}
                      </span>
                      <InlineMathText
                        text={data.quadrants.analogy_or_intuition.breakdown_boundary.replace(
                          /^(?:失效边界|breakdown\s+boundary)\s*[:：]\s*/i,
                          "",
                        )}
                        inlineDisplayMath
                      />
                    </div>
                  ) : null}
                </article>

                {/* Q3: Preconditions & Boundary Counterexample */}
                <article
                  data-testid="formula-quadrant-preconditions"
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5"
                >
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[var(--dt-bridge-ochre-ink)]">
                    <AlertTriangle size={14} aria-hidden="true" />
                    <span>{t("v130Formula.q3Title")}</span>
                  </div>
                  <p className="m-0 text-[13.5px] leading-[21px] text-[var(--foreground)]">
                    <InlineMathText
                      text={data.quadrants.preconditions_and_counterexample}
                      inlineDisplayMath
                    />
                  </p>
                </article>

                {/* Q4: 0-LLM Cross-Page Origin Locator */}
                <article
                  data-testid="formula-quadrant-origins"
                  className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5"
                >
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--dt-state-verified-ink)]">
                      <BookOpen size={14} aria-hidden="true" />
                      <span>{t("v130Formula.q4Title")}</span>
                    </div>
                    {data.quadrants.cross_page_origins.length > 0 ? (
                      <span className="rounded-full border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-xs text-[var(--muted-foreground)]">
                        {t("v130Formula.zeroTokenBadge")}
                      </span>
                    ) : null}
                  </div>
                  {data.quadrants.cross_page_origins.length > 0 ? (
                    <ul className="m-0 list-none space-y-1.5 p-0">
                      {data.quadrants.cross_page_origins.map((origin, idx) => (
                        <li
                          key={`${origin.plain_symbol}-${origin.first_page}-${idx}`}
                          className="flex flex-wrap items-start justify-between gap-2 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-xs"
                        >
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <span className="font-semibold text-[var(--foreground)]">
                              <InlineMathText text={`$${origin.symbol_latex}$`} inlineDisplayMath />
                            </span>
                            {origin.snippet ? (
                              <p className="m-0 line-clamp-2 text-xs leading-[17px] text-[var(--muted-foreground)]">
                                <InlineMathText text={origin.snippet} inlineDisplayMath />
                              </p>
                            ) : null}
                          </div>
                          <button
                            type="button"
                            data-testid={`formula-origin-jump-${origin.first_page}`}
                            onClick={() => handleJumpOriginPage(origin.first_page, origin.snippet)}
                            className="inline-flex min-h-[28px] shrink-0 items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2.5 text-xs font-semibold text-[var(--primary)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
                          >
                            <span>
                              {t("v130Formula.jumpPageBadge", { page: origin.first_page })}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="m-0 text-xs leading-[19px] text-[var(--muted-foreground)]">
                      {request?.materialId
                        ? t("v130Formula.q4NoHitsInMaterial")
                        : t("v130Formula.q4OutsideReaderHint")}
                    </p>
                  )}
                </article>
              </section>

              {/* Derivation Player + Self-Derive Mask + Drill-This-Step */}
              {data.derivation_steps.length > 0 ? (
                <section
                  data-testid="formula-derivation-player"
                  data-playback-speed={String(speed)}
                  aria-label={t("v130Formula.derivationRegionAria")}
                  className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
                >
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
                    <div className="flex items-center gap-2">
                      <Layers size={15} className="text-[var(--primary)]" aria-hidden="true" />
                      <h3 className="m-0 text-sm font-semibold text-[var(--foreground)]">
                        {t("v130Formula.derivationHeading")}
                      </h3>
                      <span className="text-xs text-[var(--muted-foreground)] tabular-nums">
                        {t("v130Formula.stepCounter", {
                          current: Math.min(lastVisibleIndex + 1, totalSteps),
                          total: totalSteps,
                        })}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {!selfDeriveMode ? (
                        <>
                          {/* Play / Step Controls */}
                          <div className="inline-flex items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5">
                            <button
                              type="button"
                              data-testid="formula-derive-prev"
                              disabled={activeStepIdx <= 0}
                              onClick={() =>
                                updatePlayer((prev) => ({
                                  isPlaying: false,
                                  activeStepIdx: Math.max(0, prev.activeStepIdx - 1),
                                }))
                              }
                              aria-label={t("v130Formula.prevStepAria")}
                              className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--foreground-secondary)] hover:bg-[var(--secondary)] disabled:opacity-40"
                            >
                              <SkipBack size={13} aria-hidden="true" />
                            </button>
                            <button
                              type="button"
                              data-testid="formula-derive-play"
                              onClick={() =>
                                updatePlayer((prev) => {
                                  const restarting =
                                    !prev.isPlaying && prev.activeStepIdx >= totalSteps - 1;
                                  return {
                                    activeStepIdx: restarting ? 0 : prev.activeStepIdx,
                                    isPlaying: !prev.isPlaying,
                                  };
                                })
                              }
                              aria-label={
                                isPlaying
                                  ? t("v130Formula.pausePlaybackAria")
                                  : t("v130Formula.startPlaybackAria")
                              }
                              className="inline-flex h-7 items-center gap-1 rounded-[var(--dt-radius-sm)] bg-[var(--primary)] px-2.5 text-xs font-semibold text-[var(--primary-foreground)]"
                            >
                              {isPlaying ? (
                                <Pause size={12} aria-hidden="true" />
                              ) : (
                                <Play size={12} aria-hidden="true" />
                              )}
                              <span>
                                {isPlaying ? t("v130Formula.pauseBtn") : t("v130Formula.playBtn")}
                              </span>
                            </button>
                            <button
                              type="button"
                              data-testid="formula-derive-next"
                              disabled={activeStepIdx >= totalSteps - 1}
                              onClick={() =>
                                updatePlayer((prev) => ({
                                  isPlaying: false,
                                  activeStepIdx: Math.min(totalSteps - 1, prev.activeStepIdx + 1),
                                }))
                              }
                              aria-label={t("v130Formula.nextStepAria")}
                              className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--foreground-secondary)] hover:bg-[var(--secondary)] disabled:opacity-40"
                            >
                              <SkipForward size={13} aria-hidden="true" />
                            </button>
                            <button
                              type="button"
                              data-testid="formula-derive-reset"
                              onClick={() =>
                                updatePlayer(() => ({
                                  isPlaying: false,
                                  activeStepIdx: 0,
                                  revealedSteps: {},
                                  stepCheckFeedback: {},
                                }))
                              }
                              aria-label={t("v130Formula.resetStepsAria")}
                              className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--foreground-secondary)] hover:bg-[var(--secondary)]"
                            >
                              <RotateCcw size={12} aria-hidden="true" />
                            </button>
                          </div>

                          {/* Speed Selector: 0.75x / 1x / 1.5x */}
                          <div
                            role="radiogroup"
                            aria-label={t("v130Formula.playbackSpeedAria")}
                            className="lk-seg inline-flex items-center gap-0.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5"
                          >
                            {PLAYBACK_SPEEDS.map((sp) => {
                              const active = speed === sp;
                              return (
                                <button
                                  key={sp}
                                  type="button"
                                  role="radio"
                                  aria-checked={active}
                                  data-testid={`formula-speed-${sp}`}
                                  onClick={() => setSpeed(sp)}
                                  className={`inline-flex min-h-[26px] items-center rounded-[var(--dt-radius-sm)] px-2 text-xs font-medium tabular-nums transition-colors ${
                                    active
                                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                                      : "text-[var(--foreground-secondary)] hover:bg-[var(--secondary)]"
                                  }`}
                                >
                                  {t("v130Formula.speedOption", { speed: sp })}
                                </button>
                              );
                            })}
                          </div>
                        </>
                      ) : null}
                      {/* Self-Derive Mask Toggle */}
                      <button
                        type="button"
                        data-testid="formula-self-derive-toggle"
                        aria-pressed={selfDeriveMode}
                        onClick={() =>
                          updatePlayer((prev) => {
                            const next = !prev.selfDeriveMode;
                            return next
                              ? {
                                  selfDeriveMode: true,
                                  isPlaying: false,
                                  revealedSteps: {},
                                  stepCheckFeedback: {},
                                  stepAttempts: {},
                                }
                              : { selfDeriveMode: false };
                          })
                        }
                        className={`inline-flex min-h-[30px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 text-xs font-semibold transition-colors ${
                          selfDeriveMode
                            ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                            : "border-[var(--primary)] bg-[var(--accent)] text-[var(--primary)] hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
                        }`}
                      >
                        {selfDeriveMode ? (
                          <Eye size={13} aria-hidden="true" />
                        ) : (
                          <EyeOff size={13} aria-hidden="true" />
                        )}
                        <span>{t("v130Formula.selfDeriveToggle")}</span>
                      </button>
                    </div>
                  </div>

                  {/* Step Cards List */}
                  <ol className="m-0 list-none space-y-2.5 p-0">
                    {data.derivation_steps.map((step, idx) => {
                      if (idx > lastVisibleIndex) return null;
                      const masked = idx === maskedIndex;
                      const isCurrent = idx === activeStepIdx && !selfDeriveMode;
                      const feedback = stepCheckFeedback[step.step_index];

                      return (
                        <li
                          key={step.step_index}
                          data-testid={`formula-step-item-${step.step_index}`}
                          data-step-masked={masked ? "true" : "false"}
                          className={`rounded-[var(--dt-radius-lg)] border p-3 transition-colors ${
                            isCurrent
                              ? "border-[var(--primary)] bg-[var(--background)]"
                              : "border-[var(--border)] bg-[var(--background)]"
                          }`}
                        >
                          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[var(--accent)] px-1.5 text-xs font-semibold text-[var(--primary)] tabular-nums">
                                {step.step_index}
                              </span>
                              <span className="text-[13.5px] font-semibold text-[var(--foreground)]">
                                {masked ? (
                                  t("v130Formula.maskedStepPrompt")
                                ) : (
                                  <InlineMathText text={step.title} inlineDisplayMath />
                                )}
                              </span>
                            </div>

                            {!masked ? (
                              <button
                                type="button"
                                data-testid={`formula-drill-step-${step.step_index}`}
                                onClick={() => handleDrillStep(step)}
                                className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
                              >
                                <MessageSquarePlus size={12} aria-hidden="true" />
                                <span>{t("v130Formula.drillStepBtn")}</span>
                              </button>
                            ) : null}
                          </div>

                          {masked ? (
                            <div
                              data-testid={`formula-step-mask-${step.step_index}`}
                              className="space-y-2 rounded-[var(--dt-radius-md)] border border-dashed border-[var(--primary)] bg-[var(--card)] p-3"
                            >
                              {step.hint ? (
                                <details className="mb-2 text-xs text-[var(--muted-foreground)]">
                                  <summary className="cursor-pointer">
                                    {t("v130Formula.maskedHintPrefix")}
                                  </summary>
                                  <div className="mt-1 text-[var(--foreground-secondary)]">
                                    <InlineMathText text={step.hint} inlineDisplayMath />
                                  </div>
                                </details>
                              ) : null}
                              <div className="flex flex-wrap items-center gap-2">
                                <input
                                  type="text"
                                  data-testid={`formula-step-attempt-${step.step_index}`}
                                  aria-label={t("v130Formula.attemptInputPlaceholder")}
                                  value={stepAttempts[step.step_index] ?? ""}
                                  onChange={(e) => {
                                    const nextVal = e.target.value;
                                    updatePlayer((prev) => {
                                      const feedback = { ...prev.stepCheckFeedback };
                                      delete feedback[step.step_index];
                                      return {
                                        stepCheckFeedback: feedback,
                                        stepAttempts: {
                                          ...prev.stepAttempts,
                                          [step.step_index]: nextVal,
                                        },
                                      };
                                    });
                                  }}
                                  onKeyDown={(e) => {
                                    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                                    if (e.key === "Enter") {
                                      e.preventDefault();
                                      handleCheckAttempt(step);
                                    }
                                  }}
                                  placeholder={t("v130Formula.attemptInputPlaceholder")}
                                  className="min-h-[34px] min-w-[140px] flex-1 rounded-[var(--dt-radius-sm)] border border-[var(--input)] bg-[var(--background)] px-2.5 font-mono text-xs text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                                />
                                <button
                                  type="button"
                                  data-testid={`formula-step-check-${step.step_index}`}
                                  disabled={!(stepAttempts[step.step_index] || "").trim()}
                                  onClick={() => handleCheckAttempt(step)}
                                  className="inline-flex min-h-[34px] items-center gap-1 rounded-[var(--dt-radius-sm)] bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
                                >
                                  <Check size={12} aria-hidden="true" />
                                  <span>{t("v130Formula.checkAttemptBtn")}</span>
                                </button>
                                <button
                                  type="button"
                                  data-testid={`formula-step-reveal-${step.step_index}`}
                                  onClick={() =>
                                    updatePlayer((prev) => ({
                                      revealedSteps: {
                                        ...prev.revealedSteps,
                                        [step.step_index]: true,
                                      },
                                    }))
                                  }
                                  className="inline-flex min-h-[34px] items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-3 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--secondary)]"
                                >
                                  <Eye size={12} aria-hidden="true" />
                                  <span>{t("v130Formula.revealStepBtn")}</span>
                                </button>
                              </div>
                              {feedback === "retry" ? (
                                <p
                                  role="status"
                                  data-testid={`formula-step-retry-${step.step_index}`}
                                  className="m-0 text-xs text-[var(--dt-bridge-ochre-ink)]"
                                >
                                  {t("v130Formula.attemptRetryMsg")}
                                </p>
                              ) : null}
                            </div>
                          ) : (
                            <div className="space-y-1.5">
                              {feedback === "matched" ? (
                                <span
                                  role="status"
                                  data-testid={`formula-step-matched-${step.step_index}`}
                                  className="inline-flex items-center gap-1 rounded-full border border-[var(--dt-state-verified-ink)] bg-[var(--dt-state-verified-wash)] px-2 py-0.5 text-xs font-semibold text-[var(--dt-state-verified-ink)]"
                                >
                                  <Check size={11} aria-hidden="true" />
                                  <span>{t("v130Formula.attemptMatchedMsg")}</span>
                                </span>
                              ) : null}
                              <div
                                className="overflow-x-auto rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-center text-[15px] text-[var(--foreground)]"
                                dangerouslySetInnerHTML={{
                                  __html: renderKatexTex(
                                    normalizeChemLatexInMath(normalizeExtendedLatex(step.latex)),
                                    true,
                                  ),
                                }}
                              />
                              <p className="m-0 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
                                <InlineMathText text={step.explanation} inlineDisplayMath />
                              </p>
                            </div>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                </section>
              ) : null}
            </>
          ) : null}
        </div>
      </FormulaBody>
    </Dialog>
  );
}
