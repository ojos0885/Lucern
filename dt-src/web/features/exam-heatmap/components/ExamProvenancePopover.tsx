"use client";

import { useEffect } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import { BookOpen, ExternalLink, FileCheck2, Info, ScanLine, Upload, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  openExamEvidenceInReader,
  type ExamEvidencePdfAnchor,
  type ExamKcHeatSummary,
  type ExamQuadrant,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface ExamProvenancePopoverProps {
  kcName: string;
  kcHeat: ExamKcHeatSummary;
  onClose: () => void;
  onJumpToPdf?: (anchor: ExamEvidencePdfAnchor) => void;
  onOpenSetManager?: () => void;
  modal?: boolean;
}

function quadrantTone(quadrant: ExamQuadrant): {
  bg: string;
  fg: string;
  border: string;
} {
  switch (quadrant) {
    case "Q1_goldmine":
      return {
        bg: "var(--accent)",
        fg: "var(--accent-foreground)",
        border: "var(--primary)",
      };
    case "Q2_guard":
      return {
        bg: "var(--warning-surface)",
        fg: "var(--warning-foreground)",
        border: "var(--warning)",
      };
    case "Q4_ballast":
      return {
        bg: "var(--success-surface)",
        fg: "var(--success-foreground)",
        border: "var(--success)",
      };
    case "Q3_defer":
    default:
      return {
        bg: "var(--muted)",
        fg: "var(--muted-foreground)",
        border: "var(--border)",
      };
  }
}

export function ExamProvenancePopover({
  kcName,
  kcHeat,
  onClose,
  onJumpToPdf,
  onOpenSetManager,
  modal = false,
}: ExamProvenancePopoverProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const tone = quadrantTone(kcHeat.quadrant);
  const officialEvidence = kcHeat.official_evidence ?? [];
  const userEvidence = kcHeat.user_evidence ?? [];

  useEffect(() => {
    if (!modal) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [modal, onClose]);

  const quadrantLabel = (() => {
    switch (kcHeat.quadrant) {
      case "Q1_goldmine":
        return t("examHeatmap.quadrant.Q1_goldmine", {
          defaultValue: "Q1 Goldmine",
        });
      case "Q2_guard":
        return t("examHeatmap.quadrant.Q2_guard", {
          defaultValue: "Q2 Guard",
        });
      case "Q3_defer":
        return t("examHeatmap.quadrant.Q3_defer", {
          defaultValue: "Q3 Defer",
        });
      case "Q4_ballast":
        return t("examHeatmap.quadrant.Q4_ballast", {
          defaultValue: "Q4 Ballast",
        });
    }
  })();

  const hasInferredDefault = userEvidence.some(
    (ev) => ev.points_source === "inferred_default",
  );
  const hasOcrReview = userEvidence.some((ev) => ev.ocr_review_required);

  const handleJump = (anchor: ExamEvidencePdfAnchor) => {
    if (onJumpToPdf) {
      onJumpToPdf(anchor);
      return;
    }
    openExamEvidenceInReader(anchor, (href) => router.push(href));
  };

  const card = (
    <section
      aria-label={t("examHeatmap.provenance.dialogAria", {
        defaultValue: "Exam evidence provenance",
      })}
      data-testid={`exam-provenance-popover-${kcHeat.kc_id}`}
      className={
        modal
          ? "flex max-h-[82vh] w-full max-w-lg flex-col gap-3 overflow-y-auto rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--popover)] p-4 text-[13px] text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
          : "flex flex-col gap-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--popover)] p-4 text-[13px] text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
      }
    >
      <div className="flex items-start justify-between gap-3 border-b border-[var(--border)] pb-2.5">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className="inline-flex items-center rounded-full border px-2 py-0.5 text-[12px] font-medium"
              style={{
                backgroundColor: tone.bg,
                color: tone.fg,
                borderColor: tone.border,
              }}
            >
              {quadrantLabel}
            </span>
            <span className="inline-flex items-center rounded-full bg-[var(--secondary)] px-2 py-0.5 text-[12px] font-medium tabular-nums text-[var(--foreground-secondary)]">
              {t("examHeatmap.provenance.heatLevelBadge", {
                level: kcHeat.heat_level,
                defaultValue: "Heat {{level}}/4",
              })}
            </span>
            <span className="inline-flex items-center rounded-full bg-[var(--secondary)] px-2 py-0.5 text-[12px] font-medium tabular-nums text-[var(--foreground-secondary)]">
              {t("examHeatmap.provenance.roiBadge", {
                roi: kcHeat.roi.toFixed(2),
                defaultValue: "ROI {{roi}}",
              })}
            </span>
          </div>
          <h4 className="font-serif text-[14.5px] font-semibold text-[var(--foreground)]">
            <InlineMathText text={kcName} inlineDisplayMath />
          </h4>
          <p className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {t("examHeatmap.provenance.masteryLine", {
              mastery: Math.round(kcHeat.honest_mastery * 100),
              retention: Math.round(kcHeat.fsrs_retrievability * 100),
              tier: kcHeat.honest_mastery_source_tier,
              defaultValue:
                "Honest mastery {{mastery}}% ({{tier}}) · Retention {{retention}}%",
            })}
          </p>
        </div>
        <button
          type="button"
          data-testid="exam-provenance-close-btn"
          aria-label={t("examHeatmap.common.close", { defaultValue: "Close" })}
          onClick={onClose}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
        >
          <X size={15} aria-hidden="true" />
        </button>
      </div>

      {hasOcrReview ? (
        <div
          data-testid="exam-provenance-ocr-notice"
          className="flex items-start gap-2 rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[12.5px] text-[var(--warning-foreground)]"
        >
          <ScanLine size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>
            {t("examHeatmap.provenance.ocrReviewNotice", {
              defaultValue:
                "Contains scanned/OCR questions — manually check integrals, matrices, and circuit diagrams against the original paper.",
            })}
          </span>
        </div>
      ) : null}

      {hasInferredDefault ? (
        <div
          data-testid="exam-provenance-inferred-notice"
          className="flex items-start gap-2 rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[12.5px] text-[var(--warning-foreground)]"
        >
          <Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>
            {t("examHeatmap.provenance.inferredDefaultNotice", {
              defaultValue:
                "Some user papers had no printed score; points were weighted using question-type defaults.",
            })}
          </span>
        </div>
      ) : null}

      {officialEvidence.length > 0 ? (
        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
            <FileCheck2
              size={13}
              className="text-[var(--primary)]"
              aria-hidden="true"
            />
            <span>
              {t("examHeatmap.provenance.officialHeading", {
                count: officialEvidence.length,
                defaultValue: "Official 5-Year Exam Evidence ({{count}})",
              })}
            </span>
          </div>
          <ul className="space-y-1">
            {officialEvidence.map((ev) => (
              <li
                key={ev.evidence_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] tabular-nums"
              >
                <span className="font-medium text-[var(--foreground)]">
                  {t("examHeatmap.provenance.officialEntryLabel", {
                    year: ev.exam_year,
                    qno: ev.question_no,
                    qtype: ev.question_type,
                    defaultValue: "{{year}} · Q{{qno}} ({{qtype}})",
                  })}
                </span>
                <span className="text-[var(--muted-foreground)]">
                  {t("examHeatmap.provenance.pointsValue", {
                    points: ev.points,
                    defaultValue: "{{points}} pts",
                  })}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {userEvidence.length > 0 ? (
        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
            <BookOpen
              size={13}
              className="text-[var(--primary)]"
              aria-hidden="true"
            />
            <span>
              {t("examHeatmap.provenance.userHeading", {
                count: userEvidence.length,
                defaultValue: "Uploaded Paper Evidence ({{count}})",
              })}
            </span>
          </div>
          <ul className="space-y-1.5">
            {userEvidence.map((ev) => (
              <li
                key={ev.evidence_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-2 text-[12.5px]"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="truncate font-medium text-[var(--foreground)]">
                    {ev.filename}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                    <span>
                      {t("examHeatmap.provenance.userEntryMeta", {
                        year: ev.exam_year,
                        qno: ev.question_no,
                        page: ev.page_1based,
                        points: ev.points,
                        defaultValue:
                          "{{year}} · Q{{qno}} · p.{{page}} · {{points}} pts",
                      })}
                    </span>
                    {ev.points_source === "inferred_default" ? (
                      <span className="rounded bg-[var(--warning-surface)] px-1.5 py-0.5 text-[12px] text-[var(--warning-foreground)]">
                        {t("examHeatmap.provenance.inferredTag", {
                          defaultValue: "Default weight",
                        })}
                      </span>
                    ) : null}
                    {ev.ocr_review_required ? (
                      <span
                        data-testid={`exam-provenance-ocr-badge-${ev.evidence_id}`}
                        className="rounded border border-[var(--warning)] bg-[var(--warning-surface)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--warning-foreground)]"
                      >
                        {t("examHeatmap.provenance.ocrReviewBadge", {
                          defaultValue: "OCR review needed",
                        })}
                      </span>
                    ) : null}
                    {ev.verified_by_user ? (
                      <span className="rounded bg-[var(--success-surface)] px-1.5 py-0.5 text-[12px] text-[var(--success-foreground)]">
                        {t("examHeatmap.provenance.verifiedTag", {
                          defaultValue: "Verified",
                        })}
                      </span>
                    ) : null}
                  </div>
                </div>
                <button
                  type="button"
                  data-testid={`exam-provenance-jump-${ev.evidence_id}`}
                  onClick={() => handleJump(ev.pdf_anchor)}
                  className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                >
                  <ExternalLink size={12} aria-hidden="true" />
                  <span>
                    {t("examHeatmap.provenance.jumpToPdfBtn", {
                      page: ev.page_1based,
                      defaultValue: "Open p.{{page}}",
                    })}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {officialEvidence.length === 0 && userEvidence.length === 0 ? (
        <div className="space-y-2.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3.5 py-3.5 text-center">
          <p className="text-[13px] font-medium text-[var(--foreground)]">
            {t("examHeatmap.provenance.empty", {
              defaultValue: "No exam provenance records found for this concept.",
            })}
          </p>
          <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {t("examHeatmap.provenance.emptyHint", {
              defaultValue:
                "Exam provenance links each concept to exact years, question numbers, and original PDF pages from past exam papers. Import past papers to unlock one-click jumps to original questions.",
            })}
          </p>
          {onOpenSetManager ? (
            <div className="pt-0.5">
              <button
                type="button"
                data-testid="exam-provenance-import-btn"
                onClick={onOpenSetManager}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <Upload size={12} aria-hidden="true" />
                <span>
                  {t("examHeatmap.provenance.importPapersBtn", {
                    defaultValue: "Import / Manage Exam Papers",
                  })}
                </span>
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );

  if (modal && typeof document !== "undefined") {
    return createPortal(
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("examHeatmap.provenance.dialogAria", {
          defaultValue: "Exam evidence provenance",
        })}
        data-testid="exam-provenance-modal-backdrop"
        onClick={(event) => {
          if (event.target === event.currentTarget) onClose();
        }}
        className="fixed inset-0 z-[70] flex items-center justify-center bg-black/35 p-4"
      >
        {card}
      </div>,
      document.body,
    );
  }

  return card;
}
