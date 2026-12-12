"use client";

import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import type { EmbeddingModelSelection } from "@/features/knowledge/model/types";

import { useTranslation } from "react-i18next";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  connectLinkedFolder as connectLinkedFolderApi,
  connectObsidianVault as connectObsidianApi,
  createKnowledgeBase as createKbApi,
  deleteKnowledgeBase as deleteKbApi,
  getKnowledgeUploadPolicy,
  invalidateKnowledgeCaches,
  listKnowledgeBases,
  listRagProviders,
  readCachedKnowledgeBases,
  readCachedRagProviders,
  readCachedUploadPolicy,
  reindexKnowledgeBase as reindexKbApi,
  retryKnowledgeBase as retryKbApi,
  setDefaultKnowledgeBase as setDefaultKbApi,
  updateKnowledgeBaseSubject as updateKbSubjectApi,
  type KnowledgeTaskResponse,
  type KnowledgeUploadPolicy,
  type RagProviderSummary,
} from "@/features/knowledge/api/catalog";
import { invalidateLearningLibraryCache } from "@/lib/learning-library";
import type { MaterialSubjectId } from "@/lib/material-subjects";
import { uploadKnowledgeBaseFiles as uploadKbApi } from "@/features/knowledge/api/files";
import {
  linkFolder as linkFolderApi,
  syncLinkedFolder as syncLinkedFolderApi,
  unlinkFolder as unlinkFolderApi,
} from "@/features/knowledge/api/folders";
import type {
  LinkedFolderInfo,
  SyncFolderResponse,
} from "@/features/knowledge/model/types";
import {
  DEFAULT_UPLOAD_POLICY,
  type KnowledgeBase,
  type ProgressInfo,
  kbHasLiveProgress,
} from "@/lib/knowledge-helpers";
import { useKnowledgeProgress } from "@/hooks/useKnowledgeProgress";
import { useKnowledgeHistory } from "@/hooks/useKnowledgeHistory";

const DEFAULT_PROVIDER_FALLBACK: RagProviderSummary[] = [
  {
    id: "native",
    name: "Native Hybrid",
    description:
      "Native zero-dependency vector + SQLite FTS5 hybrid retrieval. Works out of the box.",
  },
];

interface LoadOptions {
  force?: boolean;
  showSpinner?: boolean;
}

export function useKnowledgeBases() {
  const { t } = useTranslation();
  const [kbs, setKbs] = useState<KnowledgeBase[]>(
    () => (readCachedKnowledgeBases() as KnowledgeBase[] | undefined) ?? [],
  );
  const [providers, setProviders] = useState<RagProviderSummary[]>(
    () => readCachedRagProviders() ?? [],
  );
  const [uploadPolicy, setUploadPolicy] = useState<KnowledgeUploadPolicy>(
    () => readCachedUploadPolicy() ?? DEFAULT_UPLOAD_POLICY,
  );
  const [loading, setLoading] = useState(
    () => readCachedKnowledgeBases() === undefined,
  );
  const [error, setError] = useState<string | null>(null);
  const hasLoadedRef = useRef(readCachedKnowledgeBases() !== undefined);
  const [hasLoaded, setHasLoaded] = useState(hasLoadedRef.current);
  const listRequest = useRef(0);

  const refreshRef = useRef<(opts?: LoadOptions) => Promise<void>>(
    async () => {},
  );
  const history = useKnowledgeHistory();

  const progress = useKnowledgeProgress({
    onComplete: (kbName) => {
      void refreshRef.current({ force: true, showSpinner: false });
      // Auto-refresh once completion arrives. The complete tick may fire while
      // the kb still has live progress on the server side, so a force refresh
      // syncs the actual state.
      void kbName;
    },
    onTaskSettled: (kbName, final) => {
      history.append(kbName, {
        taskId: final.taskId,
        kind: final.kind,
        label: final.label,
        status: final.error ? "error" : "completed",
        startedAt: final.startedAt,
        completedAt: final.completedAt,
        error: final.error,
        logTail: final.logs,
      });
    },
  });

  const load = useCallback(
    async (opts?: LoadOptions) => {
      const request = ++listRequest.current;
      const showSpinner = !hasLoadedRef.current || opts?.showSpinner === true;
      if (showSpinner) setLoading(true);
      setError(null);
      // Secondary metadata (RAG providers & upload policy) have safe defaults and
      // must never block the initial shelf render behind a full-page spinner.
      void listRagProviders({ force: opts?.force })
        .then((providerList) => {
          setProviders((prev) => {
            const next = providerList.length
              ? providerList
              : DEFAULT_PROVIDER_FALLBACK;
            return JSON.stringify(prev) === JSON.stringify(next) ? prev : next;
          });
        })
        .catch(() => {
          setProviders((prev) =>
            prev.length ? prev : DEFAULT_PROVIDER_FALLBACK,
          );
        });
      void getKnowledgeUploadPolicy({ force: opts?.force })
        .then((policy) => {
          setUploadPolicy(policy);
        })
        .catch(() => undefined);

      try {
        const kbList = await listKnowledgeBases({ force: opts?.force });
        if (request !== listRequest.current) return;
        if (!Array.isArray(kbList)) throw new Error(t("Could not load your library."));
        const typedKbs = kbList as KnowledgeBase[];
        setHasLoaded(true);
        hasLoadedRef.current = true;
        setKbs(typedKbs);

        // Auto-resubscribe to progress for KBs that are still live
        // (e.g. user navigated away and came back mid-indexing).
        for (const kb of typedKbs) {
          const status = kb.status ?? kb.statistics?.status;
          const kbProgress = kb.progress ?? kb.statistics?.progress;
          if (status === "error" && kbProgress) {
            progress.setProgress(
              knowledgeBaseRef(kb),
              kbProgress as ProgressInfo,
            );
            continue;
          }
          if (
            kbHasLiveProgress({ ...kb, progress: kbProgress as ProgressInfo })
          ) {
            progress.resumeTask(
              knowledgeBaseRef(kb),
              (kbProgress as ProgressInfo) ?? {},
              kb.name,
            );
          }
        }
      } catch (err) {
        if (request === listRequest.current) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (request === listRequest.current) setLoading(false);
      }
    },
    [progress, t],
  );

  useEffect(() => {
    refreshRef.current = load;
  }, [load]);

  useEffect(() => {
    void load({ showSpinner: readCachedKnowledgeBases() === undefined });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Combined view: merge live progress into each KB so consumers see a
  // single source of truth (status + progress).
  const combinedKbs = useMemo<KnowledgeBase[]>(
    () =>
      kbs.map((kb) => ({
        ...kb,
        status: kb.status ?? kb.statistics?.status,
        progress:
          progress.progressByKb[knowledgeBaseRef(kb)] ||
          kb.progress ||
          kb.statistics?.progress,
      })),
    [kbs, progress.progressByKb],
  );

  const hasActiveWork = useMemo(
    () =>
      combinedKbs.some((kb) => kbHasLiveProgress(kb)) ||
      Object.values(progress.tasksByKb).some((task) => task.executing),
    [combinedKbs, progress.tasksByKb],
  );

  // While work is happening, poll list every 4s to pick up server-side state
  // that the WS / SSE channels may not surface (e.g. rag_initialized flip).
  useEffect(() => {
    if (!hasActiveWork) return;
    const interval = window.setInterval(() => {
      void load({ force: true, showSpinner: false });
    }, 4000);
    return () => window.clearInterval(interval);
  }, [hasActiveWork, load]);

  // ── Mutations ──
  const createKb = useCallback(
    async (params: {
      name: string;
      provider: string;
      files: File[];
      storageWorkspaceId?: string;
      pageindexMode?: "flash" | "standard";
      searchMode?: string;
      embeddingModel?: EmbeddingModelSelection;
    }): Promise<KnowledgeTaskResponse> => {
      const result = await createKbApi(params);
      invalidateKnowledgeCaches();
      invalidateLearningLibraryCache();
      const fileCount = params.files.length;
      if (result.task_id) {
        progress.startTask({
          kbName: result.id || params.name,
          taskId: result.task_id,
          kind: "create",
          label: `Create ${params.name}`,
          initialLogs: [
            `Queued create task for ${params.name}.`,
            "Waiting for backend indexing logs...",
          ],
          seed: {
            stage: "initializing",
            message: "Initializing knowledge base...",
            current: 0,
            total: fileCount,
            progress_percent: 0,
          },
        });
      }
      await load({ force: true, showSpinner: false });
      return result;
    },
    [load, progress],
  );

  const uploadFiles = useCallback(
    async (
      kbName: string,
      files: File[],
      provider?: string,
      destSubdir?: string,
    ): Promise<KnowledgeTaskResponse> => {
      const result = await uploadKbApi(kbName, files, { provider, destSubdir });
      invalidateKnowledgeCaches();
      const fileCount = files.length;
      if (result.task_id) {
        progress.startTask({
          kbName,
          taskId: result.task_id,
          kind: "upload",
          label: `Upload to ${kbName}`,
          initialLogs: [
            `Queued upload task for ${kbName}.`,
            "Waiting for backend indexing logs...",
          ],
          seed: {
            stage: "processing_documents",
            message: `Processing ${fileCount} files...`,
            current: 0,
            total: fileCount,
            progress_percent: 0,
          },
        });
      } else {
        progress.subscribeWs(kbName);
      }
      await load({ force: true, showSpinner: false });
      return result;
    },
    [load, progress],
  );

  const setDefault = useCallback(
    async (kbName: string) => {
      await setDefaultKbApi(kbName);
      await load({ force: true, showSpinner: false });
    },
    [load],
  );

  const reindex = useCallback(
    async (
      kbName: string,
      configFingerprint?: string,
      embeddingModel?: EmbeddingModelSelection,
    ): Promise<KnowledgeTaskResponse> => {
      const result = await reindexKbApi(
        kbName,
        configFingerprint,
        embeddingModel,
      );
      if (result.noop) {
        await load({ force: true, showSpinner: false });
        return result;
      }
      if (result.task_id) {
        progress.startTask({
          kbName,
          taskId: result.task_id,
          kind: "reindex",
          label: `Re-index ${kbName}`,
          initialLogs: [
            `Queued re-index task for ${kbName}.`,
            "Waiting for backend indexing logs...",
          ],
        });
      }
      await load({ force: true, showSpinner: false });
      return result;
    },
    [load, progress],
  );

  const retry = useCallback(
    async (kbName: string): Promise<KnowledgeTaskResponse> => {
      const result = await retryKbApi(kbName);
      if (result.task_id) {
        progress.startTask({
          kbName,
          taskId: result.task_id,
          kind: "retry",
          label: `Retry ${kbName}`,
          initialLogs: [
            `Queued retry task for ${kbName}.`,
            "Waiting for backend indexing logs...",
          ],
        });
      } else {
        progress.subscribeWs(kbName);
      }
      await load({ force: true, showSpinner: false });
      return result;
    },
    [load, progress],
  );

  const deleteKb = useCallback(
    async (kbName: string) => {
      await deleteKbApi(kbName);
      invalidateLearningLibraryCache();
      progress.cleanupKb(kbName);
      history.removeKb(kbName);
      await load({ force: true, showSpinner: false });
    },
    [history, load, progress],
  );

  const updateKbSubject = useCallback(
    async (kbName: string, subjectId: MaterialSubjectId) => {
      setKbs((prev) =>
        prev.map((kb) =>
          knowledgeBaseRef(kb) === kbName || kb.name === kbName
            ? {
                ...kb,
                metadata: {
                  ...kb.metadata,
                  subject_id: subjectId,
                  subject_source: "user_override",
                },
              }
            : kb,
        ),
      );
      await updateKbSubjectApi(kbName, subjectId);
      await load({ force: true, showSpinner: false });
    },
    [load],
  );

  const connectObsidian = useCallback(
    async (params: { name: string; vaultPath: string }) => {
      await connectObsidianApi(params);
      invalidateKnowledgeCaches();
      await load({ force: true, showSpinner: false });
    },
    [load],
  );

  const connectLinkedFolder = useCallback(
    async (params: { name: string; folderPath: string; provider: string }) => {
      await connectLinkedFolderApi(params);
      invalidateKnowledgeCaches();
      await load({ force: true, showSpinner: false });
    },
    [load],
  );

  const linkFolder = useCallback(
    async (kbName: string, folderPath: string): Promise<LinkedFolderInfo> => {
      const result = await linkFolderApi(kbName, folderPath);
      invalidateKnowledgeCaches();
      await load({ force: true, showSpinner: false });
      return result;
    },
    [load],
  );

  const unlinkFolder = useCallback(
    async (kbName: string, folderId: string): Promise<void> => {
      await unlinkFolderApi(kbName, folderId);
      invalidateKnowledgeCaches();
      await load({ force: true, showSpinner: false });
    },
    [load],
  );

  const syncLinkedFolder = useCallback(
    async (kbName: string, folderId: string): Promise<SyncFolderResponse> => {
      const result = await syncLinkedFolderApi(kbName, folderId);
      if (result.task_id) {
        progress.startTask({
          kbName,
          taskId: result.task_id,
          kind: "sync",
          label: "Sync linked folder",
          initialLogs: [
            "Queued linked-folder sync.",
            "Waiting for backend indexing logs...",
          ],
          seed: {
            stage: "starting",
            message: result.message,
            current: 0,
            total: result.file_count,
            progress_percent: 0,
          },
        });
      }
      invalidateKnowledgeCaches();
      await load({ force: true, showSpinner: false });
      return result;
    },
    [load, progress],
  );

  return {
    kbs: combinedKbs,
    rawKbs: kbs,
    providers,
    uploadPolicy,
    loading,
    hasLoaded,
    error,
    setError,
    progressByKb: progress.progressByKb,
    tasksByKb: progress.tasksByKb,
    dismissTask: progress.dismissTask,
    historyByKb: history.historyByKb,
    clearHistory: history.clearKb,
    refresh: load,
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
  };
}

export type UseKnowledgeBasesReturn = ReturnType<typeof useKnowledgeBases>;
