"use client";

import { useId, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SvgMathTspans } from "@/features/whiteboard/charts/WbChartHeader";
import { SVG_MATH_TEXT_STYLE } from "@/features/whiteboard/lib/exportSvgAsset";
import type { ModuleMasteryRow } from "../transport/review-workbench-api";

export interface DiagnosisRadarChartProps {
  modules: ModuleMasteryRow[];
  selectedModuleId: string | null;
  onSelectModule: (moduleId: string) => void;
}

function pctLabel(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${Math.round(value)}%`
    : "—";
}

function isFinitePct(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function clampPct(value: number | null | undefined): number {
  return isFinitePct(value) ? Math.max(0, Math.min(100, value)) : 0;
}

function truncateLabel(text: string, maxChars = 9): string {
  const chars = Array.from(text.trim());
  if (chars.length <= maxChars) return text.trim();
  return `${chars.slice(0, maxChars - 1).join("")}…`;
}

const SCALE_RINGS = [0.25, 0.5, 0.75, 1] as const;

export function DiagnosisRadarChart({
  modules,
  selectedModuleId,
  onSelectModule,
}: DiagnosisRadarChartProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const titleId = useId();
  const [hoveredModuleId, setHoveredModuleId] = useState<string | null>(null);

  const isColdStart = useMemo(
    () => modules.length > 0 && modules.every((m) => !isFinitePct(m.avg_mastery_pct)),
    [modules],
  );

  const activeModule = useMemo(() => {
    const targetId = hoveredModuleId ?? selectedModuleId;
    if (!targetId) return null;
    return modules.find((m) => m.module_id === targetId) ?? null;
  }, [hoveredModuleId, modules, selectedModuleId]);

  const isBarFallback =
    (modules.length > 0 && modules.length < 3) || modules.length > 8;

  const geometry = useMemo(() => {
    const cx = 220;
    const cy = 148;
    const maxR = 82;
    const labelR = 104;
    const count = modules.length;
    if (count < 3 || count > 8) {
      return { cx, cy, maxR, points: [], polygonPoints: "" };
    }

    const points = modules.map((mod, idx) => {
      const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / count;
      const cos = Math.cos(angle);
      const sin = Math.sin(angle);
      const hasFiniteMastery = isFinitePct(mod.avg_mastery_pct);
      const pct = clampPct(mod.avg_mastery_pct);
      const r = isColdStart
        ? maxR * 0.26
        : !hasFiniteMastery
          ? 5
          : Math.max(5, (pct / 100) * maxR);

      const vx = cx + r * cos;
      const vy = cy + r * sin;
      const ax = cx + maxR * cos;
      const ay = cy + maxR * sin;
      const lx = cx + labelR * cos;
      const ly = cy + labelR * sin;

      const textAnchor: "start" | "middle" | "end" =
        Math.abs(cos) < 0.22 ? "middle" : cos > 0 ? "start" : "end";
      const dominantBaseline: "auto" | "middle" | "hanging" =
        Math.abs(sin) < 0.22 ? "middle" : sin > 0 ? "hanging" : "auto";

      return {
        mod,
        vx,
        vy,
        ax,
        ay,
        lx,
        ly,
        textAnchor,
        dominantBaseline,
      };
    });

    const polygonPoints = points
      .map((p) => `${p.vx.toFixed(1)},${p.vy.toFixed(1)}`)
      .join(" ");

    return { cx, cy, maxR, points, polygonPoints };
  }, [isColdStart, modules]);

  return (
    <div
      data-testid="diagnosis-radar-card"
      className="flex min-w-0 flex-col justify-between rounded-[var(--dt-radius-xl)] border border-border/70 bg-[var(--card)] p-4"
    >
      <div className="mb-3 space-y-1">
        <div className="flex items-baseline justify-between gap-2">
          <h3 className="shrink-0 text-[14px] font-semibold text-[var(--foreground)]">
            {isBarFallback
              ? t("reviewWorkbench.diagnosis.radarFallbackTitle", {
                  defaultValue: "Module Mastery Overview",
                })
              : t("reviewWorkbench.diagnosis.radarTitle", {
                  defaultValue: "Module Mastery Radar",
                })}
          </h3>

          <span className="shrink-0 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {t("reviewWorkbench.diagnosis.radarHintCount", {
              defaultValue: "{{count}} modules",
              count: modules.length,
            })}
          </span>
        </div>

        <div
          data-testid="radar-hover-readout"
          className="h-[19px] min-w-0 truncate text-[12.5px] leading-[19px] tabular-nums text-[var(--muted-foreground)]"
        >
          {activeModule ? (
            <span className="font-medium text-[var(--primary)]">
              <InlineMathText text={activeModule.name} inlineDisplayMath />
              {" · "}
              {t("reviewWorkbench.diagnosis.moduleMasteryCoverage", {
                mastery: pctLabel(activeModule.avg_mastery_pct),
                covered: activeModule.covered_kcs,
                total: activeModule.total_kcs,
                defaultValue: "{{mastery}} mastery · {{covered}}/{{total}} covered",
              })}
            </span>
          ) : (
            <span aria-hidden="true">{"\u00A0"}</span>
          )}
        </div>
      </div>

      {modules.length === 0 ? (
        <div
          data-testid="radar-empty-skeleton"
          className="flex min-h-[220px] items-center justify-center rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] px-4 py-8 text-center text-[13px] text-[var(--muted-foreground)]"
        >
          {t("reviewWorkbench.diagnosis.noModulesYet")}
        </div>
      ) : isBarFallback ? (
        <div
          data-testid="module-bar-fallback"
          className={
            modules.length > 8
              ? "grid max-h-[300px] grid-cols-1 gap-2 overflow-y-auto py-1 sm:grid-cols-2"
              : "space-y-3 py-2"
          }
        >
          {modules.map((mod) => {
            const hasFiniteMastery = isFinitePct(mod.avg_mastery_pct);
            const pct = clampPct(mod.avg_mastery_pct);
            const isSelected = selectedModuleId === mod.module_id;
            const isHovered = hoveredModuleId === mod.module_id;
            return (
              <button
                key={mod.module_id}
                type="button"
                data-testid={`bar-fallback-item-${mod.module_id}`}
                aria-pressed={isSelected}
                onMouseEnter={() => setHoveredModuleId(mod.module_id)}
                onMouseLeave={() => setHoveredModuleId(null)}
                onClick={() => onSelectModule(mod.module_id)}
                className={`w-full rounded-[var(--dt-radius-lg)] border text-left transition-colors duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] ${
                  modules.length > 8 ? "px-3 py-2" : "px-3.5 py-3"
                } ${
                  isSelected || isHovered
                    ? "border-[var(--primary)] bg-[var(--accent)]"
                    : "border-border/70 bg-[var(--background)] hover:border-[var(--primary)]"
                }`}
              >
                {modules.length > 8 ? (
                  <>
                    <div className="mb-1.5 w-full truncate text-left text-[13px] font-medium text-[var(--foreground)]">
                      <InlineMathText text={mod.name} inlineDisplayMath />
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-2 min-w-0 flex-1 overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)]">
                        {hasFiniteMastery ? (
                          <div
                            className="h-full rounded-[var(--dt-radius-full)] bg-[var(--primary)] transition-[width] duration-[var(--dt-duration-medium)] ease-[var(--dt-ease-standard)]"
                            style={{ width: `${Math.max(4, pct)}%` }}
                          />
                        ) : null}
                      </div>
                      <span className="shrink-0 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                        {`${mod.covered_kcs}/${mod.total_kcs}`}
                      </span>
                      <span className="shrink-0 text-[12px] font-semibold tabular-nums text-[var(--primary)]">
                        {pctLabel(mod.avg_mastery_pct)}
                      </span>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="mb-1.5 flex items-center justify-between gap-2 text-[13px]">
                      <span className="min-w-0 truncate font-medium text-[var(--foreground)]">
                        <InlineMathText text={mod.name} inlineDisplayMath />
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums text-[var(--primary)]">
                        {t("reviewWorkbench.diagnosis.moduleMasteryCoverage", {
                          mastery: pctLabel(mod.avg_mastery_pct),
                          covered: mod.covered_kcs,
                          total: mod.total_kcs,
                          defaultValue: "{{mastery}} mastery · {{covered}}/{{total}} covered",
                        })}
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-[var(--dt-radius-full)] bg-[var(--muted)]">
                      {hasFiniteMastery ? (
                        <div
                          className="h-full rounded-[var(--dt-radius-full)] bg-[var(--primary)] transition-[width] duration-[var(--dt-duration-medium)] ease-[var(--dt-ease-standard)]"
                          style={{ width: `${Math.max(4, pct)}%` }}
                        />
                      ) : null}
                    </div>
                  </>
                )}
              </button>
            );
          })}
          {isColdStart ? (
            <p
              data-testid="radar-cold-start-prompt"
              className="pt-1 text-center text-[12.5px] leading-5 text-[var(--muted-foreground)]"
            >
              {t("reviewWorkbench.diagnosis.radarColdStartPrompt", {
                defaultValue:
                  "Complete your first practice or placement check to light up your skill profile",
              })}
            </p>
          ) : null}
        </div>
      ) : (
        <div className="relative flex items-center justify-center">
          <svg
            role="img"
            aria-labelledby={titleId}
            data-testid="module-mastery-radar-svg"
            viewBox="0 0 440 296"
            className="block h-auto w-full max-w-[440px] select-none"
          >
            <title id={titleId}>
              {t("reviewWorkbench.diagnosis.radarTitle", {
                defaultValue: "Module Mastery Radar",
              })}
            </title>

            {SCALE_RINGS.map((frac) => (
              <g key={frac}>
                <circle
                  cx={geometry.cx}
                  cy={geometry.cy}
                  r={geometry.maxR * frac}
                  fill="none"
                  stroke="var(--border)"
                  strokeOpacity={frac === 1 ? 0.95 : 0.7}
                  strokeWidth={1}
                  strokeDasharray={frac === 1 ? undefined : "3 3"}
                />
                <text
                  x={geometry.cx + (frac === 1 ? 14 : 10)}
                  y={geometry.cy - geometry.maxR * frac - (frac === 1 ? 6 : 4)}
                  dominantBaseline="auto"
                  fontSize={10}
                  style={SVG_MATH_TEXT_STYLE}
                  fill="var(--muted-foreground)"
                >
                  {`${Math.round(frac * 100)}%`}
                </text>
              </g>
            ))}

            {geometry.points.map((pt) => (
              <line
                key={`axis:${pt.mod.module_id}`}
                x1={geometry.cx}
                y1={geometry.cy}
                x2={pt.ax}
                y2={pt.ay}
                stroke="var(--border)"
                strokeOpacity={0.75}
                strokeWidth={1}
              />
            ))}

            {isColdStart ? (
              <circle
                data-testid="radar-cold-start-ring"
                cx={geometry.cx}
                cy={geometry.cy}
                r={geometry.maxR * 0.26}
                fill="var(--primary)"
                fillOpacity={0.05}
                stroke="var(--border)"
                strokeWidth={1.5}
                strokeDasharray="4 4"
              />
            ) : (
              <polygon
                data-testid="radar-mastery-polygon"
                points={geometry.polygonPoints}
                fill="var(--primary)"
                fillOpacity={0.18}
                stroke="var(--primary)"
                strokeWidth={2}
                strokeLinejoin="round"
                className="transition-opacity duration-[var(--dt-duration-medium)] ease-[var(--dt-ease-standard)]"
              />
            )}

            {geometry.points.map((pt) => {
              const isSelected = selectedModuleId === pt.mod.module_id;
              const isHovered = hoveredModuleId === pt.mod.module_id;
              const active = isSelected || isHovered;
              const plainModName = stripMathDelimitersToPlainText(pt.mod.name);
              return (
                <g key={pt.mod.module_id}>
                  <g
                    role="button"
                    tabIndex={0}
                    data-testid={`radar-vertex-${pt.mod.module_id}`}
                    aria-pressed={isSelected}
                    aria-label={t("reviewWorkbench.diagnosis.radarVertexAria", {
                      defaultValue:
                        "{{name}}: {{mastery}} mastery, {{covered}} of {{total}} concepts covered",
                      name: plainModName,
                      mastery: pctLabel(pt.mod.avg_mastery_pct),
                      covered: pt.mod.covered_kcs,
                      total: pt.mod.total_kcs,
                    })}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredModuleId(pt.mod.module_id)}
                    onMouseLeave={() => setHoveredModuleId(null)}
                    onFocus={() => setHoveredModuleId(pt.mod.module_id)}
                    onBlur={() => setHoveredModuleId(null)}
                    onClick={() => onSelectModule(pt.mod.module_id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelectModule(pt.mod.module_id);
                      }
                    }}
                  >
                    <title>{`${plainModName}: ${pctLabel(pt.mod.avg_mastery_pct)}`}</title>
                    <circle cx={pt.vx} cy={pt.vy} r={14} fill="transparent" />
                    {active ? (
                      <circle
                        cx={pt.vx}
                        cy={pt.vy}
                        r={8.5}
                        fill="var(--primary)"
                        fillOpacity={0.18}
                      />
                    ) : null}
                    <circle
                      cx={pt.vx}
                      cy={pt.vy}
                      r={active ? 5.5 : isColdStart ? 3.5 : 4.25}
                      fill={
                        active
                          ? "var(--primary)"
                          : isColdStart
                            ? "var(--muted)"
                            : "var(--card)"
                      }
                      stroke={isColdStart && !active ? "var(--muted-foreground)" : "var(--primary)"}
                      strokeWidth={isColdStart && !active ? 1.5 : 2}
                    />
                  </g>

                  <text
                    x={pt.lx}
                    y={pt.ly}
                    textAnchor={pt.textAnchor}
                    dominantBaseline={pt.dominantBaseline}
                    fontSize={11}
                    fontWeight={active ? 600 : 500}
                    style={SVG_MATH_TEXT_STYLE}
                    fill={active ? "var(--primary)" : "var(--muted-foreground)"}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredModuleId(pt.mod.module_id)}
                    onMouseLeave={() => setHoveredModuleId(null)}
                    onClick={() => onSelectModule(pt.mod.module_id)}
                  >
                    <title>{plainModName}</title>
                    <SvgMathTspans text={truncateLabel(plainModName)} />
                  </text>
                </g>
              );
            })}
          </svg>

          {isColdStart ? (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-10">
              <p
                data-testid="radar-cold-start-prompt"
                className="max-w-[210px] rounded-[var(--dt-radius-md)] border border-border/70 bg-card/95 px-3 py-1.5 text-center text-[12.5px] leading-5 text-[var(--muted-foreground)]"
              >
                {t("reviewWorkbench.diagnosis.radarColdStartPrompt", {
                  defaultValue:
                    "Complete your first practice or placement check to light up your skill profile",
                })}
              </p>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
