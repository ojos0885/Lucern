"use client";

import { useMemo, useState } from "react";
import { Check, HelpCircle, PenLine, Send } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  extractInteractivePrompt,
  formatInteractiveReply,
} from "@/lib/chat-interactive-choices";
import InlineMarkdown from "./InlineMarkdown";
import { randomUuid } from "@/lib/random-uuid";
import { browserStorage } from "@/shared/storage";

const INSTANT_SEND_KEY = "dt_chat_choice_instant_send";

function readInstantSendPref(): boolean {
  return browserStorage.readRaw("local", INSTANT_SEND_KEY) === "true";
}

function writeInstantSendPref(next: boolean): void {
  browserStorage.writeRaw("local", INSTANT_SEND_KEY, next ? "true" : "false");
}

export default function ChatChoiceBar({
  content,
  active = true,
  onSend,
  onFillInput,
}: {
  content: string;
  active?: boolean;
  onSend: (replyText: string) => void;
  onFillInput?: (draftText: string) => void;
}) {
  const { t } = useTranslation();
  const spec = useMemo(() => extractInteractivePrompt(content), [content]);
  const [selected, setSelected] = useState<string[]>([]);
  const [submittedText, setSubmittedText] = useState<string | null>(null);
  const [multiMode, setMultiMode] = useState(false);
  const [instantSend, setInstantSend] = useState<boolean>(() => readInstantSendPref());

  if (!spec || !active) return null;

  const isMulti = spec.multiple || multiMode;

  const commitSend = (keys: string[]) => {
    const text = formatInteractiveReply(spec, keys, t);
    if (!text) return;
    setSubmittedText(text);
    onSend(text);
    try {
      void import("@/lib/study-style")
        .then(({ getStudyStyleMode }) => {
          if (getStudyStyleMode() === "pure") return;
          return import("@/lib/practice-api").then((mod) =>
            mod.recordLearningXpEvent?.({
              request_id: `chat-choice-${randomUuid()}-${keys.join("-")}`,
              kind: "chat_choice",
              domain: "reasoning",
            }),
          );
        })
        .catch(() => {});
    } catch {
      // Ignore offline/test environments without practice backend
    }
  };

  const toggleItem = (key: string) => {
    if (submittedText) return;
    if (!isMulti && instantSend) {
      setSelected([key]);
      commitSend([key]);
      return;
    }
    setSelected((prev) => {
      if (isMulti) {
        return prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key];
      }
      return prev.includes(key) && prev.length === 1 ? [] : [key];
    });
  };

  const currentReply = formatInteractiveReply(spec, selected, t);

  return (
    <div
      data-study-actions=""
      data-testid="chat-interactive-choices"
      className="mt-3 rounded-xl border border-border/80 bg-card p-3"
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[var(--muted-foreground)]">
        <span className="font-medium text-[var(--foreground)]">{t(spec.titleKey)}</span>
        <div className="flex flex-wrap items-center gap-2">
          {spec.kind === "options" && !spec.multiple ? (
            <button
              type="button"
              disabled={Boolean(submittedText)}
              onClick={() => setMultiMode((v) => !v)}
              className={`rounded-md px-2 py-0.5 text-[11px] transition-colors ${
                multiMode
                  ? "bg-primary/15 font-medium text-[var(--primary)]"
                  : "hover:bg-[var(--muted)]"
              }`}
            >
              {t("Multi-select")}
            </button>
          ) : null}
          {!isMulti ? (
            <label className="inline-flex cursor-pointer items-center gap-1 select-none text-[11px]">
              <input
                type="checkbox"
                checked={instantSend}
                onChange={(e) => {
                  const next = e.target.checked;
                  setInstantSend(next);
                  writeInstantSendPref(next);
                }}
                className="h-3 w-3 accent-[var(--primary)]"
              />
              <span>{t("Instant send on click")}</span>
            </label>
          ) : null}
        </div>
      </div>

      <div className="grid gap-1.5 sm:grid-cols-2">
        {spec.items.map((item) => {
          const picked = selected.includes(item.key);
          return (
            <button
              key={item.key}
              type="button"
              disabled={Boolean(submittedText)}
              aria-pressed={picked}
              onClick={() => toggleItem(item.key)}
              onDoubleClick={() => {
                if (!submittedText) {
                  setSelected([item.key]);
                  commitSend([item.key]);
                }
              }}
              className={`flex min-w-0 items-start gap-2.5 rounded-lg border px-3 py-2 text-left text-[13px] leading-snug transition ${
                picked
                  ? "border-[var(--primary)] bg-primary/10 text-[var(--foreground)]"
                  : "border-border/75 bg-background/75 text-[var(--foreground)] hover:border-primary/45 hover:bg-muted/70"
              } disabled:cursor-not-allowed disabled:opacity-65`}
            >
              <span
                className={`mt-0.5 inline-flex h-5 min-w-5 shrink-0 items-center justify-center rounded-md px-1 text-[11px] font-semibold ${
                  picked
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "bg-[var(--secondary)] text-[var(--foreground)]"
                }`}
              >
                {picked ? <Check className="h-3 w-3" /> : item.label}
              </span>
              <span className="min-w-0 flex-1 break-words">
                <InlineMarkdown content={spec.kind === "verdict" ? t(item.text) : item.text} />
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          disabled={Boolean(submittedText)}
          onClick={() =>
            onSend(
              t(
                "Give me one short hint for this question without spoiling the final choice yet.",
              ),
            )
          }
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-45"
        >
          <HelpCircle className="h-3.5 w-3.5" />
          <span>{t("Hint first")}</span>
        </button>

        {submittedText ? (
          <span className="text-[11.5px] font-medium text-[var(--primary)]">
            {t("Submitted")} · {submittedText}
          </span>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5">
            {onFillInput && currentReply ? (
              <button
                type="button"
                onClick={() => onFillInput(t("chat.choiceReasoningDraft", {
                  reply: currentReply.replace(/[.,。，]$/u, ""),
                  defaultValue: "{{reply}}, ",
                }))}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-background/80 px-2.5 py-1 text-[12px] text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                <PenLine className="h-3 w-3" />
                <span>{t("Add reasoning")}</span>
              </button>
            ) : null}
            <button
              type="button"
              disabled={selected.length === 0}
              onClick={() => commitSend(selected)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Send className="h-3 w-3" />
              <span>
                {selected.length > 0
                  ? `${t("Send choice")} (${selected.join(", ")})`
                  : t("Select an option")}
              </span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
