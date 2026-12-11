"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  ExternalLink,
  Loader2,
  ScanText,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchExamSetInbox,
  openExamEvidenceInReader,
  patchExamEvidence,
  type ExamEvidencePdfAnchor,
  type ExamInboxItem,
  type ExamOcrNeededPage,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";

export interface MappingInboxModalProps {
  open: boolean;
  setId: string | null;
  setName?: string;
  workspaceId?: string;
  onClose: () => void;
  onResolved?: () => void;
  onJumpToPdf?: (anchor: ExamEvidencePdfAnchor) => void;
}

export function MappingInboxModal({
  open,
  setId,
  setName,
  workspaceId,
  onClose,
  onResolved,
  onJumpToPdf,
}: MappingInboxModalProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const requestKey = setId ? `${setId}:${workspaceId ?? ""}` : "";
  const [loadedKey, setLoadedKey] = useState("");
  const [items, setItems] = useState<ExamInboxItem[]>([]);
  const [ocrPages, setOcrPages] = useState<ExamOcrNeededPage[]>([]);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [draftKcById, setDraftKcById] = useState<Record<string, string>>({});
  const [draftPointsById, setDraftPointsById] = useState<
    Record<string, string>
  >({});

  useEffect(() => {
    if (!open || !setId) return;
    let alive = true;
    void fetchExamSetInbox(
      setId,
      { tier: "low,medium", limit: 50, offset: 0 },
      workspaceId,
    )
      .then((res) => {
        if (!alive) return;
        const list = res.items ?? [];
        const nextKc: Record<string, string> = {};
        const nextPts: Record<string, string> = {};
        for (const item of list) {
          nextKc[item.evidence_id] =
            item.mapped_kc_id || item.top_candidates?.[0]?.kc_id || "";
          nextPts[item.evidence_id] = String(item.points);
        }
        setItems(list);
        setOcrPages(res.ocr_needed_pages ?? []);
        setDraftKcById(nextKc);
        setDraftPointsById(nextPts);
        setError("");
        setLoadedKey(requestKey);
      })
      .catch((err) => {
        if (!alive) return;
        setError(
          err instanceof Error
            ? err.message
            : t("examHeatmap.inbox.loadError", {
                defaultValue: "Could not load unmapped evidence inbox.",
              }),
        );
        setLoadedKey(requestKey);
      });
    return () => {
      alive = false;
    };
  }, [open, requestKey, setId, t, workspaceId]);

  const loading = open && Boolean(setId) && loadedKey !== requestKey;

  const handleConfirm = async (item: ExamInboxItem) => {
    const kcId = (draftKcById[item.evidence_id] ?? "").trim();
    if (!kcId || busyId) return;
    const rawPts = Number.parseFloat(draftPointsById[item.evidence_id] ?? "");
    setBusyId(item.evidence_id);
    setError("");
    try {
      await patchExamEvidence(
        item.evidence_id,
        {
          mapped_kc_id: kcId,
          ...(Number.isFinite(rawPts) && rawPts > 0 ? { points: rawPts } : {}),
        },
        workspaceId,
      );
      setItems((prev) =>
        prev.filter((row) => row.evidence_id !== item.evidence_id),
      );
      onResolved?.();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.inbox.saveError", {
              defaultValue: "Failed to save evidence mapping.",
            }),
      );
    } finally {
      setBusyId(null);
    }
  };

  const handleArchive = async (item: ExamInboxItem) => {
    if (busyId) return;
    setBusyId(item.evidence_id);
    setError("");
    try {
      await patchExamEvidence(
        item.evidence_id,
        { is_archived: true },
        workspaceId,
      );
      setItems((prev) =>
        prev.filter((row) => row.evidence_id !== item.evidence_id),
      );
      onResolved?.();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.inbox.archiveError", {
              defaultValue: "Failed to archive item.",
            }),
      );
    } finally {
      setBusyId(null);
    }
  };

  const handleJump = (anchor: ExamEvidencePdfAnchor) => {
    if (onJumpToPdf) {
      onJumpToPdf(anchor);
      return;
    }
    openExamEvidenceInReader(anchor, (href) => router.push(href));
  };

  return (
    <Dialog
      open={open && Boolean(setId)}
      onClose={onClose}
      size="lg"
      title={t("examHeatmap.inbox.title", {
        defaultValue: "Evidence Review Inbox",
      })}
      description={
        setName
          ? t("examHeatmap.inbox.subtitleWithName", {
              name: setName,
              defaultValue:
                "{{name}} · Confirm low/medium confidence mappings before they enter the heatmap.",
            })
          : t("examHeatmap.inbox.subtitle", {
              defaultValue:
                "Confirm low/medium confidence mappings before they enter the heatmap.",
            })
      }
      closeLabel={t("examHeatmap.common.close", { defaultValue: "Close" })}
    >
      <div data-testid="mapping-inbox-modal" className="space-y-4">
        {error ? (
          <div className="flex items-start gap-2 rounded-xl border border-[var(--destructive)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-[12.5px] text-[var(--destructive)]">
            <AlertTriangle
              size={14}
              className="mt-0.5 shrink-0"
              aria-hidden="true"
            />
            <span>{error}</span>
          </div>
        ) : null}

        {ocrPages.length > 0 ? (
          <section
            data-testid="inbox-ocr-needed-section"
            className="space-y-2 rounded-[var(--dt-radius-xl)] border border-[var(--warning)] bg-[var(--warning-surface)] p-3.5 text-[12.5px] text-[var(--warning-foreground)]"
          >
            <div className="flex items-center gap-1.5 font-semibold">
              <ScanText size={14} aria-hidden="true" />
              <span>
                {t("examHeatmap.inbox.ocrHeading", {
                  count: ocrPages.length,
                  defaultValue:
                    "{{count}} page(s) require OCR before question extraction",
                })}
              </span>
            </div>
            <ul className="space-y-1">
              {ocrPages.map((pg) => (
                <li
                  key={`${pg.material_id}:${pg.page_1based}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--card)] px-2.5 py-1.5 text-[var(--foreground)]"
                >
                  <span className="truncate font-medium">{pg.filename}</span>
                  <span className="tabular-nums text-[12px] text-[var(--muted-foreground)]">
                    {t("examHeatmap.inbox.ocrPageMeta", {
                      page: pg.page_1based,
                      reason: pg.reason,
                      defaultValue: "p.{{page}} · {{reason}}",
                    })}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-[var(--muted-foreground)]">
            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            <span>
              {t("examHeatmap.inbox.loading", {
                defaultValue: "Loading pending evidence...",
              })}
            </span>
          </div>
        ) : items.length === 0 ? (
          <div
            data-testid="inbox-empty-state"
            className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-[var(--border)] bg-[var(--card)] py-10 text-center"
          >
            <CheckCircle2
              size={22}
              className="text-[var(--success)]"
              aria-hidden="true"
            />
            <p className="text-[13px] font-medium text-[var(--foreground)]">
              {t("examHeatmap.inbox.emptyTitle", {
                defaultValue: "All pending mappings are verified",
              })}
            </p>
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("examHeatmap.inbox.emptyDesc", {
                defaultValue:
                  "Low-confidence items will appear here whenever a paper set finishes parsing.",
              })}
            </p>
          </div>
        ) : (
          <ul className="space-y-3">
            {items.map((item) => {
              const draftKc = draftKcById[item.evidence_id] ?? "";
              const draftPts = draftPointsById[item.evidence_id] ?? "";
              const isBusy = busyId === item.evidence_id;
              const isLow = item.confidence_tier === "low";
              const candidates = item.top_candidates ?? [];
              return (
                <li
                  key={item.evidence_id}
                  data-testid={`inbox-item-${item.evidence_id}`}
                  className="space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
                        <span
                          className={`rounded-full px-2 py-0.5 font-medium ${
                            isLow
                              ? "bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                              : "bg-[var(--accent)] text-[var(--accent-foreground)]"
                          }`}
                        >
                          {isLow
                            ? t("examHeatmap.inbox.tierLow", {
                                pct: Math.round(item.mapping_confidence * 100),
                                defaultValue: "Low confidence ({{pct}}%)",
                              })
                            : t("examHeatmap.inbox.tierMedium", {
                                pct: Math.round(item.mapping_confidence * 100),
                                defaultValue: "Medium confidence ({{pct}}%)",
                              })}
                        </span>
                        <span className="tabular-nums text-[var(--muted-foreground)]">
                          {t("examHeatmap.inbox.itemMeta", {
                            year: item.exam_year,
                            qno: item.question_no,
                            page: item.page_1based,
                            points: item.points,
                            defaultValue:
                              "{{year}} · Q{{qno}} · p.{{page}} · {{points}} pts",
                          })}
                        </span>
                      </div>
                      <div className="truncate text-[13px] font-semibold text-[var(--foreground)]">
                        {item.filename}
                      </div>
                    </div>
                    <button
                      type="button"
                      data-testid={`inbox-jump-${item.evidence_id}`}
                      onClick={() => handleJump(item.pdf_anchor)}
                      className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
                    >
                      <ExternalLink size={12} aria-hidden="true" />
                      <span>
                        {t("examHeatmap.provenance.jumpToPdfBtn", {
                          page: item.page_1based,
                          defaultValue: "Open p.{{page}}",
                        })}
                      </span>
                    </button>
                  </div>

                  {item.quote_snippet ? (
                    <p className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] leading-relaxed text-[var(--foreground-secondary)]">
                      <InlineMathText
                        text={item.quote_snippet}
                        inlineDisplayMath
                      />
                    </p>
                  ) : null}

                  {candidates.length > 0 ? (
                    <div className="space-y-1.5">
                      <div className="text-[12px] font-medium text-[var(--muted-foreground)]">
                        {t("examHeatmap.inbox.candidatesLabel", {
                          defaultValue: "Suggested knowledge points:",
                        })}
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {candidates.map((cand) => {
                          const selected = draftKc === cand.kc_id;
                          return (
                            <button
                              key={cand.kc_id}
                              type="button"
                              onClick={() =>
                                setDraftKcById((prev) => ({
                                  ...prev,
                                  [item.evidence_id]: cand.kc_id,
                                }))
                              }
                              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-left text-[12px] transition-colors ${
                                selected
                                  ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                              }`}
                            >
                              <InlineMathText
                                text={cand.name_zh}
                                inlineDisplayMath
                              />
                              <span className="tabular-nums opacity-75">
                                {`${Math.round(cand.score * 100)}%`}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap items-end gap-2 pt-1">
                    <label className="flex min-w-[200px] flex-1 flex-col gap-1 text-[12px] text-[var(--muted-foreground)]">
                      <span>
                        {t("examHeatmap.inbox.kcInputLabel", {
                          defaultValue: "Target KC ID",
                        })}
                      </span>
                      <input
                        type="text"
                        value={draftKc}
                        onChange={(e) =>
                          setDraftKcById((prev) => ({
                            ...prev,
                            [item.evidence_id]: e.target.value,
                          }))
                        }
                        placeholder={t("examHeatmap.inbox.kcInputPlaceholder", {
                          defaultValue: "e.g. u_calc.u03.t08.s2",
                        })}
                        className="h-8 rounded-lg border border-[var(--input)] bg-[var(--background)] px-2.5 font-mono text-[12.5px] text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                      />
                    </label>
                    <label className="flex w-24 flex-col gap-1 text-[12px] text-[var(--muted-foreground)]">
                      <span>
                        {t("examHeatmap.inbox.pointsInputLabel", {
                          defaultValue: "Points",
                        })}
                      </span>
                      <input
                        type="number"
                        min={0.5}
                        step={0.5}
                        value={draftPts}
                        onChange={(e) =>
                          setDraftPointsById((prev) => ({
                            ...prev,
                            [item.evidence_id]: e.target.value,
                          }))
                        }
                        aria-label={t("examHeatmap.inbox.pointsInputLabel", {
                          defaultValue: "Points",
                        })}
                        className="h-8 rounded-lg border border-[var(--input)] bg-[var(--background)] px-2.5 text-[12.5px] tabular-nums text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                      />
                    </label>
                    <button
                      type="button"
                      data-testid={`inbox-confirm-${item.evidence_id}`}
                      disabled={!draftKc.trim() || isBusy}
                      onClick={() => void handleConfirm(item)}
                      className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-3 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-45"
                    >
                      {isBusy ? (
                        <Loader2
                          size={13}
                          className="animate-spin"
                          aria-hidden="true"
                        />
                      ) : (
                        <CheckCircle2 size={13} aria-hidden="true" />
                      )}
                      <span>
                        {t("examHeatmap.inbox.confirmBtn", {
                          defaultValue: "Confirm",
                        })}
                      </span>
                    </button>
                    <Tooltip
                      label={t("examHeatmap.inbox.archiveTitle", {
                        defaultValue: "Dismiss this extracted fragment",
                      })}
                    >
                      <button
                        type="button"
                        data-testid={`inbox-archive-${item.evidence_id}`}
                        disabled={isBusy}
                        onClick={() => void handleArchive(item)}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--destructive)] hover:text-[var(--destructive)] disabled:opacity-45"
                      >
                        <Archive size={12} aria-hidden="true" />
                        <span>
                          {t("examHeatmap.inbox.archiveBtn", {
                            defaultValue: "Dismiss",
                          })}
                        </span>
                      </button>
                    </Tooltip>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
