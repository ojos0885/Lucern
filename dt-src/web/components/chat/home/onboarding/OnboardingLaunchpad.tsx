"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Cpu, FileUp, KeyRound, Sparkles } from "lucide-react";
import { Button, InlineAlert } from "@/shared/ui";
import { useModelSetupAccess } from "@/hooks/useModelSetupAccess";
import { useCapabilityAccess } from "@/components/access/CapabilityAccessContext";
import { fetchZeroKeyReadiness, activateHostedTrial, type ZeroKeyReadinessResponse } from "@/lib/onboarding-api";
import { getSamplePacksStatus } from "@/lib/practice-export-api";
import { listReadingLibraryMaterials } from "@/lib/reading-workspace-api";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";
import {
  onDesktopWindowFocus,
  readClipboardApiKeyCandidate,
  confirmClipboardKey,
  dismissClipboardKey,
  type ClipboardHint,
} from "@/lib/desktop-bridge";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { scopedUrl } from "@/lib/workspace-scope";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import type { LearningProfileSummary } from "@/features/pedagogy/model/types";
import { SampleWalkthroughPicker } from "./SampleWalkthroughPicker";
import { QuickPdfDropEntry } from "./QuickPdfDropEntry";
import {
  PdfDropMiniPreview,
  SampleLessonMiniPreview,
} from "./OnboardingMiniPreviews";
import { bindLocalModels, probeLocalRuntime, type LocalRuntimeProbeResponse } from "./local-runtime";

const CognitiveBandOnboardingStrip = dynamic(
  () =>
    import("@/features/pedagogy/components/CognitiveBandOnboardingStrip").then(
      (m) => m.CognitiveBandOnboardingStrip,
    ),
  { ssr: false },
);

const CloudFreeKeyStep = dynamic(() => import("./CloudFreeKeyStep").then(m => m.CloudFreeKeyStep));
const LocalModelAdvisorStep = dynamic(() => import("./LocalModelAdvisorStep").then(m => m.LocalModelAdvisorStep));
type Tab = "apikey" | "local" | "sample";
export interface LaunchpadProps {
  onReady: () => void;
  onDismiss?: () => void;
  embedded?: boolean;
  initialTab?: Tab;
  /** Monotonic signal incremented whenever a model-requiring action requests Step 2. */
  reopenSignal?: number;
}

export function OnboardingLaunchpad(props: LaunchpadProps) {
  const access = useModelSetupAccess();
  return <LaunchpadContent key={access?.owner ?? "pending"} {...props} admin={Boolean(access?.admin)} />;
}

function LaunchpadContent({
  onReady,
  onDismiss,
  embedded = false,
  initialTab,
  reopenSignal = 0,
  admin,
}: LaunchpadProps & { admin: boolean }) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const { refresh } = useCapabilityAccess();
  const { effectiveBand, hydrateFromSummary } = useCognitiveProfile();
  const hydrateRef = useRef(hydrateFromSummary);
  hydrateRef.current = hydrateFromSummary;
  const language = i18n?.language?.startsWith("zh") ? "zh" : "en";
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const [choice, setChoice] = useState<Tab | null>(() =>
    reopenSignal > 0
      ? (initialTab && initialTab !== "sample" ? initialTab : "apikey")
      : null,
  );
  const [samplePreviewOpen, setSamplePreviewOpen] = useState(false);
  const [hasOwnPdf, setHasOwnPdf] = useState(false);
  const handleSamplePreviewChange = useCallback((open: boolean) => {
    setSamplePreviewOpen(open);
    // Lock Step 1 once the user actively opens a sample micro-lesson so an in-flight
    // listReadingLibraryMaterials() response never abruptly yanks them into Step 2.
    if (open) {
      setChoice((prev) => prev ?? "sample");
    }
  }, []);
  const [readiness, setReadiness] = useState<ZeroKeyReadinessResponse | null>(null);
  const [probe, setProbe] = useState<LocalRuntimeProbeResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const currentProbe = useRef<AbortController | null>(null);
  const activation = useRef<AbortController | null>(null);
  const [hint, setHint] = useState<ClipboardHint | null>(null);
  const [confirmed, setConfirmed] = useState("");
  const [canSuggest, setCanSuggest] = useState(true);
  const consent = useRef(0);

  // Reliably switch to Step 2 and close any open sample preview whenever
  // a model-requiring action increments reopenSignal (even after returning to Step 1).
  const [prevReopenSignal, setPrevReopenSignal] = useState(reopenSignal);
  const [prevInitialTab, setPrevInitialTab] = useState(initialTab);
  if (reopenSignal !== prevReopenSignal) {
    setPrevReopenSignal(reopenSignal);
    setPrevInitialTab(initialTab);
    if (reopenSignal > 0) {
      setChoice(initialTab && initialTab !== "sample" ? initialTab : "apikey");
      setSamplePreviewOpen(false);
      setCanSuggest(true);
      setError("");
    }
  } else if (initialTab !== prevInitialTab) {
    setPrevInitialTab(initialTab);
    if (initialTab !== undefined) {
      setChoice(initialTab);
      if (initialTab !== "sample") {
        setSamplePreviewOpen(false);
      }
      setError("");
    }
  }
  const fallback: Tab = embedded || (hasOwnPdf && !samplePreviewOpen) ? "apikey" : "sample";
  const requested = choice ?? initialTab ?? fallback;
  const tab: Tab = embedded
    ? (requested === "local" && admin ? "local" : "apikey")
    : (requested === "sample" || admin ? requested : "sample");
  const refreshProbe = useCallback(async () => {
    if (!admin) return;
    currentProbe.current?.abort();
    const controller = new AbortController();
    currentProbe.current = controller;
    try {
      const data = await probeLocalRuntime(controller.signal);
      if (!controller.signal.aborted) setProbe(data);
    } catch (cause) { if (!controller.signal.aborted) throw cause; }
  }, [admin]);

  useEffect(() => {
    let live = true;
    void fetchZeroKeyReadiness(false)
      .then(state => {
        if (!live) return;
        setReadiness(state);
        const summary = (
          state as ZeroKeyReadinessResponse & {
            cognitive_profile?: LearningProfileSummary | null;
          }
        )?.cognitive_profile;
        if (summary) hydrateRef.current(summary);
      })
      .catch(() => {});
    if (admin) {
      void refreshProbe().catch(() => {});
    }
    if (!embedded && !initialTab && admin) {
      void Promise.all([listReadingLibraryMaterials(), getSamplePacksStatus(language)]).then(([library, packs]) => {
        const samples = new Set(packs.installed.map(pack => pack.material_id));
        if (live) setHasOwnPdf(library.materials.some(material => material.render_mode === "pdf" && !samples.has(material.material_id)));
      }).catch(() => {});
    }
    return () => { live = false; currentProbe.current?.abort(); activation.current?.abort(); };
  }, [admin, embedded, initialTab, language, refreshProbe]);
  const announced = useRef(false);
  useEffect(() => {
    if (!embedded && !announced.current && tab === "sample") {
      announced.current = true;
      void recordBetaEvent("onboarding_launchpad_viewed", {meta: {surface: "chat"}});
    }
  }, [embedded, tab]);
  const hintRef = useRef<ClipboardHint | null>(null);
  useEffect(() => {
    hintRef.current = hint;
  }, [hint]);
  useEffect(() => {
    if (embedded || !admin || tab === "local" || !canSuggest || busy || confirmed) return;
    let active = true;
    let inFlight = false;
    const checkClipboard = async () => {
      if (!active || inFlight) return;
      inFlight = true;
      try {
        const candidate = await readClipboardApiKeyCandidate();
        if (!active) return;
        if ((hintRef.current?.fingerprint ?? null) === (candidate?.fingerprint ?? null)) {
          return;
        }
        hintRef.current = candidate;
        setHint(candidate);
      } finally {
        inFlight = false;
      }
    };
    const onTrigger = () => {
      void checkClipboard();
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void checkClipboard();
      }
    };
    void checkClipboard();
    const unsubDesktopFocus = onDesktopWindowFocus(onTrigger);
    window.addEventListener("focus", onTrigger);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      unsubDesktopFocus();
      window.removeEventListener("focus", onTrigger);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [admin, embedded, tab, canSuggest, busy, confirmed]);
  useEffect(() => () => { consent.current++; }, []);
  function cancelSuggestion() {
    consent.current++;
    if (hint) dismissClipboardKey(hint);
    setHint(null);
    setConfirmed("");
  }
  async function acceptSuggestion(candidate: ClipboardHint) {
    const generation = ++consent.current;
    setHint(null);
    const input = await confirmClipboardKey(candidate);
    if (!input || consent.current !== generation) return;
    setError("");
    setConfirmed(input);
    setChoice("apikey");
  }
  function navigate(next: Tab) {
    cancelSuggestion();
    setCanSuggest(true);
    setChoice(next);
    if (next !== "sample") setSamplePreviewOpen(false);
    setError("");
  }
  async function ready() { await Promise.allSettled([refresh()]); onReady(); }
  async function connect(trial = false) {
    if (busy || activation.current) return;
    cancelSuggestion();
    const controller = new AbortController();
    activation.current = controller;
    setBusy(true); setError("");
    try {
      if (trial) {
        await activateHostedTrial();
        if (!controller.signal.aborted) invalidateLLMOptionsCache();
      } else if (probe) {
        const rec = probe.recommended;
        await bindLocalModels(probe, { chat: rec.chat_model, embedding: rec.embed_model || "", vision: rec.vision_model || "" }, controller.signal);
      } else return;
      if (!controller.signal.aborted) await ready();
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? t(cause.message) : t("wizard.applyFailed"));
    } finally { activation.current = null; if (!controller.signal.aborted) setBusy(false); }
  }
  const isStepTwo = embedded || tab !== "sample";
  return (
    <div
      data-testid={embedded ? undefined : "first-run-onboarding-screen"}
      data-onboarding-step={isStepTwo ? "2" : "1"}
      className={embedded ? "w-full min-w-0" : "mx-auto w-full max-w-4xl px-3 py-2.5 sm:px-5 sm:py-3.5"}
    >
      <section
        data-testid="first-run-model-wizard"
        aria-label={t("onboarding.launchpadTitle")}
        className="grid min-w-0 gap-2.5 sm:gap-3"
      >
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-0.5">
            {!embedded && isStepTwo ? (
              <div className="mb-1">
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="wizard-tab-sample"
                  aria-pressed={false}
                  disabled={!hydrated}
                  onClick={() => navigate("sample")}
                  icon={<ArrowLeft size={14} />}
                >
                  {t("onboarding.backToStart")}
                </Button>
              </div>
            ) : null}
            <h1 className="font-serif text-xl leading-tight text-foreground sm:text-2xl">
              {!isStepTwo ? t("onboarding.launchpadTitle") : t("wizard.title")}
            </h1>
            {!embedded ? (
              <p className="text-[13px] leading-5 text-[var(--muted-foreground)]">
                {!isStepTwo
                  ? t("onboarding.step1Subtitle")
                  : t("onboarding.step2Subtitle")}
              </p>
            ) : null}
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {!embedded && !isStepTwo ? (
              <button
                type="button"
                data-testid="wizard-tab-sample"
                aria-pressed={true}
                disabled={!hydrated}
                onClick={() => navigate("sample")}
                className="inline-flex min-h-7 items-center gap-1.5 rounded-full bg-[var(--secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]"
              >
                <Sparkles size={12} aria-hidden="true" className="text-[var(--primary)]" />
                <span>{t("onboarding.step1Pill")}</span>
              </button>
            ) : null}
            {onDismiss ? (
              <Button
                size="sm"
                variant="ghost"
                data-testid="wizard-close-btn"
                onClick={() => {
                  cancelSuggestion();
                  onDismiss();
                }}
              >
                {t("Close")}
              </Button>
            ) : null}
          </div>
        </header>

        {hint && canSuggest && !busy && !embedded && admin && tab !== "local" ? (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-card p-3 text-sm text-foreground">
            <span role="status">
              {t("wizard.clipboardDetected", {
                provider: hint.providerHint,
                preview: hint.maskedPreview,
              })}
            </span>
            <Button
              size="sm"
              data-testid="clipboard-confirm"
              data-fingerprint={hint.fingerprint}
              onClick={() => void acceptSuggestion(hint)}
            >
              {t("wizard.clipboardConfirm")}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              data-testid="clipboard-ignore"
              onClick={cancelSuggestion}
            >
              {t("wizard.clipboardIgnore")}
            </Button>
          </div>
        ) : null}

        {admin && probe?.recommended?.chat_model && tab !== "local" ? (
          <InlineAlert
            tone="success"
            data-testid="wizard-oneclick-local-banner"
            action={
              <Button
                size="sm"
                data-testid="wizard-oneclick-local-btn"
                loading={!hydrated || busy}
                onClick={() => void connect()}
              >
                {t("onboarding.zeroKey.oneClickLocalBtn")}
              </Button>
            }
          >
            {t("onboarding.zeroKey.oneClickLocalBanner", {
              runtime: probe.recommended.label,
              model: probe.recommended.chat_model,
            })}
          </InlineAlert>
        ) : null}

        {!isStepTwo ? (
          <>
            <CognitiveBandOnboardingStrip hideSkip lightweight />

            <div
              data-testid="onboarding-intent-grid"
              data-sample-preview-open={samplePreviewOpen ? "true" : undefined}
              className="grid grid-cols-1 gap-3 md:grid-cols-2 md:items-start"
            >
              {!samplePreviewOpen ? (
                <article
                  data-testid="onboarding-intent-pdf"
                  className="flex min-w-0 flex-col gap-2.5 rounded-[var(--dt-radius-2xl)] border border-[var(--border)] bg-[var(--card)] p-3.5"
                >
                  <div className="space-y-2">
                    <div className="min-w-0 space-y-0.5">
                      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-[var(--foreground)]">
                        <FileUp size={16} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                        <span className="min-w-0 break-words">{t("onboarding.intentPdfTitle")}</span>
                      </h2>
                      <p className="text-xs leading-5 text-[var(--muted-foreground)]">
                        {t("onboarding.intentPdfDesc")}
                      </p>
                    </div>
                    <PdfDropMiniPreview />
                  </div>
                  <QuickPdfDropEntry surface="chat" variant="card" />
                </article>
              ) : null}

              <article
                data-testid="onboarding-intent-sample"
                className={`flex min-w-0 flex-col gap-2.5 rounded-[var(--dt-radius-2xl)] border border-[var(--border)] bg-[var(--card)] p-3.5 ${
                  samplePreviewOpen ? "md:col-span-2" : ""
                }`}
              >
                {!samplePreviewOpen ? (
                  <div className="space-y-2">
                    <div className="min-w-0 space-y-0.5">
                      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-[var(--foreground)]">
                        <Sparkles size={16} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                        <span className="min-w-0 break-words">{t("onboarding.intentSampleTitle")}</span>
                      </h2>
                      <p className="text-xs leading-5 text-[var(--muted-foreground)]">
                        {t("onboarding.intentSampleDesc")}
                      </p>
                    </div>
                    <SampleLessonMiniPreview />
                  </div>
                ) : null}
                <SampleWalkthroughPicker
                  language={language}
                  cognitiveBand={effectiveBand}
                  samplePacksOrder={readiness?.sample_packs}
                  layout="stack"
                  onPreviewChange={handleSamplePreviewChange}
                  onOpen={(href) => router.push(scopedUrl(href))}
                />
              </article>
            </div>

            {admin ? (
              <footer
                data-testid="onboarding-connect-model-strip"
                className="flex flex-wrap items-center justify-between gap-2.5 border-t border-[var(--border)] pt-2.5 text-[13px]"
              >
                <span className="text-[var(--muted-foreground)]">
                  {t("onboarding.step1ModelFooterPrompt")}
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    data-testid="wizard-tab-apikey"
                    aria-pressed={false}
                    variant="secondary"
                    size="sm"
                    disabled={!hydrated}
                    onClick={() => navigate("apikey")}
                    icon={<KeyRound size={14} />}
                  >
                    {t("onboarding.cloudKeyEntry")}
                  </Button>
                  <Button
                    data-testid="wizard-tab-local"
                    aria-pressed={false}
                    variant="ghost"
                    size="sm"
                    disabled={!hydrated}
                    onClick={() => navigate("local")}
                    icon={<Cpu size={14} />}
                  >
                    {t("r89.wizard.tabLocal")}
                  </Button>
                  {readiness?.hosted_trial?.available ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={!hydrated || busy}
                      onClick={() => void connect(true)}
                    >
                      {t("wizard.hostedTrialStartBtn")}
                    </Button>
                  ) : null}
                </div>
              </footer>
            ) : null}
          </>
        ) : (
          <>
            {admin ? (
              <div
                data-testid="onboarding-model-choice-grid"
                role="group"
                aria-label={t("wizard.title")}
                className="grid grid-cols-1 gap-2.5 sm:grid-cols-2"
              >
                <button
                  type="button"
                  data-liquid-control="button"
                  data-testid="wizard-tab-apikey"
                  aria-pressed={tab === "apikey"}
                  disabled={!hydrated}
                  onClick={() => navigate("apikey")}
                  className={`flex min-h-[56px] items-start gap-3 rounded-[var(--dt-radius-xl)] border px-4 py-3 text-left transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    tab === "apikey"
                      ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)]"
                  }`}
                >
                  <KeyRound size={17} aria-hidden="true" className="mt-0.5 shrink-0 text-[var(--primary)]" />
                  <span className="min-w-0 flex-1 space-y-0.5">
                    <span className="block text-sm font-semibold leading-5">
                      {t("onboarding.cloudKeyEntry")}
                    </span>
                    <span className="block text-xs leading-4 text-[var(--muted-foreground)]">
                      {t("onboarding.step2CloudDesc")}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  data-liquid-control="button"
                  data-testid="wizard-tab-local"
                  aria-pressed={tab === "local"}
                  disabled={!hydrated}
                  onClick={() => navigate("local")}
                  className={`flex min-h-[56px] items-start gap-3 rounded-[var(--dt-radius-xl)] border px-4 py-3 text-left transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    tab === "local"
                      ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)]"
                  }`}
                >
                  <Cpu size={17} aria-hidden="true" className="mt-0.5 shrink-0 text-[var(--primary)]" />
                  <span className="min-w-0 flex-1 space-y-0.5">
                    <span className="block text-sm font-semibold leading-5">
                      {t("r89.wizard.tabLocal")}
                    </span>
                    <span className="block text-xs leading-4 text-[var(--muted-foreground)]">
                      {t("onboarding.step2LocalDesc")}
                    </span>
                  </span>
                </button>
              </div>
            ) : null}

            {tab === "apikey" ? (
              <CloudFreeKeyStep
                confirmedInput={confirmed}
                onConsumed={() => setConfirmed("")}
                onSuggestionAllowed={setCanSuggest}
                embedded={embedded}
                onReady={() => void ready()}
                onSelectLocal={() => navigate("local")}
                onSelectSample={() => navigate("sample")}
              />
            ) : null}

            {tab === "local" ? (
              <LocalModelAdvisorStep
                probe={probe}
                refresh={refreshProbe}
                hardware={readiness?.local_ai?.hardware}
                onReady={() => void ready()}
              />
            ) : null}

            {admin && readiness?.hosted_trial?.available ? (
              <div className="flex justify-start">
                <Button
                  size="sm"
                  variant="secondary"
                  loading={!hydrated || busy}
                  onClick={() => void connect(true)}
                >
                  {t("wizard.hostedTrialStartBtn")}
                </Button>
              </div>
            ) : null}
          </>
        )}

        {error ? <InlineAlert tone="danger">{error}</InlineAlert> : null}
      </section>
    </div>
  );
}
