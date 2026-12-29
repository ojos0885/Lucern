"use client";

import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { useOptionalAppShellPrefs } from "@/context/AppShellContext";
import { activeWorkspaceId, workspaceIdOf } from "@/lib/workspace-scope";
import { AUTH_STATUS_UPDATED_EVENT, cachedAuthStatusSnapshot } from "@/lib/auth";
import Tooltip from "@/shared/ui/Tooltip";
import { browserStorage } from "@/shared/storage";
import { Cloud, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import {
  getWebDavConfig,
  pullWebDavSync,
  pushWebDavSync,
  WebDavSyncError,
  type WebDavConfig,
  type WebDavRound,
} from "@/features/sync-status/transport/webdav-sync-client";

export const WEBDAV_SYNC_UPDATED_EVENT = "lucern:webdav-sync-updated";

export function TopbarSyncStatusPill() {
  return <Suspense fallback={null}><ScopedStatus /></Suspense>;
}

function ScopedStatus() {
  const auth = useAuthStatus();
  const sequence = useRef(0);
  const query = useSearchParams();
  const pathname = usePathname();
  const onboarding = useOptionalAppShellPrefs()?.fullscreenOnboarding;
  // The first-run wizard removes the top bar. Wait for that decision before
  // requesting the sync configuration on a fresh chat home.
  if (pathname === "/chat" && (onboarding === null || onboarding === true)) return null;
  const workspace = (query && workspaceIdOf(query)) ?? activeWorkspaceId();
  if (!auth.statusAvailable || auth.loading || (auth.enabled && !(auth.authenticated && auth.isAdmin))) {
    return null;
  }
  const owner = auth.enabled ? auth.userId : auth.activeFamilyProfileId || auth.userId;
  if (!owner) return null;
  const identity = JSON.stringify([auth.enabled, auth.userId, auth.activeFamilyProfileId, workspace]);
  return <BoundStatus key={identity} identity={identity} workspace={workspace} sequence={sequence}
    owner={owner === "local-admin" && !auth.enabled ? "local" : owner} enabled={auth.enabled} />;
}

function BoundStatus({ identity, workspace, owner, enabled, sequence }: {
  sequence: { current: number };
  identity: string; workspace: string; owner: string; enabled: boolean;
}) {
  const { t } = useTranslation();
  const [config, setConfig] = useState<WebDavConfig | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [failed, setFailed] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const failedGeneration = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const busy = useRef(false);
  const ownEvent = useRef<Event | null>(null);
  const failureKey = useCallback((generation?: string) =>
    "lucern.webdav.incomplete:" + identity + ":" + (generation ?? ""), [identity]);

  const invalidate = useCallback(() => {
    sequence.current += 1;
    controller.current?.abort();
    controller.current = null;
    busy.current = false;
  }, [sequence]);
  const begin = useCallback(() => {
    invalidate();
    const id = sequence.current;
    const next = new AbortController();
    controller.current = next;
    return { signal: next.signal, current: () =>
      id === sequence.current && !next.signal.aborted && workspace === activeWorkspaceId() };
  }, [invalidate, sequence, workspace]);

  const fetchConfig = useCallback(async () => {
    const request = begin();
    setSyncing(false);
    try {
      const data = await getWebDavConfig(request.signal);
      if (!request.current()) return;
      const scope = data.scope;
      if (scope && (scope.workspace_id !== workspace || scope.owner_id !== owner ||
          scope.auth_mode !== (enabled ? "authenticated" : "local"))) {
        setConfig(null);
        return;
      }
      setConfig(data);
      setFailed(failedGeneration.current === failureKey(data.generation) ||
        browserStorage.readRaw("session", failureKey(data.generation)) === "1");
      setNowMs(Date.now());
    } catch {
      if (request.current()) setFailed(true);
    }
  }, [begin, enabled, failureKey, owner, workspace]);

  useLayoutEffect(() => {
    void fetchConfig();
    const changed = (event: Event) => {
      if (event !== ownEvent.current) void fetchConfig();
    };
    const leave = () => {
      invalidate();
      setConfig(null);
    };
    const checkOwner = () => {
      const status = cachedAuthStatusSnapshot();
      if (!status || JSON.stringify([status.enabled, status.user_id,
        status.active_family_profile_id, workspace]) !== identity ||
        (enabled && !status.authenticated)) leave();
    };
    window.addEventListener(AUTH_STATUS_UPDATED_EVENT, checkOwner);
    window.addEventListener("deeptutor:before-workspace-switch", leave);
    window.addEventListener("deeptutor:workspace-switch-error", changed);
    window.addEventListener(WEBDAV_SYNC_UPDATED_EVENT, changed);
    return () => {
      invalidate();
      window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, checkOwner);
      window.removeEventListener("deeptutor:before-workspace-switch", leave);
      window.removeEventListener("deeptutor:workspace-switch-error", changed);
      window.removeEventListener(WEBDAV_SYNC_UPDATED_EVENT, changed);
    };
  }, [enabled, fetchConfig, identity, invalidate, workspace]);

  useEffect(() => {
    if (!config?.enabled) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, [config?.enabled]);

  if (!config?.enabled) return null;

  async function handleManualSync() {
    if (busy.current || !config || workspace !== activeWorkspaceId()) return;
    const task = begin();
    busy.current = true;
    setSyncing(true);
    const key = failureKey(config.generation);
    // Persist an interrupted response even when the backend never saw the push.
    failedGeneration.current = key;
    browserStorage.writeRaw("session", key, "1");
    try {
      let receipt: WebDavRound;
      try {
        receipt = await pullWebDavSync({ generation: config.generation }, task.signal);
      } catch (err) {
        if (!(err instanceof WebDavSyncError)) throw err;
        if (err.missing) receipt = err.missing;
        else if (config.generation === undefined && err.status === 404 &&
                 err.message === "No remote Lucern snapshot exists yet") {
          // Only the exact legacy absence sentinel. A standalone push still probes the object.
          receipt = {};
        } else throw err;
      }
      if (!task.current()) return;
      if (config.generation && receipt.generation !== config.generation) throw new Error();
      await pushWebDavSync(receipt, task.signal);
      if (!task.current()) return;
      failedGeneration.current = null;
      browserStorage.removeRaw("session", key);
      setFailed(false);
      ownEvent.current = new CustomEvent(WEBDAV_SYNC_UPDATED_EVENT);
      window.dispatchEvent(ownEvent.current);
      ownEvent.current = null;
      if (task.current()) await fetchConfig();
    } catch {
      if (task.current()) {
        setFailed(true);
        await fetchConfig();
      }
    } finally {
      if (task.current()) {
        busy.current = false;
        setSyncing(false);
      }
    }
  }

  const syncFailed = failed || config.last_round_status === "failed" ||
    config.last_status === "push_failed" || config.last_status === "pull_failed";
  const partial = config.last_round_status === "incomplete" ||
    (!config.last_round_status && ["pull_ok", "push_ok"].includes(config.last_status));
  const lastSyncTs = config.last_sync_at;
  const date = (ts?: number | null) => ts ? new Date(ts * 1000).toLocaleString() : "—";
  const details = t("syncStatus.history", {
    pull: date(config.last_pull_at), push: date(config.last_push_at), full: date(lastSyncTs),
  });
  let statusText: string;
  if (syncing) {
    statusText = t("syncStatus.syncing");
  } else if (syncFailed) {
    statusText = t("syncStatus.syncFailed");
  } else if (partial) {
    statusText = t("syncStatus.incomplete");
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
    <Tooltip label={details}>
      <button
        type="button"
        data-testid="topbar-sync-status-pill"
        aria-label={t("syncStatus.ariaLabel") + " · " + statusText + " · " + details}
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
    </Tooltip>
  );
}
