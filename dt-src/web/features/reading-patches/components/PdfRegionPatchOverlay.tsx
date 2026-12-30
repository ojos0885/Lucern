"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, Code2, Loader2, RotateCcw, Sparkles, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { isApiError } from "@/shared/api/errors";
import {
  LazyInlineMathText as InlineMathText,
  preloadInlineMathText,
} from "@/shared/ui/LazyInlineMathText";
import {
  decidePageRegionPatch,
  listPageRegionPatches,
  refinePageRegionPatch,
  type PageRegionPatchesResponse,
  type RegionPatchAction,
  type RegionPatchItem,
} from "../transport/region-patches-client";

const PATCH_LIST_CACHE_TTL_MS = 30_000;
const PATCH_LIST_CACHE_MAX_ENTRIES = 120;
const PATCH_LIST_DEBOUNCE_MS = 180;
const PATCH_LIST_CACHE = new Map<
  string,
  { ts: number; res: PageRegionPatchesResponse }
>();

export function clearPdfRegionPatchCache(): void {
  PATCH_LIST_CACHE.clear();
}

function writePatchListCache(key: string, res: PageRegionPatchesResponse) {
  if (PATCH_LIST_CACHE.has(key)) {
    PATCH_LIST_CACHE.delete(key);
  } else if (PATCH_LIST_CACHE.size >= PATCH_LIST_CACHE_MAX_ENTRIES) {
    const oldestKey = PATCH_LIST_CACHE.keys().next().value;
    if (oldestKey !== undefined) {
      PATCH_LIST_CACHE.delete(oldestKey);
    }
  }
  PATCH_LIST_CACHE.set(key, { ts: Date.now(), res });
}

export interface PdfRegionPatchOverlayProps {
  materialId: string;
  locator: number;
  workspaceId?: string;
  materialRevision?: number;
  onApplied?: (revision: number) => void;
}

interface PageBoxRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

export function PdfRegionPatchOverlay({
  materialId,
  locator,
  workspaceId,
  materialRevision,
  onApplied,
}: PdfRegionPatchOverlayProps) {
  const { t, i18n } = useTranslation();
  const rootRef = useRef<HTMLDivElement | null>(null);
  const refineAbortRef = useRef<AbortController | null>(null);
  const [boxRect, setBoxRect] = useState<PageBoxRect | null>(null);
  const [patches, setPatches] = useState<RegionPatchItem[]>([]);
  const [revision, setRevision] = useState<number>(materialRevision ?? 1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editingSource, setEditingSource] = useState(false);
  const [draftMarkdown, setDraftMarkdown] = useState("");
  const [busyAction, setBusyAction] = useState<"refine" | RegionPatchAction | null>(null);
  const [refineElapsedSec, setRefineElapsedSec] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const resolvedWorkspace = workspaceId ?? activeWorkspaceId();
  const cacheKey = `${materialId}:${locator}:${materialRevision ?? 1}:${resolvedWorkspace ?? ""}`;
  const language = (i18n?.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";

  const visiblePatches = useMemo(
    () =>
      patches.filter(
        (p) =>
          p.status !== "dismissed" &&
          p.status !== "reverted" &&
          p.status !== "stale",
      ),
    [patches],
  );

  // Sync overlay container geometry to sibling [data-reader-page-box] (accounts for mx-auto, cropMargins, zoomScale)
  useEffect(() => {
    if (visiblePatches.length === 0) {
      return;
    }
    const root = rootRef.current;
    const parent = root?.parentElement;
    if (!parent) return;

    let rafId = 0;

    const measure = () => {
      const pageBox = parent.querySelector<HTMLElement>("[data-reader-page-box]");
      if (!pageBox) {
        setBoxRect((prev) => (prev === null ? prev : null));
        return;
      }
      const pRect = parent.getBoundingClientRect();
      const bRect = pageBox.getBoundingClientRect();
      if (bRect.width > 0 && bRect.height > 0) {
        const next: PageBoxRect = {
          left: bRect.left - pRect.left,
          top: bRect.top - pRect.top,
          width: bRect.width,
          height: bRect.height,
        };
        setBoxRect((prev) =>
          prev &&
          Math.abs(prev.left - next.left) <= 0.5 &&
          Math.abs(prev.top - next.top) <= 0.5 &&
          Math.abs(prev.width - next.width) <= 0.5 &&
          Math.abs(prev.height - next.height) <= 0.5
            ? prev
            : next,
        );
      }
    };

    const scheduleMeasure = () => {
      if (rafId) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        measure();
      });
    };

    measure();
    const pageBox = parent.querySelector<HTMLElement>("[data-reader-page-box]");
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(scheduleMeasure) : null;
    if (ro) {
      ro.observe(parent);
      if (pageBox) ro.observe(pageBox);
    }
    const mo =
      typeof MutationObserver !== "undefined" && pageBox
        ? new MutationObserver(scheduleMeasure)
        : null;
    mo?.observe(pageBox!, { attributes: true, attributeFilter: ["style"] });
    window.addEventListener("resize", scheduleMeasure);
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      ro?.disconnect();
      mo?.disconnect();
      window.removeEventListener("resize", scheduleMeasure);
    };
  }, [locator, materialId, visiblePatches.length]);

  const syncCacheFromState = useCallback(
    (nextPatches: RegionPatchItem[], nextRevision: number) => {
      const existing = PATCH_LIST_CACHE.get(cacheKey)?.res;
      writePatchListCache(cacheKey, {
        material_id: materialId,
        locator,
        revision: nextRevision,
        base_revision: existing?.base_revision ?? nextRevision,
        patches: nextPatches,
      });
    },
    [cacheKey, locator, materialId],
  );

  const refreshPatches = useCallback(async () => {
    const res = await listPageRegionPatches(materialId, locator, resolvedWorkspace);
    writePatchListCache(cacheKey, res);
    setPatches(res.patches || []);
    setRevision(res.revision || 1);
    return res;
  }, [cacheKey, locator, materialId, resolvedWorkspace]);

  // Auto-abort in-flight refinement on page/material/workspace change or unmount
  useEffect(() => {
    return () => {
      const active = refineAbortRef.current;
      refineAbortRef.current = null;
      active?.abort();
    };
  }, [cacheKey, locator, materialId]);

  // Live 1s elapsed stopwatch while region refinement is running
  useEffect(() => {
    if (busyAction !== "refine") {
      setRefineElapsedSec(0);
      return;
    }
    setRefineElapsedSec(0);
    const intervalId = window.setInterval(() => {
      setRefineElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => {
      window.clearInterval(intervalId);
    };
  }, [busyAction]);

  // 0-Token initial fetch for this active page (cache-first, 180ms debounced on miss)
  useEffect(() => {
    const controller = new AbortController();
    setBusyAction(null);
    const cached = PATCH_LIST_CACHE.get(cacheKey);
    if (cached && Date.now() - cached.ts < PATCH_LIST_CACHE_TTL_MS) {
      setPatches(cached.res.patches || []);
      setRevision(cached.res.revision || 1);
      setSelectedId(null);
      setEditingSource(false);
      setErrorMsg(null);
      return () => {
        controller.abort();
      };
    }

    const timer = window.setTimeout(() => {
      if (controller.signal.aborted) return;
      void listPageRegionPatches(materialId, locator, resolvedWorkspace)
        .then((res) => {
          if (controller.signal.aborted) return;
          writePatchListCache(cacheKey, res);
          setPatches(res.patches || []);
          setRevision(res.revision || 1);
          setSelectedId(null);
          setEditingSource(false);
          setErrorMsg(null);
        })
        .catch(() => {
          if (controller.signal.aborted) return;
          setPatches([]);
        });
    }, PATCH_LIST_DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [cacheKey, locator, materialId, resolvedWorkspace]);

  const selectedPatch = useMemo(
    () => visiblePatches.find((p) => p.patch_id === selectedId) ?? null,
    [selectedId, visiblePatches],
  );

  const popoverStyle = useMemo(() => {
    if (!selectedPatch) return undefined;
    const containerWidth =
      boxRect?.width ??
      (typeof window !== "undefined" ? window.innerWidth : 1024);
    const targetCardWidth = Math.min(460, Math.max(0, containerWidth - 16));
    const maxLeftPct =
      containerWidth > 0
        ? Math.max(2, ((containerWidth - targetCardWidth - 8) / containerWidth) * 100)
        : 2;
    const clampedLeftPct = Math.min(
      52,
      maxLeftPct,
      Math.max(2, selectedPatch.bbox[0] * 100),
    );
    return {
      top: `${Math.min(72, Math.max(4, selectedPatch.bbox[3] * 100 + 1.5))}%`,
      left: `${Number(clampedLeftPct.toFixed(2))}%`,
      maxWidth: "min(460px, calc(100% - 1rem))",
    };
  }, [boxRect?.width, selectedPatch]);

  // Esc key dismissal with CJK IME composition guard
  useEffect(() => {
    if (!selectedPatch) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Escape") {
        e.preventDefault();
        const active = refineAbortRef.current;
        refineAbortRef.current = null;
        active?.abort();
        setBusyAction((prev) => (prev === "refine" ? null : prev));
        setSelectedId(null);
        setEditingSource(false);
        setErrorMsg(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedPatch]);

  const handleSelectPatch = (patch: RegionPatchItem) => {
    setSelectedId(patch.patch_id);
    setDraftMarkdown(patch.repaired_markdown || "");
    setEditingSource(false);
    setErrorMsg(null);
  };

  const handleRefine = async (patch: RegionPatchItem) => {
    refineAbortRef.current?.abort();
    const controller = new AbortController();
    refineAbortRef.current = controller;
    setBusyAction("refine");
    setErrorMsg(null);
    try {
      const res = await refinePageRegionPatch(
        materialId,
        locator,
        {
          patch_id: patch.patch_id,
          region_kind: patch.region_kind,
          dpi: patch.region_kind === "table_multicolumn" ? 220 : 260,
          language,
        },
        resolvedWorkspace,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) {
        return;
      }
      if (!res.ok) {
        if (res.reason === "timeout") {
          setErrorMsg(
            t("m9Flow.regionPatches.refineTimeout", {
              defaultValue: "局部识别超时，请重试或手动微调源码。",
            }),
          );
        } else if (res.reason === "provider_error") {
          setErrorMsg(
            t("m9Flow.regionPatches.refineProviderError", {
              defaultValue: "识别服务暂不可用，请检查模型配置或稍后重试。",
            }),
          );
        } else {
          setErrorMsg(
            res.message ||
              t("m9Flow.regionPatches.refineFailed", {
                defaultValue: "局部识别未通过质量校验，请重试或手动微调源码。",
              }),
          );
        }
        return;
      }
      if (res.patch) {
        const updated = res.patch;
        const baseList = PATCH_LIST_CACHE.get(cacheKey)?.res.patches ?? patches;
        syncCacheFromState(
          baseList.map((item) => (item.patch_id === updated.patch_id ? updated : item)),
          revision,
        );
        setPatches((prev) =>
          prev.map((item) => (item.patch_id === updated.patch_id ? updated : item)),
        );
        setDraftMarkdown(updated.repaired_markdown || "");
      } else {
        await refreshPatches();
      }
    } catch (err) {
      const isTimeoutErr =
        (isApiError(err) && (err.code === "request_timeout" || err.status === 408)) ||
        (err instanceof DOMException && err.name === "TimeoutError") ||
        (err instanceof Error && err.name === "TimeoutError");
      const isManualCancel =
        !isTimeoutErr &&
        ((err instanceof DOMException && err.name === "AbortError") ||
          (err instanceof Error && err.name === "AbortError") ||
          (isApiError(err) && err.code === "request_aborted") ||
          controller.signal.aborted);

      if (isManualCancel) {
        setErrorMsg(null);
        setBusyAction(null);
        return;
      }
      if (isTimeoutErr) {
        setErrorMsg(
          t("m9Flow.regionPatches.refineTimeout", {
            defaultValue: "局部识别超时，请重试或手动微调源码。",
          }),
        );
      } else if (isApiError(err) && err.code === "network_error") {
        setErrorMsg(
          t("m9Flow.regionPatches.refineNetworkError", {
            defaultValue: "无法连接本地服务，请确认后端运行后重试。",
          }),
        );
      } else {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("m9Flow.regionPatches.refineError", {
                defaultValue: "局部精修请求失败。",
              }),
        );
      }
    } finally {
      if (refineAbortRef.current === controller) {
        refineAbortRef.current = null;
        setBusyAction(null);
      }
    }
  };

  const handleDecision = async (patch: RegionPatchItem, action: RegionPatchAction) => {
    setBusyAction(action);
    setErrorMsg(null);
    try {
      const edited =
        action === "confirm" && editingSource ? draftMarkdown.trim() : undefined;
      const res = await decidePageRegionPatch(
        materialId,
        locator,
        patch.patch_id,
        {
          action,
          expected_revision: revision,
          ...(edited ? { edited_markdown: edited } : {}),
        },
        resolvedWorkspace,
      );
      setRevision(res.revision);
      if (res.patch) {
        const nextPatch = res.patch;
        const baseList = PATCH_LIST_CACHE.get(cacheKey)?.res.patches ?? patches;
        syncCacheFromState(
          baseList.map((item) => (item.patch_id === nextPatch.patch_id ? nextPatch : item)),
          res.revision,
        );
        setPatches((prev) =>
          prev.map((item) => (item.patch_id === nextPatch.patch_id ? nextPatch : item)),
        );
      } else {
        await refreshPatches();
      }
      if (action === "dismiss" || action === "revert") {
        setSelectedId(null);
        setEditingSource(false);
      } else if (action === "confirm") {
        setEditingSource(false);
      }
      if (res.applied) {
        onApplied?.(res.revision);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : t("m9Flow.regionPatches.decisionError", {
              defaultValue: "提交区域变更失败，请刷新页面后重试。",
            }),
      );
    } finally {
      setBusyAction(null);
    }
  };

  if (visiblePatches.length === 0) {
    return <div ref={rootRef} className="pointer-events-none hidden" aria-hidden="true" />;
  }

  const overlayStyle = boxRect
    ? {
        left: boxRect.left,
        top: boxRect.top,
        width: boxRect.width,
        height: boxRect.height,
      }
    : undefined;

  const activePreview = editingSource
    ? draftMarkdown
    : selectedPatch?.repaired_markdown || "";

  const details = (
    <Suspense fallback={null}>
      {selectedPatch && (
        <div
          role="region"
          data-testid="region-patch-comparison-card"
          aria-label={t("m9Flow.regionPatches.cardTitle", {
            defaultValue: "局部精修对照",
          })}
          onClick={(e) => e.stopPropagation()}
          style={popoverStyle}
          className="pointer-events-auto absolute right-2 z-popover rounded-dt-xl border border-border bg-popover p-4 text-popover-foreground shadow-[var(--shadow-raised)] transition-opacity duration-short ease-standard motion-reduce:transition-none sm:right-auto"
        >
          <div className="mb-3 flex items-start justify-between gap-3">
            <div>
              <h3 className="text-[14px] font-semibold leading-[22px] text-popover-foreground">
                {selectedPatch.region_kind === "table_multicolumn"
                  ? t("m9Flow.regionPatches.tableHeading", {
                      defaultValue: "多栏表格局部精修",
                    })
                  : t("m9Flow.regionPatches.formulaHeading", {
                      defaultValue: "公式区域局部精修",
                    })}
              </h3>
              <p className="text-[12.5px] leading-[18px] text-muted-foreground">
                {selectedPatch.status === "confirmed"
                  ? t("m9Flow.regionPatches.confirmedSubtitle", {
                      defaultValue: "已确认写入当前页面修订，可按需微调或独立回退。",
                    })
                  : selectedPatch.status === "pending_review"
                    ? t("m9Flow.regionPatches.pendingSubtitle", {
                        defaultValue: "请核对高清局部识别结果，确认后将同步更新检索与符号表。",
                      })
                    : t("m9Flow.regionPatches.detectedSubtitle", {
                        defaultValue: "检测到局部识别异常，仅对该选区执行高分辨率识别。",
                      })}
              </p>
            </div>
            <button
              type="button"
              data-testid="region-patch-close-btn"
              aria-label={t("m9Flow.regionPatches.close", { defaultValue: "关闭" })}
              onClick={() => {
                const active = refineAbortRef.current;
                refineAbortRef.current = null;
                active?.abort();
                setBusyAction((prev) => (prev === "refine" ? null : prev));
                setSelectedId(null);
                setEditingSource(false);
                setErrorMsg(null);
              }}
              className="inline-flex min-h-[44px] items-center justify-center rounded-dt-md px-2 text-muted-foreground transition-colors duration-short ease-standard hover:bg-muted hover:text-foreground motion-reduce:transition-none"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-dt-md border border-border bg-secondary/50 p-2.5">
              <div className="mb-1 text-[12.5px] font-medium leading-[18px] text-muted-foreground">
                {t("m9Flow.regionPatches.originalLabel", {
                  defaultValue: "原始提取文本",
                })}
              </div>
              <pre
                data-testid="region-patch-original-excerpt"
                className="max-h-36 overflow-auto whitespace-pre-wrap break-words font-mono text-[12.5px] leading-[18px] text-muted-foreground"
              >
                {selectedPatch.original_excerpt ||
                  t("m9Flow.regionPatches.emptyExcerpt", {
                    defaultValue: "(无原生提取文本)",
                  })}
              </pre>
            </div>

            <div className="rounded-dt-md border border-border bg-card p-2.5">
              <div className="mb-1 text-[12.5px] font-medium leading-[18px] text-foreground-secondary">
                {t("m9Flow.regionPatches.repairedLabel", {
                  defaultValue: "精修预览",
                })}
              </div>
              {activePreview ? (
                <div
                  data-testid="region-patch-repaired-preview"
                  className="max-h-36 overflow-auto text-[13px] leading-[20px] text-foreground"
                >
                  <InlineMathText text={activePreview} />
                </div>
              ) : (
                <p className="text-[12.5px] leading-[18px] text-muted-foreground">
                  {t("m9Flow.regionPatches.awaitingRefine", {
                    defaultValue: "尚未生成局部精修结果，点击下方按钮开始识别。",
                  })}
                </p>
              )}
            </div>
          </div>

          {editingSource && (
            <div className="mt-3">
              <label
                htmlFor={`patch-editor-${selectedPatch.patch_id}`}
                className="mb-1 block text-[12.5px] font-medium leading-[18px] text-foreground-secondary"
              >
                {t("m9Flow.regionPatches.sourceEditLabel", {
                  defaultValue: "Markdown / LaTeX 源码",
                })}
              </label>
              <textarea
                id={`patch-editor-${selectedPatch.patch_id}`}
                data-testid="region-patch-source-textarea"
                rows={4}
                value={draftMarkdown}
                onChange={(e) => setDraftMarkdown(e.target.value)}
                className="w-full rounded-dt-md border border-input bg-card p-2 font-mono text-[12.5px] leading-[18px] text-foreground"
              />
            </div>
          )}

          {errorMsg && (
            <p
              data-testid="region-patch-error"
              className="mt-2.5 rounded-dt-sm bg-destructive/10 px-2.5 py-1.5 text-[12.5px] leading-[18px] text-danger-text"
            >
              {errorMsg}
            </p>
          )}

          <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
            {selectedPatch.status === "detected" ? (
              <>
                {busyAction === "refine" && (
                  <button
                    type="button"
                    data-testid="region-patch-cancel-refine-btn"
                    onClick={() => {
                      const active = refineAbortRef.current;
                      refineAbortRef.current = null;
                      active?.abort();
                      setErrorMsg(null);
                      setBusyAction(null);
                    }}
                    className="inline-flex min-h-[44px] items-center gap-1 rounded-dt-md border border-border bg-secondary px-3 py-2 text-[13px] font-medium text-secondary-foreground transition-colors duration-short ease-standard hover:bg-muted motion-reduce:transition-none"
                  >
                    {t("m9Flow.regionPatches.cancelRefine", {
                      defaultValue: "Cancel Refine",
                    })}
                  </button>
                )}
                <button
                  type="button"
                  data-testid="region-patch-refine-btn"
                  disabled={busyAction !== null}
                  onClick={() => void handleRefine(selectedPatch)}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-dt-md bg-primary px-3.5 py-2 text-[13px] font-medium text-primary-foreground transition-opacity duration-short ease-standard hover:opacity-95 disabled:opacity-50 motion-reduce:transition-none"
                >
                  {busyAction === "refine" ? (
                    <>
                      <Loader2 size={14} className="motion-safe:animate-spin" aria-hidden="true" />
                      <span>
                        {t("m9Flow.regionPatches.refiningElapsed", {
                          seconds: refineElapsedSec,
                          defaultValue: `Refining (${refineElapsedSec}s)...`,
                        })}
                      </span>
                    </>
                  ) : (
                    <>
                      <Sparkles size={14} aria-hidden="true" />
                      <span>
                        {t("m9Flow.regionPatches.triggerRefine", {
                          defaultValue: "触发局部精修",
                        })}
                      </span>
                    </>
                  )}
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  data-testid="region-patch-edit-toggle-btn"
                  disabled={busyAction !== null}
                  onClick={() => {
                    if (!editingSource && !draftMarkdown) {
                      setDraftMarkdown(selectedPatch.repaired_markdown || "");
                    }
                    setEditingSource((prev) => !prev);
                  }}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-dt-md border border-border bg-secondary px-3 py-2 text-[13px] font-medium text-secondary-foreground transition-colors duration-short ease-standard hover:bg-muted disabled:opacity-50 motion-reduce:transition-none"
                >
                  <Code2 size={14} aria-hidden="true" />
                  {t("m9Flow.regionPatches.editSource", {
                    defaultValue: "微调源码",
                  })}
                </button>

                {selectedPatch.status === "confirmed" && (
                  <button
                    type="button"
                    data-testid="region-patch-revert-btn"
                    disabled={busyAction !== null}
                    onClick={() => void handleDecision(selectedPatch, "revert")}
                    className="inline-flex min-h-[44px] items-center gap-1.5 rounded-dt-md border border-border bg-secondary px-3 py-2 text-[13px] font-medium text-secondary-foreground transition-colors duration-short ease-standard hover:bg-muted disabled:opacity-50 motion-reduce:transition-none"
                  >
                    <RotateCcw size={14} aria-hidden="true" />
                    {t("m9Flow.regionPatches.revert", { defaultValue: "回退" })}
                  </button>
                )}

                <button
                  type="button"
                  data-testid="region-patch-confirm-btn"
                  disabled={
                    busyAction !== null ||
                    !(editingSource
                      ? draftMarkdown.trim()
                      : selectedPatch.repaired_markdown.trim())
                  }
                  onClick={() => void handleDecision(selectedPatch, "confirm")}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-dt-md bg-primary px-3.5 py-2 text-[13px] font-medium text-primary-foreground transition-opacity duration-short ease-standard hover:opacity-95 disabled:opacity-50 motion-reduce:transition-none"
                >
                  {busyAction === "confirm" ? (
                    <Loader2 size={14} className="motion-safe:animate-spin" aria-hidden="true" />
                  ) : (
                    <Check size={14} aria-hidden="true" />
                  )}
                  {t("m9Flow.regionPatches.confirmAndSync", {
                    defaultValue: "确认并同步",
                  })}
                </button>
              </>
            )}

            {selectedPatch.status !== "confirmed" && (
              <button
                type="button"
                data-testid="region-patch-dismiss-btn"
                disabled={busyAction !== null}
                onClick={() => void handleDecision(selectedPatch, "dismiss")}
                className="inline-flex min-h-[44px] items-center gap-1 rounded-dt-md px-3 py-2 text-[13px] font-medium text-muted-foreground transition-colors duration-short ease-standard hover:bg-muted hover:text-foreground disabled:opacity-50 motion-reduce:transition-none"
              >
                {t("m9Flow.regionPatches.dismiss", { defaultValue: "忽略" })}
              </button>
            )}
          </div>
        </div>
      )}
    </Suspense>
  );

  return (
    <div
      ref={rootRef}
      data-testid={`pdf-region-patch-overlay-${locator}`}
      className={
        overlayStyle
          ? "pointer-events-none absolute"
          : "pointer-events-none absolute inset-0"
      }
      style={overlayStyle}
    >
      {visiblePatches.map((patch) => {
        const [x0, y0, x1, y1] = patch.bbox;
        const isConfirmed = patch.status === "confirmed";
        const isSelected = selectedPatch?.patch_id === patch.patch_id;
        return (
          <button
            key={patch.patch_id}
            type="button"
            data-testid={`region-patch-box-${patch.patch_id}`}
            data-patch-status={patch.status}
            onPointerEnter={preloadInlineMathText}
            onFocus={preloadInlineMathText}
            aria-label={t("m9Flow.regionPatches.boxAriaLabel", {
              defaultValue: "低置信区域：点击查看或触发局部精修",
            })}
            onClick={(e) => {
              e.stopPropagation();
              handleSelectPatch(patch);
            }}
            style={{
              left: `${x0 * 100}%`,
              top: `${y0 * 100}%`,
              width: `${Math.max(0.04, x1 - x0) * 100}%`,
              height: `${Math.max(0.03, y1 - y0) * 100}%`,
            }}
            className={`pointer-events-auto absolute min-h-[44px] cursor-pointer rounded-dt-sm text-left transition-opacity duration-short ease-standard motion-reduce:transition-none ${
              isConfirmed
                ? "border border-success/55 bg-success-surface/20 hover:bg-success-surface/35"
                : "border-[1.5px] border-dashed border-warning bg-warning-surface/45 hover:bg-warning-surface/65"
            } ${isSelected ? "ring-2 ring-ring" : ""}`}
          />
        );
      })}

      {details}
    </div>
  );
}
