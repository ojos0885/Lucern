"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { CircleHelp, SlidersHorizontal, UserCircle2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import Tooltip from "@/shared/ui/Tooltip";
import { VersionBadge } from "@/components/sidebar/VersionBadge";
import { clientEditionLabel } from "@/lib/version";
import {
  AUTH_STATUS_UPDATED_EVENT,
  fetchAuthStatus,
  type AuthStatus,
} from "@/lib/auth";
import {
  getLocalScholarName,
  LOCAL_SCHOLAR_NAME_EVENT,
} from "@/lib/scholar-avatar-marker";

export function StudioAccountMenu({
  footerSlot,
  onNavigate,
}: {
  footerSlot?: ReactNode;
  onNavigate?: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const triggerWrapRef = useRef<HTMLDivElement>(null);
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [localName, setLocalName] = useState("");

  useEffect(() => {
    let cancelled = false;
    const syncAuth = () => {
      void fetchAuthStatus().then((status) => {
        if (!cancelled) setAuthStatus(status);
      });
    };
    const syncLocalName = () => {
      if (!cancelled) setLocalName(getLocalScholarName());
    };
    syncAuth();
    syncLocalName();
    window.addEventListener(AUTH_STATUS_UPDATED_EVENT, syncAuth);
    window.addEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncLocalName);
    return () => {
      cancelled = true;
      window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, syncAuth);
      window.removeEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncLocalName);
    };
  }, []);

  const close = () => {
    setOpen(false);
    onNavigate?.();
  };

  const profileLabel =
    authStatus?.enabled && authStatus?.authenticated && authStatus.username
      ? authStatus.username
      : localName || t("profile.menuEntry", { defaultValue: "Scholar Profile" });

  return (
    <div ref={triggerWrapRef} className="relative flex flex-col items-center">
      <Tooltip label={t("Account")} side="right" suppressed={open}>
        <button
          type="button"
          data-testid="studio-account-menu-trigger"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={t("Account")}
          onClick={() => setOpen((current) => !current)}
          className="dt-studio-rail-btn"
        >
          <UserCircle2 size={18} strokeWidth={1.7} aria-hidden="true" />
        </button>
      </Tooltip>
      {open && (
        <AnchoredMenu
          anchor={triggerWrapRef}
          setOpen={setOpen}
          label={t("Account")}
          testId="studio-account-menu"
          side="right"
          align="end"
          className="w-56 gap-0.5 p-2"
        >
          <Link
            role="menuitem"
            href="/profile"
            prefetch={false}
            onClick={close}
            data-testid="studio-account-menu-profile-link"
            className="dt-menu-item"
          >
            <UserCircle2 size={15} strokeWidth={1.6} aria-hidden="true" />
            <span className="flex-1 truncate">{profileLabel}</span>
          </Link>
          <Link
            role="menuitem"
            href="/personalization"
            prefetch={false}
            onClick={close}
            className="dt-menu-item"
          >
            <SlidersHorizontal size={15} strokeWidth={1.6} aria-hidden="true" />
            <span className="flex-1 truncate">{t("navigation.personalization")}</span>
          </Link>
          <Link
            role="menuitem"
            href="/help"
            prefetch={false}
            onClick={close}
            className="dt-menu-item"
          >
            <CircleHelp size={15} strokeWidth={1.6} aria-hidden="true" />
            <span className="flex-1 truncate">{t("How to use")}</span>
          </Link>
          {footerSlot ? <div className="dt-menu-slot">{footerSlot}</div> : null}
          <div className="dt-menu-divider" />
          <div className="flex items-center justify-between gap-2 px-2 py-1 text-xs text-[var(--muted-foreground)]">
            <span
              className="min-w-0 truncate"
              title={clientEditionLabel(process.env.NEXT_PUBLIC_APP_VERSION)}
            >
              {clientEditionLabel(process.env.NEXT_PUBLIC_APP_VERSION, undefined, "short")}
            </span>
            <VersionBadge onNavigate={close} />
          </div>
        </AnchoredMenu>
      )}
    </div>
  );
}
