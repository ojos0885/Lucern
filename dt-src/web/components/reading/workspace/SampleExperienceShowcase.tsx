"use client";

import { QuickPdfDropEntry } from "@/components/chat/home/onboarding/QuickPdfDropEntry";
import Link from "next/link";
import { useState } from "react";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  KeyRound,
  Scissors,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText, renderKatexTex } from "@/shared/ui/InlineMathText";
import { scopedUrl } from "@/lib/workspace-scope";
import {
  SAMPLE_ENABLE_SNIP_EVENT,
  SAMPLE_FORMULA_SNIP_EVENT,
  detectSampleMaterialKind,
  getRecentSampleFormulaSnip,
  isExperienceChapterKind,
  publishSampleFormulaSnip,
  type ExperienceChapterKind,
  type ExperienceQuickHook,
  type LegacySampleKind,
  type SampleKind,
  type SampleSnipDemoPayload,
} from "./sample-material-helpers";
import { ExperienceQuickHooksCard } from "./ExperienceQuickHooksCard";
import { dispatchReadingFastFollowUp } from "@/lib/reading-fast-ask";

export {
  SAMPLE_ENABLE_SNIP_EVENT,
  SAMPLE_FORMULA_SNIP_EVENT,
  detectSampleMaterialKind,
  getRecentSampleFormulaSnip,
  publishSampleFormulaSnip,
  type SampleKind,
  type SampleSnipDemoPayload,
};

interface SymbolBreakdownRow {
  id: string;
  latex: string;
  meaningKey: string;
}

const MASTER_FORMULAS: Record<SampleKind, string> = {
  stem: "P(D \\mid +) = \\frac{P(+ \\mid D)\\,P(D)}{P(+ \\mid D)\\,P(D) + P(+ \\mid \\neg D)\\,P(\\neg D)}",
  humanities: "P(Y \\mid \\operatorname{do}(X)) = \\sum_{z} P(Y \\mid X, Z = z)\\,P(Z = z)",
  business: "\\Delta \\Pi = (MR - MC) \\cdot \\Delta Q - \\Delta FC > 0",
  calculus_mvt: "f(b) - f(a) = f'(\\xi)(b - a), \\quad \\xi \\in (a, b)",
  linalg_eigen: "A\\mathbf{v} = \\lambda\\mathbf{v}, \\quad A = P\\Lambda P^{-1}",
  prob_clt: "Z_n = \\frac{\\bar{X}_n - \\mu}{\\sigma / \\sqrt{n}} \\xrightarrow{d} \\mathcal{N}(0, 1)",
};

const EXPERIENCE_CHAPTER_META: Record<
  ExperienceChapterKind,
  { tagKey: string; titleKey: string; summaryKey: string }
> = {
  calculus_mvt: {
    tagKey: "readingSpeed.experience.calcTag",
    titleKey: "readingSpeed.experience.calcTitle",
    summaryKey: "readingSpeed.experience.calcSummary",
  },
  linalg_eigen: {
    tagKey: "readingSpeed.experience.linalgTag",
    titleKey: "readingSpeed.experience.linalgTitle",
    summaryKey: "readingSpeed.experience.linalgSummary",
  },
  prob_clt: {
    tagKey: "readingSpeed.experience.probTag",
    titleKey: "readingSpeed.experience.probTitle",
    summaryKey: "readingSpeed.experience.probSummary",
  },
};

const SYMBOL_BREAKDOWNS: Record<LegacySampleKind, readonly SymbolBreakdownRow[]> = {
  stem: [
    { id: "posterior", latex: "P(D \\mid +)", meaningKey: "sampleShowcase.breakdown.stem.r1" },
    { id: "sensitivity", latex: "P(+ \\mid D)", meaningKey: "sampleShowcase.breakdown.stem.r2" },
    { id: "prior", latex: "P(D)", meaningKey: "sampleShowcase.breakdown.stem.r3" },
    { id: "false_positive", latex: "P(+ \\mid \\neg D)\\,P(\\neg D)", meaningKey: "sampleShowcase.breakdown.stem.r4" },
  ],
  humanities: [
    { id: "do_op", latex: "\\operatorname{do}(X)", meaningKey: "sampleShowcase.breakdown.humanities.r1" },
    { id: "causal_effect", latex: "P(Y \\mid \\operatorname{do}(X))", meaningKey: "sampleShowcase.breakdown.humanities.r2" },
    { id: "stratum", latex: "Z = z", meaningKey: "sampleShowcase.breakdown.humanities.r3" },
    { id: "weighted_sum", latex: "\\sum_{z} P(Y \\mid X, Z = z)\\,P(Z = z)", meaningKey: "sampleShowcase.breakdown.humanities.r4" },
  ],
  business: [
    { id: "delta_pi", latex: "\\Delta \\Pi", meaningKey: "sampleShowcase.breakdown.business.r1" },
    { id: "unit_margin", latex: "MR - MC", meaningKey: "sampleShowcase.breakdown.business.r2" },
    { id: "total_margin", latex: "(MR - MC) \\cdot \\Delta Q", meaningKey: "sampleShowcase.breakdown.business.r3" },
    { id: "sunk_fc", latex: "\\Delta FC = 0", meaningKey: "sampleShowcase.breakdown.business.r4" },
  ],
};

function splitBreakdownMeaning(raw: string): { term: string; detail: string } {
  const match = raw.match(/^([^：:]{1,28})[：:]\s*(.+)$/);
  if (!match) return { term: "", detail: raw };
  return { term: match[1].trim(), detail: match[2].trim() };
}

export function SampleExperienceShowcase({
  kind,
  currentPage,
  unitCount,
  snipDemo,
  onClearSnipDemo,
  onJumpToLocator,
  onTriggerHook,
  onConnectModel,
}: {
  kind: SampleKind;
  currentPage: number;
  unitCount: number;
  snipDemo?: SampleSnipDemoPayload | null;
  onClearSnipDemo?: () => void;
  onJumpToLocator?: (locator: number, quote?: string) => void;
  onTriggerHook?: (hook: ExperienceQuickHook) => void;
  onConnectModel?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const flightCurrency = new Intl.NumberFormat(i18n?.language || "en", {
    style: "currency", currency: i18n?.language?.startsWith("zh") ? "CNY" : "USD", maximumFractionDigits: 0,
  });
  const [previewOpen, setPreviewOpen] = useState(false);
  const [dismissedSnip, setDismissedSnip] = useState<SampleSnipDemoPayload | null>(null);
  const showBreakdown = previewOpen || Boolean(snipDemo && snipDemo !== dismissedSnip);
  const [pickedChoice, setPickedChoice] = useState<string | null>(null);
  // Live Bret-Victor mini-simulation state for Page 1 interactive story bet
  const [simTicketPrice, setSimTicketPrice] = useState(199);
  const [simBaseRate, setSimBaseRate] = useState(0.1);
  const [simHeatC, setSimHeatC] = useState(34);
  const [simBanIceCream, setSimBanIceCream] = useState(false);
  const totalPages = Math.max(1, unitCount || 3);
  const clampedPage = Math.max(1, Math.min(totalPages, currentPage || 1));

  const triggerSnipOnFormulaPage = () => {
    if (clampedPage !== 2) {
      onJumpToLocator?.(2);
    }
    window.dispatchEvent(new CustomEvent(SAMPLE_ENABLE_SNIP_EVENT));
  };

  const stepItems = [
    { page: 1, label: t("sampleShowcase.step1Label") },
    { page: 2, label: t("sampleShowcase.step2Label") },
    { page: 3, label: t("sampleShowcase.step3Label") },
  ];

  if (isExperienceChapterKind(kind)) {
    const meta = EXPERIENCE_CHAPTER_META[kind];
    const isZh = (i18n?.language || "zh").toLowerCase().startsWith("zh");
    const handleHook = (hook: ExperienceQuickHook) => {
      if (onTriggerHook) {
        onTriggerHook(hook);
        return;
      }
      const prompt = isZh ? hook.promptZh : hook.promptEn;
      const quote = isZh ? hook.highlightQuoteZh : hook.highlightQuoteEn;
      onJumpToLocator?.(hook.locator, quote);
      dispatchReadingFastFollowUp({
        question: prompt,
        quote,
        locator: hook.locator,
        source: "hook",
        forceFast: true,
      });
    };

    return (
      <div
        data-testid="sample-experience-showcase"
        className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 text-xs [scrollbar-gutter:stable]"
      >
        <div className="space-y-2.5">
          <div className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--primary)]">
            <Sparkles size={12} aria-hidden="true" />
            <span>{t(meta.tagKey)}</span>
            <span>·</span>
            <span>{t("readingSpeed.experience.badge")}</span>
          </div>
          <div>
            <h3 className="text-sm font-semibold text-[var(--foreground)]">
              {t(meta.titleKey)}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
              {t(meta.summaryKey)}
            </p>
          </div>
          <div className="overflow-x-auto rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2.5 text-center text-[var(--foreground)]">
            <div
              className="[&_.katex-display]:!my-0 [&_.katex]:text-xs"
              dangerouslySetInnerHTML={{
                __html: renderKatexTex(MASTER_FORMULAS[kind], true),
              }}
            />
          </div>
          <div className="grid grid-cols-3 gap-1.5" role="tablist" aria-label={t("sampleShowcase.tabLabel")}>
            {stepItems.map((step) => {
              const active = clampedPage === step.page;
              return (
                <button
                  key={step.page}
                  type="button"
                  onClick={() => onJumpToLocator?.(step.page)}
                  className={`flex items-center justify-center gap-1 rounded-lg border px-2 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <span className="tabular-nums">{step.page}.</span>
                  <span className="truncate">{step.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        <ExperienceQuickHooksCard kind={kind} onTriggerHook={handleHook} />

        {onConnectModel && (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
            <button
              type="button"
              onClick={onConnectModel}
              className="inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
            >
              <KeyRound size={13} aria-hidden="true" />
              <span>{t("sampleShowcase.connectAiBtn")}</span>
            </button>
          </div>
        )}
      </div>
    );
  }

  const rows = SYMBOL_BREAKDOWNS[kind];

  return (
    <div
      data-testid="sample-experience-showcase"
      className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 text-xs [scrollbar-gutter:stable]"
    >
      {/* Minimal 3-step progressive header */}
      <div className="space-y-2.5">
        <div className="text-[11px] font-medium text-[var(--muted-foreground)]">
          {t("sampleShowcase.guideKicker")}
        </div>
        <div className="grid grid-cols-3 gap-1.5" role="tablist" aria-label={t("sampleShowcase.tabLabel")}>
          {stepItems.map((step) => {
            const active = clampedPage === step.page;
            const passed = clampedPage > step.page;
            return (
              <button
                key={step.page}
                type="button"
                onClick={() => onJumpToLocator?.(step.page)}
                className={`flex items-center justify-center gap-1 rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
                  active
                    ? "border-[var(--primary)] bg-primary/[0.08] text-[var(--primary)]"
                    : passed
                      ? "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-primary/40"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <span className="tabular-nums">{step.page}.</span>
                <span className="truncate">{step.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Interactive Formula Breakdown Card (triggered by snipping Page 2 or clicking preview) */}
      {showBreakdown && (
        <section
          data-testid="sample-formula-breakdown-card"
          className="space-y-3 rounded-xl border border-primary/25 bg-[var(--card)] p-3.5 shadow-2xs"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
              <Sparkles size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
              <span>{t("sampleShowcase.breakdownTitle")}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                setPreviewOpen(false);
                setDismissedSnip(snipDemo ?? null);
                onClearSnipDemo?.();
              }}
              className="text-[11px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            >
              {t("Close")}
            </button>
          </div>

          {snipDemo?.imageDataUrl ? (
            <div className="overflow-hidden rounded-lg border border-border/80 bg-[var(--background)] p-2.5">
              <div className="mb-1.5 flex items-center gap-1 text-[10.5px] font-medium text-success-foreground">
                <CheckCircle2 size={11} aria-hidden="true" />
                <span>{t("sampleShowcase.snippedPageLabel", { page: snipDemo.locator })}</span>
              </div>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={snipDemo.imageDataUrl}
                alt={t("sampleShowcase.snippedPageLabel", { page: snipDemo.locator })}
                className="max-h-24 w-full rounded bg-white object-contain p-1"
              />
            </div>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-border/80 bg-[var(--background)] px-2.5 py-2.5 text-center text-[var(--foreground)]">
              <div
                className="[&_.katex-display]:!my-0 [&_.katex]:text-[11.5px]"
                dangerouslySetInnerHTML={{
                  __html: renderKatexTex(MASTER_FORMULAS[kind], true),
                }}
              />
            </div>
          )}

          <p className="text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t(`sampleShowcase.breakdown.${kind}.summary`)}
          </p>

          <div className="divide-y divide-border/70 overflow-hidden rounded-xl border border-border/85 bg-[var(--background)]">
            {rows.map((row) => {
              const { term, detail } = splitBreakdownMeaning(t(row.meaningKey));
              return (
                <div key={row.id} className="px-3 py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="inline-flex max-w-full items-center overflow-x-auto rounded-md border border-primary/20 bg-primary/[0.06] px-2 py-1 text-[var(--foreground)] [&_.katex]:text-[12.5px]"
                      dangerouslySetInnerHTML={{
                        __html: renderKatexTex(row.latex, false),
                      }}
                    />
                    {term && (
                      <span className="text-[12px] font-semibold leading-snug text-[var(--foreground)]">
                        <InlineMathText text={term} />
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 text-[11.5px] leading-[1.6] text-[var(--muted-foreground)]">
                    <InlineMathText text={detail} />
                  </p>
                </div>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <button
              type="button"
              data-testid="sample-cite-jump-1"
              onClick={() => onJumpToLocator?.(1)}
              className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] transition hover:border-primary/40 hover:text-[var(--primary)]"
            >
              {t("sampleShowcase.backToPage1Btn")}
            </button>
            <button
              type="button"
              data-testid="sample-cite-jump-3"
              onClick={() => onJumpToLocator?.(3)}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-95"
            >
              <span>{t("sampleShowcase.goToPage3Btn")}</span>
              <ArrowRight size={11} aria-hidden="true" />
            </button>
          </div>

          <p className="border-t border-border/60 pt-2 text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t("sampleShowcase.breakdownAiHint")}
          </p>
        </section>
      )}

      {/* Calm page-specific guidance: Interactive Story Decision + Live Mini-Lab on Page 1 */}
      {clampedPage === 1 && !showBreakdown && (
        <section
          data-testid="sample-p1-interactive-story"
          className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
        >
          {kind === "business" ? (
            <>
              <div className="space-y-1">
                <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[var(--primary)]">
                  <Sparkles size={11} aria-hidden="true" />
                  <span>{t("sampleShowcase.plane.title")}</span>
                </span>
                <h4 className="text-[13px] font-semibold leading-snug text-[var(--foreground)]">
                  {t("sampleShowcase.plane.question")}
                </h4>
              </div>
              <div className="space-y-1.5">
                {[
                  {
                    id: "cfo",
                    label: t("sampleShowcase.plane.decline"),
                  },
                  {
                    id: "ceo",
                    label: t("sampleShowcase.plane.accept"),
                  },
                ].map((opt) => {
                  const selected = pickedChoice === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setPickedChoice(opt.id)}
                      className={`w-full rounded-lg border px-3 py-2 text-left text-[11.5px] font-medium transition ${
                        selected
                          ? "border-[var(--primary)] bg-primary/[0.08] text-[var(--foreground)]"
                          : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/45"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
              {pickedChoice && (
                <div className="space-y-2.5 rounded-lg border border-border/80 bg-secondary/45 p-3">
                  <p className="text-[11.5px] leading-relaxed text-[var(--foreground)]">
                    {pickedChoice === "ceo"
                      ? t("sampleShowcase.plane.gain")
                      : t("sampleShowcase.plane.review")}
                  </p>
                  <div className="space-y-1 border-t border-border/60 pt-2">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-[var(--muted-foreground)]">
                        {t("sampleShowcase.plane.price")}
                      </span>
                      <span className="font-mono font-semibold text-[var(--foreground)]">
                        {flightCurrency.format(simTicketPrice)}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={20}
                      max={350}
                      step={1}
                      aria-label={t("sampleShowcase.plane.price")}
                      aria-valuetext={flightCurrency.format(simTicketPrice)}
                      value={simTicketPrice}
                      onChange={(e) => setSimTicketPrice(Number(e.target.value))}
                      className="w-full accent-[var(--primary)]"
                    />
                    <div aria-live="polite" aria-atomic="true" className="flex items-center justify-between text-[11px]">
                      <span className="text-[var(--muted-foreground)]">
                        {t("sampleShowcase.plane.profit")}
                      </span>
                      <span
                        className={`font-mono font-semibold ${
                          simTicketPrice >= 50
                            ? "text-success-foreground"
                            : "text-[var(--destructive)]"
                        }`}
                      >
                        {flightCurrency.format((simTicketPrice - 50) * 12)}
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </>
          ) : kind === "stem" ? (
            <>
              <div className="space-y-1">
                <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[var(--primary)]">
                  <Sparkles size={11} aria-hidden="true" />
                  <span>{t("sampleShowcase.test.title")}</span>
                </span>
                <h4 className="text-[13px] font-semibold leading-snug text-[var(--foreground)]">
                  {t("sampleShowcase.test.question")}
                </h4>
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                {[
                  { id: "high", label: t("95%+") },
                  { id: "mid", label: t("~50%") },
                  { id: "low", label: t("< 10%") },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setPickedChoice(opt.id)}
                    className={`rounded-lg border px-2 py-2 text-center text-[11.5px] font-medium transition ${
                      pickedChoice === opt.id
                        ? "border-[var(--primary)] bg-primary/[0.08] text-[var(--primary)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/45"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              {pickedChoice && (
                <div className="space-y-2.5 rounded-lg border border-border/80 bg-secondary/45 p-3">
                  <p className="text-[11.5px] leading-relaxed text-[var(--foreground)]">
                    {pickedChoice === "low"
                      ? t("sampleShowcase.test.match")
                      : t("sampleShowcase.test.review")}
                  </p>
                  <div className="space-y-1 border-t border-border/60 pt-2">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-[var(--muted-foreground)]">
                        {t("sampleShowcase.test.rate")}
                      </span>
                      <span className="font-mono font-semibold text-[var(--foreground)]">
                        {simBaseRate.toFixed(1)}%
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0.1}
                      max={10}
                      step={0.1}
                      aria-label={t("sampleShowcase.test.rate")}
                      aria-valuetext={`${simBaseRate.toFixed(1)}%`}
                      value={simBaseRate}
                      onChange={(e) => setSimBaseRate(Number(e.target.value))}
                      className="w-full accent-[var(--primary)]"
                    />
                    {(() => {
                      // Use the workbook population so that even a 0.1% step has whole counts.
                      const cases = Math.round(100_000 * (simBaseRate / 100));
                      const tp = Math.round(cases * 0.99);
                      const fp = Math.round((100_000 - cases) * 0.01);
                      const post = (tp / (tp + fp)) * 100;
                      return (
                        <div aria-live="polite" aria-atomic="true" className="flex items-center justify-between gap-2 text-[11px]">
                          <span className="text-[var(--muted-foreground)]">
                            {t("sampleShowcase.test.counts", { truePositive: String(tp), falsePositive: String(fp) })}
                          </span>
                          <span className="font-mono font-semibold text-[var(--primary)]">
                            {post.toFixed(1)}%
                          </span>
                        </div>
                      );
                    })()}
                  </div>
                </div>
              )}
            </>
          ) : (
            <>
              <div className="space-y-1">
                <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[var(--primary)]">
                  <Sparkles size={11} aria-hidden="true" />
                  <span>{t("sampleShowcase.beach.title")}</span>
                </span>
                <h4 className="text-[13px] font-semibold leading-snug text-[var(--foreground)]">
                  {t("sampleShowcase.beach.question")}
                </h4>
              </div>
              <div className="space-y-1.5">
                {[
                  {
                    id: "ban",
                    label: t("sampleShowcase.beach.ban"),
                  },
                  {
                    id: "check",
                    label: t("sampleShowcase.beach.compare"),
                  },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setPickedChoice(opt.id);
                      setSimBanIceCream(opt.id === "ban");
                    }}
                    className={`w-full rounded-lg border px-3 py-2 text-left text-[11.5px] font-medium transition ${
                      pickedChoice === opt.id
                        ? "border-[var(--primary)] bg-primary/[0.08] text-[var(--foreground)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/45"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              {pickedChoice && (
                <div className="space-y-2.5 rounded-lg border border-border/80 bg-secondary/45 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-medium text-[var(--foreground)]">
                      {t("sampleShowcase.beach.temperature", { temperature: simHeatC })}
                    </span>
                    <button
                      type="button"
                      aria-pressed={simBanIceCream}
                      onClick={() => setSimBanIceCream((v) => !v)}
                      className={`rounded-md border px-2 py-0.5 text-[10.5px] font-medium transition ${
                        simBanIceCream
                          ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                          : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]"
                      }`}
                    >
                      {simBanIceCream
                        ? t("sampleShowcase.beach.open")
                        : t("sampleShowcase.beach.close")}
                    </button>
                  </div>
                  <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                    {t("sampleShowcase.beach.hint")}
                  </p>
                  <input
                    type="range"
                    min={18}
                    max={38}
                    step={1}
                    aria-label={t("sampleShowcase.beach.temperature", { temperature: simHeatC })}
                    value={simHeatC}
                    onChange={(e) => setSimHeatC(Number(e.target.value))}
                    className="w-full accent-[var(--primary)]"
                  />
                  <div className="flex items-center justify-between font-mono text-[11px]">
                    <span className="text-[var(--muted-foreground)]">
                      {t("sampleShowcase.beach.sales")}:{" "}
                      <strong className="text-[var(--foreground)]">
                        {simBanIceCream ? 0 : Math.round(20 + ((simHeatC - 18) / 20) * 140)}
                      </strong>
                    </span>
                    <span className="text-[var(--muted-foreground)]">
                      {t("sampleShowcase.beach.rescues")}:{" "}
                      <strong className="text-[var(--primary)]">
                        {Math.round(5 + ((simHeatC - 18) / 20) * 27)}
                      </strong>
                    </span>
                  </div>
                </div>
              )}
            </>
          )}

          <button
            type="button"
            onClick={() => onJumpToLocator?.(2)}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-2 text-[11.5px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-95"
          >
            <span>{t("sampleShowcase.goToPage2Btn")}</span>
            <ArrowRight size={13} aria-hidden="true" />
          </button>
        </section>
      )}

      {clampedPage === 2 && !showBreakdown && (
        <section className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
          <h4 className="text-[13px] font-semibold text-[var(--foreground)]">
            {t("sampleShowcase.p2Title")}
          </h4>
          <p className="text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t("sampleShowcase.p2Desc")}
          </p>
          <button
            type="button"
            data-testid="sample-showcase-snip-btn"
            onClick={triggerSnipOnFormulaPage}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-2 text-[11.5px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-95"
          >
            <Scissors size={13} aria-hidden="true" />
            <span>{t("sampleShowcase.p2SnipCta")}</span>
          </button>
          <button
            type="button"
            data-testid="sample-preview-breakdown-btn"
            onClick={() => setPreviewOpen(true)}
            className="block w-full text-center text-[11px] font-medium text-[var(--muted-foreground)] underline-offset-4 hover:text-[var(--primary)] hover:underline"
          >
            {t("sampleShowcase.p2PreviewLink")}
          </button>
        </section>
      )}

      {clampedPage >= 3 && (
        <section className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
          <h4 className="text-[13px] font-semibold text-[var(--foreground)]">
            {t("sampleShowcase.p3Title")}
          </h4>
          <p className="text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t("sampleShowcase.p3Desc")}
          </p>
          <Link
            href={scopedUrl("/learning/practice?autostart=daily&limit=3")}
            data-testid="sample-showcase-practice-btn"
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-2 text-xs font-semibold text-[var(--primary-foreground)] transition hover:opacity-95"
          >
            <BookOpen size={13} aria-hidden="true" />
            <span>{t("sampleShowcase.adv3Cta")}</span>
            <ArrowRight size={13} aria-hidden="true" />
          </Link>
        </section>
      )}

      {/* Quiet utility links at bottom */}
      <div className="grid grid-cols-2 gap-2 border-t border-border/60 pt-3">
        <QuickPdfDropEntry />
        {onConnectModel ? (
          <button
            type="button"
            data-testid="sample-showcase-connect-btn"
            onClick={onConnectModel}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-primary/35 bg-primary/[0.07] px-2.5 py-1.5 text-[11px] font-semibold text-[var(--primary)] transition hover:bg-primary/12"
          >
            <KeyRound size={12} aria-hidden="true" />
            <span>{t("sampleShowcase.connectAiBtn")}</span>
          </button>
        ) : null}
      </div>
    </div>
  );
}
