"use client";

import { MoreHorizontal } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import {
  type WorkspaceMenuHost,
  type WorkspaceMenuItem,
  type WorkspaceMenuSection,
} from "@/components/reading/workspace-menu-context";
import { MenuItem } from "./WorkspaceChrome";
import Tooltip from "@/shared/ui/Tooltip";

export type WorkspaceMenuSections = Partial<
  Record<WorkspaceMenuSection, WorkspaceMenuItem[]>
>;

/**
 * The collector behind the workspace's single ⋯.
 *
 * The reader and the companion hand their ⋯ items up through the host, so
 * the page has one ⋯ instead of three a hand's width apart.
 */
export function useWorkspaceMenuHost(): {
  host: WorkspaceMenuHost;
  sections: WorkspaceMenuSections;
} {
  const [sections, setSections] = useState<WorkspaceMenuSections>({});
  const host = useMemo<WorkspaceMenuHost>(
    () => ({
      register: (section, items) =>
        setSections((current) =>
          current[section] === (items ?? undefined)
            ? current
            : { ...current, [section]: items ?? undefined },
        ),
    }),
    [],
  );
  return { host, sections };
}

export function WorkspaceMenu({
  collection,
  sections,
}: {
  /** What acts on the whole collection; always first. */
  collection: WorkspaceMenuItem[];
  sections: WorkspaceMenuSections;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [menuPos, setMenuPos] = useState<{ top: number; right: number }>({
    top: 44,
    right: 12,
  });

  useLayoutEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect || (rect.width === 0 && rect.height === 0)) {
        setMenuPos({ top: 44, right: 12 });
        return;
      }
      setMenuPos({
        top: Math.max(8, Math.round(rect.bottom + 4)),
        right: Math.max(8, Math.round(window.innerWidth - rect.right)),
      });
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  const groups: Array<[string, string, WorkspaceMenuItem[] | undefined]> = [
    ["collection", t("Collection"), collection],
    ["material", t("Document"), sections.material],
    ["conversation", t("Conversation"), sections.conversation],
  ];

  return (
    <div className="relative">
      <Tooltip label={t("More")} suppressed={open}>
        <button
          ref={triggerRef}
          type="button"
          data-liquid-control="icon"
          onClick={() => setOpen((current) => !current)}
          className="flex size-7 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)]"
          aria-label={t("More")}
          aria-haspopup="menu"
          aria-expanded={open}
        >
          <MoreHorizontal size={14} />
        </button>
      </Tooltip>
      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <>
            <div
              className="fixed inset-0 z-popover"
              onClick={() => setOpen(false)}
            />
            <div
              role="menu"
              data-no-drag="true"
              aria-label={t("More")}
              style={{
                top: menuPos.top,
                right: menuPos.right,
                maxHeight: `min(560px, 76dvh, calc(100dvh - ${menuPos.top + 12}px))`,
              }}
              className="fixed z-modal w-64 overflow-y-auto overscroll-contain rounded-lg border border-[var(--border)] bg-[var(--card)] p-1 text-[12px] shadow-md dark:bg-[var(--popover)]"
            >
              {groups.map(([key, heading, items], index) => {
                if (!items?.length) return null;
                return (
                  <div key={key}>
                    {index > 0 && (
                      <div
                        className="mx-1.5 my-1 h-px bg-[var(--border)]"
                        aria-hidden
                      />
                    )}
                    <p className="px-2.5 pb-0.5 pt-1.5 text-[10.5px] font-medium text-[var(--muted-foreground)]">
                      {heading}
                    </p>
                    {items.map((item) => (
                      <MenuItem
                        key={item.key}
                        icon={item.icon}
                        label={item.label}
                        hint={item.hint}
                        active={item.active}
                        spinning={item.spinning}
                        disabled={item.disabled}
                        mobileOnly={item.mobileOnly}
                        onClick={() => {
                          // A toggle stays open so the learner sees it flip.
                          if (item.active === undefined) setOpen(false);
                          item.onSelect();
                        }}
                      />
                    ))}
                  </div>
                );
              })}
            </div>
          </>,
          document.body,
        )}
    </div>
  );
}
