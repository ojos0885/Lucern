"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
} from "react";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  Bug,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  ExternalLink,
  FolderOpen,
  ImagePlus,
  LayoutTemplate,
  Lightbulb,
  Loader2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { apiFetch, apiUrl } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import { brandVersionLabel, clientEdition } from "@/lib/version";

type FeedbackCategory = "bug" | "ui" | "rag" | "idea";

interface AttachedScreenshot {
  id: string;
  filename: string;
  sizeBytes: number;
  dataUrl: string;
}

interface FeedbackSubmitResult {
  feedback_id: string;
  delivered: "remote_branch" | "github_issue_handoff";
  branch_url: string;
  github_issue_url: string;
  local_dir: string;
  screenshot_count: number;
  accepted_count?: number;
  uploaded_count?: number;
  omitted_count?: number;
  oversize_count?: number;
  markdown: string;
  remote_error?: string;
}

const MAX_SCREENSHOTS = 3;
const MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024;
const ALLOWED_MIME_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") resolve(reader.result);
      else reject(new Error("Could not read image file."));
    };
    reader.onerror = () => reject(new Error("Could not read image file."));
    reader.readAsDataURL(file);
  });
}

function openExternalUrl(url: string): void {
  if (typeof window === "undefined" || !url) return;
  window.open(url, "_blank", "noopener,noreferrer");
}

export function QuickFeedbackDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const pathname = usePathname() || "/chat";
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [category, setCategory] = useState<FeedbackCategory>("bug");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [contact, setContact] = useState("");
  const [includeDiagnostics, setIncludeDiagnostics] = useState(true);
  const [showDiagnosticsPreview, setShowDiagnosticsPreview] = useState(false);
  const [screenshots, setScreenshots] = useState<AttachedScreenshot[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<FeedbackSubmitResult | null>(null);
  const [copiedMarkdown, setCopiedMarkdown] = useState(false);
  const [revealingFolder, setRevealingFolder] = useState(false);

  const diagnosticsPreview = useMemo(() => {
    const theme =
      typeof document !== "undefined" &&
      document.documentElement.classList.contains("dark")
        ? "dark"
        : "light";
    const viewport =
      typeof window !== "undefined"
        ? `${window.innerWidth}x${window.innerHeight}`
        : "";
    return {
      app_version: `${brandVersionLabel("1.2.10")} (${clientEdition().short})`,
      route: pathname,
      language: i18n.language || "zh",
      theme,
      viewport,
    };
  }, [i18n.language, pathname]);

  const categories = useMemo(
    () =>
      [
        {
          id: "bug" as const,
          label: t("feedback.category.bug", { defaultValue: "功能异常" }),
          Icon: Bug,
        },
        {
          id: "ui" as const,
          label: t("feedback.category.ui", { defaultValue: "界面排版" }),
          Icon: LayoutTemplate,
        },
        {
          id: "rag" as const,
          label: t("feedback.category.rag", { defaultValue: "教材与检索" }),
          Icon: BookOpen,
        },
        {
          id: "idea" as const,
          label: t("feedback.category.idea", { defaultValue: "优化建议" }),
          Icon: Lightbulb,
        },
      ] as const,
    [t],
  );

  const resetForm = useCallback(() => {
    setCategory("bug");
    setTitle("");
    setDescription("");
    setContact("");
    setIncludeDiagnostics(true);
    setShowDiagnosticsPreview(false);
    setScreenshots([]);
    setUploadError("");
    setSubmitError("");
    setResult(null);
    setCopiedMarkdown(false);
  }, []);

  const handleClose = useCallback(() => {
    if (submitting) return;
    onClose();
  }, [onClose, submitting]);

  useEffect(() => {
    if (!open) {
      setDragActive(false);
      setUploadError("");
      setSubmitError("");
    }
  }, [open]);

  const appendImageFiles = useCallback(
    async (files: FileList | File[]) => {
      const incoming = Array.from(files);
      if (!incoming.length) return;
      setUploadError("");

      const remaining = MAX_SCREENSHOTS - screenshots.length;
      if (remaining <= 0) {
        setUploadError(
          t("feedback.uploadLimitError", {
            max: MAX_SCREENSHOTS,
            defaultValue: "最多可上传 {{max}} 张补充截图。",
          }),
        );
        return;
      }

      const nextItems: AttachedScreenshot[] = [];
      let errorMsg = "";

      for (const file of incoming) {
        if (nextItems.length >= remaining) {
          errorMsg = t("feedback.uploadLimitError", {
            max: MAX_SCREENSHOTS,
            defaultValue: "最多可上传 {{max}} 张补充截图。",
          });
          break;
        }
        const mime = (file.type || "").toLowerCase();
        if (!ALLOWED_MIME_TYPES.has(mime)) {
          errorMsg = t("feedback.uploadTypeError", {
            defaultValue: "仅支持 PNG、JPG、WebP 格式的图片截图。",
          });
          continue;
        }
        if (file.size > MAX_SCREENSHOT_BYTES) {
          errorMsg = t("feedback.uploadSizeError", {
            defaultValue: "单张截图大小需不超过 5 MB。",
          });
          continue;
        }
        try {
          const dataUrl = await readFileAsDataUrl(file);
          nextItems.push({
            id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
            filename: file.name || `screenshot-${screenshots.length + nextItems.length + 1}.png`,
            sizeBytes: file.size,
            dataUrl,
          });
        } catch {
          errorMsg = t("feedback.uploadReadError", {
            defaultValue: "读取图片失败，请重试或重新截图粘贴。",
          });
        }
      }

      if (nextItems.length) {
        setScreenshots((prev) => [...prev, ...nextItems].slice(0, MAX_SCREENSHOTS));
      }
      if (errorMsg) {
        setUploadError(errorMsg);
      }
    },
    [screenshots.length, t],
  );

  const handlePaste = useCallback(
    (event: ClipboardEvent) => {
      const items = event.clipboardData?.items;
      if (!items?.length) return;
      const imageFiles: File[] = [];
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) imageFiles.push(file);
        }
      }
      if (imageFiles.length > 0) {
        event.preventDefault();
        void appendImageFiles(imageFiles);
      }
    },
    [appendImageFiles],
  );

  const handleDrop = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      event.stopPropagation();
      setDragActive(false);
      if (event.dataTransfer?.files?.length) {
        void appendImageFiles(event.dataTransfer.files);
      }
    },
    [appendImageFiles],
  );

  const handleSubmit = useCallback(async () => {
    const trimmedDesc = description.trim();
    if (!trimmedDesc) {
      setSubmitError(
        t("feedback.descriptionRequired", {
          defaultValue: "请先填写具体问题描述或优化建议。",
        }),
      );
      return;
    }
    setSubmitting(true);
    setSubmitError("");
    try {
      const res = await apiFetch(apiUrl("/api/system/feedback"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          category,
          title: title.trim(),
          description: trimmedDesc,
          contact: contact.trim(),
          include_diagnostics: includeDiagnostics,
          diagnostics: includeDiagnostics ? diagnosticsPreview : null,
          screenshots: screenshots.map((item) => ({
            filename: item.filename,
            data_url: item.dataUrl,
          })),
        }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(
          body?.detail ||
            t("feedback.submitFailed", {
              defaultValue: "反馈提交失败，请稍后重试。",
            }),
        );
      }
      const data = (await res.json()) as FeedbackSubmitResult;
      setResult(data);
    } catch (err) {
      setSubmitError(
        err instanceof Error
          ? err.message
          : t("feedback.submitFailed", {
              defaultValue: "反馈提交失败，请稍后重试。",
            }),
      );
    } finally {
      setSubmitting(false);
    }
  }, [
    category,
    contact,
    description,
    diagnosticsPreview,
    includeDiagnostics,
    screenshots,
    t,
    title,
  ]);

  const handleRevealFolder = useCallback(async () => {
    if (!result?.feedback_id || revealingFolder) return;
    setRevealingFolder(true);
    try {
      await apiFetch(apiUrl("/api/system/feedback/reveal"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ feedback_id: result.feedback_id }),
      });
    } catch {
      // Ignore if host environment forbids opening explorer
    } finally {
      setRevealingFolder(false);
    }
  }, [result?.feedback_id, revealingFolder]);

  const handleCopyMarkdown = useCallback(async () => {
    if (!result?.markdown) return;
    await copyText(result.markdown);
    setCopiedMarkdown(true);
    window.setTimeout(() => setCopiedMarkdown(false), 1800);
  }, [result?.markdown]);

  return (
    <Dialog
      open={open}
      onClose={handleClose}
      busy={submitting}
      size="md"
      closeLabel={t("Close")}
      title={t("feedback.dialogTitle", { defaultValue: "快捷反馈" })}
      description={t("feedback.dialogDesc", {
        defaultValue:
          "提交遇到的问题、截图与建议，统一归档至仓库 feedback 分支用于迭代整改。",
      })}
      footer={
        result ? (
          <div className="flex w-full flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={resetForm}
              className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
            >
              {t("feedback.submitAnother", { defaultValue: "再提一条" })}
            </button>
            <button
              type="button"
              onClick={handleClose}
              className="rounded-lg bg-[var(--primary)] px-4 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
            >
              {t("Done", { defaultValue: "完成" })}
            </button>
          </div>
        ) : (
          <div className="flex w-full flex-wrap items-center justify-between gap-3">
            <span className="text-[12px] text-[var(--muted-foreground)]">
              {t("feedback.footerPrivacyNote", {
                defaultValue: "自动脱敏 API 密钥，不上传私有教材",
              })}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={handleClose}
                className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
              >
                {t("Cancel", { defaultValue: "取消" })}
              </button>
              <button
                type="button"
                data-testid="quick-feedback-submit-btn"
                disabled={submitting || !description.trim()}
                onClick={() => void handleSubmit()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 size={13.5} className="animate-spin" aria-hidden="true" />
                ) : null}
                <span>
                  {submitting
                    ? t("feedback.submitting", { defaultValue: "正在归档…" })
                    : t("feedback.submitBtn", { defaultValue: "提交反馈" })}
                </span>
              </button>
            </div>
          </div>
        )
      }
    >
      {result ? (
        <div
          data-testid="quick-feedback-result"
          className="space-y-4 py-1 text-[13px] text-[var(--foreground)]"
        >
          <div className="flex items-start gap-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--success-surface)] px-3.5 py-3 text-[var(--success-foreground)]">
            <CheckCircle2 size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
            <div className="min-w-0 space-y-1">
              <div className="font-medium">
                {result.delivered === "remote_branch"
                  ? t("feedback.deliveredRemoteTitle", {
                      defaultValue: "反馈已直达仓库 feedback 分支",
                    })
                  : t("feedback.localArchive")}
              </div>
              <p className="text-sm leading-relaxed">
                {t(result.delivered === "remote_branch" ? "feedback.remoteReceipt" : "feedback.localReceipt", { id: result.feedback_id })}
              </p>
            </div>
          </div>

          {result.delivered === "github_issue_handoff" && (
            <pre data-testid="feedback-preview" className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-card p-3 text-sm">{result.markdown}</pre>
          )}
          {result.accepted_count !== undefined && result.accepted_count > 0 && (
            <p role="status" data-testid="feedback-receipt" className="text-sm text-foreground">
              {t("feedback.screenshotReceipt", { accepted: result.accepted_count, uploaded: result.uploaded_count, omitted: result.omitted_count })}
              {Boolean(result.oversize_count) && t("feedback.screenshotOversize", { total: result.oversize_count })}
            </p>
          )}
          {result.delivered === "github_issue_handoff" && result.screenshot_count > 0 ? (
            <div className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-3 text-[12.5px] text-[var(--foreground-secondary)]">
              <p className="leading-relaxed">
                {t("feedback.screenshotHandoffHint", {
                  count: result.screenshot_count,
                  defaultValue:
                    "你的 {{count}} 张补充截图已保存在本地反馈目录中。打开目录后可直接拖入 GitHub 提交框，确保截图一并归档。",
                })}
              </p>
              <button
                type="button"
                data-testid="quick-feedback-reveal-folder-btn"
                disabled={revealingFolder}
                onClick={() => void handleRevealFolder()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <FolderOpen size={13.5} aria-hidden="true" />
                <span>
                  {t("feedback.openScreenshotFolder", {
                    defaultValue: "打开本地截图目录",
                  })}
                </span>
              </button>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            {result.delivered === "github_issue_handoff" ? (
              <button
                type="button"
                data-testid="feedback-open-github"
                onClick={() => {
                  const url = new URL(result.github_issue_url);
                  if (url.origin !== "https://github.com" || !/^\/[\w.-]+\/[\w.-]+\/issues\/new$/.test(url.pathname)) return;
                  // Also sanitize URLs from older backends whose titles came from free text.
                  const title = url.searchParams.get("title");
                  url.search = "?labels=user-feedback";
                  url.hash = "";
                  if (title && /^\[[^\]]{1,20}\] FB-\d{8}-\d{6}-[0-9a-f]{4}$/.test(title)) url.searchParams.set("title", title);
                  openExternalUrl(url.toString());
                }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <ExternalLink size={13.5} aria-hidden="true" />
                <span>
                  {t("feedback.openGithubIssueBtn", {
                    defaultValue: "前往 GitHub 提交并归档",
                  })}
                </span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => openExternalUrl(result.branch_url)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <ExternalLink size={13.5} aria-hidden="true" />
                <span>
                  {t("feedback.viewFeedbackBranchBtn", {
                    defaultValue: "查看 feedback 分支",
                  })}
                </span>
              </button>
            )}

            <button
              type="button"
              onClick={() => void handleCopyMarkdown()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
            >
              {copiedMarkdown ? (
                <Check size={13.5} className="text-[var(--success)]" aria-hidden="true" />
              ) : (
                <Copy size={13.5} aria-hidden="true" />
              )}
              <span>
                {copiedMarkdown
                  ? t("Copied", { defaultValue: "已复制" })
                  : t("feedback.copyMarkdownBtn", { defaultValue: "复制反馈全文" })}
              </span>
            </button>
          </div>
        </div>
      ) : (
        <div
          data-testid="quick-feedback-form"
          onPaste={handlePaste}
          className="space-y-4 text-[13px] text-[var(--foreground)]"
        >
          {/* Category selection */}
          <div className="space-y-1.5">
            <span className="block text-[12.5px] font-medium text-[var(--foreground-secondary)]">
              {t("feedback.categoryLabel", { defaultValue: "反馈分类" })}
            </span>
            <div
              role="radiogroup"
              aria-label={t("feedback.categoryLabel", { defaultValue: "反馈分类" })}
              className="grid grid-cols-2 gap-2 sm:grid-cols-4"
            >
              {categories.map(({ id, label, Icon }) => {
                const active = category === id;
                return (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    data-testid={`feedback-category-${id}`}
                    onClick={() => setCategory(id)}
                    className={`inline-flex h-9 items-center justify-center gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 text-[12.5px] font-medium transition-colors ${
                      active
                        ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--input)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    <Icon size={13.5} aria-hidden="true" />
                    <span className="truncate">{label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Optional concise title */}
          <div className="space-y-1.5">
            <label
              htmlFor="quick-feedback-title"
              className="block text-[12.5px] font-medium text-[var(--foreground-secondary)]"
            >
              {t("feedback.titleLabel", { defaultValue: "一句话标题（选填）" })}
            </label>
            <input
              id="quick-feedback-title"
              type="text"
              value={title}
              maxLength={120}
              onChange={(event) => setTitle(event.target.value)}
              placeholder={t("feedback.titlePlaceholder", {
                defaultValue: "例如：扫描版教材第 25 页预览打不开",
              })}
              className="w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
            />
          </div>

          {/* Main issue description */}
          <div className="space-y-1.5">
            <label
              htmlFor="quick-feedback-description"
              className="block text-[12.5px] font-medium text-[var(--foreground-secondary)]"
            >
              {t("feedback.descriptionLabel", { defaultValue: "问题描述 / 改进建议" })}
            </label>
            <textarea
              id="quick-feedback-description"
              data-autofocus=""
              data-testid="quick-feedback-description"
              rows={4}
              value={description}
              maxLength={8000}
              onChange={(event) => {
                setDescription(event.target.value);
                if (submitError) setSubmitError("");
              }}
              placeholder={t("feedback.descriptionPlaceholder", {
                defaultValue:
                  "说明你做了什么操作、实际出现了什么现象，或期待如何优化（支持直接 Ctrl+V 粘贴截图）",
              })}
              className="w-full resize-y rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 py-2 text-[13px] leading-relaxed text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
            />
          </div>

          {/* Screenshot upload & preview */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                {t("feedback.screenshotsLabel", {
                  defaultValue: "补充截图（选填）",
                })}
              </span>
              <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                {screenshots.length} / {MAX_SCREENSHOTS}
              </span>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              multiple
              data-testid="quick-feedback-file-input"
              className="hidden"
              onChange={(event) => {
                if (event.target.files?.length) {
                  void appendImageFiles(event.target.files);
                }
                event.target.value = "";
              }}
            />

            {screenshots.length > 0 ? (
              <div className="grid grid-cols-3 gap-2.5">
                {screenshots.map((shot, idx) => (
                  <div
                    key={shot.id}
                    data-testid={`quick-feedback-screenshot-${idx}`}
                    className="group relative overflow-hidden rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)]"
                  >
                    <img
                      src={shot.dataUrl}
                      alt={shot.filename}
                      className="h-20 w-full object-cover"
                    />
                    <button
                      type="button"
                      data-testid={`quick-feedback-remove-shot-${idx}`}
                      aria-label={t("feedback.removeScreenshot", {
                        name: shot.filename,
                        defaultValue: "移除截图 {{name}}",
                      })}
                      onClick={() => {
                        setScreenshots((prev) => prev.filter((item) => item.id !== shot.id));
                        setUploadError("");
                      }}
                      className="absolute right-1 top-1 inline-flex size-6 items-center justify-center rounded-full bg-[var(--popover)] text-[var(--foreground)] shadow-sm transition-colors hover:bg-[var(--destructive)] hover:text-[var(--destructive-foreground)]"
                    >
                      <X size={12} aria-hidden="true" />
                    </button>
                    <div className="truncate px-2 py-1 text-[12px] text-[var(--muted-foreground)]">
                      {shot.filename} · {formatBytes(shot.sizeBytes)}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}

            {screenshots.length < MAX_SCREENSHOTS ? (
              <div
                role="button"
                tabIndex={0}
                data-testid="quick-feedback-dropzone"
                onClick={() => fileInputRef.current?.click()}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={handleDrop}
                className={`flex cursor-pointer items-center justify-center gap-2 rounded-[var(--dt-radius-md)] border border-dashed px-3 py-3 text-[12.5px] transition-colors ${
                  dragActive
                    ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                    : "border-[var(--input)] bg-[var(--background)] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                }`}
              >
                <ImagePlus size={15} className="shrink-0" aria-hidden="true" />
                <span>
                  {t("feedback.uploadDropHint", {
                    defaultValue:
                      "点击上传、拖拽图片，或 Ctrl+V 粘贴截图（PNG/JPG/WebP，≤ 5 MB）",
                  })}
                </span>
              </div>
            ) : null}

            {uploadError ? (
              <p
                role="alert"
                className="text-[12px] text-[var(--danger-text)]"
              >
                {uploadError}
              </p>
            ) : null}
          </div>

          {/* Optional contact + redacted diagnostics toggle */}
          <div className="space-y-2.5 border-t border-[var(--border)] pt-3">
            <input
              type="text"
              value={contact}
              maxLength={120}
              onChange={(event) => setContact(event.target.value)}
              aria-label={t("feedback.contactLabel", {
                defaultValue: "联系方式（选填）",
              })}
              placeholder={t("feedback.contactPlaceholder", {
                defaultValue: "联系方式（选填，如 GitHub ID / 邮箱，方便回访）",
              })}
              className="w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
            />

            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="inline-flex cursor-pointer items-center gap-2 text-[12.5px] text-[var(--foreground-secondary)]">
                <input
                  type="checkbox"
                  checked={includeDiagnostics}
                  onChange={(event) => setIncludeDiagnostics(event.target.checked)}
                  className="size-3.5 accent-[var(--primary)]"
                />
                <span>
                  {t("feedback.includeDiagnostics", {
                    defaultValue: "附带脱敏环境信息（版本号、当前页面与系统环境）",
                  })}
                </span>
              </label>

              {includeDiagnostics ? (
                <button
                  type="button"
                  onClick={() => setShowDiagnosticsPreview((prev) => !prev)}
                  className="inline-flex items-center gap-1 text-[12px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                >
                  <span>
                    {t("feedback.previewDiagnostics", { defaultValue: "查看字段" })}
                  </span>
                  <ChevronDown
                    size={12}
                    className={`transition-transform ${showDiagnosticsPreview ? "rotate-180" : ""}`}
                    aria-hidden="true"
                  />
                </button>
              ) : null}
            </div>

            {includeDiagnostics && showDiagnosticsPreview ? (
              <div className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 font-mono text-[12px] text-[var(--foreground-secondary)]">
                {Object.entries(diagnosticsPreview)
                  .filter(([, val]) => Boolean(val))
                  .map(([key, val]) => `${key}=${val}`)
                  .join(" · ")}
              </div>
            ) : null}
          </div>

          {submitError ? (
            <p
              role="alert"
              className="rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--card)] px-3 py-2 text-[12.5px] text-[var(--danger-text)]"
            >
              {submitError}
            </p>
          ) : null}
        </div>
      )}
    </Dialog>
  );
}
