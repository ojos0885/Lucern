"use client";

import { useCallback, useState } from "react";
import { Loader2, RotateCcw, Sparkles, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { structureVoiceQuestion } from "@/features/pedagogy/transport/voice-structurer-api";
import type { StructureQuestionResponse } from "@/features/pedagogy/model/types";

export function shouldOfferVoiceStructure(transcript: string): boolean {
  const trimmed = transcript.trim();
  if (!trimmed) return false;
  if (trimmed.includes("我已知") || /\bKnown:/i.test(trimmed)) {
    return false;
  }
  const zhCount = (trimmed.match(/[\u4e00-\u9fff]/g) ?? []).length;
  if (zhCount >= 18) return true;
  const enWords = trimmed
    .replace(/[\u4e00-\u9fff]/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean).length;
  return enWords >= 12;
}

export interface VoiceStructurePopoverProps {
  transcript: string;
  language?: "zh" | "en";
  contextExcerpt?: string;
  onApplyText: (nextText: string) => void;
  onDismiss: () => void;
}

export default function VoiceStructurePopover({
  transcript,
  language = "zh",
  contextExcerpt = "",
  onApplyText,
  onDismiss,
}: VoiceStructurePopoverProps) {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [structured, setStructured] = useState<StructureQuestionResponse | null>(null);
  const [applied, setApplied] = useState(false);

  const handleOrganize = useCallback(async () => {
    if (loading || !transcript.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const result = await structureVoiceQuestion({
        transcript,
        language,
        context_excerpt: contextExcerpt,
      });
      setStructured(result);
      setApplied(true);
      onApplyText(result.formatted_prompt);
    } catch {
      setError(t("voice.structure.error"));
    } finally {
      setLoading(false);
    }
  }, [contextExcerpt, language, loading, onApplyText, t, transcript]);

  const handleUndo = useCallback(() => {
    onApplyText(transcript);
    setApplied(false);
    setStructured(null);
  }, [onApplyText, transcript]);

  if (!shouldOfferVoiceStructure(transcript) && !structured) {
    return null;
  }

  return (
    <div className="relative px-3 pb-1.5" data-testid="voice-structure-bar">
      {structured && applied ? (
        <div
          role="region"
          aria-label={t("voice.structure.previewTitle")}
          data-testid="voice-structure-popover"
          className="dt-popup-up absolute bottom-full left-3 right-3 z-popover mb-1.5 rounded-xl border border-[var(--border)] bg-[var(--popover)] p-3 text-xs text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
        >
          <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
            <div className="flex items-center gap-1.5 font-medium text-[var(--foreground)]">
              <Sparkles size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
              <span>{t("voice.structure.previewTitle")}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                data-testid="voice-structure-undo-btn"
                onClick={handleUndo}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
              >
                <RotateCcw size={12} aria-hidden="true" />
                <span>{t("voice.structure.undoBtn")}</span>
              </button>
              <button
                type="button"
                aria-label={t("voice.structure.dismiss")}
                onClick={onDismiss}
                className="inline-flex min-h-7 min-w-7 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] hover:text-[var(--foreground)]"
              >
                <X size={13} aria-hidden="true" />
              </button>
            </div>
          </div>
          <dl className="mt-2 space-y-1.5">
            <div className="flex gap-2">
              <dt className="shrink-0 font-medium text-[var(--primary)]">
                {t("voice.structure.knownLabel")}
              </dt>
              <dd className="min-w-0 text-[var(--foreground-secondary)]">
                {structured.known || t("voice.structure.emptySlot")}
              </dd>
            </div>
            <div className="flex gap-2">
              <dt className="shrink-0 font-medium text-[var(--primary)]">
                {t("voice.structure.stuckLabel")}
              </dt>
              <dd className="min-w-0 text-[var(--foreground-secondary)]">
                {structured.stuck_point || t("voice.structure.emptySlot")}
              </dd>
            </div>
            <div className="flex gap-2">
              <dt className="shrink-0 font-medium text-[var(--primary)]">
                {t("voice.structure.goalLabel")}
              </dt>
              <dd className="min-w-0 text-[var(--foreground-secondary)]">
                {structured.goal || t("voice.structure.emptySlot")}
              </dd>
            </div>
          </dl>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3 py-1.5 text-xs text-[var(--foreground-secondary)]">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Sparkles size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
          <span className="text-[var(--muted-foreground)]">
            {applied ? t("voice.structure.appliedLabel") : t("voice.structure.promptLabel")}
          </span>
          {!applied ? (
            <button
              type="button"
              data-testid="voice-structure-organize-btn"
              disabled={loading}
              onClick={() => void handleOrganize()}
              className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-2 py-0.5 font-medium text-[var(--accent-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:brightness-95 disabled:opacity-50"
            >
              {loading ? (
                <Loader2 size={12} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
              ) : null}
              <span>{t("voice.structure.organizeBtn")}</span>
            </button>
          ) : (
            <button
              type="button"
              data-testid="voice-structure-undo-inline-btn"
              onClick={handleUndo}
              className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--card)]"
            >
              <RotateCcw size={12} aria-hidden="true" />
              <span>{t("voice.structure.undoBtn")}</span>
            </button>
          )}
          {error ? (
            <span role="alert" className="text-[var(--danger-text)]">
              {error}
            </span>
          ) : null}
        </div>
        <button
          type="button"
          data-testid="voice-structure-dismiss-btn"
          aria-label={t("voice.structure.dismiss")}
          onClick={onDismiss}
          className="inline-flex min-h-6 min-w-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--card)] hover:text-[var(--foreground)]"
        >
          <X size={13} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
