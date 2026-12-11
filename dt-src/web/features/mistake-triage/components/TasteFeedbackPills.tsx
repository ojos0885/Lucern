"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Flag, Loader2, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  upsertTasteFeedback,
  type TasteFeedbackUpsertResponse,
  type TasteVerdict,
} from "../transport/mistake-triage-client";

export interface TasteFeedbackPillsProps {
  entryId?: number | null;
  questionId?: string;
  questionText?: string;
  subjectId?: string;
  kcId?: string;
  initialVerdict?: TasteVerdict | "";
  initialReasonCode?: string;
  workspaceId?: string;
  onSaved?: (response: TasteFeedbackUpsertResponse) => void;
}

function isAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (!err || typeof err !== "object") return false;
  const rec = err as { name?: unknown; code?: unknown };
  return rec.name === "AbortError" || rec.code === "request_aborted";
}

export function TasteFeedbackPills({
  entryId = null,
  questionId = "",
  questionText = "",
  subjectId = "",
  kcId = "",
  initialVerdict = "",
  initialReasonCode = "",
  workspaceId,
  onSaved,
}: TasteFeedbackPillsProps) {
  const { t } = useTranslation();

  const [verdict, setVerdict] = useState<TasteVerdict | "">(initialVerdict);
  const [reasonCode, setReasonCode] = useState(initialReasonCode);
  const [saving, setSaving] = useState(false);
  const [toastVisible, setToastVisible] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const abortRef = useRef<AbortController | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  useEffect(() => {
    abortRef.current?.abort();
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    setVerdict(initialVerdict);
    setReasonCode(initialReasonCode);
    setToastVisible(false);
    setErrorMsg("");
  }, [entryId, initialReasonCode, initialVerdict, questionId]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, []);

  const submitFeedback = useCallback(
    async (nextVerdict: TasteVerdict, nextReasonCode: string) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setVerdict(nextVerdict);
      setReasonCode(nextReasonCode);
      setSaving(true);
      setErrorMsg("");

      try {
        const res = await upsertTasteFeedback(
          {
            entry_id: entryId,
            question_id: questionId,
            question_text: questionText,
            subject_id: subjectId,
            kc_id: kcId,
            verdict: nextVerdict,
            reason_code: nextReasonCode,
          },
          { signal: controller.signal, workspaceId },
        );
        if (!controller.signal.aborted) {
          setToastVisible(true);
          if (toastTimerRef.current !== null) {
            window.clearTimeout(toastTimerRef.current);
          }
          toastTimerRef.current = window.setTimeout(() => {
            setToastVisible(false);
          }, 3200);
          onSaved?.(res);
        }
      } catch (err) {
        if (!isAbortError(err, controller.signal)) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : t("v1_1_triage.taste.saveError", {
                  defaultValue: "本地记录品味评价失败，请重试。",
                }),
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setSaving(false);
        }
      }
    },
    [entryId, kcId, onSaved, questionId, questionText, subjectId, t, workspaceId],
  );

  const handleVerdictClick = useCallback(
    (nextVerdict: TasteVerdict) => {
      const nextReason = verdict === nextVerdict ? reasonCode : "";
      void submitFeedback(nextVerdict, nextReason);
    },
    [reasonCode, submitFeedback, verdict],
  );

  const handleReasonClick = useCallback(
    (code: string) => {
      if (!verdict) return;
      const nextReason = reasonCode === code ? "" : code;
      void submitFeedback(verdict, nextReason);
    },
    [reasonCode, submitFeedback, verdict],
  );

  const gemReasons: Array<{ code: string; label: string }> = [
    {
      code: "insightful_bridge",
      label: t("v1_1_triage.taste.reasons.insightfulBridge", {
        defaultValue: "考点串联巧妙",
      }),
    },
    {
      code: "clean_trap",
      label: t("v1_1_triage.taste.reasons.cleanTrap", {
        defaultValue: "易错点辨析精准",
      }),
    },
    {
      code: "classic_model",
      label: t("v1_1_triage.taste.reasons.classicModel", {
        defaultValue: "经典母题",
      }),
    },
  ];

  const awkwardReasons: Array<{ code: string; label: string }> = [
    {
      code: "ambiguous_stem",
      label: t("v1_1_triage.taste.reasons.ambiguousStem", {
        defaultValue: "题干表述歧义",
      }),
    },
    {
      code: "notation_issue",
      label: t("v1_1_triage.taste.reasons.notationIssue", {
        defaultValue: "符号或排版别扭",
      }),
    },
    {
      code: "tedious_arithmetic",
      label: t("v1_1_triage.taste.reasons.tediousArithmetic", {
        defaultValue: "纯繁琐计算无启发",
      }),
    },
  ];

  const reasonChips =
    verdict === "gem" ? gemReasons : verdict === "awkward" ? awkwardReasons : [];

  return (
    <div
      data-testid="taste-feedback-pills"
      className="flex flex-col gap-2"
    >
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="taste-pill-gem"
          aria-pressed={verdict === "gem"}
          disabled={saving}
          onClick={() => handleVerdictClick("gem")}
          className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-full border px-3 text-[12.5px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-60 ${
            verdict === "gem"
              ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success-foreground)]"
              : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
          }`}
        >
          <Sparkles size={13.5} aria-hidden="true" />
          <span>
            {t("v1_1_triage.taste.gemBtn", {
              defaultValue: "这题出得妙",
            })}
          </span>
        </button>

        <button
          type="button"
          data-testid="taste-pill-awkward"
          aria-pressed={verdict === "awkward"}
          disabled={saving}
          onClick={() => handleVerdictClick("awkward")}
          className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-full border px-3 text-[12.5px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-60 ${
            verdict === "awkward"
              ? "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
              : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
          }`}
        >
          <Flag size={13.5} aria-hidden="true" />
          <span>
            {t("v1_1_triage.taste.awkwardBtn", {
              defaultValue: "题干别扭",
            })}
          </span>
        </button>

        {saving ? (
          <Loader2
            size={14}
            className="animate-spin text-[var(--muted-foreground)] motion-reduce:animate-none"
            aria-hidden="true"
          />
        ) : null}

        {toastVisible && !saving ? (
          <span
            role="status"
            data-testid="taste-local-saved-toast"
            className="inline-flex items-center gap-1 text-[12.5px] text-[var(--muted-foreground)]"
          >
            <Check size={13} className="text-[var(--success)]" aria-hidden="true" />
            <span>
              {t("v1_1_triage.taste.savedLocallyToast", {
                defaultValue: "已仅记入本地品味库",
              })}
            </span>
          </span>
        ) : null}
      </div>

      {reasonChips.length > 0 ? (
        <div
          data-testid="taste-reason-chips"
          className="flex flex-wrap items-center gap-1.5"
        >
          {reasonChips.map((chip) => {
            const active = reasonCode === chip.code;
            return (
              <button
                key={chip.code}
                type="button"
                data-testid={`taste-reason-${chip.code}`}
                aria-pressed={active}
                disabled={saving}
                onClick={() => handleReasonClick(chip.code)}
                className={`inline-flex min-h-[44px] items-center rounded-full border px-3 text-[12.5px] transition-colors ${
                  active
                    ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                }`}
              >
                {chip.label}
              </button>
            );
          })}
        </div>
      ) : null}

      {errorMsg ? (
        <p role="alert" className="text-[12.5px] text-[var(--danger-text)]">
          {errorMsg}
        </p>
      ) : null}
    </div>
  );
}
