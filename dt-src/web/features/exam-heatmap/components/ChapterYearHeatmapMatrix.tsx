"use client";

import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { ExamOverlayResponse } from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { Tooltip } from "@/shared/ui/Tooltip";

export interface ChapterYearHeatmapMatrixProps {
  overlay: ExamOverlayResponse;
  selectedUnitId: string | null;
  selectedYear: number | null;
  onSelectUnit: (unitId: string) => void;
  onSelectCell: (unitId: string, year: number) => void;
}

export type HeatScoreBucket = 0 | 1 | 2 | 3 | 4;

export function fallbackUnitIdFromKc(kcId: string): string {
  const parts = kcId.split(".");
  return parts.length >= 2 ? `${parts[0]}.${parts[1]}` : kcId;
}

export function heatBucketFromScore(score: number): HeatScoreBucket {
  if (score <= 0) return 0;
  if (score < 6) return 1;
  if (score < 12) return 2;
  if (score < 20) return 3;
  return 4;
}

export function heatBucketStyle(bucket: HeatScoreBucket): {
  backgroundColor: string;
  color: string;
} {
  switch (bucket) {
    case 4:
      return {
        backgroundColor: "var(--primary)",
        color: "var(--primary-foreground)",
      };
    case 3:
      return {
        backgroundColor: "color-mix(in srgb, var(--primary) 50%, var(--card))",
        color: "var(--foreground)",
      };
    case 2:
      return {
        backgroundColor: "color-mix(in srgb, var(--primary) 28%, var(--card))",
        color: "var(--foreground)",
      };
    case 1:
      return {
        backgroundColor: "color-mix(in srgb, var(--primary) 12%, var(--card))",
        color: "var(--foreground)",
      };
    case 0:
    default:
      return {
        backgroundColor: "var(--background)",
        color: "var(--muted-foreground)",
      };
  }
}

export function formatScoreValue(score: number): string {
  if (score <= 0) return "—";
  const rounded = Math.round(score * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

interface UnitYearRow {
  unitId: string;
  unitName: string;
  avgMasteryPct: number;
  totalScore: number;
  yearScores: Record<number, number>;
  yearCounts: Record<number, number>;
}

export function ChapterYearHeatmapMatrix({
  overlay,
  selectedUnitId,
  selectedYear,
  onSelectUnit,
  onSelectCell,
}: ChapterYearHeatmapMatrixProps) {
  const { t } = useTranslation();

  const { years, rows } = useMemo(() => {
    const yearSet = new Set<number>();
    const rawWindow = overlay.official_pack_meta?.year_window;
    if (Array.isArray(rawWindow) && rawWindow.length === 2) {
      const start = Math.trunc(Number(rawWindow[0]));
      const end = Math.trunc(Number(rawWindow[1]));
      if (
        Number.isInteger(start) &&
        Number.isInteger(end) &&
        start > 0 &&
        end >= start &&
        end - start <= 20
      ) {
        for (let y = start; y <= end; y += 1) {
          yearSet.add(y);
        }
      }
    } else if (Array.isArray(rawWindow)) {
      for (const rawY of rawWindow) {
        const y = Math.trunc(Number(rawY));
        if (Number.isInteger(y) && y > 0) yearSet.add(y);
      }
    }

    const unitAcc = new Map<
      string,
      {
        kcCount: number;
        masterySum: number;
        evidenceScoreSum: number;
        yearScores: Record<number, number>;
        yearCounts: Record<number, number>;
      }
    >();

    const ensureUnit = (uid: string) => {
      let entry = unitAcc.get(uid);
      if (!entry) {
        entry = {
          kcCount: 0,
          masterySum: 0,
          evidenceScoreSum: 0,
          yearScores: {},
          yearCounts: {},
        };
        unitAcc.set(uid, entry);
      }
      return entry;
    };

    for (const uid of Object.keys(overlay.unit_heat ?? {})) {
      ensureUnit(uid);
    }

    for (const kc of Object.values(overlay.kc_heat ?? {})) {
      const uid = kc.unit_id || fallbackUnitIdFromKc(kc.kc_id);
      const acc = ensureUnit(uid);
      acc.kcCount += 1;
      acc.masterySum += Number(kc.honest_mastery || 0);

      for (const ev of kc.official_evidence ?? []) {
        const y = Math.trunc(Number(ev.exam_year));
        const pts = Number(ev.points || 0);
        if (Number.isInteger(y) && y > 0) {
          yearSet.add(y);
          acc.yearScores[y] = (acc.yearScores[y] ?? 0) + pts;
          acc.yearCounts[y] = (acc.yearCounts[y] ?? 0) + 1;
        }
        acc.evidenceScoreSum += pts;
      }

      for (const ev of kc.user_evidence ?? []) {
        const y = Math.trunc(Number(ev.exam_year));
        const pts = Number(ev.points || 0);
        if (Number.isInteger(y) && y > 0) {
          yearSet.add(y);
          acc.yearScores[y] = (acc.yearScores[y] ?? 0) + pts;
          acc.yearCounts[y] = (acc.yearCounts[y] ?? 0) + 1;
        }
        acc.evidenceScoreSum += pts;
      }
    }

    const sortedYears = [...yearSet].sort((a, b) => a - b);
    const builtRows: UnitYearRow[] = [...unitAcc.entries()]
      .sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }))
      .map(([unitId, acc]) => {
        const unitMeta = overlay.unit_heat?.[unitId];
        const unitName = unitMeta?.unit_name_zh || unitId;
        const avgMasteryPct =
          acc.kcCount > 0
            ? Math.round((acc.masterySum / acc.kcCount) * 100)
            : 0;
        const fallbackScore = Number(unitMeta?.total_score_5yr || 0);
        const totalScore =
          acc.evidenceScoreSum > 0 ? acc.evidenceScoreSum : fallbackScore;
        return {
          unitId,
          unitName,
          avgMasteryPct,
          totalScore,
          yearScores: acc.yearScores,
          yearCounts: acc.yearCounts,
        };
      });

    return { years: sortedYears, rows: builtRows };
  }, [overlay]);

  const totalColHeader =
    years.length === 5 || years.length === 0
      ? t("examHeatmap.matrix.fiveYrTotalCol", { defaultValue: "5-Yr Total" })
      : t("examHeatmap.matrix.totalScoreCol", { defaultValue: "Total" });

  return (
    <div
      data-testid="chapter-year-heatmap-matrix"
      className="flex min-w-0 flex-col gap-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
    >
      <div className="space-y-0.5">
        <h4 className="font-serif text-[14px] font-semibold text-[var(--foreground)]">
          {t("examHeatmap.matrix.heatmapTitle", {
            defaultValue: "Chapter × Year Score Heatmap",
          })}
        </h4>
        <p className="text-[12px] text-[var(--muted-foreground)]">
          {t("examHeatmap.matrix.heatmapSubtitle", {
            defaultValue:
              "Click a chapter or score cell to filter priority concepts below.",
          })}
        </p>
      </div>

      {rows.length === 0 ? (
        <p className="py-8 text-center text-[12.5px] text-[var(--muted-foreground)]">
          {t("examHeatmap.matrix.noChapterRows", {
            defaultValue: "No chapter score data available for this source.",
          })}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full table-fixed border-collapse text-left text-[12px]">
            <thead>
              <tr className="border-b border-[var(--border)] text-[12px] font-medium text-[var(--muted-foreground)]">
                <th className="w-[34%] min-w-[112px] py-2 pr-2 font-medium">
                  {t("examHeatmap.matrix.chapterCol", {
                    defaultValue: "Chapter",
                  })}
                </th>
                {years.map((year) => (
                  <th
                    key={year}
                    className="w-[44px] px-0.5 py-2 text-center font-medium tabular-nums"
                  >
                    {year}
                  </th>
                ))}
                <th className="w-[54px] whitespace-nowrap py-2 pl-1.5 text-right font-medium tabular-nums">
                  {totalColHeader}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {rows.map((row) => {
                const isUnitActive =
                  selectedUnitId === row.unitId && selectedYear === null;
                const isUnitFiltered = selectedUnitId === row.unitId;
                return (
                  <tr
                    key={row.unitId}
                    style={
                      isUnitFiltered
                        ? {
                            backgroundColor:
                              "color-mix(in srgb, var(--primary) 5%, transparent)",
                          }
                        : undefined
                    }
                  >
                    <td className="py-1.5 pr-2 align-middle">
                      <Tooltip label={row.unitName} className="block w-full">
                        <button
                          type="button"
                          data-testid={`heatmap-unit-row-${row.unitId}`}
                          aria-pressed={isUnitActive}
                          aria-label={t("examHeatmap.matrix.unitRowAria", {
                            unit: row.unitName,
                            mastery: row.avgMasteryPct,
                            defaultValue:
                              "Filter by {{unit}}, average mastery {{mastery}}%",
                          })}
                          onClick={() => onSelectUnit(row.unitId)}
                          className={`group flex w-full min-w-0 flex-col gap-1 rounded-[var(--dt-radius-sm)] px-1 py-1 text-left transition-[transform,background-color] active:scale-[0.98] ${
                            isUnitActive
                              ? "bg-[var(--accent)] text-[var(--accent-foreground)]"
                              : "text-[var(--foreground)] hover:bg-[var(--card)]"
                          }`}
                        >
                          <span className="block truncate text-[12px] font-medium leading-4">
                            {row.unitName}
                          </span>
                          <span
                            aria-hidden="true"
                            className="block h-[3px] w-full overflow-hidden rounded-full bg-[var(--muted)]"
                          >
                            <span
                              className="block h-full rounded-full bg-[var(--primary)]"
                              style={{ width: `${row.avgMasteryPct}%` }}
                            />
                          </span>
                        </button>
                      </Tooltip>
                    </td>

                    {years.map((year) => {
                      const score = row.yearScores[year] ?? 0;
                      const count = row.yearCounts[year] ?? 0;
                      const bucket = heatBucketFromScore(score);
                      const tone = heatBucketStyle(bucket);
                      const isCellSelected =
                        selectedUnitId === row.unitId && selectedYear === year;
                      const tooltipLabel = t("examHeatmap.matrix.cellTooltip", {
                        unit: row.unitName,
                        year,
                        count,
                        score:
                          score <= 0
                            ? 0
                            : Number.isInteger(score)
                              ? score
                              : Number(score.toFixed(1)),
                        defaultValue:
                          "{{unit}} · {{year}} · {{count}} questions · {{score}} pts",
                      });
                      return (
                        <td key={year} className="px-0.5 py-1 text-center">
                          <Tooltip label={tooltipLabel} className="block w-full">
                            <button
                              type="button"
                              data-testid={`heatmap-cell-${row.unitId}-${year}`}
                              data-heat-bucket={String(bucket)}
                              aria-pressed={isCellSelected}
                              aria-label={tooltipLabel}
                              onClick={() => onSelectCell(row.unitId, year)}
                              style={{
                                backgroundColor: tone.backgroundColor,
                                color: tone.color,
                              }}
                              className={`inline-flex min-h-[30px] w-full items-center justify-center rounded-[var(--dt-radius-sm)] border px-1 text-[12px] font-medium tabular-nums transition-[transform,border-color] active:scale-[0.96] ${
                                isCellSelected
                                  ? "border-[var(--foreground)] ring-1 ring-[var(--foreground)]"
                                  : "border-[var(--border)] hover:border-[var(--primary)]"
                              }`}
                            >
                              {formatScoreValue(score)}
                            </button>
                          </Tooltip>
                        </td>
                      );
                    })}

                    <td className="whitespace-nowrap py-1.5 pl-1.5 text-right align-middle font-semibold tabular-nums text-[var(--foreground)]">
                      {formatScoreValue(row.totalScore)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
