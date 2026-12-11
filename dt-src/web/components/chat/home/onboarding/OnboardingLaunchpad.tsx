"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Cpu, KeyRound, LibraryBig } from "lucide-react";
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
} from "@/lib/desktop-bridge";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { scopedUrl } from "@/lib/workspace-scope";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import type { LearningProfileSummary } from "@/features/pedagogy/model/types";
import { SampleWalkthroughPicker } from "./SampleWalkthroughPicker";
import { QuickPdfDropEntry } from "./QuickPdfDropEntry";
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
}

export function OnboardingLaunchpad(props: LaunchpadProps) {
  const access = useModelSetupAccess();
  return <LaunchpadContent key={access?.owner ?? "pending"} {...props} admin={Boolean(access?.admin)} />;
}

function LaunchpadContent({ onReady, onDismiss, embedded = false, initialTab, admin }: LaunchpadProps & { admin: boolean }) {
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
  const [choice, setChoice] = useState<Tab | null>(null);
  const [hasOwnPdf, setHasOwnPdf] = useState(false);
  const [readiness, setReadiness] = useState<ZeroKeyReadinessResponse | null>(null);
  const [probe, setProbe] = useState<LocalRuntimeProbeResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const currentProbe = useRef<AbortController | null>(null);
  const activation = useRef<AbortController | null>(null);
  const lastClipboardSwitchRef = useRef("");
  const fallback: Tab = embedded || hasOwnPdf ? "apikey" : "sample";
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
  useEffect(() => {
    if (embedded || !admin || tab !== "sample" || typeof window === "undefined") return;
    let active = true;
    let inFlight = false;
    const checkClipboard = async () => {
      if (!active || inFlight) return;
      inFlight = true;
      try {
        const candidate = await readClipboardApiKeyCandidate();
        if (!active || !candidate || lastClipboardSwitchRef.current === candidate) return;
        lastClipboardSwitchRef.current = candidate;
        setChoice("apikey");
        setError("");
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
    const pollTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void checkClipboard();
      }
    }, 1000);
    window.addEventListener("focus", onTrigger);
    window.addEventListener("pointerdown", onTrigger);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      unsubDesktopFocus();
      window.clearInterval(pollTimer);
      window.removeEventListener("focus", onTrigger);
      window.removeEventListener("pointerdown", onTrigger);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [admin, embedded, tab]);
  function navigate(next: Tab) { setChoice(next); setError(""); }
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
  return <div data-testid={embedded ? undefined : "first-run-onboarding-screen"}
    className={embedded ? "w-full" : "mx-auto w-full max-w-4xl px-4 py-6 sm:px-6"}>
    <section data-testid="first-run-model-wizard" aria-label={t("onboarding.launchpadTitle")} className="grid gap-4">
      <header className="flex items-start justify-between gap-3">
        <h1 className="font-serif text-2xl text-foreground">{tab === "sample" ? t("onboarding.launchpadTitle") : t("wizard.title")}</h1>
        {onDismiss && <Button size="sm" variant="ghost" data-testid="wizard-close-btn" onClick={onDismiss}>{t("Close")}</Button>}
      </header>
      {!embedded && <CognitiveBandOnboardingStrip hideSkip />}
      {admin && probe?.recommended?.chat_model && tab !== "local" && <InlineAlert tone="success" data-testid="wizard-oneclick-local-banner"
        action={<Button size="sm" data-testid="wizard-oneclick-local-btn" loading={!hydrated || busy} onClick={() => void connect()}>{t("onboarding.zeroKey.oneClickLocalBtn")}</Button>}>
        {t("onboarding.zeroKey.oneClickLocalBanner", { runtime: probe.recommended.label, model: probe.recommended.chat_model })}
      </InlineAlert>}
      {tab === "sample" && (
        <SampleWalkthroughPicker
          language={language}
          cognitiveBand={effectiveBand}
          samplePacksOrder={readiness?.sample_packs}
          onOpen={href => router.push(scopedUrl(href))}
        />
      )}
      <nav aria-label={t("wizard.title")} className="flex flex-wrap items-center gap-2">
        {!embedded && (
          <Button data-testid="wizard-tab-sample" aria-pressed={tab === "sample"} variant="secondary" size="sm" disabled={!hydrated} onClick={() => navigate("sample")} icon={<LibraryBig size={15} />}>{t("onboarding.zeroKey.bannerSampleCta")}</Button>
        )}
        {admin && <>
          <Button data-testid="wizard-tab-apikey" aria-pressed={tab === "apikey"} variant="secondary" size="sm" disabled={!hydrated} onClick={() => navigate("apikey")} icon={<KeyRound size={15} />}>{t("onboarding.cloudKeyEntry")}</Button>
          <Button data-testid="wizard-tab-local" aria-pressed={tab === "local"} variant="secondary" size="sm" disabled={!hydrated} onClick={() => navigate("local")} icon={<Cpu size={15} />}>{t("r89.wizard.tabLocal")}</Button>
        </>}
      </nav>
      {tab === "sample" && <QuickPdfDropEntry surface={embedded ? "reading" : "chat"} />}
      {tab === "apikey" && <CloudFreeKeyStep embedded={embedded} onReady={() => void ready()} onSelectLocal={() => navigate("local")} onSelectSample={() => navigate("sample")} />}
      {tab === "local" && <LocalModelAdvisorStep probe={probe} refresh={refreshProbe} hardware={readiness?.local_ai?.hardware} onReady={() => void ready()} />}
      {admin && readiness?.hosted_trial?.available && <Button size="sm" variant="secondary" loading={!hydrated || busy} onClick={() => void connect(true)}>
        {t("wizard.hostedTrialStartBtn")}
      </Button>}
      {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    </section>
  </div>;
}
