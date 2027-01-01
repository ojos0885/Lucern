"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ArrowRight, BookOpen, CheckCircle2, FileUp, Loader2, Rocket, Sparkles, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  bootstrapCourseClosedLoop,
  type CourseBootstrapResponse,
} from "@/lib/closed-loop-api";
import { scopedUrl } from "@/lib/workspace-scope";

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Failed to read file"));
    reader.readAsDataURL(file);
  });
}

export function OneStopCourseBootstrapModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [courseTitle, setCourseTitle] = useState("");
  const [rawText, setRawText] = useState("");
  const [fileData, setFileData] = useState<{
    name: string;
    mime: string;
    dataUrl: string;
  } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<CourseBootstrapResponse | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  if (!open) return null;

  async function handleAttach(file?: File) {
    if (!file) return;
    setError("");
    try {
      const dataUrl = await readAsDataUrl(file);
      setFileData({ name: file.name, mime: file.type || "", dataUrl });
      if (!courseTitle.trim()) {
        setCourseTitle(file.name.replace(/\.[^.]+$/, ""));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleSubmit() {
    if (!courseTitle.trim() || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const res = await bootstrapCourseClosedLoop({
        course_title: courseTitle.trim(),
        raw_text: rawText,
        file_base64: fileData?.dataUrl || "",
        filename: fileData?.name || "",
        mime_type: fileData?.mime || "",
        language: i18n.language || "zh",
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("closedLoop.bootstrapModalTitle")}
      data-testid="course-bootstrap-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--overlay)] p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-xl rounded-2xl border border-[var(--border-strong)] bg-[var(--surface-solid)] p-5 shadow-2xl sm:p-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-primary/12 px-2.5 py-0.5 text-xs font-semibold text-primary">
              <Rocket size={13} aria-hidden="true" />
              <span>{t("closedLoop.bootstrapTriggerBtn")}</span>
            </span>
            <h2 className="mt-2 text-base font-semibold text-foreground">
              {t("closedLoop.bootstrapModalTitle")}
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              {t("closedLoop.bootstrapModalSubtitle")}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label={t("Close")}
            className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        {!result ? (
          <div className="mt-4 space-y-3.5">
            <label className="block text-xs font-medium text-foreground">
              <span>{t("closedLoop.bootstrapCourseLabel")}</span>
              <input
                type="text"
                data-testid="bootstrap-course-input"
                disabled={submitting}
                value={courseTitle}
                onChange={(e) => setCourseTitle(e.target.value)}
                placeholder={t("closedLoop.bootstrapCoursePlaceholder")}
                className="mt-1.5 block w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
              />
            </label>

            <div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-foreground">
                  {t("closedLoop.bootstrapMaterialLabel")}
                </span>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".pdf,.md,.txt,image/*"
                  disabled={submitting}
                  onChange={(e) => {
                    void handleAttach(e.target.files?.[0]);
                    e.target.value = "";
                  }}
                  className="hidden"
                />
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => fileRef.current?.click()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted"
                >
                  <FileUp size={13} aria-hidden="true" />
                  <span>{t("closedLoop.smartImportFileBtn")}</span>
                </button>
              </div>
              {fileData && (
                <div className="mt-2 inline-flex items-center gap-2 rounded-lg border border-border bg-background px-2.5 py-1 text-xs">
                  <span>{fileData.name}</span>
                  <button
                    type="button"
                    onClick={() => setFileData(null)}
                    aria-label={t("closedLoop.smartImportClearAttachment")}
                    className="text-muted-foreground hover:text-foreground"
                  >
                    <X size={12} aria-hidden="true" />
                  </button>
                </div>
              )}
              <textarea
                aria-label={t("closedLoop.bootstrapMaterialPlaceholder")}
                rows={4}
                data-testid="bootstrap-material-textarea"
                disabled={submitting}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder={t("closedLoop.bootstrapMaterialPlaceholder")}
                className="mt-1.5 block w-full rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
              />
            </div>

            {error && (
              <p role="alert" className="text-xs text-destructive">
                {error}
              </p>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={!courseTitle.trim() || submitting}
                data-testid="bootstrap-submit-btn"
                onClick={() => void handleSubmit()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground disabled:opacity-45"
              >
                {submitting ? (
                  <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                ) : (
                  <Sparkles size={14} aria-hidden="true" />
                )}
                <span>
                  {submitting
                    ? t("closedLoop.bootstrapSubmitting")
                    : t("closedLoop.bootstrapSubmitBtn")}
                </span>
              </button>
            </div>
          </div>
        ) : (
          <div data-testid="bootstrap-done-panel" className="mt-4 space-y-4">
            <div className="rounded-xl border border-success/30 bg-success/[0.06] p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-success-foreground">
                <CheckCircle2 size={16} aria-hidden="true" />
                <span>
                  {t("closedLoop.bootstrapDoneTitle", {
                    title: result.course_title,
                  })}
                </span>
              </p>
              <p className="mt-1.5 text-xs leading-relaxed text-foreground">
                {t("closedLoop.bootstrapDoneSummary", {
                  modules: result.modules_count,
                  kps: result.objectives_count,
                  questions: result.seeded_questions_count,
                })}
              </p>
              {typeof result.total_pages === "number" && result.total_pages > 0 && result.toc_source && (
                <p
                  data-testid="bootstrap-toc-spine-badge"
                  className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-success/35 bg-success/10 px-2.5 py-0.5 text-[11px] font-medium text-success-foreground tabular-nums"
                >
                  <BookOpen size={11.5} aria-hidden="true" />
                  <span>
                    {t("closedLoop.bootstrapTocSpineBadge", {
                      pages: result.total_pages,
                      chapters: result.modules_count,
                      kps: result.objectives_count,
                    })}
                  </span>
                </p>
              )}
              {result.chapter_spine && result.chapter_spine.length > 0 && (
                <div
                  data-testid="bootstrap-chapter-spine-list"
                  className="mt-2.5 flex flex-wrap gap-1.5"
                >
                  {result.chapter_spine.slice(0, 4).map((ch) =>
                    ch.reading_href ? (
                      <Link
                        key={ch.module_id}
                        href={scopedUrl(ch.reading_href)}
                        onClick={onClose}
                        className="inline-flex items-center gap-1 rounded-lg border border-border bg-background/85 px-2 py-0.5 text-[11px] font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary"
                      >
                        <span className="max-w-[140px] truncate">{ch.name}</span>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          {`p.${ch.page_start}-${ch.page_end}`}
                        </span>
                      </Link>
                    ) : (
                      <span
                        key={ch.module_id}
                        className="inline-flex items-center gap-1 rounded-lg border border-border bg-background/85 px-2 py-0.5 text-[11px] font-medium text-foreground"
                      >
                        <span className="max-w-[140px] truncate">{ch.name}</span>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          {`p.${ch.page_start}-${ch.page_end}`}
                        </span>
                      </span>
                    ),
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2.5">
              {result.reading_href && (
                <Link
                  href={scopedUrl(result.reading_href)}
                  onClick={onClose}
                  data-testid="bootstrap-go-reading"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-background px-3.5 py-2 text-xs font-medium text-foreground hover:bg-muted"
                >
                  <BookOpen size={13} aria-hidden="true" />
                  <span>{t("closedLoop.bootstrapGoReading")}</span>
                </Link>
              )}
              <Link
                href={scopedUrl(result.mastery_href)}
                onClick={onClose}
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-background px-3.5 py-2 text-xs font-medium text-foreground hover:bg-muted"
              >
                <span>{t("closedLoop.bootstrapGoPlacement")}</span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
              <Link
                href={scopedUrl(result.practice_href)}
                onClick={onClose}
                data-testid="bootstrap-go-practice"
                className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground hover:opacity-95"
              >
                <span>{t("closedLoop.bootstrapGoPractice")}</span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
