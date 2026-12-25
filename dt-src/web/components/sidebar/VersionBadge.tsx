"use client";

import Link from "next/link";
import { useEffect, useState, type MouseEventHandler } from "react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";

import {
  fetchAppUpdateStatus,
  appUpdateIndicator,
  getDesktopUpdateBridge,
  subscribeAppUpdateStatus,
  type AppUpdateStatus,
} from "@/lib/app-update";

interface VersionBadgeProps {
  onNavigate?: MouseEventHandler<HTMLAnchorElement>;
}

export function VersionBadge({ onNavigate }: VersionBadgeProps) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<AppUpdateStatus | null>(null);
  const [error, setError] = useState("");
  const [storeManaged, setStoreManaged] = useState(false);

  useEffect(() => {
    let active = true;
    const bridge = getDesktopUpdateBridge();
    if (bridge?.updateCapabilities) {
      void bridge.updateCapabilities().then((caps) => {
        if (active) setStoreManaged(Boolean(caps?.storeManaged));
      }).catch(() => {});
    }
    const controller = new AbortController();
    const unsubscribe = subscribeAppUpdateStatus((signal) => {
      if (!active) return;
      if (signal.status) setStatus(signal.status);
      setError(signal.error);
    });

    void fetchAppUpdateStatus(controller.signal).catch((cause) => {
      if (!active || controller.signal.aborted) return;
      setError(
        cause instanceof Error ? cause.message : "Unable to check for updates",
      );
    });

    return () => {
      active = false;
      controller.abort();
      unsubscribe();
    };
  }, []);

  const rawIndicator = appUpdateIndicator(status, error);
  const indicator = storeManaged
    ? ({ kind: "current", label: "privateUpdates.storeManagedStatus" } as const)
    : rawIndicator;
  const state = {
    label: t(indicator.label),
    dot: indicator.kind === "current"
      ? "bg-[var(--success-dot,var(--success))] ring-2 ring-[color-mix(in_srgb,var(--success-dot,var(--success))_20%,transparent)]"
      : indicator.kind === "update" ? "bg-[var(--destructive)]"
      : "bg-[var(--muted-foreground)]",
  };

  return (
    <Tooltip label={state.label as string} side="right">
      <Link
        href="/settings/about"
        prefetch={false}
        onClick={onNavigate}
        aria-label={state.label as string}
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-background/50 hover:text-[var(--foreground)]"
      >
        <span
          aria-hidden="true"
          data-version-status={indicator.kind}
          className={`h-2 w-2 rounded-full transition-colors ${state.dot}`}
        />
      </Link>
    </Tooltip>
  );
}
