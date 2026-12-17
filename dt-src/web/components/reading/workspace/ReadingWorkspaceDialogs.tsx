"use client";

import dynamic from "next/dynamic";
import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { AnnotationItem, OutlineRow } from "@/lib/reading-api";
import type {
  OrganizedReadingNotes,
  ReadingConversation,
  ReadingLibraryMaterial,
  ReadingWorkspace,
} from "@/lib/reading-workspace-api";

// Dialogs are only needed after an explicit workspace action.
const ConversationLinkDialog = dynamic(
  () => import("./dialogs").then((module) => module.ConversationLinkDialog),
  { ssr: false },
);
const NotebookCaptureDialog = dynamic(
  () => import("./dialogs").then((module) => module.NotebookCaptureDialog),
  { ssr: false },
);
const OrganizedNotesDialog = dynamic(
  () => import("./dialogs").then((module) => module.OrganizedNotesDialog),
  { ssr: false },
);
const WorkspaceConfirmDialog = dynamic(
  () => import("./dialogs").then((module) => module.WorkspaceConfirmDialog),
  { ssr: false },
);
const WorkspaceValueDialog = dynamic(
  () => import("./dialogs").then((module) => module.WorkspaceValueDialog),
  { ssr: false },
);

const AddMaterialsDialog = dynamic(
  () =>
    import("@/components/reading/library/AddMaterialsDialog").then(
      (module) => module.AddMaterialsDialog,
    ),
  {
    ssr: false,
    loading: () => (
      <div className="fixed inset-0 z-[100] flex items-center justify-center bg-[var(--overlay)]">
        <Loader2 size={24} className="animate-spin text-[var(--primary)]" />
      </div>
    ),
  },
);

const ReadingConceptMapModal = dynamic(
  () =>
    import("@/components/reading/ReadingConceptMapModal").then(
      (module) => module.ReadingConceptMapModal,
    ),
  { ssr: false },
);

export type WorkspaceDialog =
  | "remove"
  | "rename"
  | "mastery"
  | "add"
  | "linker"
  | "notebook"
  | "notes"
  | "knowledgeSheet";

interface ReadingWorkspaceDialogsProps {
  workspace: ReadingWorkspace;
  removeTarget: ReadingLibraryMaterial | null;
  showRename: boolean;
  showMastery: boolean;
  showAddSource: boolean;
  showLinker: boolean;
  showNotebook: boolean;
  showKnowledgeSheet?: boolean;
  activeMaterialId?: string | null;
  activeMaterialTitle?: string;
  currentLocator?: number;
  outline?: OutlineRow[];
  unitCount?: number;
  annotations?: readonly AnnotationItem[];
  organizedNotes: OrganizedReadingNotes | null;
  conversations: ReadingConversation[];
  activeConversation: ReadingConversation | null;
  onClose: (dialog: WorkspaceDialog) => void;
  onRemove: (material: ReadingLibraryMaterial) => Promise<void>;
  onRename: (title: string) => Promise<void>;
  onBuildMastery: (id: string) => Promise<void>;
  onMaterialsAdded: (workspace: ReadingWorkspace) => void;
  onSaveLinks: (ids: string[]) => Promise<void>;
  onNotebookSaved: () => void;
  onSwitchMaterial?: (material: ReadingLibraryMaterial) => void;
  onJumpToSheetSource?: (
    locator: number,
    bbox?: number[],
  ) => void;
}

/** Dialog presentation; workspace state and domain operations stay in the host. */
export function ReadingWorkspaceDialogs({
  workspace,
  removeTarget,
  showRename,
  showMastery,
  showAddSource,
  showLinker,
  showNotebook,
  showKnowledgeSheet = false,
  activeMaterialId,
  activeMaterialTitle,
  currentLocator = 1,
  outline,
  unitCount,
  annotations,
  organizedNotes,
  conversations,
  activeConversation,
  onClose,
  onRemove,
  onRename,
  onBuildMastery,
  onMaterialsAdded,
  onSaveLinks,
  onNotebookSaved,
  onSwitchMaterial,
  onJumpToSheetSource,
}: ReadingWorkspaceDialogsProps) {
  const { t } = useTranslation();
  const activeUnitCount =
    unitCount ??
    workspace.tabs.find((tab) => tab.material.material_id === activeMaterialId)?.material
      .unit_count;
  return (
    <>
      {removeTarget && (
        <WorkspaceConfirmDialog
          title={t("Remove from collection")}
          body={t(
            "Remove “{{title}}” from this collection? It stays in your library.",
            { title: removeTarget.title },
          )}
          actionLabel={t("Remove")}
          onClose={() => onClose("remove")}
          onConfirm={async () => {
            await onRemove(removeTarget);
            onClose("remove");
          }}
        />
      )}

      {showRename && (
        <WorkspaceValueDialog
          title={t("Rename collection")}
          label={t("Collection name")}
          initialValue={workspace.title}
          actionLabel={t("Save")}
          onClose={() => onClose("rename")}
          onSubmit={async (value) => {
            await onRename(value);
            onClose("rename");
          }}
        />
      )}

      {showMastery && (
        <WorkspaceValueDialog
          title={t("Build Mastery Path")}
          label={t("Choose a Mastery Path ID for this collection")}
          initialValue={`reading-${workspace.workspace_id.slice(0, 8)}`}
          actionLabel={t("Build Mastery Path")}
          onClose={() => onClose("mastery")}
          onSubmit={async (value) => {
            await onBuildMastery(value);
            onClose("mastery");
          }}
        />
      )}

      {showAddSource && (
        <AddMaterialsDialog
          mode="add"
          workspaceId={workspace.workspace_id}
          onClose={() => onClose("add")}
          onDone={({ workspace: updated }) => {
            if (updated) onMaterialsAdded(updated);
            onClose("add");
          }}
        />
      )}

      {showLinker && activeConversation && (
        <ConversationLinkDialog
          conversations={conversations}
          current={activeConversation}
          onClose={() => onClose("linker")}
          onSave={async (ids) => {
            await onSaveLinks(ids);
            onClose("linker");
          }}
        />
      )}

      {showNotebook && (
        <NotebookCaptureDialog
          workspaceId={workspace.workspace_id}
          onClose={() => onClose("notebook")}
          onSaved={() => {
            onClose("notebook");
            onNotebookSaved();
          }}
        />
      )}

      {organizedNotes && (
        <OrganizedNotesDialog
          notes={organizedNotes}
          onClose={() => onClose("notes")}
        />
      )}

      {showKnowledgeSheet && activeMaterialId && (
        <ReadingConceptMapModal
          open
          initialViewMode="sheet"
          materialId={activeMaterialId}
          materialTitle={activeMaterialTitle || workspace.title}
          currentLocator={currentLocator}
          outline={outline}
          unitCount={activeUnitCount}
          annotations={annotations}
          onJumpToLocator={(targetLocator, sourceId, bboxNorm) => {
            const targetTab = sourceId
              ? workspace.tabs.find((tab) => tab.material.material_id === sourceId)
              : undefined;
            if (targetTab && targetTab.material.material_id !== workspace.active_material_id) {
              onSwitchMaterial?.(targetTab.material);
            }
            const scaledBbox =
              bboxNorm && bboxNorm.length === 4
                ? bboxNorm.map((v) => Math.round(v * 1000))
                : undefined;
            onJumpToSheetSource?.(targetLocator, scaledBbox);
          }}
          onClose={() => onClose("knowledgeSheet")}
        />
      )}
    </>
  );
}
