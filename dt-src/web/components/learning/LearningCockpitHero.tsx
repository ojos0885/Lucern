"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { useModules } from "@/hooks/useModules";
import {
  continueCacheKey,
  continueProgressLabel,
  continueResumeHref,
  fetchContinueLearning,
  type ContinueLearningResponse,
} from "@/lib/continue-learning";
import { readClientCache } from "@/lib/client-cache";
import {
  RECOVERY_PRINCIPAL_CHANGED,
  recoveryPrincipal,
} from "@/lib/recovery-principal";
import { subscribeSessionChanges } from "@/lib/session-events";
import {
  learningHistory,
  learningLibrary,
  learningTodos,
  recentLearningActivity,
  type LearningSources,
} from "@/lib/learning-dashboard";
import { LEARNING_HUB } from "@/lib/learning-routes";
import { learningSurface } from "./surfaces";
import { CockpitResumeAttentionCards } from "./CockpitResumeAttentionCards";
import { CockpitSmartNextAction } from "./CockpitSmartNextAction";
import { QuickstartSamplePackCard } from "./QuickstartSamplePackCard";
import {
  fetchClosedLoopStats,
  subscribeClosedLoopUpdates,
  type ClosedLoopStats,
} from "@/lib/closed-loop-api";
import {
  getUnifiedTodayQueue,
  type UnifiedTodayQueue,
} from "@/lib/practice-api";

const subscribeOwner = (listener: () => void) => {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
};
const noOwner = () => null;

export function LearningCockpitHero({
  sources,
  sourcesIncomplete = false,
}: {
  sources: LearningSources;
  sourcesIncomplete?: boolean;
}) {
  const { t } = useTranslation();
  const { learningPolicy } = useAuthStatus();
  const modules = useModules();
  const owner = useSyncExternalStore(subscribeOwner, recoveryPrincipal, noOwner);
  const chatSurfaceAllowed =
    !learningPolicy || learningPolicy.allowedSurfaces.includes("chat");
  const practiceAvailable = chatSurfaceAllowed && modules.available(`${LEARNING_HUB}/practice`);
  const [queueStatus, setQueueStatus] = useState<"loading" | "ready" | "error">("loading");
  const [queueAttempt, setQueueAttempt] = useState(0);
  const [resumeFailed, setResumeFailed] = useState(false);
  const [loopStats, setLoopStats] = useState<ClosedLoopStats | null>(null);
  const [unifiedQueue, setUnifiedQueue] = useState<UnifiedTodayQueue | null>(null);
  const [trackedOwner, setTrackedOwner] = useState(owner);
  const [continuePayload, setContinuePayload] =
    useState<ContinueLearningResponse | null>(() =>
      owner
        ? readClientCache<ContinueLearningResponse>(continueCacheKey(owner)) ??
          null
        : null,
    );
  const [continueResolvedOwner, setContinueResolvedOwner] = useState<string | null>(
    () => (continuePayload ? owner : null),
  );
  const [continueAttempt, setContinueAttempt] = useState(0);

  if (trackedOwner !== owner) {
    setTrackedOwner(owner);
    setQueueStatus("loading");
    setUnifiedQueue(null);
    setLoopStats(null);
    setResumeFailed(false);
    const cached = owner
      ? readClientCache<ContinueLearningResponse>(continueCacheKey(owner)) ?? null
      : null;
    setContinuePayload(cached);
    setContinueResolvedOwner(cached ? owner : null);
  }

  const continueLoading = Boolean(owner && continueResolvedOwner !== owner);

  useEffect(() => {
    if (!owner) return;
    let alive = true;
    void fetchContinueLearning(owner)
      .then((data) => {
        if (!alive || recoveryPrincipal() !== owner) return;
        setResumeFailed(false);
        setContinuePayload(data);
        setContinueResolvedOwner(owner);
      })
      .catch(() => {
        if (alive && recoveryPrincipal() === owner) {
          setResumeFailed(true);
          setContinueResolvedOwner(owner);
        }
      });
    const unsubscribe = subscribeSessionChanges(() =>
      setContinueAttempt((v) => v + 1),
    );
    return () => {
      alive = false;
      unsubscribe();
    };
  }, [owner, continueAttempt]);

  useEffect(() => {
    if (!practiceAvailable) return;
    let newest = 0;
    const loadLoop = () => {
      const request = ++newest;
      setQueueStatus("loading");
      void Promise.allSettled([
        fetchClosedLoopStats(),
        getUnifiedTodayQueue(),
      ]).then(([stats, queue]) => {
        if (request !== newest) return;
        const nextStats = stats.status === "fulfilled" ? stats.value : null;
        const nextQueue = queue.status === "fulfilled" && Number.isFinite(queue.value?.total_due)
          ? queue.value : null;
        setLoopStats(nextStats);
        setUnifiedQueue(nextQueue);
        setQueueStatus(nextStats && nextQueue ? "ready" : "error");
      });
    };
    loadLoop();
    const unsub = subscribeClosedLoopUpdates(loadLoop);
    return () => {
      newest++;
      unsub();
    };
  }, [owner, practiceAvailable, queueAttempt]);

  const libraryItems = learningLibrary(sources);
  const historyItems = learningHistory(sources);
  const fallbackItem =
    recentLearningActivity(sources)[0] ?? libraryItems[0] ?? null;
  const fallbackSurface = fallbackItem ? learningSurface(fallbackItem.kind) : null;

  const b02Resume = continuePayload?.resume ?? null;
  const fallbackResumeCard =
    fallbackItem && fallbackSurface
      ? {
          title: fallbackItem.title,
          href: fallbackItem.href,
          subtitle: t(fallbackSurface.title),
          updatedAt: fallbackItem.updatedAt,
          progress: fallbackItem.progress,
        }
      : null;
  const resumeCard = b02Resume
    ? {
        title: b02Resume.material.title,
        href: continueResumeHref(b02Resume),
        subtitle: continueProgressLabel(b02Resume, t) || t("studio.cockpit.continueTitle"),
        updatedAt: b02Resume.saved_at ?? 0,
        progress:
          b02Resume.saved_at != null && Number.isFinite(b02Resume.material.percentage)
            ? Math.min(1, Math.max(0, b02Resume.material.percentage))
            : undefined,
      }
    : !continueLoading
      ? fallbackResumeCard
      : null;

  const todos = learningTodos(sources);
  const dueKnowledgeCount = todos.reviews.reduce(
    (sum, topic) => sum + topic.reviews.filter((review) => review.due).length,
    0,
  );
  const dueMistakesCount =
    unifiedQueue?.breakdown?.practice ?? loopStats?.due_mistakes_count ?? 0;
  const fallbackAttentionCount =
    dueKnowledgeCount + todos.books.length + dueMistakesCount;
  const attentionCount =
    unifiedQueue && unifiedQueue.total_due > 0
      ? Math.max(unifiedQueue.total_due, fallbackAttentionCount)
      : fallbackAttentionCount;
  const estimatedMinutes = Math.round(attentionCount * 2.5);

  const masteryTotals = sources.mastery.reduce(
    (acc, topic) => {
      if (topic.metadata.status === "active") {
        acc.total += topic.map.counts.total;
        acc.mastered += topic.map.counts.mastered;
      }
      return acc;
    },
    { mastered: 0, total: 0 },
  );
  const masteryRatio =
    masteryTotals.total > 0 ? masteryTotals.mastered / masteryTotals.total : 0;
  const attentionStatus = sourcesIncomplete ? "error" : practiceAvailable ? queueStatus : "ready";
  const showSmartNextAction =
    practiceAvailable && attentionStatus === "ready" && (dueMistakesCount >= 5 || attentionCount >= 6);
  const showQuickstartCard = practiceAvailable && attentionStatus === "ready" &&
    !resumeCard && !resumeFailed && !continueLoading && libraryItems.length === 0 && attentionCount === 0;

  return (
    <section
      aria-label={t("studio.cockpit")}
      className="mb-6 space-y-4"
    >
      {/* Surface Anticipatory Banner ONLY for urgent exam/review pressure */}
      {showSmartNextAction && (
        <CockpitSmartNextAction
          attentionCount={attentionCount}
          dueMistakesCount={dueMistakesCount}
          estimatedMinutes={estimatedMinutes}
          resumeCard={resumeCard ?? fallbackResumeCard}
        />
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <CockpitResumeAttentionCards
          continueLoading={continueLoading}
          resumeCard={resumeCard}
          todos={todos}
          attentionCount={attentionCount}
          estimatedMinutes={estimatedMinutes}
          dueMistakesCount={dueMistakesCount}
          unifiedQueue={unifiedQueue}
          masteryRatio={masteryRatio}
          historyCount={historyItems.length}
          materialCount={libraryItems.length}
          resumeFailed={resumeFailed}
          attentionStatus={attentionStatus}
          sourcesIncomplete={sourcesIncomplete}
          primaryElsewhere={showSmartNextAction || showQuickstartCard}
          onRetry={() => {
            if (resumeFailed) setContinueAttempt(value => value + 1);
            if (queueStatus === "error") setQueueAttempt(value => value + 1);
          }}
        />
      </div>

      {showQuickstartCard && (
        <QuickstartSamplePackCard
          variant="cockpit"
          showPickerWhenEmpty
        />
      )}
    </section>
  );
}
