"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Cpu, KeyRound } from "lucide-react";
import { Button, InlineAlert } from "@/shared/ui";
import { useModelSetupAccess } from "@/hooks/useModelSetupAccess";
import { useCapabilityAccess } from "@/components/access/CapabilityAccessContext";
import { fetchZeroKeyReadiness, activateHostedTrial, type ZeroKeyReadinessResponse } from "@/lib/onboarding-api";
import { getSamplePacksStatus } from "@/lib/practice-export-api";
import { listReadingLibraryMaterials } from "@/lib/reading-workspace-api";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { scopedUrl } from "@/lib/workspace-scope";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import type { LearningProfileSummary } from "@/features/pedagogy/model/types";
import { SampleWalkthroughPicker } from "./SampleWalkthroughPicker";
import { QuickPdfDropEntry } from "./QuickPdfDropEntry";
import { bindLocalModels, probeLocalRuntime, type LocalRuntimeProbeResponse } from "./local-runtime";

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
  const [sampleMode, setSampleMode] = useState(false);
  const [samplePreviewOpen, setSamplePreviewOpen] = useState(false);
  const [hasOwnPdf, setHasOwnPdf] = useState(false);
  const handleSamplePreviewChange = useCallback((open: boolean) => {
    setSamplePreviewOpen(open);
    // Lock Step 1 once the user actively opens a sample micro-lesson so an in-flight
    // listReadingLibraryMaterials() response never abruptly yanks them into Step 2.
    if (open) {
      setChoice((prev) => prev ?? "sample");
      setSampleMode(true);
    }
  }, []);
  const [readiness, setReadiness] = useState<ZeroKeyReadinessResponse | null>(null);
  const [probe, setProbe] = useState<LocalRuntimeProbeResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const currentProbe = useRef<AbortController | null>(null);
  const activation = useRef<AbortController | null>(null);

  // Reliably switch to Step 2 and close any open sample preview whenever
  // a model-requiring action increments reopenSignal (even after returning to Step 1).
  const [prevReopenSignal, setPrevReopenSignal] = useState(reopenSignal);
  const [prevInitialTab, setPrevInitialTab] = useState(initialTab);
  if (reopenSignal !== prevReopenSignal) {
    setPrevReopenSignal(reopenSignal);
    setPrevInitialTab(initialTab);
    if (reopenSignal > 0) {
      setChoice(initialTab && initialTab !== "sample" ? initialTab : "apikey");
      setSampleMode(false);
      setSamplePreviewOpen(false);
      setError("");
    }
  } else if (initialTab !== prevInitialTab) {
    setPrevInitialTab(initialTab);
    if (initialTab !== undefined) {
      setChoice(initialTab);
      if (initialTab !== "sample") {
        setSampleMode(false);
        setSamplePreviewOpen(false);
      }
      setError("");
    }
  }
  const fallback: Tab = embedded || (hasOwnPdf && !sampleMode && !samplePreviewOpen) ? "apikey" : "sample";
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
  function navigate(next: Tab) {
    setChoice(next);
    if (next !== "sample") {
      setSampleMode(false);
      setSamplePreviewOpen(false);
    }
    setError("");
  }
  async function ready() { await Promise.allSettled([refresh()]); onReady(); }
  async function connect(trial = false) {
    if (busy || activation.current) return;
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
  const inSampleStage = !isStepTwo && (sampleMode || samplePreviewOpen);
  return (
    <div
      data-testid={embedded ? undefined : "first-run-onboarding-screen"}
      data-onboarding-step={isStepTwo ? "2" : "1"}
      className={
        embedded
          ? "w-full min-w-0"
          : inSampleStage || isStepTwo
            ? "mx-auto w-full max-w-4xl px-4 py-4 sm:px-6 sm:py-6"
            : "mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center px-4 py-8 sm:px-6 sm:py-12"
      }
    >
      <section
        data-testid="first-run-model-wizard"
        aria-label={t("onboarding.launchpadTitle")}
        className="grid min-w-0 gap-4 sm:gap-5"
      >
        {!embedded && (
          <header
            className={
              !isStepTwo && !inSampleStage
                ? "relative flex flex-col items-center text-center"
                : "flex items-start justify-between gap-3"
            }
          >
            <div className="min-w-0 space-y-1">
              {isStepTwo ? (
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
              ) : inSampleStage && !samplePreviewOpen ? (
                <div className="mb-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    data-testid="onboarding-sample-back-btn"
                    onClick={() => {
                      setSampleMode(false);
                      setSamplePreviewOpen(false);
                    }}
                    icon={<ArrowLeft size={14} />}
                  >
                    {t("onboarding.backToStart")}
                  </Button>
                </div>
              ) : null}
              <h1 className="font-serif text-2xl font-semibold leading-tight text-foreground sm:text-[28px]">
                {!isStepTwo
                  ? inSampleStage
                    ? t("onboarding.intentSampleTitle")
                    : t("onboarding.launchpadTitle")
                  : t("wizard.title")}
              </h1>
              {isStepTwo ? (
                <p className="text-[13px] leading-5 text-[var(--muted-foreground)]">
                  {t("onboarding.step2Subtitle")}
                </p>
              ) : null}
            </div>
            <div
              className={
                !isStepTwo && !inSampleStage
                  ? "absolute right-0 top-0"
                  : "flex shrink-0 items-center gap-1.5"
              }
            >
              {inSampleStage && admin ? (
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="wizard-tab-apikey"
                  aria-pressed={false}
                  disabled={!hydrated}
                  onClick={() => navigate("apikey")}
                >
                  {t("onboarding.deskConfigureModel", {
                    defaultValue: "配置 AI 模型",
                  })}
                </Button>
              ) : null}
              {onDismiss ? (
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="wizard-close-btn"
                  onClick={() => {
                    onDismiss();
                  }}
                >
                  {t("Close")}
                </Button>
              ) : null}
            </div>
          </header>
        )}

        {admin && probe?.recommended?.chat_model && tab !== "local" && isStepTwo ? (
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
          inSampleStage ? (
            <div
              data-testid="onboarding-intent-sample"
              data-sample-preview-open={samplePreviewOpen ? "true" : undefined}
              className="flex min-w-0 flex-col gap-3"
            >
              <SampleWalkthroughPicker
                language={language}
                cognitiveBand={effectiveBand}
                samplePacksOrder={readiness?.sample_packs}
                layout="grid"
                onPreviewChange={handleSamplePreviewChange}
                onOpen={(href) => router.push(scopedUrl(href))}
              />
            </div>
          ) : (
            <div data-testid="onboarding-minimal-desk" className="flex min-w-0 flex-col gap-5">
              <div data-testid="onboarding-intent-pdf" className="min-w-0">
                <QuickPdfDropEntry surface="chat" variant="desk" />
              </div>

              <footer
                data-testid="onboarding-connect-model-strip"
                className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1 text-[13px] text-[var(--muted-foreground)]"
              >
                <span>
                  {t("onboarding.deskNoMaterialPrefix", {
                    defaultValue: "手头没资料？",
                  })}
                </span>
                <button
                  type="button"
                  data-testid="onboarding-try-sample-btn"
                  disabled={!hydrated}
                  onClick={() => {
                    setChoice("sample");
                    setSampleMode(true);
                  }}
                  className="inline-flex min-h-8 items-center font-medium text-[var(--primary)] underline-offset-4 transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                >
                  {t("onboarding.deskTrySample", {
                    defaultValue: "试一节互动课",
                  })}
                </button>
                {admin ? (
                  <>
                    <span aria-hidden="true">·</span>
                    <button
                      type="button"
                      data-testid="wizard-tab-apikey"
                      aria-pressed={false}
                      disabled={!hydrated}
                      onClick={() => navigate("apikey")}
                      className="inline-flex min-h-8 items-center font-medium text-[var(--foreground)] underline-offset-4 transition-colors hover:text-[var(--primary)] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                    >
                      {t("onboarding.deskConfigureModel", {
                        defaultValue: "配置 AI 模型",
                      })}
                    </button>
                    {readiness?.hosted_trial?.available ? (
                      <>
                        <span aria-hidden="true">·</span>
                        <button
                          type="button"
                          disabled={!hydrated || busy}
                          onClick={() => void connect(true)}
                          className="inline-flex min-h-8 items-center font-medium text-[var(--muted-foreground)] underline-offset-4 transition-colors hover:text-[var(--foreground)] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                        >
                          {t("wizard.hostedTrialStartBtn")}
                        </button>
                      </>
                    ) : null}
                  </>
                ) : null}
              </footer>
            </div>
          )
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
                embedded={embedded}
                suppressLocalDiscoveryBanner={Boolean(probe?.recommended?.chat_model)}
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
