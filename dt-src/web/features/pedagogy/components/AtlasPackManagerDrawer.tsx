"use client";

import { useCallback, useState } from "react";
import {
  CheckCircle2,
  Download,
  HardDrive,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui";
import {
  formatPackSizeMb,
  isAtlasPackTaskTerminal,
  uninstallAtlasPack,
  type AtlasPackCatalogItem,
  type AtlasPackCatalogResponse,
  type AtlasPackTask,
} from "@/features/pedagogy/transport/atlas-packs-api";

export interface AtlasPackManagerDrawerProps {
  open: boolean;
  catalog: AtlasPackCatalogResponse | null;
  tasksBySubject: Record<string, AtlasPackTask>;
  refreshing?: boolean;
  onClose: () => void;
  onRefresh: (force?: boolean) => Promise<void> | void;
  onInstall: (subjectId: string) => Promise<unknown>;
  onCancel: (subjectId: string) => Promise<unknown>;
  onUninstalled?: (subjectId: string, freedBytes: number) => void;
}

function isConnectingStage(task: AtlasPackTask): boolean {
  return (
    task.status === "queued" ||
    (task.status === "downloading" &&
      Math.round(task.progress_pct ?? 0) === 0 &&
      (task.downloaded_bytes ?? 0) <= 0)
  );
}

function stageLabel(
  t: (key: string, opts?: Record<string, unknown>) => string,
  task: AtlasPackTask,
): string {
  const pct = Math.round(task.progress_pct ?? 0);
  switch (task.status) {
    case "queued":
      return t("atlasPacks.stage.queued");
    case "downloading": {
      const downloaded = task.downloaded_bytes ?? 0;
      const total = task.total_bytes ?? 0;
      if (pct === 0 && downloaded <= 0) {
        return t("atlasPacks.stage.connecting");
      }
      const base = t("atlasPacks.stage.downloading", { pct });
      if (downloaded > 0 && total > 0) {
        return `${base} (${formatPackSizeMb(downloaded)} / ${formatPackSizeMb(total)})`;
      }
      return base;
    }
    case "verifying":
      return t("atlasPacks.stage.verifying");
    case "extracting":
      return t("atlasPacks.stage.extracting");
    case "mounting":
      return t("atlasPacks.stage.mounting");
    case "completed":
      return t("atlasPacks.stage.completed");
    case "failed":
      return t("atlasPacks.stage.failed");
    case "cancelled":
      return t("atlasPacks.stage.cancelled");
    default:
      return task.stage_message || "";
  }
}

export function AtlasPackManagerDrawer({
  open,
  catalog,
  tasksBySubject,
  refreshing = false,
  onClose,
  onRefresh,
  onInstall,
  onCancel,
  onUninstalled,
}: AtlasPackManagerDrawerProps) {
  const { t, i18n } = useTranslation();
  const isZh = String(i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const [confirmSubjectId, setConfirmSubjectId] = useState<string | null>(null);
  const [busyUninstallId, setBusyUninstallId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    tone: "info" | "error";
    text: string;
  } | null>(null);

  const subjectLabel = useCallback(
    (pack: AtlasPackCatalogItem) => (isZh ? pack.name_zh : pack.name_en),
    [isZh],
  );

  const handleConfirmUninstall = async (pack: AtlasPackCatalogItem) => {
    setBusyUninstallId(pack.subject_id);
    setFeedback(null);
    try {
      const res = await uninstallAtlasPack(pack.subject_id);
      const freed = res.freed_bytes ?? 0;
      setConfirmSubjectId(null);
      setFeedback({
        tone: "info",
        text: t("atlasPacks.uninstallSuccess", {
          subject: subjectLabel(pack),
          size: formatPackSizeMb(freed),
        }),
      });
      onUninstalled?.(pack.subject_id, freed);
      await onRefresh(false);
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : t("atlasPacks.stage.failed"),
      });
    } finally {
      setBusyUninstallId(null);
    }
  };

  const packs = catalog?.packs ?? [];
  const installedCount = catalog?.installed_count ?? 0;
  const totalCount = catalog?.total_count ?? packs.length;
  const totalBytes = catalog?.total_installed_bytes ?? 0;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title={t("atlasPacks.drawerTitle")}
      description={t("atlasPacks.drawerSubtitle")}
      closeLabel={t("atlasPacks.closeDrawer")}
      footer={
        <div className="flex w-full items-center gap-2 text-[12px] text-[var(--muted-foreground)]">
          <ShieldCheck
            size={14}
            aria-hidden="true"
            className="shrink-0 text-[var(--primary)]"
          />
          <span>{t("atlasPacks.progressPreservedNote")}</span>
        </div>
      }
    >
      <div
        data-testid="atlas-pack-manager-drawer"
        className="flex flex-col gap-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-secondary/60 px-3.5 py-2.5 text-[12.5px]">
          <span
            data-testid="atlas-pack-drawer-summary"
            className="inline-flex items-center gap-1.5 font-medium tabular-nums text-[var(--foreground)]"
          >
            <HardDrive size={14} aria-hidden="true" className="text-[var(--primary)]" />
            <span>
              {t("atlasPacks.installedSummary", {
                installed: installedCount,
                total: totalCount,
                size: formatPackSizeMb(totalBytes),
              })}
            </span>
          </span>
          <button
            type="button"
            data-testid="atlas-pack-drawer-refresh"
            disabled={refreshing}
            onClick={() => void onRefresh(true)}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-60"
          >
            <RefreshCw
              size={12}
              aria-hidden="true"
              className={refreshing ? "animate-spin motion-reduce:animate-none" : ""}
            />
            <span>{t("atlasPacks.refreshBtn")}</span>
          </button>
        </div>

        {feedback ? (
          <div
            role="status"
            data-testid="atlas-pack-drawer-feedback"
            className={`rounded-xl border px-3 py-2 text-[12.5px] ${
              feedback.tone === "error"
                ? "border-destructive/40 bg-destructive/10 text-[var(--destructive)]"
                : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]"
            }`}
          >
            {feedback.text}
          </div>
        ) : null}

        <div className="max-h-[55vh] space-y-2.5 overflow-y-auto pr-1">
          {packs.map((pack) => {
            const task = tasksBySubject[pack.subject_id] ?? pack.active_task ?? null;
            const inFlight = Boolean(task && !isAtlasPackTaskTerminal(task.status));
            const title = subjectLabel(pack);
            const isConfirming = confirmSubjectId === pack.subject_id;
            const isUninstalling = busyUninstallId === pack.subject_id;
            const pct = Math.min(100, Math.max(0, Math.round(task?.progress_pct ?? 0)));

            return (
              <div
                key={pack.subject_id}
                data-testid={`atlas-pack-row-${pack.subject_id}`}
                className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-3.5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[14px] font-semibold text-[var(--foreground)]">
                        {title}
                      </span>
                      {pack.installed ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-xs font-medium text-[var(--accent-foreground)]">
                          <CheckCircle2 size={11} aria-hidden="true" />
                          <span>
                            {pack.installed_source === "builtin"
                              ? t("atlasPacks.statusBuiltin")
                              : pack.update_available
                                ? t("atlasPacks.statusUpdateAvailable")
                                : t("atlasPacks.statusInstalled")}
                          </span>
                        </span>
                      ) : !pack.compatible ? (
                        <span className="rounded-full bg-[var(--warning-surface)] px-2 py-0.5 text-xs font-medium text-[var(--warning-foreground)]">
                          {t("atlasPacks.statusIncompatible", {
                            version: pack.min_app_version,
                          })}
                        </span>
                      ) : (
                        <span className="rounded-full bg-[var(--secondary)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
                          {t("atlasPacks.statusNotInstalled")}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                      {(pack.edition_count ?? 0) > 0
                        ? t("atlasPacks.metaSummary", {
                            kcs: pack.kc_count ?? 0,
                            editions: pack.edition_count ?? 0,
                            size: formatPackSizeMb(pack.size_bytes),
                          })
                        : t("atlasPacks.metaSummaryNoEditions", {
                            kcs: pack.kc_count ?? 0,
                            size: formatPackSizeMb(pack.size_bytes),
                          })}
                    </p>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    {inFlight ? (
                      <button
                        type="button"
                        data-testid={`atlas-pack-cancel-${pack.subject_id}`}
                        onClick={() => void onCancel(pack.subject_id)}
                        className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      >
                        <span>{t("atlasPacks.cancelBtn")}</span>
                      </button>
                    ) : !pack.installed || pack.update_available ? (
                      <button
                        type="button"
                        data-testid={`atlas-pack-install-${pack.subject_id}`}
                        disabled={!pack.compatible}
                        onClick={() => {
                          setFeedback(null);
                          void onInstall(pack.subject_id).catch((err) => {
                            setFeedback({
                              tone: "error",
                              text: t("atlasPacks.installFailed", {
                                subject: title,
                                reason: err instanceof Error ? err.message : "",
                              }),
                            });
                          });
                        }}
                        className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                      >
                        <Download size={12} aria-hidden="true" />
                        <span>
                          {pack.update_available
                            ? t("atlasPacks.updateBtn")
                            : t("atlasPacks.downloadShortBtn")}
                        </span>
                      </button>
                    ) : null}

                    {!inFlight &&
                    pack.installed &&
                    pack.installed_source === "pack" ? (
                      <button
                        type="button"
                        data-testid={`atlas-pack-uninstall-${pack.subject_id}`}
                        disabled={isUninstalling}
                        onClick={() =>
                          setConfirmSubjectId((prev) =>
                            prev === pack.subject_id ? null : pack.subject_id,
                          )
                        }
                        className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:border-[var(--destructive)] hover:text-[var(--destructive)] disabled:opacity-50"
                      >
                        <Trash2 size={12} aria-hidden="true" />
                        <span>{t("atlasPacks.uninstallBtn")}</span>
                      </button>
                    ) : null}
                  </div>
                </div>

                {inFlight && task ? (
                  <div
                    data-testid={`atlas-pack-progress-${pack.subject_id}`}
                    className="mt-2.5 space-y-1"
                  >
                    <div className="flex items-center justify-between text-xs tabular-nums text-[var(--muted-foreground)]">
                      <span className="inline-flex items-center gap-1.5">
                        <Loader2
                          size={12}
                          aria-hidden="true"
                          className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                        />
                        <span>{stageLabel(t, task)}</span>
                      </span>
                      <span>{isConnectingStage(task) ? "…" : `${pct}%`}</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                      {isConnectingStage(task) ? (
                        <div className="h-full w-1/3 animate-pulse rounded-full bg-[var(--primary)] opacity-70 motion-reduce:animate-none" />
                      ) : (
                        <div
                          className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-150"
                          style={{ width: `${Math.max(4, pct)}%` }}
                        />
                      )}
                    </div>
                  </div>
                ) : null}

                {task?.status === "failed" && task.error_message ? (
                  <p
                    role="alert"
                    data-testid={`atlas-pack-error-${pack.subject_id}`}
                    className="mt-2 text-[12px] text-[var(--destructive)]"
                  >
                    {task.error_message}
                  </p>
                ) : null}

                {isConfirming ? (
                  <div
                    data-testid={`atlas-pack-confirm-${pack.subject_id}`}
                    className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12px]"
                  >
                    <span className="flex-1 text-[var(--foreground-secondary)]">
                      {t("atlasPacks.uninstallConfirm", {
                        subject: title,
                        size: formatPackSizeMb(
                          pack.local_size_bytes || pack.uncompressed_bytes || pack.size_bytes,
                        ),
                      })}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setConfirmSubjectId(null)}
                        className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      >
                        {t("atlasPacks.cancelBtn")}
                      </button>
                      <button
                        type="button"
                        data-testid={`atlas-pack-confirm-uninstall-${pack.subject_id}`}
                        disabled={isUninstalling}
                        onClick={() => void handleConfirmUninstall(pack)}
                        className="rounded-md bg-[var(--destructive)] px-2.5 py-1 text-[12px] font-medium text-[var(--destructive-foreground,var(--primary-foreground))] transition-opacity hover:opacity-90 disabled:opacity-50"
                      >
                        {t("atlasPacks.uninstallBtn")}
                      </button>
                    </div>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </Dialog>
  );
}
