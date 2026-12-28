"use client";

import dynamic from "next/dynamic";
import { createPortal } from "react-dom";
import { useState, type ComponentProps, type RefObject } from "react";
import type { FilePreviewSource } from "@/components/chat/preview/previewerFor";
import SessionViewerPanel, {
  type SessionViewerPanelHandle,
} from "@/components/chat/home/LazySessionViewerPanel";
import type { SessionViewerPanelProps } from "@/components/chat/home/SessionViewerPanel";
import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import type { SelectedBookReference } from "@/lib/book-references";
import type { SelectedReadingReference } from "@/lib/reading-references";
import type { SelectedRecord } from "@/lib/notebook-selection-types";
import type { SpaceMemoryFile } from "@/lib/space-items";
import type PageCustomizeDialogType from "@/components/customization/PageCustomizeDialog";
import type SaveToNotebookModalType from "@/components/notebook/SaveToNotebookModal";

const PageCustomizeDialog = dynamic(
  () => import("@/components/customization/PageCustomizeDialog"),
);
const NotebookRecordPicker = dynamic(
  () => import("@/components/notebook/NotebookRecordPicker"),
  { ssr: false },
);
const HistorySessionPicker = dynamic(
  () => import("@/components/chat/HistorySessionPicker"),
  { ssr: false },
);
const QuestionBankPicker = dynamic(
  () => import("@/components/chat/QuestionBankPicker"),
  { ssr: false },
);
const MemoryPicker = dynamic(() => import("@/components/chat/MemoryPicker"), {
  ssr: false,
});
const ReadingReferencePicker = dynamic(
  () => import("@/components/chat/ReadingReferencePicker"),
  { ssr: false },
);
const SaveToNotebookModal = dynamic(
  () => import("@/components/notebook/SaveToNotebookModal"),
  { ssr: false },
);
const FilePreviewDrawer = dynamic(
  () => import("@/components/chat/preview/FilePreviewDrawer"),
  { ssr: false },
);
const CitationPeekDrawer = dynamic(
  () => import("@/components/chat/home/CitationPeekDrawer"),
  { ssr: false },
);
import type { CitationPeekRequest } from "@/components/chat/home/CitationPeekDrawer";

export interface ChatCompanionDockProps {
  showNotebookPicker: boolean;
  onCloseNotebookPicker: () => void;
  onApplyNotebookRecords: (records: SelectedRecord[]) => void;

  showBookPicker: boolean;
  selectedBookReferences: SelectedBookReference[];
  onCloseBookPicker: () => void;
  onApplyBookReferences: (refs: SelectedBookReference[]) => void;

  showReadingPicker: boolean;
  selectedReadingReferences: SelectedReadingReference[];
  onCloseReadingPicker: () => void;
  onApplyReadingReferences: (refs: SelectedReadingReference[]) => void;

  showHistoryPicker: boolean;
  onCloseHistoryPicker: () => void;
  onApplyHistorySessions: (sessions: SelectedHistorySession[]) => void;

  showQuestionBankPicker: boolean;
  selectedQuestionEntries: SelectedQuestionEntry[];
  onCloseQuestionBankPicker: () => void;
  onApplyQuestionEntries: (entries: SelectedQuestionEntry[]) => void;

  showMemoryPicker: boolean;
  selectedMemoryFiles: SpaceMemoryFile[];
  onCloseMemoryPicker: () => void;
  onApplyMemoryFiles: (files: SpaceMemoryFile[]) => void;

  customizeOpen: boolean;
  customizationValue: ComponentProps<typeof PageCustomizeDialogType>["initial"];
  visibleCapabilities: ComponentProps<typeof PageCustomizeDialogType>["capabilities"];
  onCloseCustomize: () => void;

  showSaveModal: boolean;
  chatSavePayload: ComponentProps<typeof SaveToNotebookModalType>["payload"];
  chatSaveMessages?: ComponentProps<typeof SaveToNotebookModalType>["messages"];
  onCloseSaveModal: () => void;
  onNotebookSaved?: ComponentProps<typeof SaveToNotebookModalType>["onSaved"];

  previewSource: FilePreviewSource | null;
  onClosePreview: () => void;

  citationPeek?: CitationPeekRequest | null;
  onCloseCitationPeek?: () => void;

  viewerPanelRef: RefObject<SessionViewerPanelHandle | null>;
  viewerProps: SessionViewerPanelProps;
}

export function ChatCompanionDock({
  showNotebookPicker,
  onCloseNotebookPicker,
  onApplyNotebookRecords,
  showBookPicker,
  selectedBookReferences,
  onCloseBookPicker,
  onApplyBookReferences,
  showReadingPicker,
  selectedReadingReferences,
  onCloseReadingPicker,
  onApplyReadingReferences,
  showHistoryPicker,
  onCloseHistoryPicker,
  onApplyHistorySessions,
  showQuestionBankPicker,
  selectedQuestionEntries,
  onCloseQuestionBankPicker,
  onApplyQuestionEntries,
  showMemoryPicker,
  selectedMemoryFiles,
  onCloseMemoryPicker,
  onApplyMemoryFiles,
  customizeOpen,
  customizationValue,
  visibleCapabilities,
  onCloseCustomize,
  showSaveModal,
  chatSavePayload,
  chatSaveMessages,
  onCloseSaveModal,
  onNotebookSaved,
  previewSource,
  onClosePreview,
  citationPeek = null,
  onCloseCitationPeek,
  viewerPanelRef,
  viewerProps,
}: ChatCompanionDockProps) {
  const [previewMounted, setPreviewMounted] = useState(previewSource !== null);
  if (previewSource !== null && !previewMounted) {
    setPreviewMounted(true);
  }
  const [citationPeekMounted, setCitationPeekMounted] = useState(
    citationPeek !== null,
  );
  if (citationPeek !== null && !citationPeekMounted) {
    setCitationPeekMounted(true);
  }
  return (
    <>
      <NotebookRecordPicker
        open={showNotebookPicker}
        onClose={onCloseNotebookPicker}
        onApply={onApplyNotebookRecords}
      />
      <ReadingReferencePicker
        open={showReadingPicker}
        initialReferences={selectedReadingReferences}
        onClose={onCloseReadingPicker}
        onApply={onApplyReadingReferences}
      />
      <HistorySessionPicker
        open={showHistoryPicker}
        onClose={onCloseHistoryPicker}
        onApply={onApplyHistorySessions}
      />
      <QuestionBankPicker
        open={showQuestionBankPicker}
        initialSelected={selectedQuestionEntries}
        onClose={onCloseQuestionBankPicker}
        onApply={onApplyQuestionEntries}
      />
      <MemoryPicker
        open={showMemoryPicker}
        initialFiles={selectedMemoryFiles}
        onClose={onCloseMemoryPicker}
        onApply={onApplyMemoryFiles}
      />
      {customizeOpen &&
        createPortal(
          <PageCustomizeDialog
            page="chat"
            initial={customizationValue}
            capabilities={visibleCapabilities}
            onClose={onCloseCustomize}
          />,
          document.body,
        )}
      <SaveToNotebookModal
        open={showSaveModal}
        payload={chatSavePayload}
        messages={chatSaveMessages}
        onClose={onCloseSaveModal}
        onSaved={onNotebookSaved}
      />
      {previewMounted ? (
        <FilePreviewDrawer
          open={previewSource !== null}
          source={previewSource}
          onClose={onClosePreview}
        />
      ) : null}
      {citationPeekMounted && onCloseCitationPeek ? (
        <CitationPeekDrawer
          request={citationPeek}
          onClose={onCloseCitationPeek}
        />
      ) : null}
      <SessionViewerPanel ref={viewerPanelRef} {...viewerProps} />
    </>
  );
}
