"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpen, Loader2, Target } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { PendingAttachment } from "@/features/chat/controllers/pending-attachments";
import { uploadMaterial } from "@/lib/reading-api";
import { openOrReuseReadingWorkspace } from "@/lib/reading-workspace-reuse";
import { notify } from "@/lib/notifications";
import { scopedUrl } from "@/lib/workspace-scope";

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
 * R73 P1-1 / R83 A2: Quiet 2-chip result launcher shown when the user drops
 * bare files without typing a prompt. Streams native File objects directly
 * into `/api/reading/materials` + `/api/reading/workspaces` with zero Base64
 * round-trip overhead.
 */
export function BareDropActionChips({
  attachments,
  disabled,
  onTriggerPrompt,
}: {
  attachments: PendingAttachment[];
  disabled?: boolean;
  onTriggerPrompt: (prompt: string) => void;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const [uploading, setUploading] = useState(false);

  const docAttachments = attachments.filter(
    (a) =>
      a.type !== "image" &&
      /\.(pdf|epub|md|markdown|txt|docx|pptx)$/i.test(a.filename || "") &&
      Boolean(a.rawFile || a.base64),
  );
  const hasDoc = docAttachments.length > 0;

  async function openInReadingWithMultipart() {
    if (uploading || disabled) return;
    if (!hasDoc) {
      onTriggerPrompt(t("Read this material and summarize the key concepts and steps."));
      return;
    }
    setUploading(true);
    try {
      const uploadedIds: string[] = [];
      let primaryTitle = "";
      for (const att of docAttachments) {
        const file = attachmentToFile(att);
        if (!file) continue;
        const material = await uploadMaterial(file, { reuse: true });
        if (material?.material_id) {
          uploadedIds.push(material.material_id);
          if (!primaryTitle) primaryTitle = material.title || file.name;
        }
      }
      if (uploadedIds.length > 0) {
        const workspace = await openOrReuseReadingWorkspace({
          title: primaryTitle || t("Immersive reading"),
          material_ids: uploadedIds,
        });
        if (workspace?.workspace_id) {
          const firstMat = `?material=${encodeURIComponent(uploadedIds[0])}`;
          router.push(
            scopedUrl(
              `/learning/reading/${encodeURIComponent(workspace.workspace_id)}${firstMat}`,
            ),
          );
          return;
        }
      }
    } catch (err) {
      notify(
        err instanceof Error
          ? err.message
          : t("Could not open this document in the reader; asking in chat instead."),
        { tone: "info" },
      );
    } finally {
      setUploading(false);
    }
    onTriggerPrompt(t("Read this material and summarize the key concepts and steps."));
  }

  return (
    <div
      data-testid="bare-drop-action-chips"
      className="flex flex-wrap items-center gap-2 px-3 pb-2 pt-1"
    >
      <button
        type="button"
        disabled={disabled || uploading}
        onClick={() => void openInReadingWithMultipart()}
        className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 text-xs font-medium text-[var(--primary)] transition hover:bg-primary/15 disabled:opacity-50"
      >
        {uploading ? (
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
    </div>
  );
}
