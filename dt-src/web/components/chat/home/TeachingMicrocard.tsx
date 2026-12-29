"use client";

import { Fragment, useState } from "react";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  HelpCircle,
  Lightbulb,
  ListChecks,
  RotateCcw,
  XCircle,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type {
  MisconceptionMicrocard,
  QuickCheckMicrocard,
  StopThinkMicrocard,
  TeachingMicrocard as TeachingMicrocardData,
} from "@/lib/teaching-microcards";

const MICROCARD_CITATION_LINK_RE =
  /\[([^\]]+)\]\((#dt-(?:material-[^)\s]+-locator-\d+|locator-\d+|media-time-\d+))\)/g;

// Run only on prose left by InlineMathText. Keep explicit TeX, code,
// references and URLs intact. Script normalization is limited to matched
// operands so Unicode in the surrounding language or units is unchanged.
const SCRIPT_MATH =
  /`+[^`\n]*`+|https?:\/\/[^\s，。；]+|∫([₀-₉ₐₑᵢₖₘₙₒₚₛₜₓ]+)([⁰¹²³⁴-⁹ᵃᵇᶜⁱᵏᵐⁿᵗˣʸᶻ]+)|(?<![A-Za-z0-9_])([a-zA-Z])([⁰¹²³⁴-⁹]+)(?:\/(\d+(?:\.\d+)?)(?![.\da-zA-Z]))?(?![a-zA-Z0-9_])/gu;

function renderCardProse(text: string) {
  const parts = [];
  let start = 0;
  for (const match of text.matchAll(SCRIPT_MATH)) {
    const [token, lower, upper, base, exponent, denominator] = match;
    if (!base && !lower) continue;
    const power = base && base + "^{" + exponent.normalize("NFKC") + "}";
    const tex = lower
      ? "\\int_{" + lower.normalize("NFKC") + "}^{" + upper.normalize("NFKC") + "}"
      : denominator ? "\\frac{" + power + "}{" + denominator + "}" : power;
    parts.push(text.slice(start, match.index));
    parts.push(<InlineMathText key={match.index} text={"$" + tex + "$"} inlineDisplayMath />);
    start = match.index + token.length;
  }
  if (!start) return text;
  parts.push(text.slice(start));
  return parts;
}

function MicrocardInlineText({
  text,
  linkifyText,
}: {
  text: string;
  linkifyText?: (raw: string) => string;
}) {
  const linked = linkifyText ? linkifyText(text) : text;
  if (!linked.includes("](#dt-")) {
    return <InlineMathText text={linked} inlineDisplayMath renderPlain={renderCardProse} />;
  }
  const parts: Array<
    { kind: "text"; value: string } | { kind: "link"; label: string; href: string }
  > = [];
  let lastIndex = 0;
  for (const match of linked.matchAll(MICROCARD_CITATION_LINK_RE)) {
    const matchIndex = match.index ?? 0;
    if (matchIndex > lastIndex) {
      parts.push({ kind: "text", value: linked.slice(lastIndex, matchIndex) });
    }
    parts.push({ kind: "link", label: match[1], href: match[2] });
    lastIndex = matchIndex + match[0].length;
  }
  if (lastIndex < linked.length) {
    parts.push({ kind: "text", value: linked.slice(lastIndex) });
  }
  return (
    <>
      {parts.map((part, idx) =>
        part.kind === "link" ? (
          <a key={`cite-${idx}`} href={part.href}>
            {part.label}
          </a>
        ) : (
          <Fragment key={`txt-${idx}`}>
            <InlineMathText text={part.value} inlineDisplayMath renderPlain={renderCardProse} />
          </Fragment>
        ),
      )}
    </>
  );
}

function CommonMisconceptionCard({
  card,
  linkifyText,
}: {
  card: MisconceptionMicrocard;
  linkifyText?: (raw: string) => string;
}) {
  const { t } = useTranslation();

  return (
    <section
      data-testid="microcard-misconception"
      aria-label={card.title || t("microcard.misconception.badge")}
      className="my-3 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)]"
    >
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2">
        <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
          <XCircle
            size={14}
            strokeWidth={1.8}
            aria-hidden="true"
            className="shrink-0 text-[var(--destructive)]"
          />
          <span>{t("microcard.misconception.badge")}</span>
        </span>
        {card.title ? (
          <span className="min-w-0 truncate text-[12.5px] font-medium text-[var(--muted-foreground)]">
            <InlineMathText text={card.title} inlineDisplayMath renderPlain={renderCardProse} />
          </span>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-2.5 p-3.5 sm:grid-cols-2">
        <div
          data-testid="microcard-misconception-trap"
          className="rounded-lg border border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] p-3"
        >
          <div className="mb-1.5 flex items-center gap-1.5 text-[12px] font-semibold text-[var(--destructive)]">
            <XCircle size={14} strokeWidth={1.9} aria-hidden="true" className="shrink-0" />
            <span>{t("microcard.misconception.trapLabel")}</span>
          </div>
          <p className="m-0 text-[13.5px] leading-relaxed text-[var(--foreground)]">
            <MicrocardInlineText text={card.trap} linkifyText={linkifyText} />
          </p>
        </div>

        <div
          data-testid="microcard-misconception-truth"
          className="rounded-lg border border-[var(--success)] bg-[var(--success-surface)] p-3"
        >
          <div className="mb-1.5 flex items-center gap-1.5 text-[12px] font-semibold text-[var(--success)]">
            <CheckCircle2 size={14} strokeWidth={1.9} aria-hidden="true" className="shrink-0" />
            <span>{t("microcard.misconception.truthLabel")}</span>
          </div>
          <p className="m-0 text-[13.5px] leading-relaxed text-[var(--foreground)]">
            <MicrocardInlineText text={card.truth} linkifyText={linkifyText} />
          </p>
        </div>
      </div>

      {card.example ? (
        <div className="border-t border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-[13px] leading-relaxed text-[var(--foreground-secondary)]">
          <span className="mr-1.5 font-semibold text-[var(--foreground)]">
            {t("microcard.misconception.exampleLabel")}
          </span>
          <MicrocardInlineText text={card.example} linkifyText={linkifyText} />
        </div>
      ) : null}
    </section>
  );
}

function StopAndThinkCard({
  card,
  linkifyText,
}: {
  card: StopThinkMicrocard;
  linkifyText?: (raw: string) => string;
}) {
  const { t } = useTranslation();
  const [revealed, setRevealed] = useState(false);
  const [hintOpen, setHintOpen] = useState(false);

  return (
    <section
      data-testid="microcard-stop-think"
      aria-label={card.title || t("microcard.stopThink.badge")}
      className="my-3 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)]"
    >
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--accent)] px-3.5 py-2">
        <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--accent-foreground)]">
          <HelpCircle size={14} strokeWidth={1.8} aria-hidden="true" className="shrink-0" />
          <span>{t("microcard.stopThink.badge")}</span>
        </span>
        {card.title ? (
          <span className="min-w-0 truncate text-[12.5px] font-medium text-[var(--accent-foreground)]">
            <InlineMathText text={card.title} inlineDisplayMath renderPlain={renderCardProse} />
          </span>
        ) : null}
      </div>

      <div className="space-y-3 p-3.5">
        <p className="m-0 text-[14px] font-medium leading-relaxed text-[var(--foreground)]">
          <MicrocardInlineText text={card.prompt} linkifyText={linkifyText} />
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="microcard-stop-think-reveal"
            aria-expanded={revealed}
            onClick={() => setRevealed((prev) => !prev)}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--primary)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-semibold text-[var(--primary)] transition-colors hover:bg-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            {revealed ? (
              <EyeOff size={13} strokeWidth={1.8} aria-hidden="true" />
            ) : (
              <Eye size={13} strokeWidth={1.8} aria-hidden="true" />
            )}
            <span>
              {revealed
                ? t("microcard.stopThink.hideAction")
                : t("microcard.stopThink.revealAction")}
            </span>
          </button>

          {card.hint && !revealed ? (
            <button
              type="button"
              data-testid="microcard-stop-think-hint-btn"
              aria-expanded={hintOpen}
              onClick={() => setHintOpen((prev) => !prev)}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              <Lightbulb size={13} strokeWidth={1.8} aria-hidden="true" />
              <span>{t("microcard.stopThink.hintAction")}</span>
            </button>
          ) : null}
        </div>

        {hintOpen && card.hint && !revealed ? (
          <div
            data-testid="microcard-stop-think-hint"
            className="rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-[13px] leading-relaxed text-[var(--foreground-secondary)]"
          >
            <MicrocardInlineText text={card.hint} linkifyText={linkifyText} />
          </div>
        ) : null}

        {revealed ? (
          <div
            data-testid="microcard-stop-think-answer"
            className="rounded-lg border border-[var(--success)] bg-[var(--success-surface)] p-3 text-[13.5px] leading-relaxed text-[var(--foreground)]"
          >
            <div className="mb-1 text-[12px] font-semibold text-[var(--success)]">
              {t("microcard.stopThink.answerLabel")}
            </div>
            <MicrocardInlineText text={card.reveal} linkifyText={linkifyText} />
          </div>
        ) : null}
      </div>
    </section>
  );
}

function QuickCheckCard({
  card,
  linkifyText,
}: {
  card: QuickCheckMicrocard;
  linkifyText?: (raw: string) => string;
}) {
  const { t } = useTranslation();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const selectedOption = selectedId
    ? (card.options.find((opt) => opt.id === selectedId) ?? null)
    : null;
  const isSolved = Boolean(selectedOption?.correct);

  return (
    <section
      data-testid="microcard-quick-check"
      aria-label={card.title || t("microcard.quickCheck.badge")}
      className="my-3 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)]"
    >
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2">
        <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
          <ListChecks
            size={14}
            strokeWidth={1.8}
            aria-hidden="true"
            className="shrink-0 text-[var(--primary)]"
          />
          <span>{t("microcard.quickCheck.badge")}</span>
        </span>
        {selectedOption ? (
          <button
            type="button"
            data-testid="microcard-quick-check-reset"
            onClick={() => setSelectedId(null)}
            className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <RotateCcw size={12} aria-hidden="true" />
            <span>{t("microcard.quickCheck.retryAction")}</span>
          </button>
        ) : card.title ? (
          <span className="min-w-0 truncate text-[12.5px] font-medium text-[var(--muted-foreground)]">
            <InlineMathText text={card.title} inlineDisplayMath renderPlain={renderCardProse} />
          </span>
        ) : null}
      </div>

      <div className="space-y-2.5 p-3.5">
        <p className="m-0 text-[14px] font-medium leading-relaxed text-[var(--foreground)]">
          <MicrocardInlineText text={card.question} linkifyText={linkifyText} />
        </p>

        <div className="space-y-1.5" role="radiogroup" aria-label={t("microcard.quickCheck.badge")}>
          {card.options.map((opt) => {
            const isPicked = selectedId === opt.id;
            const showWrong = isPicked && !opt.correct;
            const showCorrect = isPicked && opt.correct;

            const stateClass = showCorrect
              ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--foreground)]"
              : showWrong
                ? "border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] text-[var(--foreground)]"
                : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]";

            return (
              <button
                key={opt.id}
                type="button"
                role="radio"
                aria-checked={isPicked}
                data-testid={`microcard-quick-check-opt-${opt.id}`}
                data-choice-state={
                  showCorrect ? "correct" : showWrong ? "wrong" : "idle"
                }
                onClick={() => setSelectedId(opt.id)}
                className={`flex w-full items-start gap-2.5 rounded-lg border px-3 py-2 text-left text-[13.5px] leading-relaxed transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${stateClass}`}
              >
                <span
                  className={`mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[12px] font-semibold ${
                    showCorrect
                      ? "border-[var(--success)] bg-[var(--success)] text-[var(--primary-foreground)]"
                      : showWrong
                        ? "border-[var(--destructive)] bg-[var(--destructive)] text-[var(--destructive-foreground)]"
                        : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)]"
                  }`}
                >
                  {opt.id}
                </span>
                <span className="min-w-0 flex-1">
                  <InlineMathText text={opt.label} inlineDisplayMath />
                </span>
                {showCorrect ? (
                  <CheckCircle2
                    size={16}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-[var(--success)]"
                  />
                ) : showWrong ? (
                  <XCircle
                    size={16}
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-[var(--destructive)]"
                  />
                ) : null}
              </button>
            );
          })}
        </div>

        {selectedOption ? (
          <div
            role="status"
            data-testid="microcard-quick-check-feedback"
            className={`rounded-lg border px-3 py-2.5 text-[13px] leading-relaxed text-[var(--foreground)] ${
              isSolved
                ? "border-[var(--success)] bg-[var(--success-surface)]"
                : "border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)]"
            }`}
          >
            <div
              className={`mb-1 flex items-center gap-1.5 text-[12px] font-semibold ${
                isSolved ? "text-[var(--success)]" : "text-[var(--destructive)]"
              }`}
            >
              {isSolved ? (
                <>
                  <CheckCircle2 size={14} aria-hidden="true" />
                  <span>{t("microcard.quickCheck.correctTitle")}</span>
                </>
              ) : (
                <>
                  <XCircle size={14} aria-hidden="true" />
                  <span>{t("microcard.quickCheck.wrongTitle")}</span>
                </>
              )}
            </div>
            <MicrocardInlineText
              text={
                selectedOption.feedback ||
                (isSolved
                  ? t("microcard.quickCheck.defaultCorrectFeedback")
                  : t("microcard.quickCheck.defaultWrongFeedback"))
              }
              linkifyText={linkifyText}
            />
          </div>
        ) : null}
      </div>
    </section>
  );
}

export function TeachingMicrocardSkeleton() {
  const { t } = useTranslation();
  return (
    <div
      data-testid="microcard-loading"
      aria-live="polite"
      className="my-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3.5"
    >
      <div className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
        {t("microcard.loading")}
      </div>
      <div className="mt-2 h-14 w-full animate-pulse rounded-lg bg-[var(--secondary)] motion-reduce:animate-none" />
    </div>
  );
}

export function TeachingMicrocard({
  card,
  linkifyText,
}: {
  card: TeachingMicrocardData;
  linkifyText?: (raw: string) => string;
}) {
  if (card.type === "misconception") {
    return <CommonMisconceptionCard card={card} linkifyText={linkifyText} />;
  }
  if (card.type === "stop_think") {
    return <StopAndThinkCard card={card} linkifyText={linkifyText} />;
  }
  return <QuickCheckCard card={card} linkifyText={linkifyText} />;
}

export default TeachingMicrocard;
