"use client";

import { useEffect, useRef, useState } from "react";
import { FileUp, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { apiFetch, apiUrl } from "@/lib/api";
import type { NotebookSummary } from "@/lib/notebook-api";
import {
  NOTE_IMPORT_ACCEPT,
  NoteImportClientError,
  parseNoteImportFile,
  type ParsedNoteImportResult,
} from "./note-document-importer";

export interface NoteDocumentImportSavePayload {
  notebookId: string;
  title: string;
  markdown: string;
  sourceFormat: "markdown" | "docx" | "pdf";
  sourceFilename: string;
}

export interface NoteDocumentImportModalProps {
  open: boolean;
  notebooks: NotebookSummary[];
  defaultNotebookId?: string | null;
  onClose: () => void;
  onImported?: (payload: NoteDocumentImportSavePayload) => void | Promise<void>;
}

export function NoteDocumentImportModal({
  open,
  notebooks,
  defaultNotebookId,
  onClose,
  onImported,
}: NoteDocumentImportModalProps) {
  const { t } = useTranslation();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const wasOpenRef = useRef(false);
  const [targetNotebookId, setTargetNotebookId] = useState<string>(
    defaultNotebookId || notebooks[0]?.id || "",
  );
  const [parsed, setParsed] = useState<ParsedNoteImportResult | null>(null);
  const [title, setTitle] = useState("");
  const [markdown, setMarkdown] = useState("");
  const [parsing, setParsing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const opening = open && !wasOpenRef.current;
    wasOpenRef.current = open;
    if (!opening) return;
    setTargetNotebookId(defaultNotebookId || notebooks[0]?.id || "");
    setParsed(null);
    setTitle("");
    setMarkdown("");
    setError(null);
    setParsing(false);
    setSaving(false);
  }, [open, defaultNotebookId, notebooks]);

  useEffect(() => {
    if (!open || targetNotebookId) return;
    const fallbackId = defaultNotebookId || notebooks[0]?.id || "";
    if (fallbackId) setTargetNotebookId(fallbackId);
  }, [open, targetNotebookId, defaultNotebookId, notebooks]);

  const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setParsing(true);
    setError(null);
    try {
      const result = await parseNoteImportFile(file);
      setParsed(result);
      setTitle(result.title);
      setMarkdown(result.markdown);
    } catch (err) {
      setParsed(null);
      setTitle("");
      setMarkdown("");
      if (err instanceof NoteImportClientError) {
        if (err.code === "empty_text_layer") {
          setError(t("wave2Docs.importErrorScanPdf"));
        } else if (err.code === "unsupported_format") {
          setError(t("wave2Docs.importErrorUnsupported"));
        } else if (err.code === "empty_document") {
          setError(t("wave2Docs.importErrorEmpty"));
        } else {
          setError(err.message);
        }
      } else {
        setError(err instanceof Error ? err.message : t("wave2Docs.importErrorEmpty"));
      }
    } finally {
      setParsing(false);
    }
  };

  const canSave = Boolean(
    parsed && title.trim() && markdown.trim() && !parsing && !saving,
  );

  const handleSave = async () => {
    if (!parsed || !canSave) return;
    setSaving(true);
    setError(null);
    const payload: NoteDocumentImportSavePayload = {
      notebookId: targetNotebookId || notebooks[0]?.id || "",
      title: title.trim(),
      markdown: markdown.trim(),
      sourceFormat: parsed.sourceFormat,
      sourceFilename: parsed.sourceFilename,
    };
    try {
      if (onImported) {
        await onImported(payload);
      } else {
        if (!payload.notebookId) {
          throw new Error(t("wave2Docs.importTargetNotebook"));
        }
        const res = await apiFetch(apiUrl("/api/notebooks/actions/add-record"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            notebook_ids: [payload.notebookId],
            record_type: "co_writer",
            title: payload.title,
            user_query: payload.sourceFilename,
            output: payload.markdown,
            metadata: {
              source_format: payload.sourceFormat,
              source_filename: payload.sourceFilename,
              editable: true,
            },
          }),
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("wave2Docs.importErrorEmpty"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      title={t("wave2Docs.importNoteTitle")}
      onClose={onClose}
      size="lg"
      closeLabel={t("wave2Docs.close")}
    >
      <div className="space-y-4">
        <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
          {t("wave2Docs.importNoteSubtitle")}
        </p>

        <div className="flex flex-wrap items-center gap-3">
          <input
            ref={fileInputRef}
            type="file"
            accept={NOTE_IMPORT_ACCEPT}
            data-testid="note-import-file-input"
            onChange={(e) => void handleFileChange(e)}
            className="hidden"
          />
          <button
            type="button"
            data-testid="note-import-pick-btn"
            disabled={parsing || saving}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] disabled:opacity-40"
          >
            {parsing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
            ) : (
              <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>
              {parsing ? t("wave2Docs.importParsing") : t("wave2Docs.importDropLabel")}
            </span>
          </button>

          {notebooks.length > 0 && (
            <label className="flex min-w-0 flex-1 items-center gap-2 text-xs text-[var(--muted-foreground)]">
              <span className="shrink-0">{t("wave2Docs.importTargetNotebook")}</span>
              <select
                value={targetNotebookId}
                onChange={(e) => setTargetNotebookId(e.target.value)}
                disabled={saving}
                className="min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-xs text-[var(--foreground)]"
              >
                {notebooks.map((nb) => (
                  <option key={nb.id} value={nb.id}>
                    {nb.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {error && (
          <div
            role="alert"
            data-testid="note-import-error"
            className="rounded-lg border border-[var(--destructive)] bg-[var(--card)] px-3 py-2 text-xs text-[var(--destructive)]"
          >
            {error}
          </div>
        )}

        {parsed && (
          <div className="space-y-3">
            <label className="block space-y-1">
              <span className="text-xs font-medium text-[var(--foreground)]">
                {t("wave2Docs.importTitleLabel")}
              </span>
              <input
                type="text"
                data-testid="note-import-title-input"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                disabled={saving}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-sm text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs font-medium text-[var(--foreground)]">
                {t("wave2Docs.importContentLabel")}
              </span>
              <textarea
                rows={10}
                data-testid="note-import-content-textarea"
                value={markdown}
                onChange={(e) => setMarkdown(e.target.value)}
                disabled={saving}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-3 font-mono text-xs leading-relaxed text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              />
            </label>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            disabled={saving}
            className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
          >
            {t("wave2Docs.cancel")}
          </button>
          <button
            type="button"
            data-testid="note-import-save-btn"
            disabled={!canSave}
            onClick={() => void handleSave()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {saving ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
            ) : null}
            <span>
              {saving ? t("wave2Docs.importSaving") : t("wave2Docs.importSaveBtn")}
            </span>
          </button>
        </div>
      </div>
    </Dialog>
  );
}
