"use client";

import { Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { randomUuid } from "@/lib/random-uuid";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { readingCollectionRoute } from "@/lib/learning-routes";
import { ingestUnifiedBook } from "@/features/knowledge/api/catalog";
import { openOrReuseReadingWorkspace } from "@/lib/reading-workspace-reuse";
import { recoveryPrincipalVersion } from "@/lib/recovery-principal";
import { activeWorkspaceId } from "@/lib/workspace-scope";

export function QuickPdfDropEntry({
  surface = "reading",
  variant = "dropzone",
}: {
  surface?: "chat" | "reading";
  variant?: "dropzone" | "button" | "quiet";
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const running = useRef<AbortController | null>(null);
  const uploaded = useRef<{
    file: File;
    document: { material_id: string; title: string };
    scope: string;
    owner: number;
    requestId: string;
  } | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState("");
  useEffect(() => () => { running.current?.abort(); }, []);

  async function openFile(file?: File) {
    if (!file || running.current) return;
    if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") {
      setError(t("onboarding.pdfOnly"));
      return;
    }
    const attempt = new AbortController();
    const scope = activeWorkspaceId();
    const owner = recoveryPrincipalVersion();
    const stillCurrent = () => !attempt.signal.aborted && scope === activeWorkspaceId() && owner === recoveryPrincipalVersion();
    running.current = attempt;
    setError("");
    setProgress(0);
    void recordBetaEvent("first_pdf_drop_started", { meta: { surface } });
    try {
      const saved = uploaded.current;
      const material =
        saved?.file === file && saved.scope === scope && saved.owner === owner
          ? saved.document
          : await ingestUnifiedBook(file, {
              reuse: true,
              onProgress: setProgress,
              signal: attempt.signal,
            }).then((res) => ({
              material_id: res.material_id,
              title: file.name.replace(/\.pdf$/i, ""),
            }));
      if (!stillCurrent()) return;
      const requestId = saved?.file === file && saved.scope === scope && saved.owner === owner ? saved.requestId : randomUuid();
      uploaded.current = { file, document: material, scope, owner, requestId };
      setProgress(100);
      const collection = await openOrReuseReadingWorkspace({
        title: (material.title || file.name.replace(/\.pdf$/i, "")).slice(0, 80),
        material_ids: [material.material_id],
        request_id: requestId,
      }, scope, attempt.signal);
      if (!stillCurrent()) return;
      void recordBetaEvent("first_material_imported", { meta: { surface } });
      const dest = new URL(readingCollectionRoute(collection.workspace_id, scope), window.location.origin);
      dest.searchParams.set("material", material.material_id);
      dest.searchParams.set("unit", "1");
      router.push(dest.pathname + dest.search);
    } catch (reason) {
      if (!attempt.signal.aborted) setError(reason instanceof Error ? reason.message : t("Upload failed"));
    } finally {
      running.current = null;
      if (!attempt.signal.aborted) setProgress(null);
    }
  }

  const fileInput = (
    <input
      type="file"
      accept="application/pdf,.pdf"
      hidden
      ref={input}
      onChange={event => {
        const file = event.currentTarget.files?.[0];
        event.currentTarget.value = "";
        void openFile(file);
      }}
    />
  );

  if (variant === "button" || variant === "quiet") {
    return (
      <div
        data-testid="quick-pdf-upload-action"
        className="inline-flex items-center gap-1.5"
        onDragOver={event => event.preventDefault()}
        onDrop={event => {
          event.preventDefault();
          void openFile(event.dataTransfer.files[0]);
        }}
      >
        {fileInput}
        <button
          type="button"
          disabled={progress !== null}
          onClick={() => input.current?.click()}
          className={
            variant === "quiet"
              ? "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-55"
              : "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-card/85 px-3 py-1.5 text-sm font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-55"
          }
        >
          <Upload size={15} aria-hidden="true" />
          <span>
            {progress === null
              ? t("Upload PDF")
              : progress >= 100
                ? t("onboarding.openingPdf")
                : t("onboarding.pdfUploadProgress", { percent: progress })}
          </span>
        </button>
        {error && (
          <span role="alert" className="text-xs text-[var(--danger-text)]">
            {error}
          </span>
        )}
        {error && uploaded.current && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => void openFile(uploaded.current?.file)}
          >
            {t("Retry")}
          </Button>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-dashed border-border p-3"
      onDragOver={event => event.preventDefault()}
      onDrop={event => { event.preventDefault(); void openFile(event.dataTransfer.files[0]); }}>
      {fileInput}
      <Button type="button" size="sm" variant="secondary" icon={<Upload size={15} />}
        disabled={progress !== null} onClick={() => input.current?.click()}>{t("Upload PDF")}</Button>
      <span role="status" className="text-xs text-muted-foreground">
        {progress === null ? t("onboarding.dropPdfHere") : progress >= 100 ?
          t("onboarding.openingPdf") : t("onboarding.pdfUploadProgress", { percent: progress })}
      </span>
      {error && <span role="alert" className="text-xs text-[var(--danger-text)]">{error}</span>}
      {error && uploaded.current && <Button type="button" size="sm" variant="ghost"
        onClick={() => void openFile(uploaded.current?.file)}>{t("Retry")}</Button>}
    </div>
  );
}
