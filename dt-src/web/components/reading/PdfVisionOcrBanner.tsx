"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Tooltip from "@/shared/ui/Tooltip";
import { Button } from "@/shared/ui/Button";
import { CheckCircle2, ScanText, Layers, Loader2, Scissors, Settings, Sparkles, Square, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  MAX_BATCH_VISION_OCR_PAGES,
  cancelLocalOcrJob,
  getLocalOcrJob,
  runBatchVisionOcr,
  runPageFormulaHeal,
  runPageVisionOcr,
  startLocalOcrJob,
  type LocalOcrJobStatus,
} from "@/lib/reading-vision-ocr-api";
import {
  getReadingOcrCapabilities,
  type ReadingOcrCapabilities,
} from "@/features/reading-ocr/transport/offline-ocr-client";
import { activeWorkspaceId } from "@/lib/workspace-scope";

function readJobBoolFlag(job: LocalOcrJobStatus | null, key: string): boolean {
  if (!job) return false;
  const record: Record<string, unknown> = { ...job };
  return record[key] === true;
}

export interface PdfVisionOcrBannerProps {
  materialId: string;
  locator: number;
  unitCount: number;
  flaggedPages: number[];
  workspaceId?: string;
  onApplied?: (revision: number) => void;
  onEnableSnip?: () => void;
  onConnectModel?: () => void;
  triggerSlot?: HTMLElement | null;
}

type BannerStatus =
  | { kind: "idle" }
  | { kind: "success"; cached: boolean; message: string }
  | { kind: "vision_required"; message: string }
  | { kind: "error"; message: string };

/**
 * Unified PDF Formula Repair & Recognition Banner (WP-B2).
 *
 * Converges Tier-0 deterministic math healing, Tier-1 non-blocking background
 * offline recognition, and Tier-2 Vision OCR into ONE smart primary CTA so
 * learners never have to guess which engine to click.
 */
export function PdfVisionOcrBanner({
  materialId,
  locator,
  unitCount,
  flaggedPages,
  workspaceId,
  onApplied,
  onEnableSnip,
  onConnectModel,
  triggerSlot,
}: PdfVisionOcrBannerProps) {
  const { t, i18n } = useTranslation();
  const [dismissed, setDismissed] = useState(triggerSlot !== undefined);
  const pageEpoch = useRef(0);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [runningSmart, setRunningSmart] = useState(false);
  const [runningBatch, setRunningBatch] = useState(false);
  const [confirmingBatch, setConfirmingBatch] = useState(false);
  const [bgJob, setBgJob] = useState<LocalOcrJobStatus | null>(null);
  const [ocrCaps, setOcrCaps] = useState<ReadingOcrCapabilities | null>(null);
  const [status, setStatus] = useState<BannerStatus>({ kind: "idle" });
  const [previewMarkdown, setPreviewMarkdown] = useState<string>("");
  const [previewOpen, setPreviewOpen] = useState(false);
  const pollTimerRef = useRef<number | null>(null);

  const resolvedWorkspace = workspaceId ?? activeWorkspaceId();
  const hosted = triggerSlot !== undefined;
  useLayoutEffect(() => {
    setStatus({ kind: "idle" });
    setConfirmingBatch(false);
    setPreviewMarkdown("");
    setPreviewOpen(false);
    setRunningSmart(false);
    if (hosted) setDismissed(true);
    // The same page after A → B → A is still a different visit. Do not
    // launch the vision fallback or apply stale output to the new page.
    return () => { pageEpoch.current += 1; };
  }, [materialId, locator, hosted, resolvedWorkspace]);

  useEffect(() => {
    return () => {
      if (pollTimerRef.current !== null) {
        window.clearInterval(pollTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    let live = true;
    setBgJob(null);
    setOcrCaps(null);
    void getLocalOcrJob(materialId, resolvedWorkspace).then(job => {
      if (live) setBgJob(job);
    }).catch(() => { /* Show the local option only after an affirmative probe. */ });
    void getReadingOcrCapabilities({ workspaceId: resolvedWorkspace })
      .then((caps) => {
        if (live) setOcrCaps(caps);
      })
      .catch(() => {
        /* Fail closed silently when capabilities endpoint is unavailable. */
      });
    return () => { live = false; };
  }, [materialId, resolvedWorkspace]);

  // Poll active background local OCR job without blocking the UI
  useEffect(() => {
    if (!bgJob || bgJob.status !== "running") {
      if (pollTimerRef.current !== null) {
        window.clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      return;
    }
    let live = true;
    pollTimerRef.current = window.setInterval(() => {
      void getLocalOcrJob(materialId, resolvedWorkspace)
        .then((next) => {
          if (!live) return;
          setBgJob(next);
          if (next.status === "completed") {
            setStatus({
              kind: "success",
              cached: true,
              message: t("Local CPU OCR indexed {{succeeded}}/{{total}} scanned pages ($0).", {
                succeeded: next.succeeded,
                total: next.total,
              }),
            });
            if (next.succeeded > 0 && next.revision) {
              onApplied?.(next.revision);
            }
          } else if (next.status === "failed") {
            setStatus({
              kind: "error",
              message: next.message || t("Local OCR failed."),
            });
          }
        })
        .catch(() => {
          // keep polling next tick
        });
    }, 1200);
    return () => {
      live = false;
      if (pollTimerRef.current !== null) {
        window.clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, [bgJob, materialId, onApplied, resolvedWorkspace, t]);

  const pageFlagged = flaggedPages.includes(locator);
  const bgRunning = bgJob?.status === "running";
  if ((!hosted && dismissed) || (!pageFlagged && status.kind === "idle" && !bgRunning)) {
    return null;
  }

  const language = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const canOfferShortBatch =
    unitCount > 0 && unitCount <= MAX_BATCH_VISION_OCR_PAGES && flaggedPages.length > 1;
  const canOfferLocalOcr = bgJob?.local_ocr_available === true;
  const localFormulaAvailable = Boolean(
    ocrCaps?.local_formula_ocr_available ||
      readJobBoolFlag(bgJob, "local_formula_ocr_available"),
  );
  const umiOcrAvailable = Boolean(
    ocrCaps?.umi_ocr_available || readJobBoolFlag(bgJob, "umi_ocr_available"),
  );
  const offlineOcrUnlocked = localFormulaAvailable || umiOcrAvailable;
  const visionModelAvailable =
    bgJob?.vision_model_available === true || ocrCaps?.vlm_available === true;
  const showConfigureVisionButton =
    bgJob?.local_ocr_available === false &&
    !offlineOcrUnlocked &&
    !visionModelAvailable;
  const busy = runningSmart || runningBatch;
  const offlineEngineLabels = [
    localFormulaAvailable
      ? t("offlineOcr.engineFormula", { defaultValue: "本地公式识别" })
      : null,
    umiOcrAvailable
      ? t("offlineOcr.engineUmi", { defaultValue: "Umi-OCR" })
      : null,
  ]
    .filter((item): item is string => Boolean(item))
    .join(" · ");

  /**
   * Unified Smart Repair:
   * 1. Attempts formula self-healing first (free Tier-0 Type1 CMap or 220 DPI formula repair).
   * 2. If page has sparse/scanned image content where formula sniffer skips as clean,
   *    seamlessly falls through to Tier-2 Vision OCR in the same single click.
   */
  const handleSmartRepairPage = async () => {
    const epoch = pageEpoch.current;
    setRunningSmart(true);
    setConfirmingBatch(false);
    setStatus({ kind: "idle" });
    try {
      let healRes = null;
      try {
        healRes = await runPageFormulaHeal(
          materialId,
          locator,
          { apply_to_store: true, language, dpi: 220 },
          resolvedWorkspace,
        );
      } catch {
        healRes = null;
      }

      if (pageEpoch.current !== epoch) return;
      if (healRes?.ok && healRes.healed) {
        if (healRes.locator !== locator) throw new Error(t("reader.tools.scanMismatch"));
        if (healRes.markdown?.trim()) {
          setPreviewMarkdown(healRes.markdown.trim());
        }
        setStatus({
          kind: "success",
          cached: Boolean(healRes.cached || healRes.tier === "tier0_type1_cmap"),
          message:
            healRes.tier === "tier0_type1_cmap"
              ? t("Page {{page}} formulas repaired locally via Type1 CMap ($0).", { page: locator })
              : t("Page {{page}} formulas healed at 220 DPI and saved.", { page: locator }),
        });
        if (healRes.applied) {
          onApplied?.(healRes.revision);
        }
        return;
      }

      if (healRes?.vision_required) {
        setStatus({
          kind: "vision_required",
          message: t(
            "No vision model configured yet. Bind a VLM in Settings to run visual page OCR.",
          ),
        });
        return;
      }

      const res = await runPageVisionOcr(
        materialId,
        locator,
        { apply_to_store: true, language },
        resolvedWorkspace,
      );
      if (pageEpoch.current !== epoch) return;
      if (res.locator !== locator) throw new Error(t("reader.tools.scanMismatch"));
      if (res.vision_required) {
        setStatus({
          kind: "vision_required",
          message:
            res.message ||
            t(
              "No vision model configured yet. Bind a VLM in Settings to run visual page OCR.",
            ),
        });
        return;
      }
      if (!res.ok) {
        setStatus({
          kind: "error",
          message: res.message || t("Visual OCR could not transcribe this page."),
        });
        return;
      }
      if (res.markdown?.trim()) {
        setPreviewMarkdown(res.markdown.trim());
      }
      setStatus({
        kind: "success",
        cached: res.cached,
        message: res.cached
          ? t("Page {{page}} loaded from local OCR cache ($0).", { page: locator })
          : t("Page {{page}} transcribed with Vision OCR and saved.", { page: locator }),
      });
      onApplied?.(res.revision);
    } catch (err) {
      if (pageEpoch.current !== epoch) return;
      setStatus({
        kind: "error",
        message: err instanceof Error ? err.message : t("Visual OCR failed."),
      });
    } finally {
      if (pageEpoch.current === epoch) setRunningSmart(false);
    }
  };

  const handleBatchOcr = async () => {
    setRunningBatch(true);
    setStatus({ kind: "idle" });
    try {
      const res = await runBatchVisionOcr(
        materialId,
        { locators: flaggedPages, language },
        resolvedWorkspace,
      );
      if (res.vision_required) {
        setStatus({
          kind: "vision_required",
          message: t(
            "No vision model configured yet. Bind a VLM in Settings to run visual page OCR.",
          ),
        });
        return;
      }
      setConfirmingBatch(false);
      setStatus({
        kind: "success",
        cached: res.cache_hits === res.total && res.total > 0,
        message: t(
          "Batch Vision OCR finished ({{succeeded}}/{{total}} pages, {{cached}} cached).",
          {
            succeeded: res.succeeded,
            total: res.total,
            cached: res.cache_hits,
          },
        ),
      });
      onApplied?.(res.revision);
    } catch (err) {
      setStatus({
        kind: "error",
        message: err instanceof Error ? err.message : t("Batch Vision OCR failed."),
      });
    } finally {
      setRunningBatch(false);
    }
  };

  const handleStartBackgroundOcr = async () => {
    setStatus({ kind: "idle" });
    try {
      const job = await startLocalOcrJob(
        materialId,
        { locators: flaggedPages },
        language,
        resolvedWorkspace,
      );
      setBgJob(job);
      if (job.status === "unavailable" || job.local_ocr_available === false) {
        setStatus({
          kind: "vision_required",
          message:
            job.message ||
            t(
              "No vision model configured yet. Bind a VLM in Settings to run visual page OCR.",
            ),
        });
        return;
      }
      if (job.status === "completed") {
        setStatus({
          kind: "success",
          cached: true,
          message: t("Local CPU OCR indexed {{succeeded}}/{{total}} scanned pages ($0).", {
            succeeded: job.succeeded,
            total: job.total,
          }),
        });
        if (job.succeeded > 0 && job.revision) {
          onApplied?.(job.revision);
        }
      }
    } catch (err) {
      setStatus({
        kind: "error",
        message: err instanceof Error ? err.message : t("Local OCR failed."),
      });
    }
  };

  const handleCancelBackgroundOcr = async () => {
    try {
      const stopped = await cancelLocalOcrJob(materialId, resolvedWorkspace);
      setBgJob(stopped);
    } catch {
      setBgJob(null);
    }
  };

  const label = t("reader.tools.scanHint", { page: locator });
  const trigger = triggerSlot && createPortal(
    <Tooltip label={label} suppressed={!dismissed}>
      <button type="button" ref={triggerRef} aria-label={label}
        aria-expanded={!dismissed} data-testid="reader-recognition"
        onClick={() => setDismissed(value => !value)}
        className="inline-flex min-h-11 min-w-9 items-center justify-center gap-1 rounded-lg px-1.5 text-xs text-muted-foreground hover:bg-secondary hover:text-foreground aria-expanded:text-primary pointer-coarse:min-w-11">
        {busy || bgRunning ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden /> : <ScanText size={15} aria-hidden />}
        <span className="hidden 2xl:inline">{t("reader.tools.scan")}</span>
      </button>
    </Tooltip>, triggerSlot,
  );
  if (dismissed) return trigger ?? null;
  return (
    <div
      data-testid="pdf-vision-ocr-banner"
      className="border-b border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs text-[var(--foreground)]"
    >
      {trigger}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
          <Sparkles size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
          <span className="font-medium">
            {t("reader.tools.scanNotice")}
          </span>
          {offlineOcrUnlocked && (
            <span
              data-testid="pdf-vision-ocr-offline-ready"
              className="inline-flex items-center gap-1 rounded-full border border-border bg-card px-2 py-0.5 text-xs font-medium text-success"
            >
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>
                {offlineEngineLabels
                  ? t("offlineOcr.bannerReadyDetail", {
                      engines: offlineEngineLabels,
                      defaultValue: "离线 OCR 已就绪（{{engines}} · $0）",
                    })
                  : t("offlineOcr.bannerReadyBadge", {
                      defaultValue: "离线 OCR 已就绪 ($0)",
                    })}
              </span>
            </span>
          )}
          {visionModelAvailable && (
            <span
              data-testid="pdf-vision-ocr-primary-reuse"
              className="inline-flex items-center gap-1 rounded-full bg-[var(--dt-state-familiar-wash)] px-2 py-0.5 text-xs font-medium text-[var(--dt-state-familiar)]"
            >
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>
                {bgJob?.vision_model_name
                  ? t("visionReuse.bannerConfirmedWithModel", {
                      model: bgJob.vision_model_name,
                      defaultValue:
                        "Reusing primary model vision ({{model}}) · Smart TOC & region OCR ready",
                    })
                  : t("visionReuse.bannerConfirmed", {
                      defaultValue:
                        "Reusing primary model vision (Smart TOC & region OCR ready)",
                    })}
              </span>
            </span>
          )}
          {bgRunning && bgJob && (
            <span
              data-testid="pdf-local-ocr-progress"
              className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-xs font-semibold text-[var(--accent-foreground)] tabular-nums"
            >
              <Loader2 size={11} className="animate-spin" aria-hidden="true" />
              {bgJob.processed}/{bgJob.total}
            </span>
          )}
          {status.kind === "success" && (
            <span
              data-testid="pdf-vision-ocr-status-success"
              className="inline-flex items-center gap-1 text-xs font-medium text-[var(--dt-state-verified)]"
            >
              <CheckCircle2 size={12} aria-hidden="true" />
              {status.message}
              {status.cached && (
                <span
                  data-testid="pdf-vision-ocr-cached-badge"
                  className="rounded-full bg-[var(--dt-state-verified-wash)] px-1.5 py-0.5 text-xs font-semibold text-[var(--dt-state-verified)]"
                >
                  {t("Cached $0")}
                </span>
              )}
              {previewMarkdown && (
                <button
                  type="button"
                  data-testid="pdf-vision-ocr-preview-toggle"
                  onClick={() => setPreviewOpen((prev) => !prev)}
                  className="rounded-md border border-[var(--border)] bg-[var(--dt-state-verified-wash)] px-1.5 py-0.5 text-xs font-semibold text-[var(--dt-state-verified)] hover:opacity-90"
                >
                  {previewOpen
                    ? t("Hide repaired formulas", { defaultValue: "收起公式对照" })
                    : t("Preview repaired formulas", { defaultValue: "查看修复公式" })}
                </button>
              )}
            </span>
          )}
          {status.kind === "vision_required" && !visionModelAvailable && (
            <span
              data-testid="pdf-vision-ocr-vision-required"
              className="inline-flex flex-wrap items-center gap-1.5 text-xs text-[var(--dt-state-practicing)]"
            >
              <span>· {status.message}</span>
              {onConnectModel && (
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="pdf-vision-ocr-setup-link"
                  onClick={onConnectModel}
                  icon={<Settings size={12} />}
                >
                  {t("Configure Vision Model")}
                </Button>
              )}
            </span>
          )}
          {status.kind === "error" && (
            <span
              data-testid="pdf-vision-ocr-error"
              className="text-xs text-[var(--danger-text)]"
            >
              · {status.message}
            </span>
          )}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          {showConfigureVisionButton && status.kind !== "vision_required" && onConnectModel && (
            <Button
              size="sm"
              variant="secondary"
              data-testid="pdf-vision-ocr-configure-btn"
              onClick={onConnectModel}
            >
              {t("Configure Vision Model")}
            </Button>
          )}
          {/* Single Smart Primary CTA */}
          <button
            type="button"
            data-testid="pdf-vision-ocr-page-btn"
            disabled={busy}
            onClick={() => void handleSmartRepairPage()}
            className="inline-flex items-center gap-1 rounded-md bg-[var(--primary)] px-2.5 py-1 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {runningSmart ? (
              <Loader2 size={12} className="animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles size={12} aria-hidden="true" />
            )}
            {runningSmart ? t("Recognizing page…") : t("Heal formulas")}
          </button>

          {/* Optional Secondary Action: Snip Formula */}
          {onEnableSnip && (
            <button
              type="button"
              data-testid="pdf-vision-ocr-snip-btn"
              disabled={busy}
              onClick={onEnableSnip}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
            >
              <Scissors size={12} aria-hidden="true" />
              {t("Snip region")}
            </button>
          )}

          {/* Contextual Bulk Action (<=30p confirmed batch OR >30p non-blocking background job) */}
          {canOfferShortBatch && !confirmingBatch && (
            <button
              type="button"
              data-testid="pdf-vision-ocr-batch-trigger"
              disabled={busy}
              onClick={() => setConfirmingBatch(true)}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
            >
              <Layers size={12} aria-hidden="true" />
              {t("Batch Vision OCR ({{count}} pages)", { count: flaggedPages.length })}
            </button>
          )}

          {canOfferLocalOcr && !bgRunning && (
            <button
              type="button"
              data-testid="pdf-local-ocr-batch-btn"
              disabled={busy}
              onClick={() => void handleStartBackgroundOcr()}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
            >
              <Layers size={12} aria-hidden="true" />
              {t("Local OCR ($0)")}
            </button>
          )}

          {bgRunning && (
            <button
              type="button"
              data-testid="pdf-local-ocr-cancel-btn"
              onClick={() => void handleCancelBackgroundOcr()}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--dt-state-decaying-wash)] px-2 py-1 text-xs font-medium text-[var(--dt-state-decaying)] transition-opacity hover:opacity-90"
            >
              <Square size={11} aria-hidden="true" />
              {t("Cancel")}
            </button>
          )}

          <button
            type="button"
            data-testid="pdf-vision-ocr-dismiss-btn"
            onClick={() => { setDismissed(true); triggerRef.current?.focus(); }}
            aria-label={t("Dismiss")}
            className="inline-flex size-9 items-center justify-center rounded text-muted-foreground transition-colors hover:text-foreground pointer-coarse:size-11"
          >
            <X size={12} />
          </button>
        </div>
      </div>

      {canOfferShortBatch && confirmingBatch && (
        <div
          data-testid="pdf-vision-ocr-batch-confirm-panel"
          className="mt-1.5 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-xs text-[var(--warning-foreground)]"
        >
          <span>
            {t(
              "Confirm batch Vision OCR for {{count}} flagged pages in this short PDF (<= {{max}} pages)? Pages already in local cache cost $0.",
              { count: flaggedPages.length, max: MAX_BATCH_VISION_OCR_PAGES },
            )}
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              data-testid="pdf-vision-ocr-batch-confirm-btn"
              disabled={busy}
              onClick={() => void handleBatchOcr()}
              className="inline-flex items-center gap-1 rounded-md bg-[var(--primary)] px-2 py-0.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {runningBatch && <Loader2 size={11} className="animate-spin" aria-hidden="true" />}
              {runningBatch ? t("Running batch OCR…") : t("Confirm batch OCR")}
            </button>
            <button
              type="button"
              data-testid="pdf-vision-ocr-batch-cancel-btn"
              disabled={busy}
              onClick={() => setConfirmingBatch(false)}
              className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              {t("Cancel")}
            </button>
          </div>
        </div>
      )}
      {previewOpen && previewMarkdown && (
        <div
          data-testid="pdf-vision-ocr-preview"
          className="mt-2 max-h-48 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--card)] p-2.5 font-mono text-xs leading-relaxed text-[var(--foreground)] whitespace-pre-wrap"
        >
          {previewMarkdown}
        </div>
      )}
    </div>
  );
}
