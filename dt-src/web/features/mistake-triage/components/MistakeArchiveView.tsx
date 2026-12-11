"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Download,
  FileText,
  Filter,
  FolderTree,
  Loader2,
  MapPin,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { openPdfPreciseAnchor } from "@/lib/pdf-anchor-navigation";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import type {
  NormBbox01,
  PdfPreciseAnchor,
  PdfPreciseAnchorSourceKind,
} from "@/shared/reading/pdf-precise-anchor";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  exportTasteFeedback,
  fetchMistakesIndex,
  type MistakeReasonDim,
  type MistakesIndexItem,
  type MistakesIndexResponse,
  type TasteFeedbackExportResponse,
} from "../transport/mistake-triage-client";

export interface MistakeArchiveViewProps {
  workspaceId?: string;
  onOpenWikiPage?: (pageKey: string, kcId?: string) => void;
}

function isAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (!err || typeof err !== "object") return false;
  const rec = err as { name?: unknown; code?: unknown };
  return rec.name === "AbortError" || rec.code === "request_aborted";
}

function buildAnchorPayload(
  item: MistakesIndexItem,
  fallbackWorkspaceId: string,
): PdfPreciseAnchor | null {
  const anchor = item.anchor;
  const materialId = (anchor?.material_id || item.material_id || "").trim();
  const page = anchor?.page_1based || item.page_1based;
  if (!materialId || !page || page < 1) return null;

  const validKinds = new Set<PdfPreciseAnchorSourceKind>([
    "mineru_middle",
    "pdf_text_layer",
    "user_selection",
    "locator_only",
  ]);
  const rawKind = anchor?.source_kind ?? "locator_only";
  const sourceKind: PdfPreciseAnchorSourceKind = validKinds.has(
    rawKind as PdfPreciseAnchorSourceKind,
  )
    ? (rawKind as PdfPreciseAnchorSourceKind)
    : "locator_only";

  return {
    schema_version: 1,
    ...(anchor?.anchor_id || item.anchor_id
      ? { anchor_id: anchor?.anchor_id || item.anchor_id }
      : {}),
    content_workspace_id: anchor?.content_workspace_id || fallbackWorkspaceId,
    reading_collection_id: anchor?.reading_collection_id || "",
    material_id: materialId,
    sha256: anchor?.sha256 || "",
    page_1based: page,
    bbox_norm: (anchor?.bbox_norm ?? null) as NormBbox01 | null,
    quote_hash: anchor?.quote_hash || "",
    fallback_quote: anchor?.fallback_quote || "",
    source_kind: sourceKind,
  };
}

export function MistakeArchiveView({
  workspaceId,
  onOpenWikiPage,
}: MistakeArchiveViewProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const resolvedWorkspaceId = workspaceId ?? activeWorkspaceId();

  const [subjectId, setSubjectId] = useState("");
  const [materialId, setMaterialId] = useState("");
  const [chapterKey, setChapterKey] = useState("");
  const [reasonDim, setReasonDim] = useState<"" | MistakeReasonDim>("");
  const [highConfidenceOnly, setHighConfidenceOnly] = useState(false);

  const [expandedMaterials, setExpandedMaterials] = useState<Record<string, boolean>>({});
  const [data, setData] = useState<MistakesIndexResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");

  const [exportOpen, setExportOpen] = useState(false);
  const [exportLoading, setExportLoading] = useState(false);
  const [exportError, setExportError] = useState("");
  const [exportPreview, setExportPreview] = useState<TasteFeedbackExportResponse | null>(null);
  const [downloadedNotice, setDownloadedNotice] = useState(false);

  const indexAbortRef = useRef<AbortController | null>(null);
  const exportAbortRef = useRef<AbortController | null>(null);

  const loadArchive = useCallback(async () => {
    indexAbortRef.current?.abort();
    const controller = new AbortController();
    indexAbortRef.current = controller;

    setLoading(true);
    setErrorMsg("");

    try {
      const res = await fetchMistakesIndex(
        {
          subject_id: subjectId,
          material_id: materialId,
          chapter_key: chapterKey,
          reason_dim: reasonDim,
          high_confidence_only: highConfidenceOnly,
          limit: 100,
        },
        { signal: controller.signal, workspaceId: resolvedWorkspaceId },
      );
      if (!controller.signal.aborted) {
        setData(res);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("v1_1_triage.archive.loadError", {
                defaultValue: "暂时无法加载错题档案，请稍后重试。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [
    chapterKey,
    highConfidenceOnly,
    materialId,
    reasonDim,
    resolvedWorkspaceId,
    subjectId,
    t,
  ]);

  useEffect(() => {
    void loadArchive();
    return () => {
      indexAbortRef.current?.abort();
      exportAbortRef.current?.abort();
    };
  }, [loadArchive]);

  const handleOpenExportPreview = useCallback(async () => {
    exportAbortRef.current?.abort();
    const controller = new AbortController();
    exportAbortRef.current = controller;

    setExportOpen(true);
    setExportLoading(true);
    setExportError("");
    setExportPreview(null);
    setDownloadedNotice(false);

    try {
      const res = await exportTasteFeedback(
        {},
        { signal: controller.signal, workspaceId: resolvedWorkspaceId },
      );
      if (!controller.signal.aborted) {
        setExportPreview(res);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setExportError(
          err instanceof Error
            ? err.message
            : t("v1_1_triage.archive.exportLoadError", {
                defaultValue: "生成脱敏预览失败，请重试。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setExportLoading(false);
      }
    }
  }, [resolvedWorkspaceId, t]);

  const handleDownloadJsonl = useCallback(() => {
    if (!exportPreview) return;
    const payload = exportPreview.jsonl ?? "";
    const blob = new Blob([payload], {
      type: "application/x-ndjson;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    const monthStamp = new Date().toISOString().slice(0, 7);
    anchor.href = url;
    anchor.download = `lucern-taste-feedback-${monthStamp}.jsonl`;
    anchor.click();
    URL.revokeObjectURL(url);
    setDownloadedNotice(true);
  }, [exportPreview]);

  const handleJumpAnchor = useCallback(
    (item: MistakesIndexItem) => {
      const anchorPayload = buildAnchorPayload(item, resolvedWorkspaceId);
      if (!anchorPayload) return;
      openPdfPreciseAnchor(anchorPayload, (targetUrl) => {
        router.push(targetUrl);
      });
    },
    [resolvedWorkspaceId, router],
  );

  const handleOpenWiki = useCallback(
    (item: MistakesIndexItem) => {
      const pageKey = (item.wiki_page_key || "").trim();
      const kc = (item.kc_id || "").trim();
      if (onOpenWikiPage) {
        onOpenWikiPage(pageKey, kc);
        return;
      }
      const params = new URLSearchParams({ tab: "wiki" });
      if (kc) {
        params.set("kc", kc);
      } else if (pageKey) {
        params.set("page", pageKey);
      }
      const rawPath = `/notebooks?${params.toString()}`;
      router.push(
        resolvedWorkspaceId ? scopedUrl(rawPath, resolvedWorkspaceId) : rawPath,
      );
    },
    [onOpenWikiPage, resolvedWorkspaceId, router],
  );

  const dimFilters: Array<{
    dim: "" | MistakeReasonDim;
    label: string;
    testId: string;
    count?: number;
  }> = [
    {
      dim: "",
      label: t("v1_1_triage.archive.allDims", {
        defaultValue: "全部错因",
      }),
      testId: "archive-filter-dim-all",
    },
    {
      dim: "formula_theorem_gap",
      label: t("v1_1_triage.dim.formulaTheoremGap", {
        defaultValue: "公式/定理不熟",
      }),
      testId: "archive-filter-dim-formula",
      count: data?.dim_counts?.formula_theorem_gap ?? 0,
    },
    {
      dim: "reasoning_derail_step_k",
      label: t("v1_1_triage.dim.reasoningDerail", {
        defaultValue: "第 k 步思路跑偏",
      }),
      testId: "archive-filter-dim-derail",
      count: data?.dim_counts?.reasoning_derail_step_k ?? 0,
    },
    {
      dim: "calculation_slip",
      label: t("v1_1_triage.dim.calculationSlip", {
        defaultValue: "计算粗心",
      }),
      testId: "archive-filter-dim-calculation",
      count: data?.dim_counts?.calculation_slip ?? 0,
    },
  ];

  const formatDimBadge = (item: MistakesIndexItem): string => {
    if (item.reason_dim === "formula_theorem_gap") {
      return t("v1_1_triage.dim.formulaTheoremGap", {
        defaultValue: "公式/定理不熟",
      });
    }
    if (item.reason_dim === "reasoning_derail_step_k") {
      if (item.derail_step_k && item.derail_step_k >= 1) {
        return t("v1_1_triage.archive.derailAtStepBadge", {
          step: item.derail_step_k,
          defaultValue: "第 {{step}} 步思路跑偏",
        });
      }
      return t("v1_1_triage.dim.reasoningDerail", {
        defaultValue: "第 k 步思路跑偏",
      });
    }
    if (item.reason_dim === "calculation_slip") {
      return t("v1_1_triage.dim.calculationSlip", {
        defaultValue: "计算粗心",
      });
    }
    return t("v1_1_triage.archive.untaggedBadge", {
      defaultValue: "待归因",
    });
  };

  return (
    <div
      data-testid="mistake-archive-view"
      className="flex min-h-0 flex-1 flex-col bg-[var(--background)] text-[var(--foreground)] md:flex-row"
    >
      {/* Left tree: Subject + Material/Chapter buckets */}
      <aside
        aria-label={t("v1_1_triage.archive.treeAria", {
          defaultValue: "学科与教材章节筛选树",
        })}
        className="w-full shrink-0 overflow-y-auto border-b border-[var(--border)] bg-[var(--paper-sidebar)] p-3 md:w-[270px] md:border-b-0 md:border-r"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2 px-1">
          <div className="flex items-center gap-1.5 font-serif text-[14px] font-semibold">
            <FolderTree size={15} aria-hidden="true" />
            <span>
              {t("v1_1_triage.archive.treeTitle", {
                defaultValue: "章节错题目录",
              })}
            </span>
          </div>
          <button
            type="button"
            data-testid="archive-refresh-btn"
            onClick={() => void loadArchive()}
            aria-label={t("v1_1_triage.archive.refreshBtn", {
              defaultValue: "刷新错题目录",
            })}
            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--card)] hover:text-[var(--foreground)]"
          >
            <RefreshCw size={14} aria-hidden="true" />
          </button>
        </div>

        <button
          type="button"
          data-testid="archive-tree-all"
          onClick={() => {
            setSubjectId("");
            setMaterialId("");
            setChapterKey("");
          }}
          className={`flex min-h-[44px] w-full items-center justify-between rounded-[var(--dt-radius-md)] px-3 text-left text-[13px] font-medium transition-colors ${
            !subjectId && !materialId && !chapterKey
              ? "bg-[var(--accent)] text-[var(--accent-foreground)]"
              : "text-[var(--foreground)] hover:bg-[var(--card)]"
          }`}
        >
          <span>
            {t("v1_1_triage.archive.allScope", {
              defaultValue: "全部学科与教材",
            })}
          </span>
          {data ? (
            <span className="tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
              {data.subjects.reduce((acc, s) => acc + s.count, 0)}
            </span>
          ) : null}
        </button>

        {data && data.subjects.length > 0 ? (
          <div className="mt-4 space-y-1">
            <div className="px-2 text-[12.5px] font-semibold text-[var(--muted-foreground)]">
              {t("v1_1_triage.archive.subjectsGroup", {
                defaultValue: "按学科",
              })}
            </div>
            {data.subjects.map((subj) => {
              const active = subjectId === subj.subject_id && !materialId;
              return (
                <button
                  key={subj.subject_id}
                  type="button"
                  data-testid={`archive-subject-${subj.subject_id}`}
                  onClick={() => {
                    setSubjectId(subj.subject_id);
                    setMaterialId("");
                    setChapterKey("");
                  }}
                  className={`flex min-h-[44px] w-full items-center justify-between rounded-[var(--dt-radius-md)] px-3 text-left text-[13px] transition-colors ${
                    active
                      ? "bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                      : "text-[var(--foreground)] hover:bg-[var(--card)]"
                  }`}
                >
                  <span className="truncate">{subj.label || subj.subject_id}</span>
                  <span className="ml-2 shrink-0 tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                    {subj.count}
                  </span>
                </button>
              );
            })}
          </div>
        ) : null}

        {data && data.materials.length > 0 ? (
          <div className="mt-4 space-y-1">
            <div className="px-2 text-[12.5px] font-semibold text-[var(--muted-foreground)]">
              {t("v1_1_triage.archive.materialsGroup", {
                defaultValue: "按教材章节",
              })}
            </div>
            {data.materials.map((mat) => {
              const isExpanded = expandedMaterials[mat.material_id] ?? true;
              const isMatActive = materialId === mat.material_id && !chapterKey;
              return (
                <div key={mat.material_id} className="space-y-0.5">
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedMaterials((prev) => ({
                          ...prev,
                          [mat.material_id]: !isExpanded,
                        }))
                      }
                      aria-label={t("v1_1_triage.archive.toggleMaterialAria", {
                        title: mat.material_title || mat.material_id,
                        defaultValue: "展开或收起 {{title}}",
                      })}
                      className="inline-flex min-h-[44px] min-w-[36px] shrink-0 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--muted-foreground)] hover:bg-[var(--card)]"
                    >
                      {isExpanded ? (
                        <ChevronDown size={14} aria-hidden="true" />
                      ) : (
                        <ChevronRight size={14} aria-hidden="true" />
                      )}
                    </button>
                    <button
                      type="button"
                      data-testid={`archive-material-${mat.material_id}`}
                      onClick={() => {
                        setSubjectId("");
                        setMaterialId(mat.material_id);
                        setChapterKey("");
                      }}
                      className={`flex min-h-[44px] min-w-0 flex-1 items-center justify-between rounded-[var(--dt-radius-md)] px-2.5 text-left text-[13px] transition-colors ${
                        isMatActive
                          ? "bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                          : "text-[var(--foreground)] hover:bg-[var(--card)]"
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        <FileText size={13.5} className="shrink-0" aria-hidden="true" />
                        <span className="truncate">
                          {mat.material_title || mat.material_id}
                        </span>
                      </span>
                      <span className="ml-1.5 shrink-0 tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                        {mat.count}
                      </span>
                    </button>
                  </div>

                  {isExpanded && mat.chapters.length > 0 ? (
                    <div className="ml-6 space-y-0.5 border-l border-[var(--border)] pl-2">
                      {mat.chapters.map((ch) => {
                        const isChapActive =
                          materialId === mat.material_id &&
                          chapterKey === ch.chapter_key;
                        return (
                          <button
                            key={ch.chapter_key}
                            type="button"
                            data-testid={`archive-chapter-${mat.material_id}-${ch.chapter_key}`}
                            onClick={() => {
                              setSubjectId("");
                              setMaterialId(mat.material_id);
                              setChapterKey(ch.chapter_key);
                            }}
                            className={`flex min-h-[44px] w-full items-center justify-between rounded-[var(--dt-radius-md)] px-2.5 text-left text-[12.5px] transition-colors ${
                              isChapActive
                                ? "bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                                : "text-[var(--foreground-secondary)] hover:bg-[var(--card)]"
                            }`}
                          >
                            <span className="truncate">{ch.chapter_key}</span>
                            <span className="ml-1.5 shrink-0 tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                              {ch.count}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        ) : null}
      </aside>

      {/* Main list & filters */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-[var(--muted-foreground)]">
              <Filter size={13.5} aria-hidden="true" />
              <span>
                {t("v1_1_triage.archive.filterLabel", {
                  defaultValue: "错因筛选：",
                })}
              </span>
            </span>

            {dimFilters.map((f) => {
              const active = reasonDim === f.dim;
              return (
                <button
                  key={f.dim || "all"}
                  type="button"
                  data-testid={f.testId}
                  aria-pressed={active}
                  onClick={() => setReasonDim(f.dim)}
                  className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-full border px-3 text-[12.5px] font-medium transition-colors ${
                    active
                      ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                  }`}
                >
                  <span>{f.label}</span>
                  {typeof f.count === "number" ? (
                    <span className="tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                      {f.count}
                    </span>
                  ) : null}
                </button>
              );
            })}

            <button
              type="button"
              data-testid="archive-filter-high-confidence"
              aria-pressed={highConfidenceOnly}
              onClick={() => setHighConfidenceOnly((prev) => !prev)}
              className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-full border px-3 text-[12.5px] font-medium transition-colors ${
                highConfidenceOnly
                  ? "border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] text-[var(--danger-text)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
              }`}
            >
              <AlertCircle size={13.5} aria-hidden="true" />
              <span>
                {t("v1_1_triage.archive.highConfidenceBlindspot", {
                  defaultValue: "高把握盲区",
                })}
              </span>
            </button>
          </div>

          <button
            type="button"
            data-testid="archive-export-taste-btn"
            onClick={() => void handleOpenExportPreview()}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <Download size={14} aria-hidden="true" />
            <span>
              {t("v1_1_triage.archive.exportTasteBtn", {
                defaultValue: "导出匿名品味包 (JSONL)",
              })}
            </span>
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          {loading ? (
            <div
              data-testid="archive-loading"
              className="flex min-h-[240px] items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]"
            >
              <Loader2
                size={16}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              <span>
                {t("v1_1_triage.archive.loading", {
                  defaultValue: "正在整理错题档案…",
                })}
              </span>
            </div>
          ) : errorMsg ? (
            <div
              role="alert"
              className="rounded-[var(--dt-radius-xl)] border border-[var(--destructive)] bg-[var(--card)] p-4 text-[13px] text-[var(--danger-text)]"
            >
              {errorMsg}
            </div>
          ) : !data || data.items.length === 0 ? (
            <div
              data-testid="archive-empty-state"
              className="mx-auto max-w-[56ch] rounded-[var(--dt-radius-2xl)] border border-[var(--border)] bg-[var(--card)] p-6 text-center"
            >
              <h3 className="font-serif text-[16px] font-semibold">
                {t("v1_1_triage.archive.emptyTitle", {
                  defaultValue: "当前筛选条件下暂无错题记录",
                })}
              </h3>
              <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                {t("v1_1_triage.archive.emptyDesc", {
                  defaultValue:
                    "在精练答错后点选「公式/定理不熟」「第 k 步思路跑偏」或「计算粗心」，错题会按学科与教材章节自动归档于此。",
                })}
              </p>
            </div>
          ) : (
            <div className="mx-auto max-w-[78ch] space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-[var(--muted-foreground)]">
                <span>
                  {t("v1_1_triage.archive.summaryCount", {
                    total: data.total,
                    untagged: data.untagged_count,
                    defaultValue: "共 {{total}} 条错题记录（当前范围待归因 {{untagged}} 条）",
                  })}
                </span>
              </div>

              <ul className="space-y-3" data-testid="archive-items-list">
                {data.items.map((item) => {
                  const anchorPayload = buildAnchorPayload(item, resolvedWorkspaceId);
                  const hasWikiEntry = Boolean(item.wiki_page_key || item.kc_id);
                  const displayPage = item.anchor?.page_1based || item.page_1based;

                  return (
                    <li
                      key={item.entry_id}
                      data-testid={`archive-item-${item.entry_id}`}
                      className="space-y-2.5 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--accent-foreground)]">
                            {formatDimBadge(item)}
                          </span>
                          {item.high_confidence_blindspot ? (
                            <span
                              data-testid={`archive-blindspot-${item.entry_id}`}
                              className="rounded-full border border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--danger-text)]"
                            >
                              {t("v1_1_triage.archive.highConfidenceBlindspot", {
                                defaultValue: "高把握盲区",
                              })}
                            </span>
                          ) : null}
                          {item.kc_label || item.kc_id ? (
                            <span className="text-[12.5px] text-[var(--muted-foreground)]">
                              <InlineMathText
                                text={item.kc_label || item.kc_id}
                                inlineDisplayMath
                              />
                            </span>
                          ) : null}
                          {item.chapter_key ? (
                            <span className="text-[12.5px] text-[var(--muted-foreground)]">
                              {item.chapter_key}
                            </span>
                          ) : null}
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          {anchorPayload && displayPage ? (
                            <button
                              type="button"
                              data-testid={`archive-jump-anchor-${item.entry_id}`}
                              onClick={() => handleJumpAnchor(item)}
                              className="inline-flex min-h-[44px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium tabular-nums text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                            >
                              <MapPin size={13.5} aria-hidden="true" />
                              <span>
                                {t("v1_1_triage.archive.pageAnchorLabel", {
                                  page: displayPage,
                                  defaultValue: "[p.{{page}}]",
                                })}
                              </span>
                            </button>
                          ) : null}

                          {hasWikiEntry ? (
                            <button
                              type="button"
                              data-testid={`archive-open-wiki-${item.entry_id}`}
                              onClick={() => handleOpenWiki(item)}
                              className="inline-flex min-h-[44px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                            >
                              <BookOpen size={13.5} aria-hidden="true" />
                              <span>
                                {t("v1_1_triage.archive.openWikiBtn", {
                                  defaultValue: "知识维基页",
                                })}
                              </span>
                            </button>
                          ) : null}
                        </div>
                      </div>

                      <div
                        data-testid={`archive-stem-${item.entry_id}`}
                        className="text-[14px] leading-relaxed text-[var(--foreground)]"
                      >
                        <InlineMathText text={item.question} inlineDisplayMath />
                      </div>

                      {item.note_short ? (
                        <div className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-[12.5px] leading-relaxed text-[var(--secondary-foreground)]">
                          {item.note_short}
                        </div>
                      ) : null}

                      {(item.user_answer || item.correct_answer) ? (
                        <div className="flex flex-wrap gap-x-5 gap-y-1 text-[12.5px] text-[var(--muted-foreground)]">
                          {item.user_answer ? (
                            <span>
                              {t("v1_1_triage.archive.yourAnswerPrefix", {
                                defaultValue: "当时作答：",
                              })}{" "}
                              <InlineMathText text={item.user_answer} inlineDisplayMath />
                            </span>
                          ) : null}
                          {item.correct_answer ? (
                            <span className="text-[var(--success-foreground)]">
                              {t("v1_1_triage.archive.correctAnswerPrefix", {
                                defaultValue: "参考答案：",
                              })}{" "}
                              <InlineMathText text={item.correct_answer} inlineDisplayMath />
                            </span>
                          ) : null}
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      </div>

      {/* Plaintext sanitized preview modal before local JSONL download */}
      <Dialog
        open={exportOpen}
        onClose={() => setExportOpen(false)}
        size="lg"
        busy={exportLoading}
        title={t("v1_1_triage.archive.exportModalTitle", {
          defaultValue: "匿名品味包明文预览",
        })}
        description={t("v1_1_triage.archive.exportPrivacyNotice", {
          defaultValue:
            "严格本地脱敏导出 · 仅含题目哈希、学科、知识点、品味标签、原因码与年月，0 账号标识、0 本地路径、0 原题与笔记 · 0 静默上传",
        })}
        closeLabel={t("v1_1_triage.archive.closeExportModal", {
          defaultValue: "关闭导出预览",
        })}
        footer={
          <>
            <button
              type="button"
              onClick={() => setExportOpen(false)}
              className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-4 text-[13px] text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
            >
              {t("v1_1_triage.archive.cancelExportBtn", {
                defaultValue: "取消",
              })}
            </button>
            <button
              type="button"
              data-testid="taste-export-download-btn"
              disabled={exportLoading || !exportPreview}
              onClick={handleDownloadJsonl}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:opacity-50"
            >
              <Download size={15} aria-hidden="true" />
              <span>
                {t("v1_1_triage.archive.confirmDownloadBtn", {
                  defaultValue: "确认下载本地 JSONL",
                })}
              </span>
            </button>
          </>
        }
      >
        <div data-testid="taste-export-preview-modal" className="space-y-3">
          {exportLoading ? (
            <div className="flex min-h-[160px] items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
              <Loader2
                size={16}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              <span>
                {t("v1_1_triage.archive.preparingExport", {
                  defaultValue: "正在生成明文脱敏 JSONL 预览…",
                })}
              </span>
            </div>
          ) : exportError ? (
            <div
              role="alert"
              className="rounded-[var(--dt-radius-lg)] border border-[var(--destructive)] bg-[var(--background)] p-3.5 text-[13px] text-[var(--danger-text)]"
            >
              {exportError}
            </div>
          ) : exportPreview ? (
            <>
              <div className="flex flex-wrap items-center gap-3 rounded-[var(--dt-radius-lg)] border border-[var(--success)] bg-[var(--success-surface)] px-3.5 py-2.5 text-[12.5px] text-[var(--success-foreground)]">
                <ShieldCheck size={16} aria-hidden="true" />
                <span>
                  {t("v1_1_triage.archive.exportCountsSummary", {
                    total: exportPreview.total_count,
                    gem: exportPreview.gem_count,
                    awkward: exportPreview.awkward_count,
                    defaultValue:
                      "共 {{total}} 条（好题 {{gem}} · 别扭 {{awkward}}）· 已通过白名单脱敏校验",
                  })}
                </span>
              </div>

              <div className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("v1_1_triage.archive.exportSchemaFields", {
                  fields: exportPreview.schema_fields.join(", "),
                  defaultValue: "导出字段白名单：{{fields}}",
                })}
              </div>

              <pre
                data-testid="taste-export-jsonl-preview"
                className="max-h-[260px] overflow-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3 font-mono text-[12.5px] leading-relaxed text-[var(--foreground)]"
              >
                {exportPreview.jsonl ||
                  t("v1_1_triage.archive.exportEmptyJsonl", {
                    defaultValue: "（当前暂无品味反馈记录）",
                  })}
              </pre>

              {downloadedNotice ? (
                <p
                  role="status"
                  data-testid="taste-export-downloaded-status"
                  className="text-[12.5px] font-medium text-[var(--success)]"
                >
                  {t("v1_1_triage.archive.downloadedNotice", {
                    defaultValue: "已保存到本地下载目录。",
                  })}
                </p>
              ) : null}
            </>
          ) : null}
        </div>
      </Dialog>
    </div>
  );
}
