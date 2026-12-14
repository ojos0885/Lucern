"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { memo, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  consumeColdStartupDestination,
  getStartupViewMode,
} from "@/lib/startup-view";

const ContinueLearning = dynamic(
  () => import("@/components/chat/home/ContinueLearning"),
  { ssr: false },
);

const AmbientAutopilotStrip = dynamic(
  () =>
    import("@/components/learning/AmbientAutopilotStrip").then(
      (mod) => mod.AmbientAutopilotStrip,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mx-auto mt-3 w-full max-w-[960px] px-6"
      >
        <div className="h-[44px] w-full rounded-xl border border-[var(--border)] bg-[var(--card)]" />
      </div>
    ),
  },
);

const FirstRunModelWizard = dynamic(
  () => import("@/components/chat/home/FirstRunModelWizard"),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        data-onboarding-loading="true"
        className="mx-auto w-full max-w-[960px] px-6 pt-4"
      >
        <div className="h-[396px] w-full rounded-2xl border border-border/60 bg-card/45" />
      </div>
    ),
  },
);

const QuickPdfDropEntry = dynamic(
  () =>
    import("@/components/chat/home/onboarding/QuickPdfDropEntry").then(
      (mod) => mod.QuickPdfDropEntry,
    ),
  {
    ssr: false,
    loading: () => (
      <span
        aria-hidden="true"
        className="inline-block h-9 w-28 rounded-lg bg-[var(--secondary)]"
      />
    ),
  },
);
const QuickstartSamplePackCard = dynamic(
  () =>
    import("@/components/learning/QuickstartSamplePackCard").then(
      (mod) => mod.QuickstartSamplePackCard,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mx-auto w-full max-w-[960px] px-6 pt-3"
      >
        <div className="h-[116px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]" />
      </div>
    ),
  },
);

function ColdStartupRedirect({ needsModelSetup }: { needsModelSetup: boolean }) {
  const router = useRouter();
  useEffect(() => {
    const dest = consumeColdStartupDestination({ needsModelSetup });
    if (dest) {
      router.replace(dest);
    }
  }, [needsModelSetup, router]);
  return null;
}

export const ChatWelcomeStage = memo(function ChatWelcomeStage({
  needsModelSetup = false,
  minimalHome = false,
  showReadingHistory = false,
  returningStudent = false,
  llmOptionsReady = true,
  wizardReopenSignal = 0,
  wizardDismissed,
  onDismissWizard,
  onReopenWizard,
  onModelReady,
}: {
  needsModelSetup?: boolean;
  minimalHome?: boolean;
  showReadingHistory?: boolean;
  returningStudent?: boolean;
  llmOptionsReady?: boolean;
  wizardReopenSignal?: number;
  wizardDismissed?: boolean;
  onDismissWizard?: () => void;
  onReopenWizard?: () => void;
  onModelReady?: () => void;
} = {}) {
  const { t } = useTranslation();
  const [localDismissedSignal, setLocalDismissedSignal] = useState<number | null>(null);
  const [localReopenSignal, setLocalReopenSignal] = useState(0);
  const [nonChatBoot] = useState(() => getStartupViewMode() !== "chat");
  const dismissed =
    typeof wizardDismissed === "boolean"
      ? wizardDismissed
      : localDismissedSignal === wizardReopenSignal;
  const effectiveReopenSignal = wizardReopenSignal + localReopenSignal;

  const handleDismiss = () => {
    setLocalDismissedSignal(wizardReopenSignal);
    onDismissWizard?.();
  };

  const handleReopen = () => {
    setLocalDismissedSignal(null);
    setLocalReopenSignal((n) => n + 1);
    onReopenWizard?.();
  };

  return (
    <div className={needsModelSetup && !dismissed ? "flex min-h-full w-full flex-1 flex-col" : "flex w-full flex-col"}>
      {nonChatBoot && llmOptionsReady && !needsModelSetup ? (
        <ColdStartupRedirect needsModelSetup={needsModelSetup} />
      ) : null}
      {needsModelSetup && !dismissed ? (
        <FirstRunModelWizard
          initialTab={effectiveReopenSignal > 0 ? "apikey" : undefined}
          reopenSignal={effectiveReopenSignal}
          onReady={() => {
            handleDismiss();
            onModelReady?.();
          }}
          onDismiss={handleDismiss}
        />
      ) : needsModelSetup && dismissed && !returningStudent ? (
        <>
          <div
            data-testid="dismissed-model-setup-strip"
            className="mx-auto mt-2 flex w-full max-w-[960px] items-center justify-between gap-2 px-6"
          >
            <div className="flex w-full items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-1.5 text-xs">
              <span className="min-w-0 flex-1 truncate text-[var(--muted-foreground)]">
                {t("One step left to connect your AI model, or try an offline sample pack below.", {
                  defaultValue: "还差 1 步配置 AI 模型即可开始对话，也可以先免费体验下方离线样包。",
                })}
              </span>
              <button
                type="button"
                onClick={handleReopen}
                className="inline-flex min-h-7 shrink-0 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                {t("Complete 1-min setup", { defaultValue: "1 分钟完成配置" })}
              </button>
            </div>
          </div>
          <AmbientAutopilotStrip hideWhenCalm className="mx-auto mt-1.5 w-full max-w-[960px] px-6" />
          <ContinueLearning
            hideNetworkWelcome
            compact
            actionSlot={<QuickPdfDropEntry surface="chat" variant="quiet" />}
          />
          <QuickstartSamplePackCard variant="chat" />
        </>
      ) : minimalHome || returningStudent ? (
        <div className="mx-auto w-full max-w-[960px] px-6 pt-[var(--dt-space-xl)] pb-[var(--dt-space-sm)] lg:pr-56">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
            <h1
              id="learning-start-title"
              className="font-serif text-[clamp(26px,3vw,32px)] font-semibold leading-snug text-foreground"
            >
              {t(returningStudent ? "study.homeTitle" : "Start with a book")}
            </h1>
            {needsModelSetup && returningStudent && (
              <button
                type="button"
                onClick={handleReopen}
                className="inline-flex min-h-11 items-center rounded-md text-sm text-muted-foreground hover:text-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                {t("study.connectModel")}
              </button>
            )}
          </div>
          {showReadingHistory && <ContinueLearning resumeOnly />}
        </div>
      ) : (
        <>
          <AmbientAutopilotStrip hideWhenCalm className="mx-auto mt-3 w-full max-w-[960px] px-6" />
          <ContinueLearning
            actionSlot={<QuickPdfDropEntry surface="chat" variant="quiet" />}
          />
        </>
      )}
    </div>
  );
});
