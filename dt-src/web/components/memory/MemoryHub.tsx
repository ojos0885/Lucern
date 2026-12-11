"use client";

import Link from "next/link";
import { useState } from "react";
import { Brain, PauseCircle, PlayCircle, RefreshCw, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { PageHeader, pageActionClass } from "@/components/layout/FeaturePage";
import { MemoryMastery } from "./MemoryMastery";
import MemoryArchivedBanner from "./MemoryArchivedBanner";
import { MemoryBlindspotsCard } from "./MemoryBlindspotsCard";
import { MemoryLedgerCard } from "./MemoryLedgerCard";
import { useMemoryHubData } from "./useMemoryHubData";
import { apiRequest } from "@/shared/api/typed-client";

export default function MemoryHub() {
  const { t } = useTranslation();
  const [epoch, setEpoch] = useState(0);
  const overview = useMemoryHubData<{ backups: string[] }>("overview", epoch);
  const recording = useMemoryHubData<{ paused: boolean }>("recording", epoch);
  const paused = Boolean(recording.data?.paused);
  const latestBackup = overview.data?.backups?.at(-1) ?? null;
  const loading = overview.loading || recording.loading;
  const [pauseBusy, setPauseBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  async function handleToggleRecording() {
    if (pauseBusy || recording.loading) return;
    setPauseBusy(true);
    setActionError(null);
    try {
      recording.setData(await apiRequest("put", "/api/memory/recording", {
        body: { paused: !paused },
      }));
    } catch (error) {
      setActionError(error instanceof Error ? error.message : t("Action failed"));
    } finally { setPauseBusy(false); }
  }
  return (
    <div className="space-y-6" data-testid="memory-single-page-hub">
      <PageHeader
        icon={Brain}
        title={t("What AI knows about me")}
        description={t(
          "Review and edit the learning preferences, background notes, and blindspots your tutor remembers.",
        )}
        action={
          <div className="flex flex-wrap items-center gap-2.5 text-[12px] text-[var(--muted-foreground)]">
            <button
              type="button"
              data-testid="memory-recording-toggle"
              disabled={pauseBusy}
              onClick={() => void handleToggleRecording()}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition disabled:opacity-50 ${
                paused
                  ? "border-warning/40 bg-[var(--warning-surface)] text-[var(--warning-foreground)] hover:opacity-90"
                  : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:bg-[var(--muted)]"
              }`}
            >
              {paused ? (
                <PlayCircle className="h-3.5 w-3.5" />
              ) : (
                <PauseCircle className="h-3.5 w-3.5" />
              )}
              <span>
                {paused ? t("Resume recording") : t("Pause recording")}
              </span>
            </button>
            <button
              type="button"
              onClick={() => setEpoch(value => value + 1)}
              className={pageActionClass("secondary")}
            >
              <RefreshCw
                className={loading ? "h-3 w-3 animate-spin" : "h-3 w-3"}
              />
              {t("Refresh")}
            </button>
            <Link
              href="/settings#memory"
              className="inline-flex items-center gap-1.5 rounded-md border border-transparent px-2.5 py-1 transition hover:bg-[var(--muted)]"
            >
              {t("Memory settings")}
            </Link>
          </div>
        }
      />

      {(actionError || overview.error || recording.error) ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-xl border border-destructive/40 bg-destructive/10 px-4 py-2.5 text-xs text-[var(--destructive)]"
        >
          <span>{actionError || overview.error || recording.error}</span>
          {actionError && <button
            type="button"
            aria-label={t("Close")}
            onClick={() => setActionError(null)}
            className="rounded p-0.5 hover:bg-destructive/15"
          >
            <X className="h-3.5 w-3.5" />
          </button>}
        </div>
      ) : null}

      {paused && (
        <div
          role="status"
          data-testid="memory-recording-paused-banner"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-warning/40 bg-[var(--warning-surface)] px-4 py-3 text-xs text-[var(--warning-foreground)]"
        >
          <span>
            {t(
              "Memory recording is paused. Chats, practice, and partner turns will not write new automatic memory entries until you resume.",
            )}
          </span>
          <button
            type="button"
            onClick={() => void handleToggleRecording()}
            className="rounded-lg border border-warning/45 bg-[var(--background)] px-2.5 py-1 font-semibold text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            {t("Resume recording")}
          </button>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <MemoryLedgerCard kind="preferences" epoch={epoch} onError={setActionError} />
        <MemoryBlindspotsCard epoch={epoch} setActionError={setActionError} />
      </div>
      <MemoryMastery epoch={epoch} />
      <MemoryLedgerCard kind="profile" epoch={epoch} onError={setActionError} />
      <MemoryArchivedBanner latestBackup={latestBackup} variant="compact" />
    </div>
  );
}
