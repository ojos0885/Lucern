"use client";

import { Fragment, memo, useEffect, useRef, useState } from "react";
import {
  BookMarked,
  ChevronDown,
  ChevronRight,
  Database,
  Paperclip,
  UserRound,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { SPACE_ITEMS } from "@/lib/space-items";
import { setPickerOrigin } from "@/lib/picker-origin";

type SelectableSpaceKey =
  | "attach"
  | "knowledge"
  | "chat_history"
  | "books"
  | "reading"
  | "notebooks"
  | "question_bank"
  | "persona"
  | "memory";

export interface ChatSpaceSelectionCounts {
  attachments: number;
  knowledge: number;
  chatHistory: number;
  books?: number;
  reading: number;
  notebooks: number;
  questionBank: number;
  persona: number;
  memory: number;
}

interface ChatSpaceMenuProps {
  variant: "toolbar" | "mention" | "resources";
  query?: string;
  selectedCounts: ChatSpaceSelectionCounts;
  /** Hide the Knowledge entry when no knowledge bases are configured. */
  knowledgeAvailable?: boolean;
  /**
   * Hide the Persona entry. The main chat sets this to false — its
   * persona lives in the standalone toolbar selector (and `/persona`),
   * not in this menu. The quiz follow-up keeps the entry: this menu is
   * its only persona entry point.
   */
  personaAvailable?: boolean;
  /** Show imported Reading materials on surfaces that wire its picker. */
  readingAvailable?: boolean;
  onSelectItem: (key: SelectableSpaceKey) => void;
}

const PRIMARY_KEYS = new Set<SelectableSpaceKey>([
  "reading",
  "question_bank",
  "attach",
]);

const ITEM_ORDER: SelectableSpaceKey[] = [
  "reading",
  "question_bank",
  "attach",
  "knowledge",
  "notebooks",
  "chat_history",
  "memory",
  "persona",
];

function countFor(
  key: SelectableSpaceKey,
  counts: ChatSpaceSelectionCounts,
): number {
  switch (key) {
    case "attach":
      return counts.attachments;
    case "knowledge":
      return counts.knowledge;
    case "chat_history":
      return counts.chatHistory;
    case "books":
      return counts.books ?? 0;
    case "reading":
      return counts.reading;
    case "notebooks":
      return counts.notebooks;
    case "question_bank":
      return counts.questionBank;
    case "persona":
      return counts.persona;
    case "memory":
      return counts.memory;
    default:
      return 0;
  }
}

export default memo(function ChatSpaceMenu({
  variant,
  query = "",
  selectedCounts,
  knowledgeAvailable = true,
  personaAvailable = true,
  readingAvailable = false,
  onSelectItem,
}: ChatSpaceMenuProps) {
  const { t } = useTranslation();
  const compact = variant !== "mention";
  const isMention = variant === "mention";
  const trimmedQuery = query.trim().toLowerCase();

  const items = ITEM_ORDER.filter((key) => {
    if (key === "knowledge") return knowledgeAvailable;
    if (key === "persona") return personaAvailable;
    if (key === "reading") return readingAvailable;
    return true;
  })
    .map((key) => {
      if (key === "attach") {
        return {
          key,
          label: "Attach files",
          description: "Upload images, Office docs, code & text.",
          icon: Paperclip,
        };
      }
      if (key === "knowledge") {
        return {
          key,
          label: "Knowledge",
          description: "Search the selected knowledge bases.",
          icon: Database,
        };
      }
      if (key === "reading") {
        return {
          key,
          label: "Reading",
          description: "Reference imported reading sections in chat.",
          icon: BookMarked,
        };
      }
      if (key === "persona") {
        return {
          key,
          label: "Persona",
          description: "Apply a behavior persona for this turn.",
          icon: UserRound,
        };
      }
      return SPACE_ITEMS.find((it) => it.key === key)!;
    })
    .filter(Boolean)
    .filter((item) => t(item.label).toLowerCase().includes(trimmedQuery));

  const primaryItems = items.filter((item) =>
    PRIMARY_KEYS.has(item.key as SelectableSpaceKey),
  );
  const secondaryItems = items.filter(
    (item) => !PRIMARY_KEYS.has(item.key as SelectableSpaceKey),
  );
  const secondarySelectedCount = secondaryItems.reduce(
    (sum, item) => sum + countFor(item.key as SelectableSpaceKey, selectedCounts),
    0,
  );
  const [moreExpanded, setMoreExpanded] = useState(
    () => secondarySelectedCount > 0,
  );
  const showSecondary =
    isMention || trimmedQuery.length > 0 || moreExpanded;

  const [activeIdx, setActiveIdx] = useState(0);
  const activeIdxRef = useRef(activeIdx);
  const itemsRef = useRef(items);
  const onSelectItemRef = useRef(onSelectItem);
  useEffect(() => {
    activeIdxRef.current = activeIdx;
  }, [activeIdx]);
  useEffect(() => {
    itemsRef.current = items;
  }, [items]);
  useEffect(() => {
    onSelectItemRef.current = onSelectItem;
  }, [onSelectItem]);

  useEffect(() => {
    if (!isMention) return;
    const handler = (e: KeyboardEvent) => {
      const list = itemsRef.current;
      if (list.length === 0) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((i) => (i + 1) % list.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((i) => (i - 1 + list.length) % list.length);
      } else if (e.key === "Enter") {
        const item = list[activeIdxRef.current];
        if (!item) return;
        e.preventDefault();
        onSelectItemRef.current(item.key as SelectableSpaceKey);
      }
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [isMention]);

  const renderRow = (
    item: (typeof items)[number],
    idx: number,
  ) => {
    const { key, label, description, icon: Icon } = item;
    const count = countFor(key as SelectableSpaceKey, selectedCounts);
    const isActive = isMention && idx === activeIdx;
    const opensPicker = key !== "attach";
    return (
      <Fragment key={key}>
        <button
          type="button"
          role={isMention ? "option" : undefined}
          aria-selected={isMention ? isActive : undefined}
          onMouseEnter={isMention ? () => setActiveIdx(idx) : undefined}
          onClick={(e) => {
            setPickerOrigin(e.currentTarget.getBoundingClientRect());
            onSelectItem(key as SelectableSpaceKey);
          }}
          className={`${variant === "resources" && key === "attach" ? "col-span-2" : ""} flex w-full items-center gap-2.5 text-left transition-[background-color,transform] active:scale-[0.98] active:bg-muted/70 ${
            isActive || count > 0 ? "bg-primary/[0.07]" : "hover:bg-muted/40"
          } ${
            compact ? "px-3 py-2 text-[12px]" : "rounded-xl px-3 py-2.5 text-[13px]"
          }`}
        >
          <Icon
            size={15}
            strokeWidth={1.7}
            className={`shrink-0 ${count > 0 ? "text-[var(--primary)]" : "text-[var(--muted-foreground)]"}`}
          />
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium text-[var(--foreground)]">
              {t(label)}
            </span>
            {!compact && (
              <span className="mt-0.5 block truncate text-[11px] text-[var(--muted-foreground)]">
                {t(description)}
              </span>
            )}
          </span>
          {count > 0 && (
            <span className="shrink-0 rounded-full bg-primary/10 px-1.5 py-px text-[9px] font-semibold text-[var(--primary)]">
              {count}
            </span>
          )}
          {opensPicker && (
            <ChevronRight
              size={14}
              strokeWidth={1.8}
              className="shrink-0 text-muted-foreground/55"
            />
          )}
        </button>
      </Fragment>
    );
  };

  return (
    <div
      role={isMention ? "listbox" : undefined}
      aria-label={isMention ? t("Reference space") : undefined}
      className={
        variant === "resources"
          ? "w-full py-1"
          : `rounded-xl border border-[var(--border)] bg-[var(--popover)] shadow-lg ${
              compact ? "w-[280px] py-1.5" : "w-64 p-2"
            }`
      }
    >
      <div
        className={
          variant === "resources"
            ? "grid grid-cols-2"
            : compact
              ? ""
              : "space-y-1"
        }
      >
        {isMention
          ? items.map((item, idx) => renderRow(item, idx))
          : (
            <>
              {primaryItems.map((item, idx) => renderRow(item, idx))}
              {secondaryItems.length > 0 && (
                <div
                  className={
                    variant === "resources"
                      ? "col-span-2 border-t border-border/60 pt-1"
                      : "mx-2 my-1 border-t border-border/60 pt-1"
                  }
                >
                  <button
                    type="button"
                    data-testid="chat-space-more-toggle"
                    aria-expanded={showSecondary}
                    onClick={() => setMoreExpanded((prev) => !prev)}
                    className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-[11.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-muted/40 hover:text-[var(--foreground)]"
                  >
                    <span>{t("More context")}</span>
                    <span className="inline-flex items-center gap-1">
                      {secondarySelectedCount > 0 && (
                        <span className="rounded-full bg-primary/10 px-1.5 py-px text-[9px] font-semibold text-[var(--primary)]">
                          {secondarySelectedCount}
                        </span>
                      )}
                      {showSecondary ? (
                        <ChevronDown size={13} />
                      ) : (
                        <ChevronRight size={13} />
                      )}
                    </span>
                  </button>
                </div>
              )}
              {showSecondary &&
                secondaryItems.map((item, idx) =>
                  renderRow(item, primaryItems.length + idx),
                )}
            </>
          )}
      </div>
    </div>
  );
});
