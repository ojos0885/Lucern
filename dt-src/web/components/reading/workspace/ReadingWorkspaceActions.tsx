"use client";

/**
 * The reading workspace's right-hand action cluster.
 *
 * Extracted from the page shell so the shell stays a layout: every control here
 * is a label plus a callback, and none of them needs the page's state shape
 * beyond the booleans below. The left half of the bar (back, contents toggle,
 * the title that renames, add material) stays in the shell — the contents
 * toggle is part of the layout the shell owns.
 */

import {
  BookOpen,
  Expand,
  Focus,
  ListChecks,
  MessagesSquare,
  Minimize2,
  Network,
  PanelRightClose,
  PanelRightOpen,
  SquarePen,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import type { WorkspaceMenuItem } from "@/components/reading/workspace-menu-context";
import { SegmentedChoice } from "@/shared/ui/SegmentedChoice";
import Tooltip from "@/shared/ui/Tooltip";
import { useReadingStudioCopy } from "@/hooks/useReadingStudioCopy";
import { PageToolButtons, ReadAloudButton, useMobilePageToolMenu } from "./ReadAloudButton";
import { WorkspaceMenu, type WorkspaceMenuSections } from "./WorkspaceMenu";
import type { ReadingLayoutPreset } from "./useReadingPanelLayout";

export interface ReadingWorkspaceActionsProps {
  notice: string;
  /** False while the material is missing or still parsing: the page tools wait. */
  materialReady: boolean;
  streaming: boolean;
  onQuiz: () => void;
  onChapterStudy?: () => void;
  onOpenKnowledgeSheet?: () => void;
  learning: boolean;
  onToggleLearning: () => void;
  menuSections: WorkspaceMenuSections;
  collectionMenu: WorkspaceMenuItem[];
  onNewConversation: () => void;
  canStartConversation: boolean;
  companionOpen: boolean;
  onToggleCompanion: () => void;
  /** Deprecated: kept optional for test/caller compatibility. */
  isDesktopWide?: boolean;
  companionFocus?: boolean;
  onToggleCompanionFocus?: () => void;
  showLayoutStrip?: boolean;
  activePreset?: ReadingLayoutPreset | null;
  onApplyLayoutPreset?: (preset: ReadingLayoutPreset) => void;
}

const ICON_BUTTON =
  "flex size-7 shrink-0 items-center justify-center rounded-md transition-colors hover:bg-muted pointer-coarse:size-11";

export function ReadingWorkspaceActions({
  notice,
  materialReady,
  streaming,
  onQuiz,
  onChapterStudy,
  onOpenKnowledgeSheet,
  learning,
  onToggleLearning,
  menuSections,
  collectionMenu,
  onNewConversation,
  canStartConversation,
  companionOpen,
  onToggleCompanion,
  activePreset = "reading",
  onApplyLayoutPreset,
  showLayoutStrip = false,
}: ReadingWorkspaceActionsProps) {
  const { t } = useTranslation();
  const learningLabel = learning ? t("Exit learning mode") : t("Fullscreen learning");
  const mobileTools = useMobilePageToolMenu({ materialReady, streaming, onQuiz });

  const extraMaterialItems: WorkspaceMenuItem[] = [];
  if (onOpenKnowledgeSheet) {
    extraMaterialItems.push({
      key: "knowledge-sheet",
      icon: Network,
      label: t("knowledgeSheet.readerEntryMenu", {
        defaultValue: "全景知识挂图 / 一页纸速查图谱",
      }),
      disabled: !materialReady,
      onSelect: onOpenKnowledgeSheet,
    });
  }
  if (onChapterStudy) {
    extraMaterialItems.push({
      key: "chapter-study",
      icon: ListChecks,
      label: t("Chapter goals and journal"),
      disabled: !materialReady,
      onSelect: onChapterStudy,
    });
  }

  const extraConversationItems: WorkspaceMenuItem[] = [
    {
      key: "new-conversation",
      icon: SquarePen,
      label: t("New conversation"),
      disabled: !canStartConversation,
      onSelect: onNewConversation,
    },
  ];

  const sections = {
    ...menuSections,
    material: [
      ...mobileTools,
      ...extraMaterialItems,
      ...(menuSections.material ?? []),
    ],
    conversation: [
      ...extraConversationItems,
      ...(menuSections.conversation ?? []),
    ],
  };
  const layouts = [
    { value: "reading", icon: BookOpen, label: t("Reading layout") },
    { value: "discussion", icon: MessagesSquare, label: t("Reading and discussion") },
    { value: "focus", icon: Focus, label: t("Focus on document") },
  ] as const;
  const layoutItems: WorkspaceMenuItem[] = onApplyLayoutPreset && !showLayoutStrip
    ? layouts.map(({ value, label, icon }) => ({
        key: `layout-${value}`, icon, label, onSelect: () => onApplyLayoutPreset(value),
      }))
    : [];

  return (
    <div className="ml-auto flex shrink-0 items-center gap-0.5">
      {onApplyLayoutPreset && showLayoutStrip && (
        <div className="mr-1.5" data-reading-presets="true">
          <SegmentedChoice iconsOnly label={t("Reading layout")} value={activePreset}
            options={layouts} onChange={onApplyLayoutPreset} />
        </div>
      )}
      {notice && (
        <span className="hidden max-w-[220px] truncate px-2 text-xs text-[var(--muted-foreground)] 2xl:inline">
          {notice}
        </span>
      )}
      {/* Below md the same actions live in the menu, leaving room for the title. */}
      <span data-desktop-page-tools="" className="hidden md:contents">
        {onOpenKnowledgeSheet ? (
          <Tooltip
            label={t("knowledgeSheet.readerEntryTooltip", {
              defaultValue: "全景知识挂图",
            })}
          >
            <button
              type="button"
              data-liquid-control="icon"
              data-testid="reading-knowledge-sheet-trigger"
              disabled={!materialReady}
              onClick={onOpenKnowledgeSheet}
              className={`${ICON_BUTTON} text-[var(--muted-foreground)] hover:text-[var(--primary)] disabled:opacity-40`}
              aria-label={t("knowledgeSheet.readerEntryTooltip", {
                defaultValue: "全景知识挂图",
              })}
            >
              <Network size={14} aria-hidden="true" />
            </button>
          </Tooltip>
        ) : null}
        <ReadAloudButton disabled={!materialReady} />
        <PageToolButtons disabled={!materialReady || streaming} onQuiz={onQuiz} />
      </span>

      {/* An icon, like every other control on this bar: as the only labelled
          button it read as the page's primary action. */}
      <Tooltip label={learningLabel}>
        <button
          type="button"
          data-liquid-control="icon"
          onClick={onToggleLearning}
          className={`${ICON_BUTTON} ${
            learning
              ? "text-[var(--primary)]"
              : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          }`}
          aria-pressed={learning}
          aria-label={learningLabel}
        >
          {learning ? <Minimize2 size={14} /> : <Expand size={14} />}
        </button>
      </Tooltip>
      <WorkspaceMenu
        sections={sections}
        collection={[...layoutItems, ...collectionMenu]}
      />
      <Tooltip label={t("Reading companion")}>
        <button
          type="button"
          data-liquid-control="icon"
          data-companion-trigger=""
          onClick={onToggleCompanion}
          className={`flex size-7 pointer-coarse:size-11 items-center justify-center rounded-md transition-colors hover:bg-[var(--muted)] ${
            companionOpen ? "text-[var(--primary)]" : "text-[var(--muted-foreground)]"
          }`}
          aria-label={t("Reading companion")}
          aria-expanded={companionOpen}
        >
          {companionOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
        </button>
      </Tooltip>
    </div>
  );
}

export function ReadingFocusBar({
  onOpenOutline,
  onOpenCompanion,
  onExitFocus,
}: {
  onOpenOutline: () => void;
  onOpenCompanion: () => void;
  onExitFocus: () => void;
}) {
  const studioCopy = useReadingStudioCopy();
  return (
    <div
      data-reading-focus-bar="true"
      className="pointer-events-auto absolute right-4 top-3 z-20 hidden items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--popover)] px-2 py-1 text-xs font-medium text-[var(--popover-foreground)] shadow-sm lg:inline-flex"
    >
      <button
        type="button"
        data-liquid-control="button"
        onClick={onOpenOutline}
        className="rounded-full px-2 py-0.5 hover:bg-[var(--muted)]"
      >
        {studioCopy("outline_short")}
      </button>
      <button
        type="button"
        data-liquid-control="button"
        onClick={onOpenCompanion}
        className="rounded-full px-2 py-0.5 hover:bg-[var(--muted)]"
      >
        {studioCopy("companion_short")}
      </button>
      <button
        type="button"
        data-liquid-control="button"
        onClick={onExitFocus}
        className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[var(--foreground)] hover:opacity-85"
      >
        {studioCopy("exit_focus")}
      </button>
    </div>
  );
}
