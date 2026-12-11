"use client";

import { Check, Monitor } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { WorkspaceChoiceList } from "@/components/sidebar/WorkspaceMenu";
import { THEME_PREVIEW_PALETTES } from "@/lib/design-palettes";
import { chooseQuickTheme } from "@/lib/quick-theme-preference";
import {
  getStoredThemePreference,
  type Theme,
  type ThemePreference,
} from "@/lib/theme";

const THEME_OPTIONS: ReadonlyArray<{
  id: ThemePreference;
  labelKey: string;
  preview?: Theme;
}> = [
  { id: "system", labelKey: "System" },
  { id: "light", labelKey: "Warm Paper", preview: "light" },
  { id: "dark", labelKey: "Dark", preview: "dark" },
];

export function QuickWorkspacePopover({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  return (
    <div
      role="menu"
      data-no-drag="true"
      aria-label={t("Manage workspaces")}
      className="dt-popover left-0 right-auto top-[calc(100%+8px)] bottom-auto z-[70] w-60 origin-top-left rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
    >
      <WorkspaceChoiceList onChoose={onClose} />
    </div>
  );
}

export function QuickAppearancePopover({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const currentOption = useRef<HTMLButtonElement>(null);
  const selectedPreference = getStoredThemePreference() ?? "system";
  useEffect(() => {
    // The header can open before Next has loaded this menu's chunk.
    currentOption.current?.focus({ preventScroll: true });
  }, []);
  return (
    <div
      role="menu"
      data-no-drag="true"
      aria-label={t("Theme")}
      className="dt-popover left-auto right-0 top-[calc(100%+8px)] bottom-auto z-[70] w-56 origin-top-right rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
    >
      <div className="dt-menu-label">{t("Theme")}</div>
      {THEME_OPTIONS.map((item) => {
        const palette = item.preview ? THEME_PREVIEW_PALETTES[item.preview] : null;
        const selected = selectedPreference === item.id;
        return (
          <button
            key={item.id}
            ref={selected ? currentOption : undefined}
            type="button"
            role="menuitemradio"
            data-no-drag="true"
            aria-checked={selected}
            tabIndex={-1}
            onClick={(event) => {
              const rect = event.currentTarget.getBoundingClientRect();
              const origin =
                event.clientX > 0 || event.clientY > 0
                  ? { x: event.clientX, y: event.clientY }
                  : { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
              chooseQuickTheme(item.id, origin);
              onClose();
            }}
            className="dt-menu-item"
          >
            {palette ? (
              <span
                aria-hidden="true"
                className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border"
                style={{
                  backgroundColor: palette.bg,
                  borderColor: palette.border,
                }}
              >
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: palette.primary }}
                />
              </span>
            ) : (
              <Monitor size={15} strokeWidth={1.7} className="shrink-0 opacity-75" aria-hidden="true" />
            )}
            <span className="min-w-0 flex-1 truncate">{t(item.labelKey)}</span>
            {selected && <Check size={14} strokeWidth={2} className="shrink-0 text-[var(--primary)]" />}
          </button>
        );
      })}
    </div>
  );
}
