"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Loader2, ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { fetchClosedBookRetests, submitClosedBookRetest, type ClosedBookRetestItem } from "@/lib/practice-retests";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export function AmbientAutopilotStrip({
  showClosedBookInline = false,
  className = "",
  onRetestCleared,
}: {
  showClosedBookInline?: boolean;
  /** On welcome surfaces like `/chat`, stay silent when there is no urgent review backlog so the primary book hero owns the spotlight. */
  hideWhenCalm?: boolean;
  className?: string;
  onRetestCleared?: () => void;
  onStartMicroSession?: (entryIds: number[]) => void;
}) {
  const { t, i18n } = useTranslation();
  const lang: "zh" | "en" = String(i18n?.language || "zh").toLowerCase().startsWith("zh")
    ? "zh"
    : "en";

  const [retests, setRetests] = useState<ClosedBookRetestItem[]>([]);
  const [answerDrafts, setAnswerDrafts] = useState<Record<string, string>>({});
  const [derivationDrafts, setDerivationDrafts] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<Record<string, { ok: boolean; text: string }>>({});

  const [loadError, setLoadError] = useState(false);
  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await fetchClosedBookRetests(false, signal);
      if (!signal?.aborted) {
        setRetests(response.retests);
        setLoadError(false);
      }
    } catch {
      if (!signal?.aborted) setLoadError(true);
    }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);
  async function handleSubmitRetest(item: ClosedBookRetestItem) {
    const draft = (answerDrafts[item.retest_id] || "").trim();
    if (!draft || busyId) return;
    setBusyId(item.retest_id);
    try {
      const res = await submitClosedBookRetest({
        retest_id: item.retest_id,
        user_answer: draft,
        hints_used: 0,
        derivation_steps: (derivationDrafts[item.retest_id] || "").trim(),
        language: lang,
      });
      setFeedback((prev) => ({
        ...prev,
        [item.retest_id]: {
          ok: res.mastery_unlocked,
          text: res.mastery_unlocked
            ? t("synergy.closedBook.unlockedMsg")
            : res.reason || t("synergy.closedBook.retryMsg"),
        },
      }));
      if (res.mastery_unlocked) {
        setRetests((prev) => prev.filter((r) => r.retest_id !== item.retest_id));
        onRetestCleared?.();
        void load();
      }
    } catch {
      setFeedback((prev) => ({
        ...prev,
        [item.retest_id]: { ok: false, text: t("synergy.closedBook.submitFailed") },
      }));
    } finally {
      setBusyId(null);
    }
  }


  if (loadError && showClosedBookInline) return <button type="button" onClick={() => void load()}>{t("Retry")}</button>;
  if (!retests.length) return null;
  return (
    <div data-testid="ambient-autopilot-strip" className={className}>
      {!showClosedBookInline && <Link href={scopedUrl("/learning/practice")}>{t("Closed-book retests")} ({retests.length})</Link>}
      {showClosedBookInline && (
        <div
          data-testid="closed-book-retests-panel"
          className="space-y-2.5 rounded-xl border border-warning/30 bg-warning/[0.06] p-3.5 text-xs"
        >
          <div className="flex items-center gap-2 font-semibold text-warning-foreground">
            <ShieldAlert size={15} aria-hidden="true" />
            <span>{t("synergy.closedBook.panelTitle", { count: retests.length })}</span>
          </div>
          <p className="text-[11px] text-[var(--muted-foreground)]">
            {t("synergy.closedBook.panelSubtitle")}
          </p>
          <div className="space-y-2">
            {retests.slice(0, 5).map((item) => {
              const fb = feedback[item.retest_id];
              return (
                <div
                  key={item.retest_id}
                  data-testid={`closed-book-item-${item.retest_id}`}
                  className="space-y-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2.5"
                >
                  <div className="text-[13.5px] font-medium leading-relaxed text-[var(--foreground)]">
                    <InlineMathText text={item.question} inlineDisplayMath />
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <input
                      aria-label={t("synergy.closedBook.answerPlaceholder")}
                      type="text"
                      data-testid={`closed-book-input-${item.retest_id}`}
                      value={answerDrafts[item.retest_id] ?? ""}
                      onChange={(e) =>
                        setAnswerDrafts((prev) => ({ ...prev, [item.retest_id]: e.target.value }))
                      }
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                          e.preventDefault();
                          void handleSubmitRetest(item);
                        }
                      }}
                      placeholder={t("synergy.closedBook.answerPlaceholder")}
                      className="h-8 flex-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs text-[var(--foreground)]"
                    />
                    <button
                      type="button"
                      data-testid={`closed-book-submit-${item.retest_id}`}
                      disabled={busyId === item.retest_id || !(answerDrafts[item.retest_id] || "").trim()}
                      onClick={() => void handleSubmitRetest(item)}
                      className="inline-flex h-8 shrink-0 items-center justify-center gap-1 rounded-lg bg-[var(--primary)] px-3 text-[11.5px] font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-50"
                    >
                      {busyId === item.retest_id ? (
                        <Loader2 size={12} className="animate-spin" />
                      ) : (
                        <CheckCircle2 size={12} />
                      )}
                      <span>{t("synergy.closedBook.verifyBtn")}</span>
                    </button>
                  </div>
                  <details className="text-[11px] text-[var(--muted-foreground)]">
                    <summary className="cursor-pointer select-none hover:text-[var(--foreground)]">
                      {t("synergy.closedBook.derivationToggle")}
                    </summary>
                    <textarea
                      aria-label={t("synergy.closedBook.derivationPlaceholder")}
                      rows={2}
                      data-testid={`closed-book-steps-${item.retest_id}`}
                      value={derivationDrafts[item.retest_id] ?? ""}
                      onChange={(e) =>
                        setDerivationDrafts((prev) => ({ ...prev, [item.retest_id]: e.target.value }))
                      }
                      placeholder={t("synergy.closedBook.derivationPlaceholder")}
                      className="mt-1.5 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[11px] text-[var(--foreground)]"
                    />
                  </details>
                  {fb && (
                    <p
                      className={`text-[11px] font-medium ${
                        fb.ok
                          ? "text-success-foreground"
                          : "text-warning-foreground"
                      }`}
                    >
                      <InlineMathText text={fb.text} inlineDisplayMath />
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
