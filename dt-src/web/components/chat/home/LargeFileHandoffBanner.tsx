"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpen, Database, FileText, Loader2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { formatBytes } from "@/lib/doc-attachments";
import { uploadMaterial } from "@/lib/reading-api";
import { openOrReuseReadingWorkspace } from "@/lib/reading-workspace-reuse";
import {
  createKnowledgeBase,
  getEngineModelOptions,
} from "@/features/knowledge/api/client";
import { notify } from "@/lib/notifications";
import { scopedUrl } from "@/lib/workspace-scope";
import { suggestKbNameFromFiles } from "@/lib/kb-chat-handoff";

export interface LargeFileHandoffBannerProps {
  files: File[];
  hasEmbeddingModel?: boolean;
  onDismiss: () => void;
  onKnowledgeBaseCreated?: (kbName: string) => void;
}

/**
 * R83 A2: Intercepts large documents dropped into Chat (20–200 MB) and offers
 * zero-reupload streaming handoffs into Immersive Reader or a Knowledge Base
 * instead of discarding the file with a dead-end "File too large" error.
 */
export function LargeFileHandoffBanner({
  files,
  hasEmbeddingModel: hasEmbeddingProp,
  onDismiss,
  onKnowledgeBaseCreated,
}: LargeFileHandoffBannerProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const [busyMode, setBusyMode] = useState<"reader" | "kb" | null>(null);
  const [error, setError] = useState("");
  const [detectedEmbedding, setDetectedEmbedding] = useState<boolean>(
    hasEmbeddingProp ?? true,
  );

  useEffect(() => {
    if (typeof hasEmbeddingProp === "boolean") {
      setDetectedEmbedding(hasEmbeddingProp);
      return;
    }
    let cancelled = false;
    void getEngineModelOptions(["embedding"])
      .then((res) => {
        if (cancelled) return;
        const active = res.embedding?.active;
        const hasActive = Boolean(active?.profile_id && active?.model_id);
        const hasOptions = (res.embedding?.options?.length ?? 0) > 0;
        setDetectedEmbedding(hasActive || hasOptions);
      })
      .catch(() => {
        // Optimistic default if endpoint is unavailable
      });
    return () => {
      cancelled = true;
    };
  }, [hasEmbeddingProp]);

  const hasEmbeddingModel = hasEmbeddingProp ?? detectedEmbedding;

  if (!files.length) return null;

  const first = files[0];
  const totalBytes = files.reduce((sum, file) => sum + file.size, 0);
  const label =
    files.length === 1
      ? `${first.name} (${formatBytes(first.size)})`
      : t("{{name}} and {{count}} more ({{size}})", {
          name: first.name,
          count: files.length - 1,
          size: formatBytes(totalBytes),
        });

  const handleOpenInReader = async () => {
    if (busyMode) return;
    setBusyMode("reader");
    setError("");
    try {
      const materialIds: string[] = [];
      let primaryTitle = "";
      for (const file of files) {
        const material = await uploadMaterial(file, { reuse: true });
        if (material?.material_id) {
          materialIds.push(material.material_id);
          if (!primaryTitle) primaryTitle = material.title || file.name;
        }
      }
      if (!materialIds.length) {
        throw new Error(t("Upload succeeded without a readable material."));
      }
      const workspace = await openOrReuseReadingWorkspace({
        title: primaryTitle || first.name,
        material_ids: materialIds,
      });
      onDismiss();
      router.push(
        scopedUrl(
          `/learning/reading/${encodeURIComponent(workspace.workspace_id)}?material=${encodeURIComponent(materialIds[0])}`,
        ),
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("Failed to open document in Immersive Reader."),
      );
    } finally {
      setBusyMode(null);
    }
  };

  const handleCreateKb = async () => {
    if (busyMode) return;
    setBusyMode("kb");
    setError("");
    try {
      const baseName = suggestKbNameFromFiles(files);
      const provider = hasEmbeddingModel ? "native" : "pageindex-oss";
      let createdName = baseName;
      try {
        await createKnowledgeBase({
          name: createdName,
          provider,
          files,
        });
      } catch (firstErr) {
        const message = firstErr instanceof Error ? firstErr.message : "";
        if (/exist|duplicate|already/i.test(message)) {
          createdName = `${baseName.slice(0, 40)}-${String(Date.now()).slice(-4)}`;
          await createKnowledgeBase({
            name: createdName,
            provider,
            files,
          });
        } else {
          throw firstErr;
        }
      }
      notify(
        t(
          "Knowledge base \"{{name}}\" is indexing in the background and has been selected for this chat.",
          { name: createdName },
        ),
        { tone: "info" },
      );
      onKnowledgeBaseCreated?.(createdName);
      onDismiss();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("Failed to create knowledge base from dropped document."),
      );
    } finally {
      setBusyMode(null);
    }
  };

  return (
    <div
      data-testid="large-file-handoff-banner"
      className="mx-3 mt-2.5 rounded-xl border border-primary/25 bg-primary/[0.04] px-3 py-2.5 text-xs"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2">
          <FileText
            size={15}
            aria-hidden="true"
            className="mt-0.5 shrink-0 text-[var(--primary)]"
          />
          <div className="min-w-0">
            <p className="truncate font-medium text-[var(--foreground)]">
              {label}
            </p>
            <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--muted-foreground)]">
              {t(
                "This document is larger than a single-turn chat attachment. Send it directly without re-selecting the file:",
              )}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          disabled={busyMode !== null}
          aria-label={t("Dismiss")}
          className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
        >
          <X size={13} aria-hidden="true" />
        </button>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="large-file-open-reader-btn"
          disabled={busyMode !== null}
          onClick={() => void handleOpenInReader()}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1 text-[11.5px] font-medium text-[var(--primary-foreground)] transition hover:opacity-95 disabled:opacity-50"
        >
          {busyMode === "reader" ? (
            <Loader2 size={13} className="animate-spin" aria-hidden="true" />
          ) : (
            <BookOpen size={13} aria-hidden="true" />
          )}
          <span>{t("Open in Immersive Reader")}</span>
        </button>
        <button
          type="button"
          data-testid="large-file-create-kb-btn"
          disabled={busyMode !== null}
          onClick={() => void handleCreateKb()}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
        >
          {busyMode === "kb" ? (
            <Loader2 size={13} className="animate-spin" aria-hidden="true" />
          ) : (
            <Database size={13} aria-hidden="true" />
          )}
          <span>
            {hasEmbeddingModel
              ? t("Create Knowledge Base")
              : t("Create Knowledge Base (TOC mode)")}
          </span>
        </button>
      </div>
      {error && (
        <p className="mt-1.5 text-[11px] text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
    </div>
  );
}
