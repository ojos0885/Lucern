"use client";

import {
  kbDocCount,
  knowledgeBaseRef,
  resolveKbStatus,
  uploadPolicyForProvider,
  validateFiles,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";
import { moveKnowledgeBase, resourceUsage } from "@/lib/workspaces-api";
import { useConfirmDialog } from "@/components/ui/ConfirmDialog";
import { apiFetch, apiUrl } from "@/lib/api";
import type { EmbeddingModelSelection } from "@/features/knowledge/model/types";
import {
  getEngineModelOptions,
} from "@/features/knowledge/api/engines";
import { updateKnowledgeBaseSubject } from "@/features/knowledge/api/catalog";
import { extractBookSmartToc } from "@/lib/reading-workspace-api";
import { suggestKbNameFromFiles } from "@/lib/kb-chat-handoff";
import {
  inferMaterialSubject,
  setStoredKbSubject,
  type MaterialSubjectId,
  type MaterialWorkSummary,
} from "@/lib/materials-library-meta";
import { notify } from "@/lib/notifications";
import { scopedUrl } from "@/lib/workspace-scope";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { useKnowledgeBases } from "@/hooks/useKnowledgeBases";
import KnowledgeHome from "./KnowledgeHome";
import {
  decodeResourceSegment,
  knowledgeBaseRoute,
} from "@/lib/resource-routes";
import type {
  LinkedFolderInfo,
  SyncFolderResponse,
} from "@/features/knowledge/model/types";

const panelLoading = () => (
  <div
    className="flex min-h-0 flex-1 items-center justify-center"
    aria-busy="true"
  >
    <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" />
  </div>
);

const KnowledgeBaseDetail = dynamic(() => import("./KnowledgeBaseDetail"), {
  loading: panelLoading,
  ssr: false,
});
const CreateKbModal = dynamic(() => import("./CreateKbModal"), {
  ssr: false,
});

export default function KnowledgePage() {
  const { t } = useTranslation();
  const { confirm: confirmAction, dialog: confirmDialog } = useConfirmDialog();
  const router = useRouter();
  const routeParams = useParams<{ kbName?: string }>();
  const searchParams = useSearchParams();
  const initialKb = decodeResourceSegment(routeParams.kbName);
  const legacyEngineRedirect =
    Boolean(searchParams.get("engine")) ||
    searchParams.get("section") === "engines";

  useEffect(() => {
    if (!legacyEngineRedirect) return;
    router.replace("/settings/knowledge?advanced=engines", { scroll: false });
  }, [legacyEngineRedirect, router]);

  const {
    kbs: allKbs,
    providers,
    uploadPolicy,
    loading,
    hasLoaded,
    error,
    setError,
    tasksByKb,
    historyByKb,
    clearHistory,
    refresh,
    createKb,
    uploadFiles,
    setDefault,
    reindex,
    retry,
    deleteKb,
    updateKbSubject,
    connectObsidian,
    connectLinkedFolder,
    linkFolder,
    unlinkFolder,
    syncLinkedFolder,
  } = useKnowledgeBases();

  const kbs = useMemo(
    () => allKbs.filter((kb) => kb.metadata?.type !== "subagent"),
    [allKbs],
  );

  const [explicitSelection, setExplicitSelection] = useState<string | null>(
    initialKb,
  );
  const [manualCreateOpen, setManualCreateOpen] = useState(false);
  const [droppedFiles, setDroppedFiles] = useState<File[]>([]);
  const importRequested = searchParams.get("create") === "textbook";
  const createOpen = manualCreateOpen || importRequested;

  const setCreateOpen = useCallback(
    (open: boolean) => {
      setManualCreateOpen(open);
      if (!open) {
        setDroppedFiles([]);
      }
      if (!open && importRequested) {
        const params = new URLSearchParams(searchParams.toString());
        params.delete("create");
        const queryStr = params.toString();
        const pathname = knowledgeBaseRoute(initialKb);
        router.replace(queryStr ? `${pathname}?${queryStr}` : pathname, {
          scroll: false,
        });
      }
    },
    [importRequested, initialKb, router, searchParams],
  );

  const [createPreset, setCreatePreset] = useState<{
    mode: "new" | "link";
    source?: string;
  } | null>(null);

  const openCreate = useCallback(() => {
    setCreatePreset(null);
    setDroppedFiles([]);
    setCreateOpen(true);
  }, [setCreateOpen]);

  const [view, setView] = useState<"home" | "kb">(initialKb ? "kb" : "home");

  useEffect(() => {
    if (initialKb) {
      setExplicitSelection(initialKb);
      setView("kb");
    } else if (view === "kb") {
      setExplicitSelection(null);
      setView("home");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialKb]);

  const openKb = useCallback((name: string) => {
    setExplicitSelection(name);
    setView("kb");
  }, []);

  const selectedKbName = useMemo<string | null>(() => {
    if (loading && explicitSelection) return explicitSelection;
    const exact = kbs.find((kb) => knowledgeBaseRef(kb) === explicitSelection);
    if (exact) return knowledgeBaseRef(exact);
    const legacy = kbs.filter((kb) => kb.name === explicitSelection);
    if (legacy.length === 1) return knowledgeBaseRef(legacy[0]);
    if (explicitSelection) return explicitSelection;
    if (!kbs.length) return null;
    return knowledgeBaseRef(kbs.find((kb) => kb.is_default) ?? kbs[0]);
  }, [explicitSelection, kbs, loading]);

  const selectedKb = useMemo(
    () => kbs.find((kb) => knowledgeBaseRef(kb) === selectedKbName) ?? null,
    [kbs, selectedKbName],
  );

  useEffect(() => {
    if (
      loading ||
      !explicitSelection ||
      kbs.some(
        (kb) =>
          knowledgeBaseRef(kb) === explicitSelection ||
          kb.name === explicitSelection,
      )
    ) {
      return;
    }
    let cancelled = false;
    void apiFetch(
      apiUrl(`/api/knowledge-bases/${encodeURIComponent(explicitSelection)}?resource_library=true`),
    )
      .then((response) => (response.ok ? response.json() : null))
      .then((detail: { id?: string } | null) => {
        if (
          !cancelled &&
          detail?.id &&
          kbs.some((kb) => knowledgeBaseRef(kb) === detail.id)
        ) {
          setExplicitSelection(detail.id);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [explicitSelection, kbs, loading]);

  const urlKb = view === "kb" ? (selectedKbName ?? null) : null;
  useEffect(() => {
    if (typeof window === "undefined" || legacyEngineRedirect) return;
    if (initialKb === urlKb) return;
    const params = new URLSearchParams(Array.from(searchParams.entries()));
    params.delete("kb");
    const search = params.toString();
    const pathname = knowledgeBaseRoute(urlKb);
    router.replace(search ? `${pathname}?${search}` : pathname, {
      scroll: false,
    });
  }, [initialKb, legacyEngineRedirect, router, searchParams, urlKb]);

  const handleCreate = useCallback(
    async (params: {
      name: string;
      provider: string;
      files: File[];
      storageWorkspaceId?: string;
      pageindexMode?: "flash" | "standard";
      searchMode?: string;
      embeddingModel?: EmbeddingModelSelection;
    }) => {
      try {
        const result = await createKb(params);
        openKb(result.id || `account:kb:${params.name}`);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [createKb, openKb, setError],
  );

  const handleQuickImportFiles = useCallback(
    async (files: File[]) => {
      if (!files.length) return;
      const defaultProvider =
        providers.find((provider) => provider.configured !== false)?.id ??
        "native";
      const policy = uploadPolicyForProvider(uploadPolicy, defaultProvider);
      const selection = validateFiles(files, policy, t);
      const hasZeroByteFile = files.some((file) => file.size <= 0);
      const validNonEmptyFiles = selection.validFiles.filter(
        (file) => file.size > 0,
      );
      const nonEmptyFiles = hasZeroByteFile
        ? files.filter((file) => file.size > 0)
        : files;

      if (validNonEmptyFiles.length === 0) {
        if (hasZeroByteFile) {
          notify(
            t("materialsLibrary.emptyFileRejected", {
              defaultValue:
                "Empty (0-byte) files cannot be auto-imported. Choose a non-empty file.",
            }),
            { tone: "info" },
          );
        }
        setCreatePreset(null);
        setDroppedFiles(nonEmptyFiles);
        setManualCreateOpen(true);
        return;
      }

      if (hasZeroByteFile) {
        notify(
          t("materialsLibrary.emptyFileRejected", {
            defaultValue:
              "Empty (0-byte) files cannot be auto-imported. Choose a non-empty file.",
          }),
          { tone: "info" },
        );
      }

      const baseName = suggestKbNameFromFiles(validNonEmptyFiles);
      const existingNames = new Set(kbs.map((kb) => kb.name.toLowerCase()));
      let candidateName = baseName;
      let suffix = 2;
      while (existingNames.has(candidateName.toLowerCase())) {
        candidateName = `${baseName.slice(0, 42)} ${suffix}`;
        suffix += 1;
      }

      let embeddingModel: EmbeddingModelSelection | undefined;
      if (defaultProvider === "native" || defaultProvider === "llamaindex") {
        try {
          const modelOptions = await getEngineModelOptions(["embedding"]);
          const embeddingKind = modelOptions.embedding;
          if (
            embeddingKind?.active?.profile_id &&
            embeddingKind?.active?.model_id
          ) {
            embeddingModel = {
              profile_id: embeddingKind.active.profile_id,
              model_id: embeddingKind.active.model_id,
            };
          } else if (embeddingKind?.options?.length) {
            embeddingModel = {
              profile_id: embeddingKind.options[0].profile_id,
              model_id: embeddingKind.options[0].model_id,
            };
          } else {
            setCreatePreset(null);
            setDroppedFiles(nonEmptyFiles);
            setManualCreateOpen(true);
            return;
          }
        } catch {
          setCreatePreset(null);
          setDroppedFiles(nonEmptyFiles);
          setManualCreateOpen(true);
          return;
        }
      }

      try {
        const result = await createKb({
          name: candidateName,
          provider: defaultProvider,
          files: validNonEmptyFiles,
          embeddingModel,
        });
        const createdRef = result.id || `account:kb:${candidateName}`;
        const subject = inferMaterialSubject(
          candidateName,
          validNonEmptyFiles.map((file) => file.name),
        );
        setStoredKbSubject(createdRef, subject);
        setStoredKbSubject(candidateName, subject);
        void updateKnowledgeBaseSubject(createdRef, subject).catch(() => undefined);
      } catch (err) {
        notify(
          err instanceof Error && err.message
            ? err.message
            : t("materialsLibrary.quickImportFailed", {
                defaultValue: "自动导入失败，请检查配置后手动导入。",
              }),
          { tone: "error" },
        );
        setCreatePreset(null);
        setDroppedFiles(nonEmptyFiles);
        setManualCreateOpen(true);
      }
    },
    [createKb, kbs, providers, t, uploadPolicy],
  );

  const handleOpenReader = useCallback(
    async (kb: KnowledgeBase, summary: MaterialWorkSummary) => {
      const kbRef = knowledgeBaseRef(kb);
      const targetFile = summary.primaryReadableFile;
      if (summary.primaryMaterialId) {
        try {
          const { openOrReuseReadingWorkspace } = await import(
            "@/lib/reading-workspace-reuse"
          );
          const workspace = await openOrReuseReadingWorkspace({
            title: kb.name,
            material_ids: [summary.primaryMaterialId],
          });
          router.push(
            scopedUrl(
              `/learning/reading/${encodeURIComponent(workspace.workspace_id)}?material=${encodeURIComponent(summary.primaryMaterialId)}`,
            ),
          );
        } catch (err) {
          notify(
            err instanceof Error
              ? err.message
              : t("materialsLibrary.noReadableFile", {
                  defaultValue:
                    "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
                }),
            { tone: "error" },
          );
        }
        return;
      }
      if (!targetFile) {
        notify(
          t("materialsLibrary.noReadableFile", {
            defaultValue:
              "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
          }),
          { tone: "info" },
        );
        return;
      }
      try {
        const { ensureReadingMaterial } = await import(
          "@/lib/reading-workspace-api"
        );
        const ensured = await ensureReadingMaterial({
          kb_name: kbRef,
          document_key: targetFile.name,
          title: targetFile.name,
        });
        if (!ensured.available || !ensured.material_id) {
          notify(
            ensured.detail ||
              t("materialsLibrary.noReadableFile", {
                defaultValue:
                  "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
              }),
            { tone: "error" },
          );
          return;
        }
        const { openOrReuseReadingWorkspace } = await import(
          "@/lib/reading-workspace-reuse"
        );
        const workspace = await openOrReuseReadingWorkspace({
          title: targetFile.name.replace(/\.[^.]+$/, "") || kb.name,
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
            : t("materialsLibrary.noReadableFile", {
                defaultValue:
                  "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
              }),
          { tone: "error" },
        );
      }
    },
    [router, t],
  );

  const handleAskBook = useCallback(
    (kbRef: string) => {
      router.push(scopedUrl(`/chat?kb=${encodeURIComponent(kbRef)}`));
    },
    [router],
  );

  const handleMove = useCallback(
    async (sourceId: string, targetWorkspaceId: string) => {
      try {
        const result = await moveKnowledgeBase(sourceId, targetWorkspaceId);
        await refresh({ force: true });
        openKb(result.target_id);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [openKb, refresh, setError],
  );

  const handleUpdateSubject = useCallback(
    async (kbName: string, subjectId: MaterialSubjectId) => {
      try {
        await updateKbSubject(kbName, subjectId);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [setError, updateKbSubject],
  );

  const handleSetDefault = useCallback(
    async (name: string) => {
      try {
        await setDefault(name);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [setDefault, setError],
  );

  const handleDelete = useCallback(
    async (name: string, skipConfirm = false) => {
      try {
        if (!skipConfirm) {
          const workspaces = await resourceUsage("knowledge_bases", name);
          const ok = await confirmAction({
            title: t('Delete knowledge base "{{name}}"?', { name }),
            description: workspaces.length
              ? t("Used by workspaces: {{names}}", { names: workspaces.join(", ") })
              : undefined,
            confirmLabel: t("Delete"),
            tone: "danger",
          });
          if (!ok) {
            return;
          }
        }
        await deleteKb(name);
        if (explicitSelection === name) {
          setExplicitSelection(null);
          setView("home");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [confirmAction, deleteKb, explicitSelection, setError, t],
  );

  const handleUpload = useCallback(
    async (kbName: string, files: File[], destSubdir?: string) => {
      try {
        await uploadFiles(kbName, files, undefined, destSubdir);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [setError, uploadFiles],
  );

  const handleLinkFolder = useCallback(
    async (kbName: string, folderPath: string): Promise<LinkedFolderInfo> => {
      try {
        return await linkFolder(kbName, folderPath);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [linkFolder, setError],
  );

  const handleUnlinkFolder = useCallback(
    async (kbName: string, folderId: string): Promise<void> => {
      try {
        await unlinkFolder(kbName, folderId);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [setError, unlinkFolder],
  );

  const handleSyncFolder = useCallback(
    async (kbName: string, folderId: string): Promise<SyncFolderResponse> => {
      try {
        return await syncLinkedFolder(kbName, folderId);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [setError, syncLinkedFolder],
  );

  const handleReindex = useCallback(
    async (
      kbName: string,
      configFingerprint?: string,
      embeddingModel?: EmbeddingModelSelection,
    ) => {
      try {
        await reindex(kbName, configFingerprint, embeddingModel);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        throw err;
      }
    },
    [reindex, setError],
  );

  const handleExtractSmartToc = useCallback(
    async (kb: KnowledgeBase, summary: MaterialWorkSummary) => {
      try {
        const res = await extractBookSmartToc({
          kb_name: kb.name,
          material_id: summary.primaryMaterialId ?? undefined,
          force: true,
        });
        if (res.ok && res.outline_count > 0) {
          notify(
            t("materialsLibrary.smartTocSuccess", {
              count: res.outline_count,
              defaultValue: "Extracted {{count}} chapter entries.",
            }),
            { tone: "success" },
          );
          await refresh({ force: true, showSpinner: false });
        } else if (res.calibration_required && (res.uncalibrated_count ?? 0) > 0) {
          notify(
            res.message ||
              t("materialsLibrary.smartTocCalibrationRequired", {
                count: res.uncalibrated_count,
                defaultValue:
                  "Extracted {{count}} TOC entries, but body page offset calibration is still needed in the reader.",
              }),
            {
              tone: "info",
              durationMs: 8000,
              action: {
                label: t("materialsLibrary.openReaderToCalibrate", {
                  defaultValue: "去阅读器校准",
                }),
                onClick: () => {
                  void handleOpenReader(kb, summary);
                },
              },
            },
          );
        } else if (res.vision_required) {
          notify(
            t("materialsLibrary.smartTocVisionRequired", {
              defaultValue:
                "Configure a vision-capable model in Settings to extract a scanned PDF table of contents.",
            }),
            {
              tone: "info",
              durationMs: 8000,
              action: {
                label: t("materialsLibrary.openModelSettings", {
                  defaultValue: "去配置模型",
                }),
                onClick: () => {
                  router.push("/settings/llm");
                },
              },
            },
          );
        } else {
          notify(
            res.message ||
              t("materialsLibrary.smartTocEmpty", {
                defaultValue:
                  "Could not detect a printed table of contents in the opening pages.",
              }),
            { tone: "info" },
          );
        }
      } catch (err) {
        notify(
          err instanceof Error
            ? err.message
            : t("materialsLibrary.smartTocFailed", {
                defaultValue: "Smart TOC extraction failed. Please try again.",
              }),
          { tone: "error" },
        );
      }
    },
    [handleOpenReader, refresh, router, t],
  );

  const handleRetry = useCallback(
    async (kbName: string) => {
      try {
        await retry(kbName);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [retry, setError],
  );

  const handleRepair = useCallback(
    async (kbRef: string) => {
      const target = kbs.find((item) => knowledgeBaseRef(item) === kbRef);
      const isErrorState =
        target !== undefined &&
        (resolveKbStatus(target) === "error" ||
          (target.progress ?? target.statistics?.progress)?.stage === "error");
      if (isErrorState) {
        await handleRetry(kbRef);
        return;
      }
      try {
        await handleReindex(kbRef);
      } catch {
        // handleReindex already records the top error banner state.
      }
    },
    [handleReindex, handleRetry, kbs],
  );

  if (legacyEngineRedirect) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-[var(--background)]">
        <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" />
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-[var(--background)]">
      {error && (
        <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--warning-surface)] px-4 py-2 text-[12.5px] text-[var(--danger-text)]">
          <span className="truncate">{error}</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void refresh({ force: true, showSpinner: !kbs.length })}
              className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)]"
            >
              {t("Retry")}
            </button>
            {kbs.length > 0 && <button
              type="button"
              onClick={() => setError(null)}
              className="rounded-md px-2 py-0.5 text-xs font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--card)]"
            >
              {t("Dismiss")}
            </button>}
          </div>
        </div>
      )}

      {loading && kbs.length === 0 ? (
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" />
        </div>
      ) : !kbs.length && (error || hasLoaded === false) ? null : (
        <div className="flex min-h-0 flex-1">
          {view === "home" ? (
            <KnowledgeHome
              kbs={kbs}
              onOpenKb={openKb}
              onCreate={openCreate}
              onQuickImportFiles={handleQuickImportFiles}
              onOpenReader={handleOpenReader}
              onExtractSmartToc={handleExtractSmartToc}
              onAskBook={handleAskBook}
              onRepair={handleRepair}
              onDeleteKb={(name) => handleDelete(name, true)}
            />
          ) : (
            <KnowledgeBaseDetail
              kb={selectedKb}
              uploadPolicy={uploadPolicy}
              task={
                selectedKb ? tasksByKb[knowledgeBaseRef(selectedKb)] : undefined
              }
              history={
                selectedKb
                  ? (historyByKb[knowledgeBaseRef(selectedKb)] ?? [])
                  : []
              }
              onCreate={openCreate}
              onUpload={handleUpload}
              onLinkFolder={handleLinkFolder}
              onUnlinkFolder={handleUnlinkFolder}
              onSyncFolder={handleSyncFolder}
              onReindex={handleReindex}
              onRetry={handleRetry}
              onSetDefault={handleSetDefault}
              onDelete={handleDelete}
              onMove={handleMove}
              onUpdateSubject={handleUpdateSubject}
              onClearHistory={clearHistory}
              onBack={() => {
                setExplicitSelection(null);
                setView("home");
                void refresh({ force: true, showSpinner: false });
              }}
            />
          )}
        </div>
      )}

      {createOpen ? (
        <CreateKbModal
          isOpen
          onClose={() => setCreateOpen(false)}
          providers={providers}
          uploadPolicy={uploadPolicy}
          onCreate={handleCreate}
          onConnectLinkedFolder={connectLinkedFolder}
          onConnectObsidian={connectObsidian}
          initialMode={createPreset?.mode}
          initialSource={createPreset?.source}
          initialFiles={droppedFiles}
          existingKbs={kbs.map((kb) => ({
            name: kb.name,
            isEmpty:
              kb.metadata?.type !== "obsidian" &&
              kb.metadata?.type !== "marginnote4" &&
              kb.metadata?.type !== "kiwix" &&
              kbDocCount(kb) === 0,
          }))}
          onConfigureProvider={() => {
            setCreateOpen(false);
            router.push("/settings/knowledge?advanced=engines");
          }}
        />
      ) : null}
      {confirmDialog}
    </div>
  );
}
