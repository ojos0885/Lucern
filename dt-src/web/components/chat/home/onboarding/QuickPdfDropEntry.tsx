"use client";

import { FileText, Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { inferMaterialSubject, type MaterialSubject } from "@/lib/material-subjects";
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
  selectedBook,
}: {
  surface?: "chat" | "reading";
  selectedBook?: {
    file: File; title: string; subject: MaterialSubject; disabled: boolean;
    onBusy: (busy: boolean) => void;
  };
  variant?: "dropzone" | "button" | "quiet" | "card" | "desk";
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const running = useRef<AbortController | null>(null);
  const uploaded = useRef<{
    file: File;
    document: { material_id: string; title: string };
    subject: MaterialSubject;
    scope: string;
    owner: number;
    requestId: string;
  } | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  useEffect(() => () => { running.current?.abort(); }, []);

  async function openFile(file?: File) {
    if (!file || running.current) return;
    if (!selectedBook && !/\.pdf$/i.test(file.name) && file.type !== "application/pdf") {
      setError(t("onboarding.pdfOnly"));
      return;
    }
    const attempt = new AbortController();
    const scope = activeWorkspaceId();
    const owner = recoveryPrincipalVersion();
    const stillCurrent = () => !attempt.signal.aborted && scope === activeWorkspaceId() && owner === recoveryPrincipalVersion();
    running.current = attempt;
    selectedBook?.onBusy(true);
    setError("");
    setProgress(0);
    void recordBetaEvent("first_pdf_drop_started", { meta: { surface } });
    try {
      const saved = uploaded.current;
      const title = selectedBook?.title || file.name.replace(/\.pdf$/i, "");
      const subject = selectedBook?.subject ?? inferMaterialSubject(title, [file.name]);
      const cached = saved?.file === file && saved.scope === scope && saved.owner === owner &&
        saved.document.title === title && saved.subject === subject ? saved : null;
      const id = cached?.document.material_id ?? (await ingestUnifiedBook(file, {
        reuse: true,
        ...(selectedBook ? { kbName: title, title } : {}),
        subjectId: subject,
        onProgress: setProgress,
        signal: attempt.signal,
      })).material_id;
      if (!id) throw new Error(t("Upload failed"));
      const material = { material_id: id, title };
      if (!stillCurrent()) return;
      const requestId = cached?.requestId ?? randomUuid();
      uploaded.current = { file, document: material, scope, owner, requestId, subject };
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
      dest.searchParams.set("breakdown", "1");
      // The reader opens new books at page one and restores progress on reload.
      if (selectedBook && new URLSearchParams(window.location.search).get("create") === "textbook") {
        router.replace(dest.pathname + dest.search);
      } else {
        router.push(dest.pathname + dest.search);
      }
    } catch (reason) {
      if (!attempt.signal.aborted) setError(reason instanceof Error ? reason.message : t("Upload failed"));
    } finally {
      running.current = null;
      if (!attempt.signal.aborted) {
        setProgress(null);
        selectedBook?.onBusy(false);
      }
    }
  }

  if (selectedBook) {
    return (
      <>
        {error && <span role="alert" className="w-full break-words text-sm text-[var(--danger-text)]">{error}</span>}
        <button type="button" disabled={selectedBook.disabled || progress !== null}
          className="min-h-11 rounded-lg bg-primary px-3 text-sm font-medium text-primary-foreground disabled:opacity-50"
          onClick={() => void openFile(selectedBook.file)}>
          {progress === null ? (error ? t("Retry") : t("library.importAndRead"))
            : progress >= 100 ? t("library.openingBook") : t("onboarding.pdfUploadProgress", { percent: progress })}
        </button>
      </>
    );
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

  if (variant === "desk") {
    return (
      <div
        data-testid="quick-pdf-card-dropzone"
        data-dragging={dragging ? "true" : undefined}
        className={`flex flex-col items-center justify-center gap-3.5 rounded-[12px] border border-dashed px-6 py-10 text-center transition-[border-color,background-color] duration-150 ease-out motion-reduce:transition-none sm:px-10 sm:py-12 ${
          dragging
            ? "border-[var(--primary)] bg-[var(--accent)]"
            : "border-[var(--border)] bg-[var(--card)] hover:border-[var(--ring)]"
        }`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!dragging) setDragging(true);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
            setDragging(false);
          }
        }}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          void openFile(event.dataTransfer.files[0]);
        }}
      >
        {fileInput}
        <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[var(--secondary)] text-[var(--primary)]">
          <FileText size={20} aria-hidden="true" />
        </div>
        <div className="space-y-1">
          <p className="text-[15px] font-medium text-[var(--foreground)]">
            {t("onboarding.deskDropTitle", {
              defaultValue: "上传教材或试卷，翻到题目页就能拆题",
            })}
          </p>
          <p role="status" className="text-[13px] text-[var(--muted-foreground)]">
            {progress === null
              ? t("onboarding.dropPdfHere")
              : progress >= 100
                ? t("onboarding.openingPdf")
                : t("onboarding.pdfUploadProgress", { percent: progress })}
          </p>
        </div>
        <Button
          type="button"
          size="md"
          variant="primary"
          icon={<Upload size={15} />}
          disabled={progress !== null}
          onClick={() => input.current?.click()}
        >
          {progress === null
            ? t("Upload PDF")
            : progress >= 100
              ? t("onboarding.openingPdf")
              : t("onboarding.pdfUploadProgress", { percent: progress })}
        </Button>
        {progress !== null ? (
          <div className="h-1.5 w-full max-w-xs overflow-hidden rounded-full bg-[var(--muted)]">
            <div
              className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-medium ease-standard motion-reduce:transition-none"
              style={{ width: `${Math.max(8, Math.min(100, progress))}%` }}
            />
          </div>
        ) : null}
        {error ? (
          <div className="flex flex-wrap items-center justify-center gap-2">
            <span role="alert" className="text-xs text-[var(--danger-text)]">
              {error}
            </span>
            {uploaded.current ? (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => void openFile(uploaded.current?.file)}
              >
                {t("Retry")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  if (variant === "card") {
    return (
      <div
        data-testid="quick-pdf-card-dropzone"
        data-dragging={dragging ? "true" : undefined}
        className={`flex flex-col items-start gap-2 rounded-[var(--dt-radius-lg)] border border-dashed p-3 transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none ${
          dragging
            ? "border-[var(--primary)] bg-[var(--accent)]"
            : "border-[var(--border)] bg-[var(--background)] hover:border-[var(--ring)]"
        }`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!dragging) setDragging(true);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
            setDragging(false);
          }
        }}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          void openFile(event.dataTransfer.files[0]);
        }}
      >
        {fileInput}
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          <Button
            type="button"
            size="sm"
            variant="primary"
            data-tactile="commit"
            icon={<Upload size={15} />}
            disabled={progress !== null}
            onClick={() => input.current?.click()}
          >
            {progress === null
              ? t("Upload PDF")
              : progress >= 100
                ? t("onboarding.openingPdf")
                : t("onboarding.pdfUploadProgress", { percent: progress })}
          </Button>
          <span role="status" className="text-xs text-[var(--muted-foreground)]">
            {progress === null
              ? t("onboarding.dropPdfHere")
              : progress >= 100
                ? t("onboarding.openingPdf")
                : t("onboarding.pdfUploadProgress", { percent: progress })}
          </span>
        </div>
        {progress !== null ? (
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
            <div
              className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-medium ease-standard motion-reduce:transition-none"
              style={{ width: `${Math.max(8, Math.min(100, progress))}%` }}
            />
          </div>
        ) : null}
        {error ? (
          <div className="flex flex-wrap items-center gap-2">
            <span role="alert" className="text-xs text-[var(--danger-text)]">
              {error}
            </span>
            {uploaded.current ? (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => void openFile(uploaded.current?.file)}
              >
                {t("Retry")}
              </Button>
            ) : null}
          </div>
        ) : null}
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
