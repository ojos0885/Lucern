"use client";

import { memo } from "react";
import dynamic from "next/dynamic";
import { Loader2 } from "lucide-react";
import { ReaderPane } from "@/components/reading/ReaderPane";
import ReadingProgressLine from "@/components/reading/ReadingProgressLine";
import type { ReaderHeading } from "@/lib/reading-outline";
import type { ReadingBookmark } from "@/lib/reading-api";
import { isArchivedVideo } from "@/lib/reading-failure";
import {
  retryReadingMaterial,
  type ReadingLibraryMaterial,
  type SubtitleCueDetail,
} from "@/lib/reading-workspace-api";
import type { TranscriptRow } from "./types";
import type { ReadingLayoutPreset } from "./useReadingPanelLayout";
import {
  EmptyWorkspace,
  MaterialFailure,
  MaterialProcessing,
} from "./WorkspaceChrome";
import { ReadingFocusBar } from "./ReadingWorkspaceActions";

const MediaReadingStage = dynamic(
  () => import("./MediaReadingStage").then((module) => module.MediaReadingStage),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full items-center justify-center">
        <Loader2 size={24} className="animate-spin text-[var(--primary)]" />
      </div>
    ),
  },
);

export const ReadingWorkspaceStage = memo(function ReadingWorkspaceStage({
  workspaceId,
  sessionId,
  activePreset,
  restorePreset,
  isDesktopWide,
  isMedia,
  activeTabMaterial,
  material,
  activeLocator,
  linkedSessionIds,
  transcript,
  transcriptUnavailable,
  chaptersOnly,
  transcriptProgress,
  ensureTranscriptRange,
  subtitleEditable,
  applySubtitleCueCorrection,
  onRefresh,
  documentJump,
  openCompare,
  breakdownRequested,
  breakdownBusy,
  onHeadingsChange,
  onActiveHeadingChange,
  onLocatorChange,
  onSearchOpen,
  reportViewportLocator,
  headingJump,
  cameFromQuestions,
  bookmarks,
  onToggleBookmark,
  onCloseReader,
  onOpenAddSource,
  onOpenOutline,
  onOpenCompanion,
  onApplyPreset,
  headSlot = null,
  onExclusivePanelOpen,
  onExclusivePanelClose,
  closeExclusivePanelsNonce = 0,
}: {
  workspaceId: string;
  sessionId: string | null;
  activePreset: ReadingLayoutPreset | null;
  restorePreset: ReadingLayoutPreset;
  isDesktopWide: boolean;
  isMedia: boolean;
  activeTabMaterial: ReadingLibraryMaterial | null;
  material: {
    revision?: number;
    unit?: string;
    unit_refs?: { locator: number; source_href: string; title: string }[];
  } | null;
  activeLocator: number;
  linkedSessionIds: string[];
  transcript: TranscriptRow[];
  transcriptUnavailable: boolean;
  chaptersOnly: boolean;
  transcriptProgress?: { loaded: number; total: number; loadingMore: boolean };
  ensureTranscriptRange?: (firstLocator: number, count?: number) => unknown;
  subtitleEditable: boolean;
  applySubtitleCueCorrection: (saved: SubtitleCueDetail) => void;
  onRefresh: () => Promise<void>;
  documentJump: {
    locator: number;
    bbox?: number[];
    bboxSpace?: "normalised";
    quote?: string;
    flashColor?: "yellow" | "green" | "blue" | "pink" | "purple";
    pulse?: boolean;
    nonce: number;
  } | null;
  openCompare: boolean;
  breakdownRequested?: boolean;
  breakdownBusy?: boolean;
  onHeadingsChange: (headings: ReaderHeading[]) => void;
  onActiveHeadingChange: (id: string | null) => void;
  onLocatorChange: (locator: number) => void;
  onSearchOpen?: () => void;
  reportViewportLocator: (locator: number) => void;
  headingJump: {
    id: string;
    nonce: number;
    locator?: number;
    sourceHref?: string;
  } | null;
  cameFromQuestions: boolean;
  bookmarks: ReadingBookmark[];
  onToggleBookmark: (locator: number, label?: string) => void;
  onCloseReader: () => void;
  onOpenAddSource: () => void;
  onOpenOutline: () => void;
  onOpenCompanion: () => void;
  onApplyPreset: (preset: ReadingLayoutPreset) => void;
  headSlot?: HTMLElement | null;
  onExclusivePanelOpen?: (panel: "mindmap" | "scratchpad") => void;
  onExclusivePanelClose?: (panel: "mindmap" | "scratchpad") => void;
  closeExclusivePanelsNonce?: number;
}) {
  return (
    <section
      data-focus-preset={activePreset ?? undefined}
      className="relative isolate min-h-0 min-w-0 overflow-hidden border-r border-[var(--border)] bg-[var(--secondary)] dark:border-[var(--border)] dark:bg-[var(--secondary)]"
    >
      {isDesktopWide &&
      activePreset === "focus" &&
      !isMedia &&
      activeTabMaterial?.status === "ready" ? (
        <ReadingFocusBar
          onOpenOutline={onOpenOutline}
          onOpenCompanion={onOpenCompanion}
          onExitFocus={() => onApplyPreset(restorePreset)}
        />
      ) : null}
      {!activeTabMaterial ? (
        <EmptyWorkspace onAdd={onOpenAddSource} />
      ) : activeTabMaterial.status === "failed" ||
        (isArchivedVideo(activeTabMaterial) &&
          activeTabMaterial.status !== "ready") ? (
        <MaterialFailure
          material={activeTabMaterial}
          onRetry={async () => {
            await retryReadingMaterial(activeTabMaterial.material_id);
            await onRefresh();
          }}
        />
      ) : activeTabMaterial.status !== "ready" ? (
        <MaterialProcessing material={activeTabMaterial} />
      ) : isMedia ? (
        <MediaReadingStage
          key={activeTabMaterial.material_id}
          material={activeTabMaterial}
          title={activeTabMaterial.title}
          refs={material?.unit_refs ?? []}
          transcript={material?.unit === "segment" ? transcript : []}
          transcriptUnavailable={transcriptUnavailable}
          chaptersOnly={chaptersOnly}
          activeLocator={activeLocator}
          revision={material?.revision ?? 1}
          workspaceId={workspaceId}
          linkedSessionIds={linkedSessionIds}
          transcriptProgress={transcriptProgress}
          ensureTranscriptRange={ensureTranscriptRange}
          subtitleEditable={subtitleEditable}
          onSubtitleCueSaved={applySubtitleCueCorrection}
          onRefresh={onRefresh}
          onLocatorChange={(locator) => {
            onLocatorChange(locator);
            reportViewportLocator(locator);
          }}
        />
      ) : (
        <div className="h-full [&>div]:border-r-0">
          <ReaderPane
            expectedMaterialId={activeTabMaterial.material_id}
            sessionId={sessionId}
            externalJump={documentJump}
            openCompare={openCompare}
            breakdownRequested={breakdownRequested}
            breakdownBusy={breakdownBusy}
            onHeadingsChange={onHeadingsChange}
            onActiveHeadingChange={onActiveHeadingChange}
            onLocatorChange={onLocatorChange}
            onSearchOpen={onSearchOpen}
            workspaceId={workspaceId}
            headingJump={headingJump}
            ownAnnotationList={cameFromQuestions}
            bookmarks={bookmarks}
            onToggleBookmark={onToggleBookmark}
            onClose={onCloseReader}
            headSlot={headSlot}
            onExclusivePanelOpen={onExclusivePanelOpen}
            onExclusivePanelClose={onExclusivePanelClose}
            closeExclusivePanelsNonce={closeExclusivePanelsNonce}
          />
        </div>
      )}

      <ReadingProgressLine />
    </section>
  );
});
