"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Download,
  Flame,
  FolderCog,
  Inbox,
  Info,
  Loader2,
  ScanLine,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  downloadExamSetCsv,
  listExamPaperSets,
  type ExamHeatLevel,
  type ExamOverlayMode,
  type ExamOverlayResponse,
  type ExamPaperSetSummary,
  type KaoyanTrack,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";

export interface ExamHeatmapToggleProps {
  enabled: boolean;
  onToggle: (enabled: boolean) => void;
  mode: ExamOverlayMode;
  onModeChange: (mode: ExamOverlayMode) => void;
  track: KaoyanTrack;
  onTrackChange: (track: KaoyanTrack) => void;
  subjectId: string;
  workspaceId?: string;
  selectedSetId: string | null;
  onSetChange: (setId: string | null) => void;
  overlay: ExamOverlayResponse | null;
  loading?: boolean;
  onOpenM0Drawer?: () => void;
  onOpenInbox?: (setId: string, setName?: string) => void;
  onOpenSetManager?: () => void;
  controlsOnly?: boolean;
  hideTrack?: boolean;
}

export function heatLevelStyle(level: number): {
  bg: string;
  fg: string;
  border: string;
} {
  switch (level) {
    case 4:
      return {
        bg: "var(--primary)",
        fg: "var(--primary-foreground)",
        border: "var(--primary)",
      };
    case 3:
      return {
        bg: "var(--accent)",
        fg: "var(--accent-foreground)",
        border: "var(--primary)",
      };
    case 2:
      return {
        bg: "var(--warning-surface)",
        fg: "var(--warning-foreground)",
        border: "var(--warning)",
      };
    case 1:
      return {
        bg: "var(--secondary)",
        fg: "var(--foreground-secondary)",
        border: "var(--border)",
      };
    case 0:
    default:
      return {
        bg: "var(--muted)",
        fg: "var(--muted-foreground)",
        border: "var(--border)",
      };
  }
}

const HEAT_LEVELS: readonly ExamHeatLevel[] = [0, 1, 2, 3, 4];
const MODES: readonly ExamOverlayMode[] = [
  "official_only",
  "user_set_only",
  "blended",
];
const TRACKS: readonly KaoyanTrack[] = ["M1", "M2", "M3"];

export function ExamHeatmapToggle({
  enabled,
  onToggle,
  mode,
  onModeChange,
  track,
  onTrackChange,
  subjectId,
  workspaceId,
  selectedSetId,
  onSetChange,
  overlay,
  loading = false,
  onOpenM0Drawer,
  onOpenInbox,
  onOpenSetManager,
  controlsOnly = false,
  hideTrack = false,
}: ExamHeatmapToggleProps) {
  const { t } = useTranslation();
  const [sets, setSets] = useState<ExamPaperSetSummary[]>([]);
  const [exportingCsv, setExportingCsv] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    void listExamPaperSets(
      { scope_kind: "atlas_subject", scope_id: subjectId },
      workspaceId,
    )
      .then((res) => {
        if (!alive) return;
        const list = res.sets ?? [];
        setSets(list);
        if (!selectedSetId && list.length > 0 && mode !== "official_only") {
          onSetChange(list[0].set_id);
        }
      })
      .catch(() => {
        if (alive) setSets([]);
      });
    return () => {
      alive = false;
    };
  }, [enabled, mode, onSetChange, selectedSetId, subjectId, workspaceId]);

  const modeLabel = (m: ExamOverlayMode) => {
    switch (m) {
      case "official_only":
        return t("examHeatmap.mode.official_only", {
          defaultValue: "5-Yr Official",
        });
      case "user_set_only":
        return t("examHeatmap.mode.user_set_only", {
          defaultValue: "My Papers",
        });
      case "blended":
        return t("examHeatmap.mode.blended", {
          defaultValue: "Blended",
        });
    }
  };

  const selectedSet = sets.find((s) => s.set_id === selectedSetId) ?? null;
  const inboxCount =
    overlay?.user_set_meta?.unmapped_inbox_count ??
    selectedSet?.unmapped_inbox_count ??
    0;
  const guardrails = overlay?.guardrails ?? null;

  const handleExportCsv = async () => {
    if (!selectedSetId || exportingCsv) return;
    setExportingCsv(true);
    setExportError(null);
    try {
      await downloadExamSetCsv(
        selectedSetId,
        workspaceId,
        overlay?.user_set_meta?.name ?? selectedSet?.name,
      );
    } catch {
      setExportError(
        t("examHeatmap.exportCsvError", {
          defaultValue: "Failed to export exam CSV. Please try again.",
        }),
      );
    } finally {
      setExportingCsv(false);
    }
  };

  if (controlsOnly && !enabled) {
    return null;
  }

  return (
    <div
      data-testid="exam-heatmap-toggle-bar"
      className="flex flex-col gap-2"
    >
      {!controlsOnly ? (
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="exam-heatmap-toggle-btn"
          aria-pressed={enabled}
          onClick={() => onToggle(!enabled)}
          className={`inline-flex min-h-9 items-center gap-1.5 rounded-xl border px-3 py-1.5 text-[12.5px] font-medium transition-colors ${
            enabled
              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
              : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
          }`}
        >
          {loading ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : (
            <Flame
              size={14}
              className={enabled ? "text-[var(--primary)]" : ""}
              aria-hidden="true"
            />
          )}
          <span>
            {t("examHeatmap.toggle.label", {
              defaultValue: "Exam Heatmap",
            })}
          </span>
        </button>

        {onOpenM0Drawer ? (
          <button
            type="button"
            data-testid="exam-heatmap-m0-btn"
            onClick={onOpenM0Drawer}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)]"
          >
            <Sparkles
              size={13}
              className="text-[var(--primary)]"
              aria-hidden="true"
            />
            <span>
              {t("examHeatmap.m0.quickBtn", {
                defaultValue: "基础补漏",
              })}
            </span>
          </button>
        ) : null}
      </div>
      ) : null}

      {enabled ? (
        <div
          data-testid="exam-heatmap-controls-strip"
          className="flex flex-col gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2.5 text-[12.5px]"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <div
                role="group"
                aria-label={t("examHeatmap.toggle.modeGroupAria", {
                  defaultValue: "Exam source mode",
                })}
                className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--card)] p-0.5"
              >
                {MODES.map((m) => (
                  <button
                    key={m}
                    type="button"
                    data-testid={`exam-heatmap-mode-${m}`}
                    aria-pressed={mode === m}
                    onClick={() => onModeChange(m)}
                    className={`rounded-md px-2.5 py-1 text-[12px] font-medium transition-colors ${
                      mode === m
                        ? "bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    {modeLabel(m)}
                  </button>
                ))}
              </div>

              {!hideTrack && <div
                role="group"
                aria-label={t("examHeatmap.toggle.trackGroupAria", {
                  defaultValue: "Exam track",
                })}
                className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--card)] p-0.5"
              >
                {TRACKS.map((tr) => (
                  <button
                    key={tr}
                    type="button"
                    data-testid={`exam-heatmap-track-${tr}`}
                    aria-pressed={track === tr}
                    onClick={() => onTrackChange(tr)}
                    className={`rounded-md px-2 py-1 text-[12px] font-medium tabular-nums transition-colors ${
                      track === tr
                        ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    {tr}
                  </button>
                ))}
              </div>}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {mode !== "official_only" ? (
                <>
                  <select
                    value={selectedSetId ?? ""}
                    onChange={(e) =>
                      onSetChange(e.target.value ? e.target.value : null)
                    }
                    aria-label={t("examHeatmap.toggle.selectSetAria", {
                      defaultValue: "Select exam paper set",
                    })}
                    data-testid="exam-heatmap-set-select"
                    className="h-8 max-w-[200px] rounded-lg border border-[var(--input)] bg-[var(--card)] px-2 text-[12px] text-[var(--foreground)]"
                  >
                    <option value="">
                      {t("examHeatmap.toggle.noSetOption", {
                        defaultValue: "Select paper set...",
                      })}
                    </option>
                    {sets.map((s) => (
                      <option key={s.set_id} value={s.set_id}>
                        {s.name}
                      </option>
                    ))}
                  </select>

                  {selectedSetId && onOpenInbox ? (
                    <button
                      type="button"
                      data-testid="exam-heatmap-open-inbox-btn"
                      onClick={() =>
                        onOpenInbox(
                          selectedSetId,
                          overlay?.user_set_meta?.name ?? selectedSet?.name,
                        )
                      }
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12px] font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
                    >
                      <Inbox size={12} aria-hidden="true" />
                      <span>
                        {t("examHeatmap.sets.inboxBtn", {
                          count: inboxCount,
                          defaultValue: "Inbox ({{count}})",
                        })}
                      </span>
                    </button>
                  ) : null}

                  {selectedSetId ? (
                    <button
                      type="button"
                      data-testid="exam-heatmap-export-csv-btn"
                      disabled={exportingCsv}
                      onClick={() => void handleExportCsv()}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
                    >
                      {exportingCsv ? (
                        <Loader2
                          size={12}
                          className="animate-spin"
                          aria-hidden="true"
                        />
                      ) : (
                        <Download size={12} aria-hidden="true" />
                      )}
                      <span>
                        {t("examHeatmap.exportCsvBtn", {
                          defaultValue: "Export Exam CSV",
                        })}
                      </span>
                    </button>
                  ) : null}

                  {onOpenSetManager ? (
                    <button
                      type="button"
                      data-testid="exam-heatmap-manage-sets-btn"
                      onClick={onOpenSetManager}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12px] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                    >
                      <FolderCog size={12} aria-hidden="true" />
                      <span>
                        {t("examHeatmap.sets.manageShortBtn", {
                          defaultValue: "Manage Sets",
                        })}
                      </span>
                    </button>
                  ) : null}
                </>
              ) : null}

              <div
                data-testid="exam-heatmap-legend"
                className="flex items-center gap-1 text-[12px]"
              >
                <span className="text-[var(--muted-foreground)]">
                  {t("examHeatmap.toggle.heatLegendLabel", {
                    defaultValue: "Heat:",
                  })}
                </span>
                {HEAT_LEVELS.map((lvl) => {
                  const style = heatLevelStyle(lvl);
                  return (
                    <span
                      key={lvl}
                      data-testid={`heat-legend-chip-${lvl}`}
                      className="inline-flex h-5 min-w-5 items-center justify-center rounded border px-1 text-[12px] font-medium tabular-nums"
                      style={{
                        backgroundColor: style.bg,
                        color: style.fg,
                        borderColor: style.border,
                      }}
                    >
                      {lvl}
                    </span>
                  );
                })}
              </div>
            </div>
          </div>

          {exportError ? (
            <div
              role="alert"
              data-testid="exam-heatmap-export-csv-error"
              className="flex items-start gap-1.5 rounded-lg border border-[var(--destructive)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12px] text-[var(--destructive)]"
            >
              <AlertTriangle
                size={13}
                className="mt-0.5 shrink-0"
                aria-hidden="true"
              />
              <span>{exportError}</span>
            </div>
          ) : null}

          {guardrails?.small_sample_warning ? (
            <div
              data-testid="exam-heatmap-small-sample-banner"
              className="flex items-start gap-1.5 rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12px] text-[var(--warning-foreground)]"
            >
              <AlertTriangle
                size={13}
                className="mt-0.5 shrink-0"
                aria-hidden="true"
              />
              <span>
                {(guardrails.paper_count ?? 0) >= 3 &&
                (guardrails.year_count ?? 0) < 3
                  ? t("examHeatmap.guardrail.smallSampleYears", {
                      count: guardrails.paper_count ?? 0,
                      years: guardrails.year_count ?? 0,
                      defaultValue:
                        "{{count}} past papers cover only {{years}} distinct year(s) (< 3 years) — still prone to single-year overfitting. Add 3–5 years of cross-year exams or reference teacher slides.",
                    })
                  : t("examHeatmap.guardrail.smallSample", {
                      count: guardrails.paper_count ?? 0,
                      defaultValue:
                        "Only {{count}} past paper(s) analyzed — high risk of small-sample overfitting. Add 3–5 years of past exams or anchor to teacher slides.",
                    })}
              </span>
            </div>
          ) : null}

          {guardrails?.ocr_review_required ? (
            <div
              data-testid="exam-heatmap-ocr-review-banner"
              className="flex items-start gap-1.5 rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12px] text-[var(--warning-foreground)]"
            >
              <ScanLine
                size={13}
                className="mt-0.5 shrink-0"
                aria-hidden="true"
              />
              <span>
                {t("examHeatmap.guardrail.ocrReview", {
                  count:
                    guardrails.ocr_question_count ??
                    guardrails.ocr_needed_pages ??
                    0,
                  defaultValue:
                    "Includes scanned/OCR items ({{count}}) — manually verify integrals, matrices, and circuit formulas against the original paper.",
                })}
              </span>
            </div>
          ) : null}

          {guardrails?.preserve_derivations ? (
            <div
              data-testid="exam-heatmap-derivation-guardrail-banner"
              className="flex items-start gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--accent)] px-2.5 py-1.5 text-[12px] text-[var(--accent-foreground)]"
            >
              <ShieldCheck
                size={13}
                className="mt-0.5 shrink-0 text-[var(--primary)]"
                aria-hidden="true"
              />
              <span>
                {t("examHeatmap.guardrail.preserveDerivations", {
                  defaultValue:
                    "Kaoyan/competition derivation guardrail active — action chains preserve full theorem proofs and low-frequency variants; boundary preconditions are mandatory.",
                })}
              </span>
            </div>
          ) : null}

          {overlay?.user_set_meta?.inferred_default_points_notice ? (
            <div className="flex items-center gap-1.5 rounded-lg bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12px] text-[var(--warning-foreground)]">
              <Info size={13} className="shrink-0" aria-hidden="true" />
              <span>
                {t("examHeatmap.provenance.inferredDefaultNotice", {
                  defaultValue:
                    "Some user papers had no printed score; points were weighted using question-type defaults.",
                })}
              </span>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
