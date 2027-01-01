"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BookmarkPlus,
  CheckCircle2,
  Cpu,
  KeyRound,
  Send,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { stageWebAiReplyCards } from "@/lib/onboarding-api";
import { scopedUrl } from "@/lib/workspace-scope";
import type { SampleKind } from "./sample-material-helpers";
import {
  SAMPLE_DEMO_ASK_EVENT,
  buildSampleDemoReply,
  consumeRecentSampleDemoAsk,
  detectDemoActionKind,
  getSampleDemoStarters,
  type SampleDemoAskDetail,
  type SampleDemoTurn,
} from "./sample-demo-engine";

/**
 * Slice streaming Markdown cleanly without cutting inside an inline `$...$`
 * LaTeX formula or `**...**` bold span so raw delimiters never flash on screen.
 */
function safeMarkdownStreamSlice(text: string, cursor: number): string {
  if (cursor >= text.length) return text;
  let end = cursor;
  const prefix = text.slice(0, end);
  // Close an open inline math span `$...$`
  const unescapedDollars = (prefix.match(/(?<!\\)\$/g) ?? []).length;
  if (unescapedDollars % 2 === 1) {
    const closeIdx = text.indexOf("$", end);
    if (closeIdx !== -1 && closeIdx - end <= 64) {
      end = closeIdx + 1;
    } else {
      const openIdx = prefix.lastIndexOf("$");
      if (openIdx >= 0) end = openIdx;
    }
  }
  // Close an open bold span `**...**`
  const afterMath = text.slice(0, end);
  const boldMarkers = (afterMath.match(/\*\*/g) ?? []).length;
  if (boldMarkers % 2 === 1) {
    const closeBold = text.indexOf("**", end);
    if (closeBold !== -1 && closeBold - end <= 40) {
      end = closeBold + 2;
    } else {
      const openBold = afterMath.lastIndexOf("**");
      if (openBold >= 0) end = openBold;
    }
  }
  return text.slice(0, end);
}

export function SampleDemoChatView({
  kind,
  materialId,
  materialTitle,
  currentPage,
  onJumpToLocator,
  onOpenConnectModal,
}: {
  kind: SampleKind;
  materialId: string;
  materialTitle: string;
  currentPage: number;
  onJumpToLocator?: (locator: number) => void;
  onOpenConnectModal: (initialTab: "apikey" | "local") => void;
}) {
  const { t, i18n } = useTranslation();
  const lang: "zh" | "en" = String(i18n?.language || "zh").toLowerCase().startsWith("zh")
    ? "zh"
    : "en";

  const [turns, setTurns] = useState<SampleDemoTurn[]>([]);
  const [input, setInput] = useState("");
  const [streamingTurnId, setStreamingTurnId] = useState<string | null>(null);
  const [revealedChars, setRevealedChars] = useState<Record<string, number>>({});
  const [quizChoices, setQuizChoices] = useState<Record<string, number>>({});
  const [savedCardTurnIds, setSavedCardTurnIds] = useState<Record<string, boolean>>({});
  const [savingCardId, setSavingCardId] = useState<string | null>(null);
  const scrollEndRef = useRef<HTMLDivElement | null>(null);
  const streamTimerRef = useRef<number | null>(null);

  const runDemoTurn = useCallback(
    (detail: SampleDemoAskDetail) => {
      const quote = String(detail.quote || "").trim();
      const prompt = String(detail.prompt || "").trim();
      const locator = Math.max(1, Math.floor(detail.locator || currentPage || 1));
      const action = detectDemoActionKind(prompt, detail.action);
      const userText =
        prompt ||
        (action === "quiz"
          ? t("Quiz me on this page")
          : quote
            ? t("sampleDemo.askAboutSelectionDefault")
            : "");
      if (!userText && !quote) return;

      const isUserTyped = detail.source === "user";
      const userTurnId = `demo-u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      const assistantTurnId = `demo-a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      const reply = buildSampleDemoReply({
        kind,
        action,
        quote,
        prompt: userText,
        locator,
        lang,
      });

      setTurns((prev) => [
        ...prev,
        // Only render a user chat bubble when the user explicitly typed a follow-up question.
        // System-dispatched selection/starter/quiz actions answer directly without cluttering the view.
        ...(isUserTyped
          ? [
              {
                id: userTurnId,
                role: "user" as const,
                quote: quote || undefined,
                locator,
                text: userText,
              },
            ]
          : []),
        {
          id: assistantTurnId,
          role: "assistant",
          quote: !isUserTyped && quote ? quote : undefined,
          locator,
          ...reply,
        },
      ]);

      if (streamTimerRef.current !== null) {
        window.clearInterval(streamTimerRef.current);
        streamTimerRef.current = null;
      }
      const total = reply.text.length;
      const step = Math.max(6, Math.ceil(total / 18));
      let cursor = 0;
      setStreamingTurnId(assistantTurnId);
      setRevealedChars((prev) => ({ ...prev, [assistantTurnId]: Math.min(total, step) }));
      streamTimerRef.current = window.setInterval(() => {
        cursor += step;
        if (cursor >= total) {
          setRevealedChars((prev) => ({ ...prev, [assistantTurnId]: total }));
          setStreamingTurnId(null);
          if (streamTimerRef.current !== null) {
            window.clearInterval(streamTimerRef.current);
            streamTimerRef.current = null;
          }
          return;
        }
        setRevealedChars((prev) => ({ ...prev, [assistantTurnId]: cursor }));
      }, 24);
    },
    [currentPage, kind, lang, t],
  );

  // Consume any recent selection/quiz event that mounted this view, and listen for new ones
  useEffect(() => {
    const recent = consumeRecentSampleDemoAsk();
    if (recent) {
      runDemoTurn(recent);
    }
    const onDemoAsk = (event: Event) => {
      const detail = (event as CustomEvent<SampleDemoAskDetail>).detail;
      if (detail) runDemoTurn(detail);
    };
    window.addEventListener(SAMPLE_DEMO_ASK_EVENT, onDemoAsk);
    return () => {
      window.removeEventListener(SAMPLE_DEMO_ASK_EVENT, onDemoAsk);
      if (streamTimerRef.current !== null) {
        window.clearInterval(streamTimerRef.current);
        streamTimerRef.current = null;
      }
    };
  }, [runDemoTurn]);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, streamingTurnId]);

  const handleSaveDemoCard = async (turn: SampleDemoTurn) => {
    if (!turn.cardPayload || savingCardId === turn.id || savedCardTurnIds[turn.id]) return;
    setSavingCardId(turn.id);
    try {
      await stageWebAiReplyCards({
        reply_text: `Q: ${turn.cardPayload.question}\nA: ${turn.cardPayload.answer}`,
        source_title: materialTitle,
        material_id: materialId,
        page: turn.locator || currentPage,
      });
      setSavedCardTurnIds((prev) => ({ ...prev, [turn.id]: true }));
    } catch {
      // Non-fatal in offline demo
    } finally {
      setSavingCardId(null);
    }
  };

  const starters = getSampleDemoStarters(kind, lang);

  return (
    <div
      data-testid="sample-demo-chat-view"
      className="flex min-h-0 flex-1 flex-col text-xs"
    >
      {/* Honest Demo Mode header strip + 1-click Zero-Cost Real Model Mount */}
      <div className="mx-3.5 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-primary/25 bg-primary/[0.06] px-3 py-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="size-2 shrink-0 rounded-full bg-[var(--primary)]" />
          <span className="truncate text-[11px] font-semibold text-[var(--foreground)]">
            {t("sampleDemo.bannerLabel")}
          </span>
        </div>
        <button
          type="button"
          data-testid="sample-demo-connect-model-btn"
          onClick={() => onOpenConnectModal("apikey")}
          className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[10.5px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-95"
        >
          <KeyRound size={11} aria-hidden="true" />
          <span>{t("sampleDemo.mountRealModelBtn")}</span>
        </button>
      </div>

      {/* Conversation thread */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3.5 py-3 [scrollbar-gutter:stable]">
        {turns.length === 0 ? (
          <div className="space-y-3 pt-1">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5">
              <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[var(--foreground)]">
                <Sparkles size={13} className="text-[var(--primary)]" aria-hidden="true" />
                <span>{t("sampleDemo.emptyTitle")}</span>
              </div>
              <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
                {t("sampleDemo.emptyDesc")}
              </p>
            </div>

            <div className="space-y-1.5">
              <div className="px-0.5 text-[10.5px] font-medium text-[var(--muted-foreground)]">
                {t("sampleDemo.startersHeading")}
              </div>
              {starters.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() =>
                    runDemoTurn({
                      prompt: item.prompt,
                      locator: item.locator,
                      action: item.action,
                      source: "auto",
                    })
                  }
                  className="flex w-full items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-left text-[11.5px] font-medium text-[var(--foreground)] transition hover:border-primary/45 hover:bg-primary/[0.04]"
                >
                  <span className="min-w-0 flex-1">{item.label}</span>
                  <ArrowRight size={12} className="shrink-0 text-[var(--muted-foreground)]" />
                </button>
              ))}
            </div>
          </div>
        ) : (
          turns.map((turn) => {
            if (turn.role === "user") {
              return (
                <div key={turn.id} className="flex justify-end">
                  <div className="max-w-[88%] space-y-1 rounded-2xl bg-[var(--secondary)] px-3 py-2 text-[12px] text-[var(--foreground)]">
                    {turn.quote && (
                      <blockquote className="line-clamp-2 border-l-2 border-[var(--primary)] pl-2 text-[11px] italic text-[var(--muted-foreground)]">
                        {turn.quote}
                      </blockquote>
                    )}
                    <p className="leading-relaxed">{turn.text}</p>
                  </div>
                </div>
              );
            }

            const visibleCount = revealedChars[turn.id] ?? turn.text.length;
            const visibleText = safeMarkdownStreamSlice(turn.text, visibleCount);
            const stillStreaming = streamingTurnId === turn.id && visibleCount < turn.text.length;
            const picked = quizChoices[turn.id];
            const cardSaved = Boolean(savedCardTurnIds[turn.id]);

            return (
              <article
                key={turn.id}
                data-testid="sample-demo-assistant-turn"
                className="space-y-2.5 rounded-2xl border border-[var(--border)] bg-[var(--background)] p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[var(--primary)]">
                    <Sparkles size={11} aria-hidden="true" />
                    <span>{t("sampleDemo.replySourceBadge")}</span>
                  </span>
                  {turn.citations && turn.citations.length > 0 && (
                    <div className="flex items-center gap-1">
                      {turn.citations.map((p) => (
                        <button
                          key={p}
                          type="button"
                          onClick={() => onJumpToLocator?.(p)}
                          className="rounded border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--foreground)] transition hover:border-primary/50 hover:text-[var(--primary)]"
                        >
                          {`p.${p}`}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {turn.quote && (
                  <blockquote className="line-clamp-2 border-l-2 border-primary/55 pl-2.5 text-[11px] leading-snug text-[var(--muted-foreground)]">
                    {turn.quote}
                  </blockquote>
                )}

                <div className="text-[12.5px] leading-relaxed text-[var(--foreground)]">
                  <MarkdownRenderer
                    content={visibleText}
                    variant="compact"
                    enableMath
                    className="text-[12.5px] [&_p]:my-1.5 [&_ul]:my-1.5 [&_ul]:pl-4 [&_li]:my-0.5"
                  />
                  {stillStreaming && (
                    <span className="ml-0.5 inline-block h-3.5 w-1 animate-pulse bg-[var(--primary)] align-middle" />
                  )}
                </div>

                {!stillStreaming && turn.quiz && (
                  <div className="space-y-2 rounded-xl border border-border/80 bg-[var(--card)] p-2.5">
                    <p className="text-[11.5px] font-semibold leading-snug text-[var(--foreground)]">
                      <InlineMathText text={turn.quiz.prompt} />
                    </p>
                    <div className="space-y-1.5">
                      {turn.quiz.options.map((opt, idx) => {
                        const isPicked = picked === idx;
                        const isCorrect = idx === turn.quiz?.correctIndex;
                        const answered = typeof picked === "number";
                        return (
                          <button
                            key={opt}
                            type="button"
                            onClick={() =>
                              setQuizChoices((prev) => ({ ...prev, [turn.id]: idx }))
                            }
                            className={`flex w-full items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left text-[11.5px] transition ${
                              answered && isCorrect
                                ? "border-success/50 bg-success/10 font-medium text-success-foreground"
                                : answered && isPicked && !isCorrect
                                  ? "border-destructive/45 bg-destructive/10 text-[var(--destructive)]"
                                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/45"
                            }`}
                          >
                            <span className="font-mono text-[10.5px] opacity-70">
                              {String.fromCharCode(65 + idx)}.
                            </span>
                            <span className="flex-1">
                              <InlineMathText text={opt} inlineDisplayMath />
                            </span>
                          </button>
                        );
                      })}
                    </div>
                    {typeof picked === "number" && (
                      <div className="space-y-1.5 rounded-lg bg-secondary/45 px-2.5 py-2 text-[11px] leading-relaxed text-[var(--foreground)]">
                        <p>
                          <InlineMathText text={turn.quiz.explanation} />
                        </p>
                        <Link
                          href={scopedUrl("/learning/practice")}
                          className="inline-flex items-center gap-1 font-semibold text-[var(--primary)] underline-offset-4 hover:underline"
                        >
                          <span>{t("sampleShowcase.adv3Cta")}</span>
                          <ArrowRight size={11} aria-hidden="true" />
                        </Link>
                      </div>
                    )}
                  </div>
                )}

                {!stillStreaming && (
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/50 pt-2">
                    {turn.cardPayload ? (
                      <button
                        type="button"
                        disabled={cardSaved || savingCardId === turn.id}
                        onClick={() => void handleSaveDemoCard(turn)}
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[10.5px] font-medium transition ${
                          cardSaved
                            ? "bg-success/12 text-success-foreground"
                            : "border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-primary/45 hover:text-[var(--primary)]"
                        }`}
                      >
                        {cardSaved ? (
                          <CheckCircle2 size={11} aria-hidden="true" />
                        ) : (
                          <BookmarkPlus size={11} aria-hidden="true" />
                        )}
                        <span>
                          {cardSaved
                            ? t("sampleDemo.cardSavedBadge")
                            : t("sampleDemo.saveFsrsCardBtn")}
                        </span>
                      </button>
                    ) : (
                      <span />
                    )}

                    {turn.offTopicHint ? (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onOpenConnectModal("apikey")}
                          className="inline-flex items-center gap-1 rounded-md bg-[var(--primary)] px-2.5 py-1 text-[10.5px] font-semibold text-[var(--primary-foreground)] hover:opacity-95"
                        >
                          <KeyRound size={10.5} />
                          <span>{t("sampleDemo.mountRealModelBtn")}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => onOpenConnectModal("local")}
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-[10.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                        >
                          <Cpu size={10.5} />
                          <span>{t("r89.wizard.tabLocal")}</span>
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onOpenConnectModal("apikey")}
                        className="text-[10.5px] font-medium text-[var(--muted-foreground)] underline-offset-4 hover:text-[var(--primary)] hover:underline"
                      >
                        {t("sampleDemo.upgradeInlineHint")}
                      </button>
                    )}
                  </div>
                )}
              </article>
            );
          })
        )}
        <div ref={scrollEndRef} className="h-px" />
      </div>

      {/* Interactive Demo Composer (always accepts input, never crashes) */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const trimmed = input.trim();
          if (!trimmed) return;
          setInput("");
          runDemoTurn({ prompt: trimmed, locator: currentPage, source: "user" });
        }}
        className="shrink-0 border-t border-[var(--border)] bg-[var(--card)] p-3"
      >
        <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 focus-within:border-[var(--primary)]">
          <input
            aria-label={t("sampleDemo.inputPlaceholder")}
            type="text"
            data-testid="sample-demo-chat-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={t("sampleDemo.inputPlaceholder")}
            className="min-w-0 flex-1 bg-transparent text-[12px] text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)]"
          />
          <button
            type="submit"
            disabled={!input.trim()}
            aria-label={t("Send")}
            className="inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)] transition hover:opacity-95 disabled:opacity-40"
          >
            <Send size={13} aria-hidden="true" />
          </button>
        </div>
      </form>
    </div>
  );
}
