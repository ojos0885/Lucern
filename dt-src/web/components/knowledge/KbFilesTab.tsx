"use client";

import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { BookOpen, Loader2 } from "lucide-react";
import {
  knowledgeBaseFilePath,
  knowledgeBaseFilePreviewTextPath,
  type KbDocRole,
  type KnowledgeBaseFile,
} from "@/features/knowledge/api/files";
import type { KnowledgeBase } from "@/lib/knowledge-helpers";
import type { TaskState } from "@/hooks/useKnowledgeProgress";
import type { FilePreviewSource } from "@/components/chat/preview/previewerFor";
import { useCollapsiblePanel } from "@/hooks/useCollapsiblePanel";
import { isReadableKbDocument } from "@/lib/kb-chat-handoff";
import { ensureReadingMaterial } from "@/lib/reading-workspace-api";
import { openOrReuseReadingWorkspace } from "@/lib/reading-workspace-reuse";
import { notify } from "@/lib/notifications";
import { scopedUrl } from "@/lib/workspace-scope";
import KbDocumentList from "./KbDocumentList";
import KbFilePreview from "./KbFilePreview";
import KbVisualCoverage from "./KbVisualCoverage";

// The spot check pulls in the reader's compare seam plus its own API module;
// loading it on demand keeps it out of the /knowledge-bases route's first-load
// budget (550KB, see scripts/route_budgets.mjs) for every visit that never
// reviews a parse.
const KbQualityReview = dynamic(() => import("./KbQualityReview"), { ssr: false });

interface KbFilesTabProps {
  kb: KnowledgeBase;
  task?: TaskState;
  onFileRoleChanged?: (filename: string, nextRole: KbDocRole) => void;
  onFilesLoaded?: (files: KnowledgeBaseFile[]) => void;
}

/**
 * Master-detail view for the "Files" tab: list of raw documents on the
 * left, inline preview pane on the right. Both the parent KB list (in
 * `/knowledge-bases`) and this file list can be collapsed to icon-only strips
 * to reclaim horizontal space for the actual preview content.
 */
export default function KbFilesTab({
  kb,
  task,
  onFileRoleChanged,
  onFilesLoaded,
}: KbFilesTabProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const kbRef = knowledgeBaseRef(kb);
  const [selectedFile, setSelectedFile] = useState<KnowledgeBaseFile | null>(
    null,
  );
  const [openingReader, setOpeningReader] = useState(false);
  const fileListPanel = useCollapsiblePanel("knowledge-file-list");

  // Bump refreshKey when the active create/upload task settles so newly
  // indexed files appear automatically.
  const taskExecuting = task?.executing === true;
  const [refreshKey, setRefreshKey] = useState(0);
  useEffect(() => {
    if (!taskExecuting) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setRefreshKey((n) => n + 1);
    }
  }, [taskExecuting]);

  const previewSource = useMemo<FilePreviewSource | null>(() => {
    if (!selectedFile) return null;
    return {
      filename: selectedFile.name,
      mimeType: selectedFile.mime_type ?? undefined,
      url: knowledgeBaseFilePath(kbRef, selectedFile.name),
      extractedTextUrl: knowledgeBaseFilePreviewTextPath(
        kbRef,
        selectedFile.name,
      ),
      size: selectedFile.size,
      id: `${kbRef}/${selectedFile.name}`,
    };
  }, [kbRef, selectedFile]);

  const canOpenInReader =
    Boolean(selectedFile) && isReadableKbDocument(selectedFile?.name);

  const handleOpenInReader = async () => {
    if (!selectedFile || !canOpenInReader || openingReader) return;
    setOpeningReader(true);
    try {
      const ensured = await ensureReadingMaterial({
        kb_name: kbRef,
        document_key: selectedFile.name,
        title: selectedFile.name,
      });
      if (!ensured.available || !ensured.material_id) {
        notify(
          ensured.detail ||
            t("This document is not ready for Immersive Reader yet."),
          { tone: "error" },
        );
        return;
      }
      const workspace = await openOrReuseReadingWorkspace({
        title: selectedFile.name.replace(/\.[^.]+$/, "") || selectedFile.name,
        material_ids: [ensured.material_id],
      });
      router.push(
        scopedUrl(
          `/learning/reading/${encodeURIComponent(workspace.workspace_id)}?material=${encodeURIComponent(ensured.material_id)}`,
        ),
      );
    } catch (err) {
      notify(
        err instanceof Error
          ? err.message
          : t("Could not open this file in Immersive Reader."),
        { tone: "error" },
      );
    } finally {
      setOpeningReader(false);
    }
  };

  return (
    <div className="flex h-full min-h-0">
      <KbDocumentList
        kbName={kbRef}
        refreshKey={refreshKey}
        selectedFile={selectedFile?.name ?? null}
        onSelect={setSelectedFile}
        collapsed={fileListPanel.collapsed}
        onToggleCollapsed={fileListPanel.toggle}
        readOnly={Boolean(kb.read_only)}
        onFileRoleChanged={onFileRoleChanged}
        onFilesLoaded={onFilesLoaded}
      />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {selectedFile && <KbVisualCoverage key={`${kbRef}/${selectedFile.name}`} kbName={kbRef} sourcePath={selectedFile.name} revision={refreshKey} />}
        {selectedFile && (
          <KbQualityReview
            key={`quality-${kbRef}/${selectedFile.name}`}
            kbName={kbRef}
            sourcePath={selectedFile.name}
            revision={refreshKey}
          />
        )}
        <KbFilePreview
          source={previewSource}
          headerActions={
            canOpenInReader ? (
              <button
                type="button"
                data-testid="kb-file-open-reader-btn"
                disabled={openingReader}
                onClick={() => void handleOpenInReader()}
                className="inline-flex h-7 items-center gap-1.5 rounded-md border border-primary/30 bg-primary/10 px-2.5 text-[11.5px] font-medium text-[var(--primary)] transition-colors hover:bg-primary/15 disabled:opacity-50"
              >
                {openingReader ? (
                  <Loader2 size={12} className="animate-spin" aria-hidden="true" />
                ) : (
                  <BookOpen size={12} aria-hidden="true" />
                )}
                <span>{t("Open in Immersive Reader")}</span>
              </button>
            ) : undefined
          }
          fileListCollapsed={fileListPanel.collapsed}
          onToggleFileList={fileListPanel.toggle}
        />
      </div>
    </div>
  );
}
