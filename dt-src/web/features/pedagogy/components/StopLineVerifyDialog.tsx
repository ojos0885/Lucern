"use client";

import { useCallback, useId, useState } from "react";
import { CheckCircle2, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { StopLineSpec, VerifyStopLineResponse } from "../model/stop-line";
import { verifyModuleStopLine } from "../transport/stop-line-api";

export interface StopLineVerifyDialogProps {
  open: boolean;
  bookId: string;
  moduleId: string;
  moduleName: string;
  stopLine: StopLineSpec;
  onClose: () => void;
  onVerified: (response: VerifyStopLineResponse) => void;
}

export function StopLineVerifyDialog({
  open,
  bookId,
  moduleId,
  moduleName,
  stopLine,
  onClose,
  onVerified,
}: StopLineVerifyDialogProps) {
  const { t, i18n } = useTranslation();
  const inputId = useId();
  const language: "zh" | "en" = i18n.language?.toLowerCase().startsWith("en") ? "en" : "zh";
  const [answerText, setAnswerText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VerifyStopLineResponse | null>(null);

  const handleSubmit = useCallback(async () => {
    const trimmed = answerText.trim();
    if (trimmed.length < 4 || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const response = await verifyModuleStopLine(bookId, moduleId, {
        answer_text: trimmed,
        language,
      });
      setResult(response);
      onVerified(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("pedagogy.stopLine.verifyError"));
    } finally {
      setSubmitting(false);
    }
  }, [answerText, bookId, language, moduleId, onVerified, submitting, t]);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("pedagogy.stopLine.verifyTitle", { module: moduleName })}
      closeLabel={t("Close")}
      size="md"
    >
      <div className="space-y-4">
        <p className="text-sm leading-relaxed text-[var(--foreground)]">
          <InlineMathText
            text={stopLine.verification_prompt || stopLine.summary}
            inlineDisplayMath
          />
        </p>

        {stopLine.anti_rabbit_hole_note && (
          <p className="border-l-2 border-[var(--border)] pl-3 text-xs leading-relaxed text-[var(--muted-foreground)]">
            <InlineMathText text={stopLine.anti_rabbit_hole_note} inlineDisplayMath />
          </p>
        )}

        <div className="space-y-1.5">
          <label htmlFor={inputId} className="block text-xs font-medium text-[var(--foreground)]">
            {t("pedagogy.stopLine.answerLabel")}
          </label>
          <textarea
            id={inputId}
            data-testid="stop-line-verify-input"
            rows={4}
            disabled={submitting}
            value={answerText}
            onChange={(event) => setAnswerText(event.target.value)}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing || event.keyCode === 229) return;
              if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                event.preventDefault();
                void handleSubmit();
              }
            }}
            placeholder={t("pedagogy.stopLine.answerPlaceholder")}
            className="w-full resize-y rounded-xl border border-[var(--input)] bg-[var(--background)] p-3 text-sm leading-relaxed text-[var(--foreground)] focus:border-[var(--ring)] focus:outline-2 focus:outline-[var(--ring)]"
          />
        </div>

        {error && (
          <InlineAlert tone="danger" role="alert">
            {error}
          </InlineAlert>
        )}

        {result && (
          <InlineAlert
            tone={result.passed ? "success" : "warning"}
            role="status"
            data-testid="stop-line-verify-result"
          >
            <div className="space-y-1">
              <p className="flex items-center gap-1.5 font-medium">
                {result.passed && <CheckCircle2 size={14} aria-hidden="true" />}
                <InlineMathText text={result.feedback} inlineDisplayMath />
              </p>
              {result.missing_criterion && (
                <p className="text-xs text-[var(--muted-foreground)]">
                  <InlineMathText text={result.missing_criterion} inlineDisplayMath />
                </p>
              )}
              {result.suggest_advance && (
                <p className="text-xs font-medium text-[var(--primary)]">
                  {t("pedagogy.stopLine.readyToAdvance")}
                </p>
              )}
            </div>
          </InlineAlert>
        )}

        <div className="flex items-center justify-end gap-2 pt-1">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            {t("Close")}
          </Button>
          <Button
            type="button"
            size="sm"
            data-testid="stop-line-verify-submit"
            disabled={submitting || answerText.trim().length < 4}
            onClick={() => void handleSubmit()}
          >
            {submitting ? (
              <>
                <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                <span>{t("pedagogy.stopLine.verifying")}</span>
              </>
            ) : (
              <span>{t("pedagogy.stopLine.verifySubmitBtn")}</span>
            )}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
