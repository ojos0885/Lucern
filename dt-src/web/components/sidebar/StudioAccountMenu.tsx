"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { CircleHelp, SlidersHorizontal } from "lucide-react";
import { useTranslation } from "react-i18next";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import Tooltip from "@/shared/ui/Tooltip";
import { VersionBadge } from "@/components/sidebar/VersionBadge";
import { UserAvatar } from "@/components/UserAvatar";
import { brandVersionLabel, clientEditionLabel } from "@/lib/version";
import {
  AUTH_STATUS_UPDATED_EVENT,
  fetchAuthStatus,
  type AuthStatus,
} from "@/lib/auth";
import {
  DEFAULT_LOCAL_SCHOLAR_AVATAR,
  getLocalScholarAvatarMarker,
  getLocalScholarName,
  LOCAL_SCHOLAR_AVATAR_EVENT,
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
  const [localAvatar, setLocalAvatar] = useState(DEFAULT_LOCAL_SCHOLAR_AVATAR);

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
    const syncLocalAvatar = () => {
      if (!cancelled) setLocalAvatar(getLocalScholarAvatarMarker());
    };
    syncAuth();
    syncLocalName();
    syncLocalAvatar();
    window.addEventListener(AUTH_STATUS_UPDATED_EVENT, syncAuth);
    window.addEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncLocalName);
    window.addEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncLocalAvatar);
    return () => {
      cancelled = true;
      window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, syncAuth);
      window.removeEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncLocalName);
      window.removeEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncLocalAvatar);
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
  const activeAvatar =
    authStatus?.enabled && authStatus?.authenticated && authStatus.avatar
      ? authStatus.avatar
      : localAvatar;

  return (
    <div ref={triggerWrapRef} className="relative flex flex-col items-center">
      <Tooltip label={profileLabel} side="right" suppressed={open}>
        <button
          type="button"
          data-testid="studio-account-menu-trigger"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={t("Account")}
          onClick={() => setOpen((current) => !current)}
          className="dt-studio-rail-btn"
        >
          <UserAvatar
            username={profileLabel}
            userId={authStatus?.enabled ? authStatus.user_id : undefined}
            avatar={activeAvatar}
            role={authStatus?.enabled ? authStatus.role : undefined}
            size={24}
            suppressTitle
          />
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
            <UserAvatar
              username={profileLabel}
              userId={authStatus?.enabled ? authStatus.user_id : undefined}
              avatar={activeAvatar}
              role={authStatus?.enabled ? authStatus.role : undefined}
              size={20}
              suppressTitle
            />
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
              {brandVersionLabel(process.env.NEXT_PUBLIC_APP_VERSION)}
            </span>
            <VersionBadge onNavigate={close} />
          </div>
        </AnchoredMenu>
      )}
    </div>
  );
}
