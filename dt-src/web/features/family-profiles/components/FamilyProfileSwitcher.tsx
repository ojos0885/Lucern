"use client";

import Link from "next/link";
import { Check, ChevronDown, Settings2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { manageFamilyProfiles } from "@/features/family-profiles/transport/family-profiles-client";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { changeFamilyPrincipal } from "@/lib/recovery-principal";
import { notifyAuthPrincipalChanged, type FamilyProfileSummary } from "@/lib/auth";
import { notify } from "@/lib/notifications";
import { useMenuPopover } from "@/shared/ui/useMenuPopover";

interface AvatarToneStyle {
  backgroundColor: string;
  color: string;
  borderColor: string;
}

const AVATAR_TONES: Record<string, AvatarToneStyle> = {
  terracotta: {
    backgroundColor: "var(--accent)",
    color: "var(--accent-foreground)",
    borderColor: "var(--primary)",
  },
  sage: {
    backgroundColor: "var(--success-surface)",
    color: "var(--success-foreground)",
    borderColor: "var(--success)",
  },
  cobalt: {
    backgroundColor: "var(--info-surface)",
    color: "var(--info-foreground)",
    borderColor: "var(--info)",
  },
  ochre: {
    backgroundColor: "var(--warning-surface)",
    color: "var(--warning-foreground)",
    borderColor: "var(--warning)",
  },
  sand: {
    backgroundColor: "var(--muted)",
    color: "var(--foreground)",
    borderColor: "var(--border)",
  },
};

function avatarToneStyle(color: string): AvatarToneStyle {
  return AVATAR_TONES[color] ?? AVATAR_TONES.terracotta;
}

function profileInitial(name: string): string {
  const trimmed = name.trim();
  return trimmed ? Array.from(trimmed)[0].toUpperCase() : "L";
}

function gradeBandLabel(
  t: (key: string) => string,
  gradeBand: string,
): string {
  switch (gradeBand) {
    case "primary":
      return t("familyProfiles.grade.primary");
    case "junior_high":
      return t("familyProfiles.grade.junior_high");
    case "senior_high":
      return t("familyProfiles.grade.senior_high");
    case "university":
      return t("familyProfiles.grade.university");
    default:
      return t("familyProfiles.grade.general");
  }
}

export function FamilyProfileSwitcher() {
  const { t } = useTranslation();
  const {
    enabled,
    loading,
    familyProfiles,
    activeFamilyProfileId,
    userId,
  } = useAuthStatus();
  const [open, setOpen] = useState(false);
  const [switchingId, setSwitchingId] = useState<string | null>(null);
  const menuRef = useMenuPopover<HTMLDivElement>(open, setOpen);

  const activeId = activeFamilyProfileId || userId;
  if (enabled || loading || !familyProfiles?.length || (activeId && familyProfiles.length < 2)) {
    return null;
  }

  const activeProfile: FamilyProfileSummary =
    familyProfiles.find((profile) => profile.id === activeId) ??
    familyProfiles[0];
  const activeTone = avatarToneStyle(activeProfile.avatar_color);

  async function handleSelectProfile(profile: FamilyProfileSummary) {
    if (profile.id === activeId) {
      setOpen(false);
      return;
    }
    setSwitchingId(profile.id);
    try {
      await changeFamilyPrincipal(() => manageFamilyProfiles({
        action: "switch",
        profile_id: profile.id,
      }), notifyAuthPrincipalChanged);
      setOpen(false);
    } catch (error) {
      const message =
        error instanceof Error && error.message
          ? error.message
          : t("familyProfiles.switcherLabel");
      notify(message, { tone: "error" });
    } finally {
      setSwitchingId(null);
    }
  }

  return (
    <div ref={menuRef} className="relative shrink-0">
      <button
        type="button"
        data-testid="family-profile-switcher-trigger"
        data-no-drag="true"
        aria-label={t("familyProfiles.switcherLabel")}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="dt-studio-header-btn max-w-[148px] border border-border/70 bg-secondary/65 text-[var(--foreground)]"
      >
        <span
          aria-hidden="true"
          className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-[12px] font-semibold leading-none"
          style={activeTone}
        >
          {activeId ? profileInitial(activeProfile.name) : "?"}
        </span>
        <span className="truncate text-[12.5px] font-medium">
          {activeId ? activeProfile.name : t("familyProfiles.switcherLabel")}
        </span>
        <ChevronDown
          size={13}
          strokeWidth={1.7}
          className="shrink-0 opacity-60"
          aria-hidden="true"
        />
      </button>

      {open && (
        <div
          role="menu"
          data-testid="family-profile-switcher-menu"
          data-no-drag="true"
          aria-label={t("familyProfiles.switcherLabel")}
          className="dt-popover left-auto right-0 top-[calc(100%+8px)] bottom-auto w-64 origin-top-right rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
        >
          <div className="dt-menu-label">{t("familyProfiles.switcherLabel")}</div>

          <div className="max-h-[240px] overflow-y-auto overscroll-contain">
            {familyProfiles.map((profile) => {
              const isActive = profile.id === activeId;
              const tone = avatarToneStyle(profile.avatar_color);
              return (
                <button
                  key={profile.id}
                  type="button"
                  role="menuitemradio"
                  data-testid={`family-profile-option-${profile.id}`}
                  data-no-drag="true"
                  aria-checked={isActive}
                  disabled={switchingId !== null}
                  onClick={() => void handleSelectProfile(profile)}
                  className="dt-menu-item min-h-[38px]"
                >
                  <span
                    aria-hidden="true"
                    className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[12px] font-semibold"
                    style={tone}
                  >
                    {profileInitial(profile.name)}
                  </span>
                  <span className="min-w-0 flex-1 text-left">
                    <span className="block truncate text-[13px] font-medium">
                      {profile.name}
                    </span>
                    {profile.grade_band && (
                      <span className="block truncate text-[12px] text-[var(--muted-foreground)]">
                        {gradeBandLabel(t, profile.grade_band)}
                      </span>
                    )}
                  </span>
                  {isActive && (
                    <Check
                      size={14}
                      strokeWidth={2}
                      className="shrink-0 text-[var(--primary)]"
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </div>

          <div className="dt-menu-divider" />

          <Link
            href="/settings/appearance"
            role="menuitem"
            data-testid="family-profile-manage-link"
            data-no-drag="true"
            onClick={() => setOpen(false)}
            className="dt-menu-item min-h-[34px] text-[12.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            <Settings2 size={14} strokeWidth={1.7} className="shrink-0" aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate">
              {t("familyProfiles.manageLink")}
            </span>
          </Link>
        </div>
      )}
    </div>
  );
}
