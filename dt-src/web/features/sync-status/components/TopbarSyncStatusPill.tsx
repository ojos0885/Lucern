"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Cloud, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import {
  getWebDavConfig,
  pullWebDavSync,
  pushWebDavSync,
  WebDavSyncError,
  type WebDavConfig,
} from "@/features/sync-status/transport/webdav-sync-client";

export const WEBDAV_SYNC_UPDATED_EVENT = "lucern:webdav-sync-updated";

function resolveLastSyncTs(config: WebDavConfig | null): number | null {
  if (!config) return null;
  if (typeof config.last_sync_at === "number" && config.last_sync_at > 0) {
    return config.last_sync_at;
  }
  const latest = Math.max(config.last_push_at ?? 0, config.last_pull_at ?? 0);
  return latest > 0 ? latest : null;
}

function isNotFoundError(err: unknown): boolean {
  if (err instanceof WebDavSyncError) return err.status === 404;
  if (typeof err === "object" && err !== null && "status" in err) {
    return (err as { status?: unknown }).status === 404;
  }
  return false;
}

export function TopbarSyncStatusPill() {
  const { t } = useTranslation();
  const auth = useAuthStatus();
  const canAccessSync =
    !auth.loading && (!auth.enabled || (auth.authenticated && auth.isAdmin));
  const principalKey = `${auth.userId ?? ""}:${auth.activeFamilyProfileId ?? ""}`;

  const [config, setConfig] = useState<WebDavConfig | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [syncFailed, setSyncFailed] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const skipSelfEventRef = useRef(false);

  const fetchConfig = useCallback(async () => {
    if (!canAccessSync) return;
    try {
      const data = await getWebDavConfig();
      setConfig(data);
      setNowMs(Date.now());
    } catch {
      // Quietly tolerate unreachable backend in topbar pill
    }
  }, [canAccessSync]);

  useEffect(() => {
    if (!canAccessSync) {
      setConfig(null);
      return;
    }
    setSyncFailed(false);
    void fetchConfig();
  }, [canAccessSync, principalKey, fetchConfig]);

  useEffect(() => {
    if (!canAccessSync || typeof window === "undefined") return;
    const handleUpdated = () => {
      if (skipSelfEventRef.current) {
        skipSelfEventRef.current = false;
        return;
      }
      setSyncFailed(false);
      void fetchConfig();
    };
    window.addEventListener(WEBDAV_SYNC_UPDATED_EVENT, handleUpdated);
    return () => {
      window.removeEventListener(WEBDAV_SYNC_UPDATED_EVENT, handleUpdated);
    };
  }, [canAccessSync, fetchConfig]);

  useEffect(() => {
    if (!config?.enabled || typeof window === "undefined") return;
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 60_000);
    return () => {
      window.clearInterval(timer);
    };
  }, [config?.enabled]);

  if (!canAccessSync || !config || !config.enabled) {
    return null;
  }

  async function handleManualSync() {
    if (syncing) return;
    setSyncing(true);
    setSyncFailed(false);
    try {
      try {
        await pullWebDavSync();
      } catch (err) {
        if (!isNotFoundError(err)) {
          setSyncFailed(true);
          return;
        }
      }
      await pushWebDavSync();
      await fetchConfig();
      if (typeof window !== "undefined") {
        skipSelfEventRef.current = true;
        window.dispatchEvent(new CustomEvent(WEBDAV_SYNC_UPDATED_EVENT));
      }
    } catch {
      setSyncFailed(true);
    } finally {
      setSyncing(false);
    }
  }

  const lastSyncTs = resolveLastSyncTs(config);
  let statusText: string;
  if (syncing) {
    statusText = t("syncStatus.syncing");
  } else if (syncFailed) {
    statusText = t("syncStatus.syncFailed");
  } else if (!lastSyncTs) {
    statusText = t("syncStatus.pending");
  } else {
    const elapsedSec = Math.max(0, Math.floor(nowMs / 1000 - lastSyncTs));
    if (elapsedSec < 60) {
      statusText = t("syncStatus.justNow");
    } else if (elapsedSec < 3600) {
      statusText = t("syncStatus.minutesAgo", {
        count: Math.max(1, Math.floor(elapsedSec / 60)),
      });
    } else {
      statusText = t("syncStatus.hoursAgo", {
        count: Math.max(1, Math.floor(elapsedSec / 3600)),
      });
    }
  }

  return (
    <button
      type="button"
      data-testid="topbar-sync-status-pill"
      aria-label={t("syncStatus.ariaLabel")}
      disabled={syncing}
      onClick={() => void handleManualSync()}
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-[12px] font-medium transition-colors disabled:opacity-60 ${
        syncFailed
          ? "border-[var(--destructive)] bg-[var(--secondary)] text-[var(--destructive)] hover:bg-[var(--muted)]"
          : "border-[var(--border)] bg-[var(--secondary)] text-[var(--foreground)] hover:bg-[var(--muted)]"
      }`}
    >
      {syncing ? (
        <RefreshCw
          size={13}
          aria-hidden="true"
          className="animate-spin text-[var(--primary)]"
        />
      ) : (
        <Cloud
          size={13}
          aria-hidden="true"
          className={
            syncFailed ? "text-[var(--destructive)]" : "text-[var(--primary)]"
          }
        />
      )}
      <span>{statusText}</span>
    </button>
  );
}
