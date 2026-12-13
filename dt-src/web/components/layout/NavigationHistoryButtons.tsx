"use client";

import { useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { navBackShortcut, navForwardShortcut } from "@/lib/shortcuts";
import {
  canGoBackFrom,
  canGoForwardFrom,
  getNavigationHistorySnapshot,
  getNavigationTargets,
  getServerNavigationHistorySnapshot,
  goBackInApp,
  goForwardInApp,
  subscribeNavigationHistory,
} from "@/lib/navigation-history";

export interface NavigationHistoryButtonsProps {
  pathname?: string;
  fallbackHref?: string | null;
  /** @deprecated Ignored internally; linear history drives Back navigation. */
  explicitBackHref?: string | null;
  onFallbackOverride?: () => void;
  variant?: "studio" | "compact";
}

export function NavigationHistoryButtons({
  pathname,
  fallbackHref,
  onFallbackOverride,
}: NavigationHistoryButtonsProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const snapshot = useSyncExternalStore(
    subscribeNavigationHistory,
    getNavigationHistorySnapshot,
    getServerNavigationHistorySnapshot,
  );

  const effectivePathname =
    pathname ??
    snapshot.entries[snapshot.index]?.pathname ??
    (typeof window !== "undefined" ? window.location.pathname : "");

  const canGoBack =
    (Boolean(onFallbackOverride && snapshot.index <= 0) ||
      canGoBackFrom(snapshot, effectivePathname, fallbackHref)) &&
    !snapshot.isTransitioning;
  const canGoForward = canGoForwardFrom(snapshot) && !snapshot.isTransitioning;

  const { backTarget, forwardTarget } = getNavigationTargets(
    snapshot,
    effectivePathname,
    fallbackHref,
  );

  const backLabel = backTarget
    ? t("navigation.backTo", {
        target: t(backTarget.labelKey),
        defaultValue: "Back to {{target}}",
      })
    : t("navigation.backPage");
  const forwardLabel = forwardTarget
    ? t("navigation.forwardTo", {
        target: t(forwardTarget.labelKey),
        defaultValue: "Forward to {{target}}",
      })
    : t("navigation.forwardPage");

  const handleBack = () => {
    goBackInApp(router.push, {
      pathname: effectivePathname,
      fallbackHref,
      onFallbackOverride,
    });
  };

  const handleForward = () => {
    goForwardInApp(router.push);
  };

  return (
    <div
      data-testid="studio-nav-history"
      className="dt-studio-nav-group"
    >
      <Tooltip
        label={backLabel}
        shortcut={navBackShortcut()}
        side="bottom"
        suppressed={!canGoBack}
      >
        <button
          type="button"
          data-no-drag="true"
          data-testid="nav-history-back"
          aria-label={backLabel}
          disabled={!canGoBack}
          onClick={handleBack}
          className="dt-studio-nav-btn focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
        >
          <ArrowLeft size={15} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </Tooltip>
      <Tooltip
        label={forwardLabel}
        shortcut={navForwardShortcut()}
        side="bottom"
        suppressed={!canGoForward}
      >
        <button
          type="button"
          data-no-drag="true"
          data-testid="nav-history-forward"
          aria-label={forwardLabel}
          disabled={!canGoForward}
          onClick={handleForward}
          className="dt-studio-nav-btn focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
        >
          <ArrowRight size={15} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </Tooltip>
    </div>
  );
}

export function MobileNavigationBackButton({ pathname }: { pathname?: string }) {
  const { t } = useTranslation();
  const router = useRouter();
  const snapshot = useSyncExternalStore(
    subscribeNavigationHistory,
    getNavigationHistorySnapshot,
    getServerNavigationHistorySnapshot,
  );

  const effectivePathname =
    pathname ??
    snapshot.entries[snapshot.index]?.pathname ??
    (typeof window !== "undefined" ? window.location.pathname : "");

  if (!canGoBackFrom(snapshot, effectivePathname)) return null;

  const { backTarget } = getNavigationTargets(snapshot, effectivePathname);
  const backLabel = backTarget
    ? t("navigation.backTo", {
        target: t(backTarget.labelKey),
        defaultValue: "Back to {{target}}",
      })
    : t("navigation.backPage");

  return (
    <button
      type="button"
      data-liquid-control="icon"
      data-testid="mobile-nav-history-back"
      aria-label={backLabel}
      onClick={() => goBackInApp(router.push, { pathname: effectivePathname })}
      className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/55 hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
    >
      <ArrowLeft size={18} strokeWidth={1.7} aria-hidden="true" />
    </button>
  );
}
