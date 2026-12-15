"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  FileUp,
  Loader2,
  PackagePlus,
  Trash2,
  Wind,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { recordBetaEvent, type BetaEventMeta } from "@/lib/beta-telemetry";
import {
  getRetentionContract,
  installCuratedPack,
  listCuratedPacks,
  removeCuratedPack,
  setRetentionMaintenanceMode,
  smoothOverdueBacklog,
  type CuratedStarterPackItem,
  type MaintenanceMode,
  type RetentionContractStatus,
} from "@/lib/practice-export-api";

export interface CuratedPacksAndRetentionStripProps {
  workspaceId?: string;
  revision?: number;
  totalCards?: number;
  dueCount?: number;
  hideBacklogRescue?: boolean;
  onStartQuickContract: (limit: number) => void;
  onOpenAnkiImport: () => void;
  onChanged: (notice: string) => void;
}

/**
 * R79 Batch 79.2 & 79.3 — D30 Retention Engine Strip:
 * 1. Today's 5-Minute Minimum Streak Contract (5 cards keeps momentum alive)
 * 2. Anti-Backlog Bankruptcy Rescue (spreads overdue backlog over 3 or 5 days without amputating FSRS stability)
 * 3. Zero-Ops Curated Public Starter Packs (5 bilingual packs + remote static JSON) & 1-Click Anki .apkg Migration
 */
export function CuratedPacksAndRetentionStrip({
  workspaceId,
  revision = 0,
  totalCards = 0,
  dueCount = 0,
  hideBacklogRescue = false,
  onStartQuickContract,
  onOpenAnkiImport,
  onChanged,
}: CuratedPacksAndRetentionStripProps) {
  const { t, i18n } = useTranslation();
  const lang: "en" | "zh" = String(i18n?.language || "zh").toLowerCase().startsWith("zh")
    ? "zh"
    : "en";

  const [contract, setContract] = useState<RetentionContractStatus | null>(null);
  const [packs, setPacks] = useState<CuratedStarterPackItem[]>([]);
  const [smoothing, setSmoothing] = useState<number | null>(null);
  const [maintenanceBusy, setMaintenanceBusy] = useState<MaintenanceMode | null>(null);
  const [packBusy, setPackBusy] = useState<string | null>(null);
  const [banner, setBanner] = useState("");
  const [packsOpenOverride, setPacksOpenOverride] = useState<boolean | null>(null);

  const loadAll = useCallback(async () => {
    const tz =
      typeof Intl !== "undefined"
        ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
        : "Asia/Shanghai";
    const [contractRes, packsRes] = await Promise.allSettled([
      getRetentionContract(5, tz, workspaceId),
      listCuratedPacks(lang, "", workspaceId),
    ]);
    if (contractRes.status === "fulfilled" && contractRes.value) {
      setContract(contractRes.value);
    }
    if (packsRes.status === "fulfilled" && packsRes.value?.packs) {
      setPacks(packsRes.value.packs);
    }
  }, [lang, workspaceId]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      if (!active) return;
      await loadAll();
    };
    void run();
    return () => {
      active = false;
    };
  }, [loadAll, revision]);

  async function handleSmoothBacklog(spreadDays: number) {
    if (smoothing !== null) return;
    setSmoothing(spreadDays);
    setBanner("");
    const tz =
      typeof Intl !== "undefined"
        ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
        : "Asia/Shanghai";
    try {
      const res = await smoothOverdueBacklog(
        { spread_days: spreadDays, keep_today: 15, timezone: tz },
        workspaceId,
      );
      const msg = t("r79.backlogSmoothedNotice", {
        moved: res.rescheduled_count,
        kept: res.kept_today,
        days: res.spread_days,
      });
      setBanner(msg);
      await loadAll();
      onChanged(msg);
    } catch {
      setBanner(t("r79.backlogSmoothFailed"));
    } finally {
      setSmoothing(null);
    }
  }

  async function handleComeback15Restart() {
    if (smoothing !== null) return;
    setSmoothing(15);
    setBanner("");
    const tz =
      typeof Intl !== "undefined"
        ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
        : "Asia/Shanghai";
    try {
      const res = await smoothOverdueBacklog(
        { spread_days: 5, keep_today: 15, timezone: tz },
        workspaceId,
      );
      const msg = t("v129Retention.comebackDone", {
        kept: res.kept_today,
        moved: res.rescheduled_count,
      });
      setBanner(msg);
      await loadAll();
      onChanged(msg);
      onStartQuickContract(15);
    } catch {
      setBanner(t("r79.backlogSmoothFailed"));
    } finally {
      setSmoothing(null);
    }
  }

  async function handleMaintenanceMode(mode: MaintenanceMode) {
    if (maintenanceBusy !== null) return;
    setMaintenanceBusy(mode);
    setBanner("");
    const tz =
      typeof Intl !== "undefined"
        ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai"
        : "Asia/Shanghai";
    try {
      const res = await setRetentionMaintenanceMode({ mode, timezone: tz }, workspaceId);
      const msgKey =
        mode === "post_exam"
          ? "v129Retention.maintenancePostExamDone"
          : mode === "frozen"
            ? "v129Retention.maintenanceFrozenDone"
            : "v129Retention.maintenanceStandardDone";
      const msg = t(msgKey, { count: res.affected_cards });
      setBanner(msg);
      await loadAll();
      onChanged(msg);
    } catch {
      setBanner(t("v129Retention.maintenanceFailed"));
    } finally {
      setMaintenanceBusy(null);
    }
  }

  async function handleInstallPack(packId: string) {
    if (packBusy) return;
    setPackBusy(packId);
    setBanner("");
    try {
      const res = await installCuratedPack(packId, lang, "", workspaceId);
      const safePackId: BetaEventMeta["pack_id"] =
        packId === "calculus_core" ||
        packId === "linear_algebra_eigen" ||
        packId === "probability_traps" ||
        packId === "cs408_os_net" ||
        packId === "humanities_critical_arg"
          ? packId
          : "remote";
      void recordBetaEvent("curated_pack_installed", {
        statusCode: "ok",
        meta: { pack_id: safePackId, surface: "practice", ui_language: lang },
      });
      const msg = t("r79.curatedInstalledNotice", {
        title: res.title,
        count: res.installed_count,
      });
      setBanner(msg);
      await loadAll();
      onChanged(msg);
    } catch {
      void recordBetaEvent("curated_pack_installed", {
        statusCode: "unavailable",
        meta: { surface: "practice", ui_language: lang },
      });
      setBanner(t("r79.curatedActionFailed"));
    } finally {
      setPackBusy(null);
    }
  }

  async function handleRemovePack(packId: string) {
    if (packBusy) return;
    setPackBusy(packId);
    setBanner("");
    try {
      const res = await removeCuratedPack(packId, workspaceId);
      const msg = t("r79.curatedRemovedNotice", { count: res.removed_count });
      setBanner(msg);
      await loadAll();
      onChanged(msg);
    } catch {
      setBanner(t("r79.curatedActionFailed"));
    } finally {
      setPackBusy(null);
    }
  }

  const effectiveTotal = Math.max(totalCards, contract?.total_cards ?? 0);
  const showPacksExpandedByDefault = effectiveTotal === 0;
  const isPacksOpen = packsOpenOverride ?? showPacksExpandedByDefault;

  return (
    <div data-testid="r79-retention-strip" className="space-y-4">
      {banner && (
        <div
          role="status"
          data-testid="r79-retention-status"
          className="rounded-xl border border-emerald-500/25 bg-emerald-500/[0.06] px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300"
        >
          {banner}
        </div>
      )}

      {/* 1. Anti-Backlog Bankruptcy & Comeback 15-Card Guilt-Free Rescue */}
      {!hideBacklogRescue && contract && (contract.backlog_alert || contract.comeback_gap_detected) && (
        <section
          data-testid="r79-backlog-rescue-card"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/35 bg-amber-500/[0.06] px-5 py-3.5 text-xs"
        >
          <div className="flex min-w-0 flex-1 items-start gap-2.5">
            <Wind size={16} className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-400" />
            <div className="min-w-0">
              <p className="font-semibold text-foreground">
                {contract.comeback_gap_detected && !contract.backlog_alert
                  ? t("v129Retention.comebackTitle", {
                      days: contract.days_since_last_review ?? 3,
                      count: contract.overdue_count,
                    })
                  : t("r79.backlogAlertTitle", { count: contract.overdue_count })}
              </p>
              <p className="mt-0.5 text-[11.5px] leading-relaxed text-muted-foreground">
                {contract.comeback_gap_detected && !contract.backlog_alert
                  ? t("v129Retention.comebackSubtitle")
                  : t("r79.backlogAlertSubtitle")}
              </p>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            {contract.comeback_gap_detected ? (
              <button
                type="button"
                data-testid="v129-comeback-15-btn"
                disabled={smoothing !== null}
                onClick={() => void handleComeback15Restart()}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground hover:opacity-95 disabled:opacity-45"
              >
                {smoothing === 15 ? <Loader2 size={12} className="animate-spin motion-reduce:animate-none" /> : null}
                <span>{t("v129Retention.comeback15Btn")}</span>
              </button>
            ) : null}
            <button
              type="button"
              data-testid="r79-smooth-3d-btn"
              disabled={smoothing !== null}
              onClick={() => void handleSmoothBacklog(3)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-amber-600 px-3 text-xs font-semibold text-white hover:opacity-95 disabled:opacity-45"
            >
              {smoothing === 3 ? <Loader2 size={12} className="animate-spin" /> : null}
              <span>{t("r79.smooth3DaysBtn")}</span>
            </button>
            <button
              type="button"
              data-testid="r79-smooth-5d-btn"
              disabled={smoothing !== null}
              onClick={() => void handleSmoothBacklog(5)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-amber-600/40 bg-background px-3 text-xs font-medium text-amber-700 hover:bg-amber-500/10 disabled:opacity-45 dark:text-amber-300"
            >
              {smoothing === 5 ? <Loader2 size={12} className="animate-spin" /> : null}
              <span>{t("r79.smooth5DaysBtn")}</span>
            </button>
          </div>
        </section>
      )}

      {/* 2. Post-Exam Low-Maintenance Mode (90% standard / 75% post-exam / frozen) */}
      {effectiveTotal > 0 && contract && (
        <section
          data-testid="v129-maintenance-mode-bar"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-card px-5 py-3 text-xs"
        >
          <div className="min-w-0">
            <p className="font-semibold text-foreground">{t("v129Retention.maintenanceTitle")}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {contract.maintenance_mode === "frozen"
                ? t("v129Retention.maintenanceFrozenHint", { count: contract.frozen_count ?? 0 })
                : contract.maintenance_mode === "post_exam"
                  ? t("v129Retention.maintenancePostExamHint")
                  : t("v129Retention.maintenanceStandardHint")}
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-1.5" role="group" aria-label={t("v129Retention.maintenanceTitle")}>
            {(
              [
                { mode: "standard" as const, label: t("v129Retention.modeStandard") },
                { mode: "post_exam" as const, label: t("v129Retention.modePostExam") },
                { mode: "frozen" as const, label: t("v129Retention.modeFrozen") },
              ] as const
            ).map((opt) => {
              const active = (contract.maintenance_mode ?? "standard") === opt.mode;
              return (
                <button
                  key={opt.mode}
                  type="button"
                  data-testid={`v129-maintenance-${opt.mode}-btn`}
                  aria-pressed={active}
                  disabled={maintenanceBusy !== null || active}
                  onClick={() => void handleMaintenanceMode(opt.mode)}
                  className={`inline-flex h-7 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition-colors disabled:opacity-60 ${
                    active
                      ? "border-primary/40 bg-primary/10 text-primary"
                      : "border-border bg-background text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {maintenanceBusy === opt.mode ? <Loader2 size={11} className="animate-spin motion-reduce:animate-none" /> : null}
                  <span>{opt.label}</span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* 3. Zero-Ops Curated Starter Packs & 1-Click Anki .apkg Migration */}
      {packs.length > 0 && (
        <details
          data-testid="r79-curated-packs-drawer"
          open={isPacksOpen}
          className="group overflow-hidden rounded-2xl border border-border bg-card"
        >
          <summary
            onClick={(event) => {
              event.preventDefault();
              setPacksOpenOverride(!isPacksOpen);
            }}
            className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3 px-5 py-3.5 text-xs hover:bg-muted/35"
          >
            <div className="flex min-w-0 items-center gap-2">
              <PackagePlus size={15} className="shrink-0 text-primary" aria-hidden="true" />
              <span className="font-semibold text-foreground">{t("r79.curatedHubTitle")}</span>
              <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[10.5px] font-medium text-primary">
                {t("r79.curatedHubBadge", { count: packs.length })}
              </span>
            </div>
            <ChevronDown
              size={15}
              aria-hidden="true"
              className="shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
            />
          </summary>

          <div className="space-y-4 border-t border-border/65 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/25 bg-primary/[0.04] px-4 py-3 text-xs">
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-foreground">{t("r79.ankiMigrateTitle")}</p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {t("r79.ankiMigrateSubtitle")}
                </p>
              </div>
              <button
                type="button"
                data-testid="r79-anki-migrate-btn"
                onClick={onOpenAnkiImport}
                className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-primary/35 bg-background px-3 text-xs font-semibold text-primary hover:bg-primary/10"
              >
                <FileUp size={13} aria-hidden="true" />
                <span>{t("r79.ankiMigrateBtn")}</span>
              </button>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {packs.map((pack) => {
                const busy = packBusy === pack.pack_id;
                return (
                  <div
                    key={pack.pack_id}
                    data-testid={`curated-pack-card-${pack.pack_id}`}
                    className="flex flex-col justify-between gap-3 rounded-xl border border-border bg-background p-3.5 text-xs"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-semibold leading-snug text-foreground">{pack.title}</p>
                        <span className="shrink-0 rounded-md bg-muted px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-muted-foreground">
                          {t("r79.curatedCardCount", { count: pack.card_count })}
                        </span>
                      </div>
                      <p className="mt-1.5 text-[11px] leading-relaxed text-muted-foreground">
                        {pack.summary}
                      </p>
                    </div>
                    <div className="flex items-center justify-end gap-2 pt-1">
                      {pack.installed ? (
                        <>
                          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
                            <CheckCircle2 size={12} />
                            {t("r79.curatedInstalledLabel")}
                          </span>
                          <button
                            type="button"
                            data-testid={`curated-remove-${pack.pack_id}`}
                            disabled={Boolean(packBusy)}
                            onClick={() => void handleRemovePack(pack.pack_id)}
                            className="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-[11px] text-muted-foreground hover:bg-muted disabled:opacity-45"
                          >
                            {busy ? <Loader2 size={11} className="animate-spin" /> : <Trash2 size={11} />}
                            <span>{t("r79.curatedRemoveBtn")}</span>
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          data-testid={`curated-install-${pack.pack_id}`}
                          disabled={Boolean(packBusy)}
                          onClick={() => void handleInstallPack(pack.pack_id)}
                          className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-semibold text-primary-foreground hover:opacity-90 disabled:opacity-45"
                        >
                          {busy ? <Loader2 size={11} className="animate-spin" /> : <PackagePlus size={11} />}
                          <span>{t("r79.curatedInstallBtn")}</span>
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </details>
      )}
    </div>
  );
}
