"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpen, ListOrdered, Loader2, Target } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import type { PendingAttachment } from "@/features/chat/controllers/pending-attachments";
import { uploadMaterial } from "@/lib/reading-api";
import { openOrReuseReadingWorkspace } from "@/lib/reading-workspace-reuse";
import { notify } from "@/lib/notifications";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { readingMaterialRoute } from "@/lib/learning-routes";

function attachmentToFile(att: PendingAttachment): File | null {
  if (att.rawFile) return att.rawFile;
  if (!att.base64) return null;
  const raw = att.base64.includes(",") ? att.base64.split(",", 2)[1] : att.base64;
  try {
    const bin = atob(raw);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    return new File([bytes], att.filename || "material.pdf", {
      type: att.mimeType || "application/octet-stream",
    });
  } catch {
    return null;
  }
}

/**
 * File actions shared by the home and continuing chat composers.
 * The reader handoff streams native File objects directly
 * into `/api/reading/materials` + `/api/reading/workspaces` with zero Base64
 * round-trip overhead.
 */
export function BareDropActionChips({
  attachments,
  hasDraft = false,
  disabled,
  onTriggerPrompt,
}: {
  attachments: PendingAttachment[];
  hasDraft?: boolean;
  disabled?: boolean;
  onTriggerPrompt: (prompt: string) => void;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const [pendingAction, setPendingAction] = useState<"breakdown" | "read" | null>(null);
  const uploading = pendingAction !== null;

  const docAttachments = attachments.filter(
    (a) =>
      a.type !== "image" &&
      /\.(pdf|epub|md|markdown|txt|docx|pptx)$/i.test(a.filename || "") &&
      Boolean(a.rawFile || a.base64),
  );
  const hasDoc = docAttachments.length > 0;

  // Screenshots and short notes go through the ordinary send path. For a
  // document, let the learner pick a page before any model call.
  const pickPage = !hasDraft && hasDoc && docAttachments.length === attachments.length &&
    docAttachments.some((file) => /\.(pdf|docx|epub|pptx)$/i.test(file.filename));

  async function openInReadingWithMultipart(action?: "breakdown") {
    const scope = activeWorkspaceId();
    if (uploading || disabled) return;
    if (!hasDoc) {
      onTriggerPrompt(t("Read this material and summarize the key concepts and steps."));
      return;
    }
    setPendingAction(action ?? "read");
    try {
      const uploadedIds: string[] = [];
      let primaryTitle = "";
      for (const att of docAttachments) {
        const file = attachmentToFile(att);
        if (activeWorkspaceId() !== scope) return;
        if (!file) {
          if (action) throw new Error(t("problemBreakdown.importFailed"));
          continue;
        }
        const material = await uploadMaterial(file, { reuse: true });
        if (activeWorkspaceId() !== scope) return;
        if (action && !material?.material_id) throw new Error(t("problemBreakdown.importFailed"));
        if (material?.material_id) {
          uploadedIds.push(material.material_id);
          if (!primaryTitle) primaryTitle = material.title || file.name;
        }
      }
      if (uploadedIds.length > 0) {
        const workspace = await openOrReuseReadingWorkspace({
          title: primaryTitle || t("Immersive reading"),
          material_ids: uploadedIds,
        }, scope);
        if (activeWorkspaceId() !== scope) return;
        if (workspace?.workspace_id) {
          router.push(readingMaterialRoute(workspace.workspace_id, uploadedIds[0], scope, action));
          return;
        }
      }
      if (action) throw new Error(t("problemBreakdown.importFailed"));
    } catch (err) {
      if (activeWorkspaceId() !== scope) return;
      if (action) {
        notify(t("problemBreakdown.importFailed"), { tone: "error" });
        return;
      }
      notify(
        err instanceof Error
          ? err.message
          : t("Could not open this document in the reader; asking in chat instead."),
        { tone: "info" },
      );
    } finally {
      setPendingAction(null);
    }
    onTriggerPrompt(t("Read this material and summarize the key concepts and steps."));
  }

  return (
    <div
      data-testid="bare-drop-action-chips"
      className="flex flex-wrap items-center gap-2 px-3 pb-2 pt-1"
    >
      <Tooltip label={pickPage ? t("problemBreakdown.document") : t("problemBreakdown.direct")}>
        <button
          type="button"
          data-testid="attachment-breakdown"
          aria-busy={pendingAction === "breakdown"}
          disabled={disabled || uploading}
          onClick={() => {
            if (pickPage) void openInReadingWithMultipart("breakdown");
            else onTriggerPrompt(t("problemBreakdown.attachmentPrompt"));
          }}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-full bg-primary px-3 text-xs font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
        >
          {pendingAction === "breakdown" ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : (
            <ListOrdered size={14} aria-hidden="true" />
          )}
          {t("problemBreakdown.action")}
        </button>
      </Tooltip>
      {!hasDraft && <>
      <button
        type="button"
        disabled={disabled || uploading}
        aria-busy={pendingAction === "read"}
        onClick={() => void openInReadingWithMultipart()}
        className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 text-xs font-medium text-[var(--primary)] transition hover:bg-primary/15 disabled:opacity-50"
      >
        {pendingAction === "read" ? (
          <Loader2 size={13} className="animate-spin" aria-hidden="true" />
        ) : (
          <BookOpen size={13} aria-hidden="true" />
        )}
        <span>{t("Read & summarize key points")}</span>
      </button>
      <button
        type="button"
        disabled={disabled || uploading}
        onClick={() =>
          onTriggerPrompt(
            t("Extract key practice questions or propose a structured mastery course from this material."),
          )
        }
        className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-border bg-secondary/50 px-3 py-1 text-xs font-medium text-[var(--foreground)] transition hover:bg-secondary disabled:opacity-50"
      >
        <Target size={13} className="text-[var(--primary)]" aria-hidden="true" />
        <span>{t("Turn into practice or study path")}</span>
      </button>
      </>}
    </div>
  );
}
