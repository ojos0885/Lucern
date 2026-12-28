"use client";

import { useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { ArrowRight, BookOpen, MessageSquare, PlayCircle, RotateCcw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { displaySessionTitle } from "@/lib/session-title";
import {
  clearContinueDismissed,
  continueActionLabelKey,
  continueCacheKey,
  continueProgressLabel,
  continueResumeHref,
  fetchContinueLearning,
  isContinueDismissed,
  type ContinueLearningResponse,
} from "@/lib/continue-learning";
import { readClientCache } from "@/lib/client-cache";
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from "@/lib/recovery-principal";
import { subscribeSessionChanges } from "@/lib/session-events";
import { useUnifiedDueCount } from "@/lib/closed-loop-events";
import { useScholarIdentity } from "@/hooks/useScholarIdentity";
import { resolveScholarGreeting } from "@/lib/scholar-greeting";
const StudyResume = dynamic(() => import("@/features/course-study/StudyResume"), { ssr: false });
const CognitiveBandOnboardingStrip = dynamic(
  () =>
    import("@/features/pedagogy/components/CognitiveBandOnboardingStrip").then(
      (m) => m.CognitiveBandOnboardingStrip,
    ),
  { ssr: false },
);
const NetworkWelcome = dynamic(() => import('@/components/settings/NetworkWelcome'));

const subscribeOwner = (listener: () => void) => {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
};
const noOwner = () => null;

/** Textbook and media resume entry driven by B02 continue-learning summary. */
export default function ContinueLearning({
  hideNetworkWelcome = false,
  compact = false,
  actionSlot = null,
  resumeOnly = false,
  hideDuplicatePicker = false,
}: {
  hideNetworkWelcome?: boolean;
  compact?: boolean;
  resumeOnly?: boolean;
  actionSlot?: ReactNode;
  hideDuplicatePicker?: boolean;
} = {}) {
  const owner = useSyncExternalStore(subscribeOwner, recoveryPrincipal, noOwner);
  return (
    <ContinueLearningForOwner
      key={owner ?? 'unresolved'}
      owner={owner}
      hideNetworkWelcome={hideNetworkWelcome}
      compact={compact}
      resumeOnly={resumeOnly}
      actionSlot={actionSlot}
      hideDuplicatePicker={hideDuplicatePicker}
    />
  );
}

function ContinueLearningForOwner({
  owner,
  hideNetworkWelcome,
  compact,
  resumeOnly,
  actionSlot,
  hideDuplicatePicker,
}: {
  owner: string | null;
  hideNetworkWelcome: boolean;
  compact: boolean;
  resumeOnly: boolean;
  actionSlot?: ReactNode;
  hideDuplicatePicker: boolean;
}) {
  const { t } = useTranslation();
  const { preferredName } = useScholarIdentity();
  const unifiedDueCount = useUnifiedDueCount();
  const startHeadline = resolveScholarGreeting(preferredName, t) ?? t("Start with a book");
  const [payload, setPayload] = useState<ContinueLearningResponse | null>(() =>
    owner ? readClientCache<ContinueLearningResponse>(continueCacheKey(owner)) ?? null : null,
  );
  const [status, setStatus] = useState<"loading" | "ready" | "error">(() => payload ? 'ready' : 'loading');
  const [attempt, setAttempt] = useState(0);
  const [hidden, setHidden] = useState(() => payload ? isContinueDismissed(payload) : false);
  const [bandStripDismissed, setBandStripDismissed] = useState(false);
  useEffect(() => {
    if (!owner) return;
    let alive = true;
    void fetchContinueLearning(owner)
      .then(data => {
        if (!alive || recoveryPrincipal() !== owner) return;
        setPayload(data); setHidden(isContinueDismissed(data)); setStatus("ready");
      })
      .catch(() => { if (alive) setStatus("error"); });
    const unsubscribe = subscribeSessionChanges(() => setAttempt(value => value + 1));
    return () => { alive = false; unsubscribe(); };
  }, [attempt, owner]);

  const resume = payload?.resume;
  const session = payload?.session;
  const bookHref = resume ? continueResumeHref(resume) : "/learning/reading/materials";
  const progressText = resume ? continueProgressLabel(resume, t) : "";
  const actionLabelKey = resume ? continueActionLabelKey(resume) : "Start learning";
  const linkClass = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]";
  // Secondary routes read as quiet text actions under the headline so the
  // composer below stays the one obvious place to start.
  const quietClass = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13.5px] font-medium transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]";
  const hasResume = Boolean(resume && !hidden);
  const showCognitiveStrip = Boolean(
    !compact &&
      !hideDuplicatePicker &&
      payload?.cognitive_profile &&
      payload.cognitive_profile.initialized === false &&
      !bandStripDismissed,
  );
  const showCompactStatusBox =
    status === "error" || hidden || Boolean(resume) || Boolean(session) || !hideNetworkWelcome;

  if (resumeOnly) {
    const progress = resume?.progress;
    const isSavedPage =
      progress?.kind === "page"
        ? Number.isSafeInteger(progress.page) && progress.page > 0
        : progress === undefined &&
            resume?.saved_at != null &&
            (!resume.material.render_mode || resume.material.render_mode === "pdf") &&
            Number.isSafeInteger(resume.material.page) &&
            resume.material.page > 0;
    const isSavedTime = progress?.kind === "time" && resume?.saved_at != null;
    const isSavedUnit = progress?.kind === "unit" && Number.isSafeInteger(progress.locator) && progress.locator > 0;
    const hasSavedMaterial =
      Boolean(resume?.workspace_id && resume.material.material_id && !hidden && status === "ready") &&
      (isSavedPage || isSavedTime || isSavedUnit);
    const pageNumber =
      progress?.kind === "page" ? progress.page : (resume?.material.page ?? 0);
    const ResumeIcon = isSavedTime ? PlayCircle : BookOpen;
    const resumeDetail = isSavedPage
      ? t("Page {{page}}", { page: pageNumber })
      : progressText;

    const primaryResume = hasSavedMaterial && resume ? (
      <Link
        className="inline-flex min-h-11 max-w-full items-center gap-2 text-sm text-primary hover:underline pointer-coarse:min-h-11"
        href={bookHref}
        data-resume-reading=""
      >
        <ResumeIcon size={15} aria-hidden="true" className="shrink-0" />
        <span className="min-w-0 truncate">
          {t("home.continueBook", { title: resume.material.title })}
        </span>
        {resumeDetail ? <span className="shrink-0 tabular-nums">{resumeDetail}</span> : null}
      </Link>
    ) : !hidden && status === "ready" && session?.session_id ? (
      <Link
        className="inline-flex min-h-11 max-w-full items-center gap-2 text-sm text-primary hover:underline pointer-coarse:min-h-11"
        href={`/chat/${encodeURIComponent(session.session_id)}`}
        data-resume-session=""
      >
        <MessageSquare size={15} aria-hidden="true" className="shrink-0" />
        <span className="min-w-0 truncate">{displaySessionTitle(session.title, t("Continue conversation"))}</span>
        <span className="shrink-0 text-xs text-[var(--muted-foreground)]">{t("Continue conversation")}</span>
      </Link>
    ) : null;

    const dueChip = unifiedDueCount > 0 ? (
      <Link
        href="/learning/practice"
        data-testid="home-resume-due-chip"
        className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-3 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
      >
        <RotateCcw size={12.5} aria-hidden="true" />
        <span className="tabular-nums">
          {t("home.dueReviewChip", {
            count: unifiedDueCount,
            defaultValue: "{{count}} due today",
          })}
        </span>
        <ArrowRight size={12} aria-hidden="true" />
      </Link>
    ) : null;

    const studyOrFallback = owner ? (
      <StudyResume fallback={primaryResume} newerThan={resume?.saved_at ?? 0} />
    ) : (
      primaryResume
    );

    if (!dueChip) return studyOrFallback;
    return (
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1.5">
        {studyOrFallback}
        {dueChip}
      </div>
    );
  }
  if (compact) {
    return (
      <section aria-labelledby="learning-start-title" className="dt-learning-start mx-auto w-full max-w-[960px] px-6 pb-1 pt-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 id="learning-start-title" className="font-serif text-[22px] font-semibold leading-tight tracking-[-0.02em] text-[var(--foreground)]">{startHeadline}</h1>
          <div className="flex flex-wrap items-center gap-1 text-[var(--muted-foreground)]">
            {!hideDuplicatePicker ? actionSlot : null}
            <Link
              data-testid="continue-learning-review-link"
              href="/learning/practice"
              className="inline-flex min-h-8 items-center justify-center gap-1.5 rounded-lg px-2 py-1 text-[13px] font-medium transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <RotateCcw size={14} aria-hidden="true" />
              {t("Today's review")}
            </Link>
            {!hideDuplicatePicker ? (
              <Link data-liquid-control="button" href="/learning/reading/materials" className="inline-flex min-h-8 items-center justify-center gap-1.5 rounded-lg px-2 py-1 text-[13px] font-medium transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]">
                <BookOpen size={15} aria-hidden="true" />{t("Choose a textbook")}
              </Link>
            ) : null}
          </div>
        </div>
        {owner && <StudyResume />}
        {showCompactStatusBox && status !== "loading" ? (
          <div className="mt-1.5 flex flex-col justify-center rounded-xl bg-[var(--secondary)] px-3.5 py-2">
            {status === "error" ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p role="status" className="text-xs text-[var(--muted-foreground)]">{t("Your last task could not be loaded. You can still choose a textbook.")}</p>
                <button type="button" className={`${linkClass} text-[var(--primary)] hover:bg-[var(--muted)]`} onClick={() => { setStatus("loading"); setAttempt(value => value + 1); }}>{t("Retry")}</button>
              </div>
            ) : hidden ? (
              <button type="button" className={`${linkClass} text-[var(--primary)] hover:bg-[var(--muted)]`} onClick={() => { clearContinueDismissed(); setHidden(false); }}>{t("Show my last learning task")}</button>
            ) : resume ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 flex-1 basis-48">
                  <h2 className="truncate text-xs font-semibold leading-5 text-[var(--foreground)]">{resume.material.title}</h2>
                  {progressText ? (
                    <p className="text-xs tabular-nums text-[var(--muted-foreground)]">{progressText}</p>
                  ) : null}
                </div>
                <div className="flex flex-wrap gap-2">
                  {session ? <Link className={`${linkClass} text-[var(--foreground)] hover:bg-[var(--muted)]`} href={`/chat/${encodeURIComponent(session.session_id)}`}>{t("Continue conversation")}</Link> : null}
                  <Link href={bookHref} className={`${linkClass} border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]`}>{t(actionLabelKey)}<ArrowRight size={15} aria-hidden="true" /></Link>
                </div>
              </div>
            ) : session ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 flex-1 truncate text-xs text-[var(--foreground)]">{displaySessionTitle(session.title, t("Continue conversation"))}</span>
                <Link className={`${linkClass} text-[var(--primary)] hover:bg-[var(--muted)]`} href={`/chat/${encodeURIComponent(session.session_id)}`}>{t("Continue conversation")}<ArrowRight size={15} aria-hidden="true" /></Link>
              </div>
            ) : (
              <NetworkWelcome fallback={t("No saved learning task yet. Choose a textbook to begin.")} />
            )}
          </div>
        ) : null}
      </section>
    );
  }

  return (
    <section aria-labelledby="learning-start-title" className="dt-learning-start mx-auto w-full max-w-[960px] px-6 pb-3 pt-6">
      <div className="flex flex-col items-center text-center">
        <h1 id="learning-start-title" className="font-serif text-[clamp(28px,3.2vw,36px)] font-semibold leading-[1.15] tracking-[-0.025em] text-[var(--foreground)]">{startHeadline}</h1>
        <p className="mt-2 max-w-[46ch] text-sm leading-6 text-[var(--muted-foreground)]">{t("Continue a saved lesson, open a textbook, or ask below.")}</p>
        <div className="mt-2.5 flex flex-wrap items-center justify-center gap-1 text-[var(--muted-foreground)]">
          {!hideDuplicatePicker ? actionSlot : null}
          <Link
            data-testid="continue-learning-review-link"
            href="/learning/practice"
            className={`${quietClass} hover:text-[var(--foreground)]`}
          >
            <RotateCcw size={15} aria-hidden="true" />
            {t("Today's review")}
          </Link>
          {!hideDuplicatePicker ? (
            <Link data-liquid-control="button" href="/learning/reading/materials" className={`${quietClass} ${hasResume ? "hover:text-[var(--foreground)]" : "text-[var(--primary)]"}`}>
              <BookOpen size={16} aria-hidden="true" />{t("Choose a textbook")}
            </Link>
          ) : null}
        </div>
      </div>
      {showCognitiveStrip ? (
        <div className="mt-5">
          <CognitiveBandOnboardingStrip
            compact
            initialSummary={payload?.cognitive_profile}
            collapseOnComplete
            onComplete={() => setBandStripDismissed(true)}
          />
        </div>
      ) : null}
      <div className="mt-5 flex min-h-[72px] flex-col justify-center rounded-2xl bg-[var(--secondary)] px-5 py-3.5">
        {status === "loading" ? (
          <p role="status" className="text-sm text-[var(--muted-foreground)]">{t("Loading your last learning task…")}</p>
        ) : status === "error" ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="text-sm text-[var(--muted-foreground)]">{t("Your last task could not be loaded. You can still choose a textbook.")}</p>
            <button type="button" className={`${linkClass} text-[var(--primary)] hover:bg-[var(--muted)]`} onClick={() => { setStatus("loading"); setAttempt(value => value + 1); }}>{t("Retry")}</button>
          </div>
        ) : hidden ? (
          <button type="button" className={`${linkClass} text-[var(--primary)] hover:bg-[var(--muted)]`} onClick={() => { clearContinueDismissed(); setHidden(false); }}>{t("Show my last learning task")}</button>
        ) : resume ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0 flex-1 basis-48">
              <h2 className="break-words text-sm font-semibold leading-5 text-[var(--foreground)]">{resume.material.title}</h2>
              {progressText ? (
                <p className="mt-0.5 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">{progressText}</p>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-2">
              {session ? <Link className={`${linkClass} text-[var(--foreground)] hover:bg-[var(--muted)]`} href={`/chat/${encodeURIComponent(session.session_id)}`}>{t("Continue conversation")}</Link> : null}
              <Link href={bookHref} className={`${linkClass} bg-[var(--primary)] text-[var(--primary-foreground)] hover:brightness-95`}>{t(actionLabelKey)}<ArrowRight size={15} aria-hidden="true" /></Link>
            </div>
          </div>
        ) : session ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="min-w-0 flex-1 break-words text-sm text-[var(--foreground)]">{displaySessionTitle(session.title, t("Continue conversation"))}</span>
            <Link className={`${linkClass} text-[var(--primary)] hover:bg-[var(--muted)]`} href={`/chat/${encodeURIComponent(session.session_id)}`}>{t("Continue conversation")}<ArrowRight size={15} aria-hidden="true" /></Link>
          </div>
        ) : hideNetworkWelcome ? (
          <p className="text-sm text-[var(--muted-foreground)]">
            {t("No saved learning task yet. Choose a textbook to begin.")}
          </p>
        ) : <NetworkWelcome fallback={t("No saved learning task yet. Choose a textbook to begin.")} />}
      </div>
    </section>
  );
}
