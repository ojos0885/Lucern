"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { ScanLine, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { getUnitText } from "@/lib/reading-api";
import { READER_ASK_EVENT } from "./reading-actions-context";

const actions = {
  page: { label: "problemBreakdown.page", prompt: "problemBreakdown.pagePrompt" },
  slide: { label: "problemBreakdown.slide", prompt: "problemBreakdown.slidePrompt" },
  chapter: { label: "problemBreakdown.chapter", prompt: "problemBreakdown.chapterPrompt" },
  section: { label: "problemBreakdown.section", prompt: "problemBreakdown.sectionPrompt" },
} as const;

export function QuestionBreakdownBar({
  materialId, locator, unit, snipping, onToggleSnip, onClose, streaming,
}: {
  materialId: string;
  locator: number;
  unit: string;
  snipping: boolean;
  onToggleSnip?: () => void;
  onClose: () => void;
  streaming: boolean;
}) {
  const { t } = useTranslation();
  const request = useRef<AbortController | null>(null);
  const [status, setStatus] = useState<"idle" | "loading" | "empty" | "failed">("idle");
  const page = unit === "page";
  const action = unit === "page" || unit === "slide" || unit === "chapter" ? actions[unit] : actions.section;
  const loading = status === "loading";

  useLayoutEffect(() => {
    setStatus("idle");
    return () => {
      request.current?.abort();
      request.current = null;
    };
  }, [materialId, locator, streaming]);

  const ask = async () => {
    if (request.current || streaming) return;
    const controller = new AbortController();
    request.current = controller;
    setStatus("loading");
    try {
      const result = await getUnitText(materialId, locator, controller.signal);
      if (controller.signal.aborted) return;
      if (result.locator !== locator) {
        setStatus("failed");
        return;
      }
      const quote = result.text.trim().slice(0, 3600);
      if (!quote) {
        setStatus("empty");
        return;
      }
      const prompt = t(action.prompt, { page: locator });
      window.dispatchEvent(new CustomEvent(READER_ASK_EVENT, {
        detail: { prompt, locator, unit, quote, breakdown: true, wholeUnit: true },
      }));
      setStatus("idle");
    } catch {
      if (!controller.signal.aborted) setStatus("failed");
    } finally {
      if (request.current === controller) request.current = null;
    }
  };

  return (
    <div
      data-testid="question-breakdown-bar"
      data-reader-banner="top"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border bg-card px-3 py-1.5 text-xs"
    >
      <span className="min-w-0 flex-1 basis-36 text-[var(--muted-foreground)]" role="status">
        {status === "empty" ? t("problemBreakdown.empty")
          : status === "failed" ? t("problemBreakdown.readFailed")
          : snipping ? t("problemBreakdown.drag")
          : page && onToggleSnip ? t("problemBreakdown.hint") : t("problemBreakdown.textHint")}
      </span>
      <button type="button" data-testid="breakdown-unit" onClick={() => void ask()}
        disabled={streaming || loading}
        className="min-h-9 rounded-lg bg-primary px-3 font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50">
        {loading ? t("problemBreakdown.loading") : t(action.label)}
      </button>
      {page && onToggleSnip && (
        <button type="button" data-testid="breakdown-snip" onClick={onToggleSnip}
          aria-pressed={snipping} disabled={loading || streaming}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-border px-2 text-primary hover:bg-accent aria-pressed:bg-accent disabled:opacity-50">
          <ScanLine size={15} aria-hidden="true" />
          {t("problemBreakdown.choose")}
        </button>
      )}
      <button type="button" aria-label={t("problemBreakdown.close")} onClick={onClose}
        className="grid size-9 place-items-center rounded-lg hover:bg-muted">
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
