"use client";

import Link from "next/link";
import { ArrowRight, ChevronDown, FileText, PlayCircle, Rocket, Zap } from "lucide-react";
import { useTranslation } from "react-i18next";
import { PedagogyModeSwitch } from "@/components/chat/home/PedagogyModeSwitch";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { ClosedLoopStats, CognitiveHabitLedger } from "@/lib/closed-loop-api";

export interface CockpitClosedLoopBarProps {
  loopStats: ClosedLoopStats | null;
  ledger: CognitiveHabitLedger | null;
  onOpenBootstrap: () => void;
  onOpenCheatsheet: () => void;
}

export function CockpitClosedLoopBar({
  loopStats,
  ledger,
  onOpenBootstrap,
  onOpenCheatsheet,
}: CockpitClosedLoopBarProps) {
  const { t } = useTranslation();
  const dueMistakes = loopStats?.due_mistakes_count ?? 0;
  const verifiedCount = loopStats?.transfer_verified_count ?? 0;
  const roiCount = loopStats?.top_roi_weaknesses?.length ?? 0;
  const hasDiagnostics =
    roiCount > 0 ||
    Boolean(loopStats?.active_blindspot_tags?.length) ||
    Boolean(ledger && (ledger.total_transfer_tested > 0 || ledger.cognitive_habits.length > 0));

  return (
    <div
      data-testid="cockpit-closed-loop-strip"
      className="rounded-2xl border border-border/90 bg-[var(--card)] px-5 py-4 text-xs shadow-[0_8px_28px_-14px_rgba(69,49,31,0.14)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <div className="flex items-center gap-2">
            <span className="inline-flex size-6 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-[var(--primary)]">
              <Zap size={13.5} aria-hidden="true" />
            </span>
            <span className="font-semibold text-[var(--foreground)]">
              {t("closedLoop.cockpitTitle")}
            </span>
          </div>

          <p className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
            <span>{t("closedLoop.cockpitDueMistakesLabel")}</span>{" "}
            <strong className="font-semibold text-[var(--foreground)]">{dueMistakes}</strong>
            <span aria-hidden="true" className="mx-1.5 opacity-45">
              ·
            </span>
            <span>{t("closedLoop.cockpitVerifiedLabel")}</span>{" "}
            <strong className="font-semibold text-[var(--foreground)]">{verifiedCount}</strong>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <PedagogyModeSwitch compact />
          <button
            type="button"
            data-testid="one-stop-bootstrap-btn"
            onClick={onOpenBootstrap}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-xl border border-border bg-secondary/45 px-3 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
          >
            <Rocket size={12.5} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("closedLoop.bootstrapTriggerBtn")}</span>
          </button>
          <Link
            href={scopedUrl(loopStats?.recommended_href || "/learning/practice?autostart=daily")}
            prefetch={false}
            data-testid="cockpit-start-daily-loop"
            className="inline-flex min-h-8 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1 text-[11.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95"
          >
            <PlayCircle size={13} aria-hidden="true" />
            <span>
              {t("closedLoop.cockpitStartDailyLoop", {
                minutes: loopStats?.recommended_minutes ?? 20,
              })}
            </span>
            <ArrowRight size={12} aria-hidden="true" />
          </Link>
        </div>
      </div>

      <details
        data-testid="cockpit-diagnostics-drawer"
        className="dt-reveal-accordion group mt-2 border-t border-border/50 pt-2"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-md py-0.5 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]">
          <span className="inline-flex flex-wrap items-center gap-2">
            <span>{t("closedLoop.cockpitDiagnosticsSummary")}</span>
            {roiCount > 0 && (
              <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[10.5px] font-medium tabular-nums text-[var(--primary)]">
                {t("closedLoop.cockpitDiagnosticsRoiBadge", { count: roiCount })}
              </span>
            )}
          </span>
          <ChevronDown
            size={13.5}
            aria-hidden="true"
            className="shrink-0 transition-transform group-open:rotate-180"
          />
        </summary>

        <div className="mt-2.5 space-y-2.5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-2 text-[var(--muted-foreground)] tabular-nums">
              <span className="rounded-md border border-border bg-secondary/45 px-2 py-0.5">
                {t("closedLoop.cockpitCapturedLabel")}{" "}
                <strong className="font-semibold text-[var(--foreground)]">
                  {loopStats?.captured_micro_checks ?? 0}
                </strong>
              </span>
              {(loopStats?.illusions_caught_count ?? 0) > 0 && (
                <span className="rounded-md border border-border bg-secondary/45 px-2 py-0.5">
                  {t("closedLoop.cockpitIllusionLabel")}{" "}
                  <strong className="font-semibold text-[var(--foreground)]">
                    {loopStats?.illusions_caught_count ?? 0}
                  </strong>
                </span>
              )}
              {(loopStats?.cascaded_saved_count ?? 0) > 0 && (
                <span className="rounded-md border border-border bg-secondary/45 px-2 py-0.5">
                  {t("closedLoop.cockpitCascadedSavedLabel")}{" "}
                  <strong className="font-semibold text-[var(--foreground)]">
                    {loopStats?.cascaded_saved_count ?? 0}
                  </strong>
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="cockpit-cheatsheet-btn"
                onClick={onOpenCheatsheet}
                className="inline-flex min-h-7 items-center gap-1.5 rounded-lg border border-border bg-secondary/40 px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
              >
                <FileText size={12} className="text-[var(--primary)]" aria-hidden="true" />
                <span>{t("closedLoop.cheatsheetBtn")}</span>
              </button>
              <Link
                href={scopedUrl("/learning/mastery")}
                prefetch={false}
                className="inline-flex min-h-7 items-center gap-1 rounded-lg border border-border bg-secondary/40 px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted"
              >
                <span>{t("closedLoop.cockpitActionMastery")}</span>
                <ArrowRight size={11.5} aria-hidden="true" />
              </Link>
            </div>
          </div>

          {loopStats?.top_roi_weaknesses && loopStats.top_roi_weaknesses.length > 0 && (
            <div
              data-testid="top-roi-weaknesses-card"
              className="flex flex-wrap items-center justify-between gap-2 border-t border-border/45 pt-2 text-[11px]"
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-semibold text-[var(--primary)]">
                  {t("closedLoop.roiTopWeaknessesTitle")}
                </span>
                {loopStats.top_roi_weaknesses.map((w, idx) => (
                  <span
                    key={w.kc_id}
                    data-testid={`cockpit-roi-item-${idx + 1}`}
                    className="inline-flex items-center gap-1 rounded-md border border-border bg-secondary/40 px-2 py-0.5 font-medium text-[var(--foreground)] tabular-nums"
                  >
                    <span>
                      {`#${idx + 1} `}
                      <InlineMathText text={w.kc_label} inlineDisplayMath />
                    </span>
                    <span className="text-[10px] text-[var(--muted-foreground)]">
                      {t("closedLoop.roiItemMeta", {
                        mastery: w.mastery_pct,
                        retention: w.retrievability_pct,
                      })}
                    </span>
                  </span>
                ))}
              </div>
              <Link
                href={scopedUrl("/learning/practice?autostart=daily&limit=5")}
                prefetch={false}
                data-testid="top-roi-sweep-btn"
                className="inline-flex items-center gap-1 rounded-full border border-primary/35 bg-primary/10 px-2.5 py-0.5 font-semibold text-[var(--primary)] hover:bg-primary/18"
              >
                <span>{t("closedLoop.roiTenMinSweepBtn")}</span>
                <ArrowRight size={11} aria-hidden="true" />
              </Link>
            </div>
          )}

          {loopStats?.active_blindspot_tags && loopStats.active_blindspot_tags.length > 0 && (
            <div
              data-testid="cockpit-blindspot-radar"
              className="flex flex-wrap items-center gap-1.5 border-t border-border/45 pt-2 text-[11px]"
            >
              <span className="font-medium text-[var(--muted-foreground)]">
                {t("closedLoop.cockpitRadarLabel")}
              </span>
              {loopStats.active_blindspot_tags.map((tag) => (
                <span
                  key={tag}
                  className="rounded-md border border-border bg-secondary/45 px-2 py-0.5 font-medium text-[var(--foreground)]"
                >
                  {tag}
                </span>
              ))}
            </div>
          )}

          {ledger && (ledger.total_transfer_tested > 0 || ledger.cognitive_habits.length > 0) && (
            <div
              data-testid="cockpit-cognitive-ledger"
              className="flex flex-wrap items-center justify-between gap-2 border-t border-border/45 pt-2 text-[11px]"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-[var(--foreground)]">
                  {t("closedLoop.ledgerTitle")}
                </span>
                <span className="text-[var(--muted-foreground)] tabular-nums">
                  {t("closedLoop.ledgerMetrics", {
                    rate:
                      ledger.total_transfer_tested > 0
                        ? `${Math.round(ledger.first_pass_transfer_rate)}%`
                        : t("closedLoop.ledgerInsufficientSamples"),
                    transferN: ledger.total_transfer_tested,
                    verified: ledger.verified_mastered_count ?? ledger.graduated_blindspots_count,
                    delayed:
                      ledger.delayed_retention_rate != null
                        ? `${Math.round(ledger.delayed_retention_rate)}% (n=${ledger.delayed_retention_samples})`
                        : t("closedLoop.ledgerInsufficientSamples"),
                  })}
                </span>
              </div>
              {ledger.cognitive_habits[0] && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[var(--muted-foreground)]">
                    {t("closedLoop.ledgerHabitPrefix")}
                  </span>
                  <span className="rounded-md border border-destructive/30 bg-destructive/10 px-2 py-0.5 font-semibold text-destructive">
                    {ledger.cognitive_habits[0].label} ×{ledger.cognitive_habits[0].count}
                  </span>
                  <span className="text-[var(--muted-foreground)]">
                    {ledger.cognitive_habits[0].prescription}
                  </span>
                </div>
              )}
            </div>
          )}

          {!hasDiagnostics && (
            <p className="text-[11px] text-[var(--muted-foreground)]">
              {t("closedLoop.cockpitDiagnosticsEmpty")}
            </p>
          )}
        </div>
      </details>
    </div>
  );
}
