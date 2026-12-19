"use client";

import Link from "next/link";
import {
  Check,
  ArrowUpRight,
  Plug,
  CircleAlert,
  FileAudio,
  FileText,
  Film,
  Library,
  Loader2,
  StickyNote,
  Youtube,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { type ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { isArchivedVideo, readingFailureMessage } from "@/lib/reading-failure";
export { ChromeToolButton } from "@/components/reading/ReaderPaneChrome";

export function iconForMaterial(material: ReadingLibraryMaterial) {
  if (material.source_kind === "youtube") return Youtube;
  if (isArchivedVideo(material)) return Film;
  if (material.render_mode === "video") return Film;
  if (material.render_mode === "audio") return FileAudio;
  return FileText;
}

export function MenuItem({
  icon: Icon,
  label,
  onClick,
  disabled,
  hint,
  active,
  spinning,
  mobileOnly = false,
}: {
  icon: typeof StickyNote;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  /** A second line under the label — why it is disabled, or what it acts on. */
  hint?: string;
  /** A setting that is on. Toggles report it; plain actions leave it unset. */
  active?: boolean;
  spinning?: boolean;
  /** Below `md` only: a desktop control the converged mobile header moved here. */
  mobileOnly?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-liquid-control="menu-item"
      disabled={disabled}
      role={active === undefined ? undefined : "menuitemcheckbox"}
      aria-checked={active}
      className={`${mobileOnly ? "md:hidden " : ""}flex w-full items-start gap-2 rounded-md px-2.5 py-2 text-left text-[var(--foreground)] transition hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:bg-transparent`}
    >
      <Icon
        size={13}
        className={`mt-[2px] shrink-0 ${
          active ? "text-[var(--primary)]" : "text-[var(--muted-foreground)]"
        } ${spinning ? "animate-spin" : ""}`}
      />
      <span className="min-w-0 flex-1">
        <span className="block">{label}</span>
        {hint ? (
          <span className="mt-0.5 block text-[10.5px] leading-snug text-[var(--muted-foreground)]">
            {hint}
          </span>
        ) : null}
      </span>
      {active ? (
        <Check size={13} className="mt-[2px] shrink-0 text-[var(--primary)]" />
      ) : null}
    </button>
  );
}

export function CompanionWelcome({
  hasMaterial,
  onQuickAsk,
  onAddMaterial,
}: {
  hasMaterial: boolean;
  onQuickAsk?: (prompt: string) => void;
  onAddMaterial?: () => void;
}) {
  const { t } = useTranslation();
  const starters = [
    {
      id: "summarize",
      label: t("Summarize this page"),
      prompt: t("Summarize the core concepts and key takeaways of this page in 3 bullet points."),
    },
    {
      id: "example",
      label: t("Give an intuitive example"),
      prompt: t("Explain the main idea on this page with one simple, intuitive everyday example."),
    },
    {
      id: "check",
      label: t("Quiz me on this page"),
      prompt: t("Ask me one short check-your-understanding question based on this page so I can test myself."),
    },
  ];
  return (
    <div className="mx-auto flex min-h-full max-w-[300px] flex-col items-center justify-center py-10 text-center">
      <SelectPassageMark />
      <p className="mt-5 font-serif text-[18px] font-medium tracking-[-0.01em] text-[var(--foreground)]">
        {t("Read and ask as you go")}
      </p>
      <p className="mt-2 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
        {hasMaterial
          ? t(
              "Select any passage to ask about it, explain it or translate it — or just ask below. Answers point back to the page they come from.",
            )
          : t("Add material to begin a reading conversation.")}
      </p>
      {hasMaterial && onQuickAsk && (
        <div
          data-testid="reading-empty-starter-chips"
          className="mt-4 flex flex-wrap justify-center gap-1.5"
        >
          {starters.map((chip) => (
            <button
              key={chip.id}
              type="button"
              onClick={() => onQuickAsk(chip.prompt)}
              className="rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
            >
              {chip.label}
            </button>
          ))}
        </div>
      )}
      {!hasMaterial && onAddMaterial && (
        <button
          type="button"
          data-testid="reading-empty-add-material-btn"
          onClick={onAddMaterial}
          className="mt-4 inline-flex min-h-9 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
        >
          {t("v1_1_polish_a.trackB.addMaterialCta", { defaultValue: "导入教材或资料" })}
        </button>
      )}
    </div>
  );
}

export function CompanionGuideEmptyState({
  onQuickAsk,
  offline,
  onConnect,
}: {
  offline?: boolean;
  onConnect?: () => void;
  onQuickAsk?: (prompt: string) => void;
}) {
  const { t } = useTranslation();
  const starters = [
    {
      id: "summarize",
      label: t("reader.margin.why"),
      prompt: t("reader.margin.whyPrompt"),
    },
    {
      id: "example",
      label: t("reader.margin.example"),
      prompt: t("Explain the main idea on this page with one simple, intuitive everyday example."),
    },
    {
      id: "check",
      label: t("reader.margin.trap"),
      prompt: t("reader.margin.trapPrompt"),
    },
  ];
  if (offline && onConnect) return (
    <div data-testid="reading-guide-empty-guidance" className="flex flex-wrap items-center justify-between gap-x-2 border-t border-border px-5 text-xs text-muted-foreground">
      <span>{t("reader.guide.ownText")}</span>
      <button type="button" onClick={onConnect}
        className="inline-flex min-h-11 items-center gap-1.5 font-medium text-primary hover:underline">
        <Plug size={14} aria-hidden />{t("reader.guide.connect")}
      </button>
    </div>
  );
  return (
    <section
      data-testid="reading-guide-empty-guidance"
      aria-label={t("reader.guide.heading")}
      className="border-t border-border px-5 py-3"
    >
      <p className="text-xs leading-relaxed text-muted-foreground">
        {t("reader.guide.hint")}
      </p>
      {onQuickAsk ? (
        <div
          data-testid="reading-guide-quick-chips"
          aria-label={t("v1_1_polish_a.trackB.guideQuickChipsLabel", {
            defaultValue: "快捷研习操作",
          })}
          className="mt-1 flex flex-wrap items-center gap-x-4"
        >
          {starters.map((chip) => (
            <button
              key={chip.id}
              type="button"
              onClick={() => onQuickAsk(chip.prompt)}
              className="flex min-h-11 items-center gap-1 text-left text-sm font-medium text-foreground hover:text-primary"
            >
              {chip.label} <ArrowUpRight size={13} aria-hidden className="text-muted-foreground" />
            </button>
          ))}
        </div>
      ) : null}
    </section>
  );
}

/**
 * A page with one line picked out — the gesture the panel is waiting for,
 * drawn instead of an icon that stands for "AI". Theme tokens only, so it
 * follows light and dark without a second drawing.
 */
function SelectPassageMark() {
  const line = "fill-[color-mix(in_srgb,var(--muted-foreground)_22%,transparent)]";
  return (
    <svg
      width="64"
      height="72"
      viewBox="0 0 64 72"
      aria-hidden="true"
      className="overflow-visible"
    >
      <rect
        x="8.5"
        y="4.5"
        width="47"
        height="63"
        rx="7"
        className="fill-[var(--card)] stroke-[var(--border)]"
      />
      <rect x="17" y="17" width="30" height="3" rx="1.5" className={line} />
      <rect x="17" y="25" width="26" height="3" rx="1.5" className={line} />
      <rect
        x="14.5"
        y="30.5"
        width="30"
        height="10"
        rx="2.5"
        className="fill-[color-mix(in_srgb,var(--primary)_16%,transparent)]"
      />
      <rect
        x="17"
        y="34"
        width="25"
        height="3"
        rx="1.5"
        className="fill-[var(--primary)]"
      />
      <path
        d="M44.5 29v13"
        strokeWidth="1.5"
        strokeLinecap="round"
        className="stroke-[var(--primary)]"
      />
      <rect x="17" y="46" width="30" height="3" rx="1.5" className={line} />
      <rect x="17" y="54" width="18" height="3" rx="1.5" className={line} />
    </svg>
  );
}

export function EmptyWorkspace({ onAdd }: { onAdd: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex h-full flex-col items-center justify-center text-center">
      <Library size={25} className="text-[var(--primary)]" />
      <p className="mt-3 font-serif text-[18px] font-medium">
        {t("Add material to begin")}
      </p>
      <button
        type="button"
        onClick={onAdd}
        data-liquid-control="primary"
        className="mt-5 rounded-xl bg-[var(--primary)] px-4 py-2 text-[11px] font-semibold text-[var(--primary-foreground)]"
      >
        {t("Add material")}
      </button>
    </div>
  );
}

export function MaterialProcessing({
  material,
}: {
  material: ReadingLibraryMaterial;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex h-full flex-col items-center justify-center text-center">
      <Loader2 size={24} className="animate-spin text-[var(--primary)]" />
      <p className="mt-4 font-serif text-[18px] font-medium">
        {t("Preparing {{title}}", { title: material.title })}
      </p>
      <p className="mt-2 text-[10.5px] text-[var(--muted-foreground)]">
        {t("Extracting structure and grounded passages…")} {material.progress}%
      </p>
    </div>
  );
}

export function MaterialFailure({
  material,
  onRetry,
}: {
  material: ReadingLibraryMaterial;
  onRetry: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState("");

  const retry = async () => {
    setRetrying(true);
    setRetryError("");
    try {
      await onRetry();
    } catch (caught) {
      setRetryError(
        caught instanceof Error
          ? caught.message
          : t("Try importing this material again."),
      );
    } finally {
      setRetrying(false);
    }
  };

  if (isArchivedVideo(material)) return (
    <div className="m-auto max-w-prose p-8 text-center">
      <p className="font-medium">{t("Archived video")}</p>
      <p className="my-3 text-sm leading-6 text-[var(--muted-foreground)]">{t("Video playback for this source has been retired. Previously saved subtitles and notes are kept.")}</p>
      <Link className="text-sm text-[var(--primary)] underline underline-offset-4" href="/learning/reading/materials?view=video">{t("Study a YouTube video")}</Link>
    </div>
  );
  return (
    <div className="flex h-full flex-col items-center justify-center px-8 text-center">
      <CircleAlert size={24} className="text-destructive" />
      <p className="mt-4 font-serif text-[18px] font-medium">
        {t("This material could not be prepared")}
      </p>
      <p className="mt-2 max-w-lg text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
        {readingFailureMessage(material, t) ||
          t("Try importing this material again.")}
      </p>
      {retryError && (
        <p className="mt-2 max-w-lg text-[10.5px] text-destructive">{retryError}</p>
      )}
      <button
        type="button"
        onClick={() => void retry()}
        data-liquid-control="primary"
        disabled={retrying}
        className="mt-5 inline-flex h-9 items-center gap-2 rounded-xl bg-[var(--primary)] px-4 text-[11px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-90 disabled:cursor-wait disabled:opacity-60"
      >
        {retrying && <Loader2 size={12} className="animate-spin" />}
        {retrying ? t("Retrying…") : t("Retry")}
      </button>
    </div>
  );
}
