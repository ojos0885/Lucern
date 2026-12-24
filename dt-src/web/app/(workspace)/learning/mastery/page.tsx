"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  BookOpen,
  Compass,
  Download,
  FileUp,
  Loader2,
  Package,
  Pencil,
  Play,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  CourseScopeChip,
  useCourseScope,
} from "@/components/courses/CourseScope";
import {
  SUBJECT_COVER_TOKEN_MAP,
  SubjectCoverSvg,
} from "@/components/courses/SubjectCoverSvg";
import {
  LearningEmptyState,
  LearningErrorState,
  LearningShell,
  LearningSkeleton,
} from "@/components/learning/LearningShell";
import { useCreateRequest, requestedLearningCreation } from "@/components/learning/create-request";
import { topicDisplayName } from "@/components/space/learning/format";
import {
  STEM_ATLAS_SUBJECTS,
  findStemAtlasSubject,
} from "@/features/pedagogy/data/stem-atlas-catalog";
import { useAtlasPackInstaller } from "@/features/pedagogy/hooks/useAtlasPackInstaller";
import { setSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import {
  fetchAtlasPackCatalog,
  formatPackSizeMb,
  isAtlasPackTaskTerminal,
  type AtlasPackCatalogItem,
  type AtlasPackCatalogResponse,
} from "@/features/pedagogy/transport/atlas-packs-api";
import { notify } from "@/lib/notifications";
import { type MasteryTopic } from "@/lib/learning-api";
import {
  learningLibrary,
  libraryItemKey,
  readCachedLearningLibrary,
} from "@/lib/learning-library";
import {
  MASTERY_OPENING_SCOPE,
  masteryOpeningMessage,
  masterySessionRoute,
} from "@/lib/mastery-mode";
import { LEARNING_HUB, masteryTopicRoute } from "@/lib/learning-routes";
import { setPendingLLMSelection } from "@/lib/pending-llm-selection";
import { setPendingPrompt } from "@/lib/pending-prompt";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";

const OneStopCourseBootstrapModal = dynamic(
  () =>
    import("@/components/learning/OneStopCourseBootstrapModal").then(
      (mod) => mod.OneStopCourseBootstrapModal,
    ),
  { ssr: false },
);

const CreateTopicWizard = dynamic(
  () =>
    import("@/components/space/learning/CreateTopicWizard").then(
      (mod) => mod.CreateTopicWizard,
    ),
  { ssr: false },
);

const QuickIntakeCard = dynamic(
  () =>
    import("@/features/pedagogy/components/QuickIntakeCard").then(
      (mod) => mod.QuickIntakeCard,
    ),
  { ssr: false },
);

const AtlasPackManagerDrawer = dynamic(
  () =>
    import("@/features/pedagogy/components/AtlasPackManagerDrawer").then(
      (mod) => mod.AtlasPackManagerDrawer,
    ),
  { ssr: false },
);

const StudyResume = dynamic(() => import("@/features/course-study/StudyResume"), { ssr: false });
const LazyCoursesShelf = dynamic(() => import("@/components/courses/CoursesShelf"), { ssr: false });
type CourseHubFilter = "all" | "active" | "standard" | "custom" | "courses";

function choosePrimaryAtlasTopic(a: MasteryTopic, b: MasteryTopic): MasteryTopic {
  const aProgress = (a.map?.counts?.mastered ?? 0) > 0 || a.session_count > 0 ? 1 : 0;
  const bProgress = (b.map?.counts?.mastered ?? 0) > 0 || b.session_count > 0 ? 1 : 0;
  if (aProgress !== bProgress) return aProgress > bProgress ? a : b;
  const aTotal = a.map?.counts?.total ?? 0;
  const bTotal = b.map?.counts?.total ?? 0;
  if (aTotal !== bTotal) return aTotal > bTotal ? a : b;
  return (a.updated_at ?? 0) >= (b.updated_at ?? 0) ? a : b;
}

function deduplicateByAtlasSubject(list: MasteryTopic[]): MasteryTopic[] {
  const bySubject = new Map<string, MasteryTopic>();
  const custom: MasteryTopic[] = [];
  for (const topic of list) {
    const sid = (topic.atlas_subject_id || "").trim();
    if (!sid) {
      custom.push(topic);
      continue;
    }
    const existing = bySubject.get(sid);
    bySubject.set(sid, existing ? choosePrimaryAtlasTopic(existing, topic) : topic);
  }
  const seen = new Set<string>();
  const result: MasteryTopic[] = [];
  for (const topic of list) {
    const sid = (topic.atlas_subject_id || "").trim();
    if (!sid) {
      result.push(topic);
      continue;
    }
    if (!seen.has(sid)) {
      seen.add(sid);
      const winner = bySubject.get(sid);
      if (winner) result.push(winner);
    }
  }
  return result.length > 0 ? result : custom;
}

function hasStudyProgress(topic: MasteryTopic) {
  return topic.session_count > 0 || (topic.map?.counts?.mastered ?? 0) > 0 ||
    (topic.map?.counts?.learning ?? 0) > 0;
}

function MasteryPathRoute() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { t, i18n } = useTranslation();
  const isZh = String(i18n?.language ?? "zh").toLowerCase().startsWith("zh");

  const cachedLibrary = readCachedLearningLibrary<MasteryTopic>("mastery");
  const [topics, setTopics] = useState<MasteryTopic[]>(
    () => cachedLibrary?.items ?? [],
  );
  const [loading, setLoading] = useState(() => !cachedLibrary);
  const [error, setError] = useState<string | null>(null);

  const requestedSubject = searchParams.get("subject");
  const requestedView = searchParams.get("view");
  const [filter, setFilter] = useState<CourseHubFilter>(() =>
    requestedView === "courses" ? "courses" : requestedSubject ? "standard" : "all",
  );
  const prevRequestedViewRef = useRef<string | null>(requestedView);
  useEffect(() => {
    const prev = prevRequestedViewRef.current;
    prevRequestedViewRef.current = requestedView;
    if (requestedView === "courses") {
      setFilter("courses");
    } else if (prev === "courses" && !requestedView) {
      setFilter(requestedSubject ? "standard" : "all");
    }
  }, [requestedView, requestedSubject]);
  const selectFilter = useCallback(
    (next: CourseHubFilter) => {
      setFilter(next);
      if (typeof window === "undefined") return;
      const url = new URL(window.location.href);
      const currentView = url.searchParams.get("view");
      if (next === "courses" && currentView !== "courses") {
        url.searchParams.set("view", "courses");
        window.history.replaceState(
          window.history.state,
          "",
          `${url.pathname}${url.search}${url.hash}`,
        );
      } else if (next !== "courses" && currentView === "courses") {
        url.searchParams.delete("view");
        window.history.replaceState(
          window.history.state,
          "",
          `${url.pathname}${url.search}${url.hash}`,
        );
      }
    },
    [],
  );
  const [bootstrapOpen, setBootstrapOpen] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(requestedLearningCreation);
  const [packDrawerOpen, setPackDrawerOpen] = useState(false);
  const [packCatalog, setPackCatalog] = useState<AtlasPackCatalogResponse | null>(
    null,
  );
  const [packCatalogRefreshing, setPackCatalogRefreshing] = useState(true);
  const catalogRequestId = useRef(0);
  const [dismissedIntakePathIds, setDismissedIntakePathIds] = useState<
    Record<string, boolean>
  >({});
  const wizardTriggerRef = useRef<HTMLElement | null>(null);
  const filterGroupRef = useRef<HTMLDivElement>(null);

  useCreateRequest(() => setWizardOpen(true));
  const scope = useCourseScope();

  const loadTopics = useCallback(async () => {
    setError(null);
    try {
      const result = await learningLibrary<MasteryTopic>("mastery");
      setTopics(result.items);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : t("The atlas could not be loaded."),
      );
    } finally {
      setLoading(false);
    }
  }, [t]);

  const loadPackCatalog = useCallback(async (forceRefresh = false) => {
    const requestId = ++catalogRequestId.current;
    setPackCatalogRefreshing(true);
    try {
      const data = await fetchAtlasPackCatalog(forceRefresh);
      if (catalogRequestId.current === requestId) setPackCatalog(data);
    } catch {
      // Keep the last known installation state. A first-load failure is retriable.
    } finally {
      if (catalogRequestId.current === requestId) setPackCatalogRefreshing(false);
    }
  }, []);

  const { tasksBySubject, startInstall, cancelInstall, trackActiveTask } =
    useAtlasPackInstaller({
      onTaskTerminal: (task) => {
        if (task.status === "completed") {
          const subjectMeta = findStemAtlasSubject(task.subject_id);
          const label = subjectMeta
            ? isZh
              ? subjectMeta.nameZh
              : subjectMeta.nameEn
            : task.subject_id;
          notify(t("atlasPacks.installSuccess", { subject: label }), {
            tone: "success",
          });
          if (subjectMeta) {
            setSubjectFocusScope(subjectMeta.subjectId);
          }
          void loadPackCatalog(false);
          void loadTopics();
        } else if (task.status === "failed") {
          const subjectMeta = findStemAtlasSubject(task.subject_id);
          const label = subjectMeta
            ? isZh
              ? subjectMeta.nameZh
              : subjectMeta.nameEn
            : task.subject_id;
          notify(
            t("atlasPacks.installFailed", {
              subject: label,
              reason: task.error_message || t("atlasPacks.stage.failed"),
            }),
            { tone: "error" },
          );
        }
      },
    });

  useEffect(() => {
    void loadTopics();
    void loadPackCatalog(false);
  }, [loadPackCatalog, loadTopics]);

  useEffect(() => {
    const normalized = (requestedSubject ?? "").trim();
    if (normalized && findStemAtlasSubject(normalized)) {
      setSubjectFocusScope(normalized);
    }
  }, [requestedSubject]);

  useEffect(() => {
    if (!packCatalog?.packs) return;
    for (const pack of packCatalog.packs) {
      if (pack.active_task) {
        trackActiveTask(pack.subject_id, pack.active_task);
      }
    }
  }, [packCatalog, trackActiveTask]);

  const packBySubjectId = useMemo(() => {
    const map = new Map<string, AtlasPackCatalogItem>();
    for (const pack of packCatalog?.packs ?? []) {
      map.set(pack.subject_id, pack);
    }
    return map;
  }, [packCatalog]);

  const scopedTopics = useMemo(() => {
    const active = topics.filter(
      (topic) => !topic.metadata?.status || topic.metadata.status === "active",
    );
    const filtered = !scope
      ? active
      : (() => {
          const allowed = new Set(scope.refIds("mastery_path"));
          return active.filter(
            (topic) =>
              allowed.has(topic.path_id) &&
              (topic.content_workspace_id ?? "") === activeWorkspaceId(),
          );
        })();
    return deduplicateByAtlasSubject(filtered);
  }, [scope, topics]);

  const filteredTopics = useMemo(() => {
    if (filter === "active") {
      return scopedTopics.filter(hasStudyProgress);
    }
    if (filter === "standard") {
      return scopedTopics.filter((topic) => Boolean(topic.atlas_subject_id));
    }
    if (filter === "custom") {
      return scopedTopics.filter((topic) => !topic.atlas_subject_id);
    }
    return scopedTopics;
  }, [filter, scopedTopics]);

  const activeSubjectIds = useMemo(
    () =>
      new Set(
        scopedTopics
          .map((topic) => topic.atlas_subject_id)
          .filter((id): id is string => Boolean(id)),
      ),
    [scopedTopics],
  );

  const catalogSubjects = useMemo(() => {
    if (filter !== "all" && filter !== "standard") return [];
    const items = STEM_ATLAS_SUBJECTS.filter(
      (subj) => !activeSubjectIds.has(subj.subjectId),
    );
    if (requestedSubject) {
      return [...items].sort((a, b) =>
        a.subjectId === requestedSubject
          ? -1
          : b.subjectId === requestedSubject
            ? 1
            : 0,
      );
    }
    return items;
  }, [activeSubjectIds, filter, requestedSubject]);

  const intakeCandidate = useMemo(() => {
    return scopedTopics.find((topic) => {
      if (dismissedIntakePathIds[topic.path_id]) return false;
      if (topic.placement_completed) return false;
      const kps = (topic.map?.modules ?? []).flatMap(
        (m) => m.knowledge_points ?? [],
      );
      return kps.length > 0 && (topic.map?.counts?.mastered ?? 0) === 0;
    });
  }, [dismissedIntakePathIds, scopedTopics]);

  const intakeKcs = useMemo(() => {
    if (!intakeCandidate) return [];
    return (intakeCandidate.map?.modules ?? [])
      .flatMap((m) => m.knowledge_points ?? [])
      .slice(0, 8)
      .map((kp) => ({ id: kp.id, name: kp.name }));
  }, [intakeCandidate]);

  const studying = filteredTopics.filter(hasStudyProgress);
  const optional = filteredTopics.filter(topic => !hasStudyProgress(topic));
  const lastActivity = (item: MasteryTopic) => Math.max(
    item.updated_at ?? 0, item.metadata?.updated_at ?? 0, item.metadata?.created_at ?? 0,
  );
  studying.sort((a, b) => lastActivity(b) - lastActivity(a));
  const primaryCourse = studying[0];

  const filters: Array<{ id: CourseHubFilter; label: string }> = [
    {
      id: "all",
      label: t("b2b.courseHub.filterAll", { defaultValue: "全部课程" }),
    },
    {
      id: "active",
      label: t("b2b.courseHub.filterActive", { defaultValue: "进行中" }),
    },
    {
      id: "standard",
      label: t("b2b.courseHub.filterStandard", {
        defaultValue: "10 科标准体系",
      }),
    },
    {
      id: "custom",
      label: t("b2b.courseHub.filterCustom", { defaultValue: "自传教材课" }),
    },
    {
      id: "courses",
      label: t("My courses"),
    },
  ];

  const renderTopic = (topic: MasteryTopic) => {
    const displayName = topicDisplayName(topic, t);
    const atlasSubject = findStemAtlasSubject(topic.atlas_subject_id);
    const rawTotal = topic.map?.counts?.total ?? 0;
    const total = atlasSubject
      ? Math.max(rawTotal, atlasSubject.kcCount)
      : rawTotal;
    const mastered = topic.map?.counts?.mastered ?? 0;
    const isZeroProgress = !hasStudyProgress(topic);
    const isPrimaryCourse = topic === primaryCourse;
    const synopsis = topic.metadata?.description || topic.metadata?.goal ||
      (atlasSubject && (isZh ? atlasSubject.previewZh : atlasSubject.previewEn)) ||
      topic.map?.modules?.slice(0, 2).map(module => module.name).filter(Boolean).join(" · ");
    const pct =
      total > 0 ? Math.min(100, Math.round((mastered / total) * 100)) : 0;
    const coverId = topic.atlas_subject_id || "general";
    const palette =
      SUBJECT_COVER_TOKEN_MAP[
        (coverId in SUBJECT_COVER_TOKEN_MAP
          ? coverId
          : "general") as keyof typeof SUBJECT_COVER_TOKEN_MAP
      ];

    return (
      <article
        key={libraryItemKey(topic, topic.path_id)}
        data-testid={`course-hub-card-${topic.path_id}`}
        className="flex flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--card)]"
      >
        <div
          className="h-28 w-full overflow-hidden border-b border-[var(--border)]"
          style={{ backgroundColor: palette.wash }}
        >
          <SubjectCoverSvg
            subjectId={coverId}
            title={displayName}
            className="h-full w-full object-cover"
          />
        </div>
        <div className="flex flex-1 flex-col p-4">
          <h3 className="font-serif text-[16px] font-semibold leading-snug text-[var(--foreground)]">
            {displayName}
          </h3>
          {synopsis ? (
            <p className="mt-1 line-clamp-2 text-[12.5px] leading-[1.45] text-[var(--muted-foreground)]">
              {synopsis}
            </p>
          ) : null}

          {isZeroProgress || !total ? (
            <p className="mt-3 text-xs text-muted-foreground">
              {total > 0 ? `${total} ${t("knowledge points")}` : t("learning.courseIntro")}
            </p>
          ) : <div className="mt-3">
            <div className="flex items-center justify-between text-[12px] tabular-nums text-[var(--muted-foreground)]">
              <span>
                {mastered}/{total} {t("knowledge points")}
              </span>
              <span>{pct}%</span>
            </div>
            <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
              <div
                className="h-full rounded-full bg-[var(--primary)]"
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>}

          <div className="mt-auto flex flex-wrap items-center gap-2 pt-4">
            {(() => {
              const sid = topic.atlas_subject_id || "";
              const packInfo = sid ? packBySubjectId.get(sid) : undefined;
              const topicTask = sid
                ? (tasksBySubject[sid] ?? packInfo?.active_task ?? null)
                : null;
              const topicInFlight = Boolean(
                topicTask && !isAtlasPackTaskTerminal(topicTask.status),
              );
              const needsRedownload = Boolean(packInfo && !packInfo.installed);
              const topicPct = Math.min(
                100,
                Math.max(0, Math.round(topicTask?.progress_pct ?? 0)),
              );
              if (topicInFlight && topicTask && sid) {
                return (
                  <div
                    data-testid={`course-hub-topic-pack-progress-${topic.path_id}`}
                    className="w-full space-y-1.5"
                  >
                    <div className="flex items-center justify-between text-[12px] tabular-nums text-[var(--muted-foreground)]">
                      <span className="inline-flex items-center gap-1.5">
                        <Loader2
                          size={12}
                          aria-hidden="true"
                          className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                        />
                        <span>
                          {topicTask.status === "downloading"
                            ? topicPct === 0 && (topicTask.downloaded_bytes ?? 0) <= 0
                              ? t("atlasPacks.stage.connecting")
                              : t("atlasPacks.stage.downloading", { pct: topicPct })
                            : t(`atlasPacks.stage.${topicTask.status}`)}
                        </span>
                      </span>
                      <button
                        type="button"
                        onClick={() => void cancelInstall(sid, topicTask.task_id)}
                        className="text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      >
                        {t("atlasPacks.cancelBtn")}
                      </button>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                      {topicTask.status === "queued" ||
                      (topicTask.status === "downloading" &&
                        topicPct === 0 &&
                        (topicTask.downloaded_bytes ?? 0) <= 0) ? (
                        <div className="h-full w-1/3 animate-pulse rounded-full bg-[var(--primary)] opacity-70 motion-reduce:animate-none" />
                      ) : (
                        <div
                          className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-150"
                          style={{ width: `${Math.max(4, topicPct)}%` }}
                        />
                      )}
                    </div>
                  </div>
                );
              }
              if (needsRedownload && packInfo && sid) {
                return (
                  <button
                    type="button"
                    data-testid={`course-hub-redownload-pack-${topic.path_id}`}
                    disabled={packInfo.compatible === false}
                    onClick={() => {
                      void startInstall(sid).catch((err) => {
                        notify(
                          t("atlasPacks.installFailed", {
                            subject: displayName,
                            reason:
                              err instanceof Error
                                ? err.message
                                : t("atlasPacks.stage.failed"),
                          }),
                          { tone: "error" },
                        );
                      });
                    }}
                    className="inline-flex min-h-9 w-full items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                  >
                    <Download size={13} aria-hidden="true" />
                    <span>
                      {t("atlasPacks.redownloadToResumeBtn", {
                        size: formatPackSizeMb(packInfo.size_bytes),
                      })}
                    </span>
                  </button>
                );
              }
              return (
                <>
                  <Link
                    href={masteryTopicRoute(
                      topic.path_id,
                      topic.content_workspace_id,
                    )}
                    data-testid={`course-hub-lesson-${topic.path_id}`}
                    data-primary-course={isPrimaryCourse ? "true" : undefined}
                    className={`inline-flex min-h-9 flex-1 items-center justify-center gap-1.5 rounded-xl px-3 py-1.5 text-[12.5px] font-medium ${
                      isPrimaryCourse
                        ? "bg-[var(--primary)] text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                        : "border border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                    }`}
                  >
                    <Play size={13} aria-hidden="true" />
                    <span>
                      {isZeroProgress
                        ? t("v1_1_polish_a.trackC.startWhiteboardLesson", {
                            defaultValue: "开始白板课",
                          })
                        : t("b2b.courseHub.continueLesson", {
                            defaultValue: "继续白板课",
                          })}
                    </span>
                  </Link>
                  <Link
                    href={masterySessionRoute(
                      topic.path_id,
                      "review",
                      "",
                      topic.content_workspace_id,
                    )}
                    data-testid={`course-hub-practice-${topic.path_id}`}
                    className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <Pencil size={13} aria-hidden="true" />
                    <span>
                      {t("b2b.courseHub.startPractice", {
                        defaultValue: "闯关练习",
                      })}
                    </span>
                  </Link>
                </>
              );
            })()}
          </div>
        </div>
      </article>
    );
  };

  const hasCards = filteredTopics.length > 0 || catalogSubjects.length > 0;

  return (
    <>
      <LearningShell
        className="mastery-shell"
        scopeChip={scope ? <CourseScopeChip scope={scope} /> : null}
        title={t("b2b.courseHub.title", { defaultValue: "我的课程中心" })}
        subtitle={t(
          "Work through each topic's knowledge points, then pick up any session where you left off.",
        )}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="course-hub-manage-packs-btn"
              onClick={() => setPackDrawerOpen(true)}
              className="relative inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <Package size={15} aria-hidden="true" />
              <span>{t("atlasPacks.manageBtn")}</span>
              {(packCatalog?.update_available_count ?? 0) > 0 ? (
                <span
                  data-testid="course-hub-packs-update-badge"
                  className="inline-flex min-w-5 items-center justify-center rounded-full bg-[var(--primary)] px-1.5 text-xs font-semibold tabular-nums text-[var(--primary-foreground)]"
                >
                  {packCatalog?.update_available_count}
                </span>
              ) : null}
            </button>
            <button
              type="button"
              data-testid="course-hub-import-pdf-btn"
              data-liquid-control="primary"
              onClick={() => setBootstrapOpen(true)}
              className="inline-flex min-h-9 shrink-0 items-center justify-center gap-2 rounded-xl bg-[var(--primary)] px-4 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <FileUp size={15} aria-hidden="true" />
              <span>
                {t("b2b.courseHub.importPdf", {
                  defaultValue: "+ 导入 PDF 定制课",
                })}
              </span>
            </button>
          </div>
        }
      >
        <StudyResume exam />
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <div
            ref={filterGroupRef}
            role="radiogroup"
            aria-label={t("b2b.courseHub.title", {
              defaultValue: "我的课程中心",
            })}
            className="lk-seg inline-flex flex-wrap items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-1"
          >
            {filters.map((item, idx) => {
              const checked = filter === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="radio"
                  data-liquid-control="tab"
                  data-testid={`course-hub-filter-${item.id}`}
                  aria-checked={checked}
                  tabIndex={checked ? 0 : -1}
                  onClick={() => selectFilter(item.id)}
                  onKeyDown={(event) => {
                    if (
                      !["ArrowLeft", "ArrowRight", "Home", "End"].includes(
                        event.key,
                      )
                    ) {
                      return;
                    }
                    event.preventDefault();
                    const nextIdx =
                      event.key === "Home"
                        ? 0
                        : event.key === "End"
                          ? filters.length - 1
                          : event.key === "ArrowRight"
                            ? (idx + 1) % filters.length
                            : (idx - 1 + filters.length) % filters.length;
                    const nextFilter = filters[nextIdx].id;
                    selectFilter(nextFilter);
                    filterGroupRef.current
                      ?.querySelector<HTMLButtonElement>(
                        `[data-testid="course-hub-filter-${nextFilter}"]`,
                      )
                      ?.focus();
                  }}
                  className={`inline-flex min-h-8 items-center rounded-lg px-3 py-1 text-[13px] font-medium transition-colors ${
                    checked
                      ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs ring-1 ring-[var(--border)]"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>

        {filter === "courses" ? (
          <div className="mt-6" data-testid="course-hub-study-courses">
            <LazyCoursesShelf embedded />
          </div>
        ) : (
        <>
        {intakeCandidate && intakeKcs.length > 0 ? (
          <QuickIntakeCard
            className="mt-5"
            pathId={intakeCandidate.path_id}
            courseTitle={topicDisplayName(intakeCandidate, t)}
            subjectId={intakeCandidate.atlas_subject_id ?? undefined}
            workspaceId={intakeCandidate.content_workspace_id}
            knowledgePoints={intakeKcs}
            onCompleted={() => {
              void loadTopics();
            }}
            onSkip={() => {
              setDismissedIntakePathIds((prev) => ({
                ...prev,
                [intakeCandidate.path_id]: true,
              }));
            }}
          />
        ) : null}

        {(packCatalog?.missing_restored_subjects?.length ?? 0) > 0 ? (
          <div
            role="status"
            data-testid="course-hub-restored-missing-banner"
            className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border)] bg-secondary/60 px-4 py-3"
          >
            <div className="space-y-0.5">
              <p className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("atlasPacks.restoredMissingBannerTitle", {
                  count: packCatalog?.missing_restored_subjects?.length ?? 0,
                })}
              </p>
              <p className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("atlasPacks.restoredMissingBannerDesc")}
              </p>
            </div>
            <button
              type="button"
              data-testid="course-hub-restored-download-all-btn"
              onClick={() => {
                const missing = packCatalog?.missing_restored_subjects ?? [];
                void Promise.allSettled(
                  missing.map((sid) => startInstall(sid, false)),
                );
              }}
              className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
            >
              <Download size={13} aria-hidden="true" />
              <span>{t("atlasPacks.restoredDownloadAllBtn")}</span>
            </button>
          </div>
        ) : null}

        {error ? (
          <div className="mt-6">
            <LearningErrorState
              message={error}
              onRetry={() => {
                setLoading(true);
                void loadTopics();
              }}
            />
          </div>
        ) : null}

        {loading && !hasCards ? (
          <LearningSkeleton count={6} />
        ) : hasCards ? (
          <section
            data-testid="course-hub-grid"
            aria-label={t("b2b.courseHub.title", {
              defaultValue: "我的课程中心",
            })}
            className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3"
          >
            {studying.length > 0 && (
              <>
                <h2 className="col-span-full font-serif text-lg font-semibold">{t("learning.studying")}</h2>
                {studying.map(renderTopic)}
              </>
            )}
            {(optional.length > 0 || catalogSubjects.length > 0) && (
              <h2 className="col-span-full mt-2 font-serif text-lg font-semibold">{t("learning.optional")}</h2>
            )}
            {packCatalog && packCatalog.installed_count === 0 && catalogSubjects.length > 0 ? (
              <div
                data-testid="course-hub-zero-pack-banner"
                className="col-span-full flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--border)] bg-secondary/60 px-4 py-3"
              >
                <div className="space-y-0.5">
                  <p className="text-[14px] font-semibold text-[var(--foreground)]">
                    {t("atlasPacks.coldStartBannerTitle")}
                  </p>
                  <p className="text-[12.5px] text-[var(--muted-foreground)]">
                    {t("atlasPacks.coldStartBannerDesc")}
                  </p>
                </div>
              </div>
            ) : null}
            {optional.map(renderTopic)}
            {catalogSubjects.map((subject) => {
              const title = isZh ? subject.nameZh : subject.nameEn;
              const preview = isZh ? subject.previewZh : subject.previewEn;
              const palette = SUBJECT_COVER_TOKEN_MAP[subject.subjectId];
              const isHighlighted = requestedSubject === subject.subjectId;
              const packInfo = packBySubjectId.get(subject.subjectId);
              const task =
                tasksBySubject[subject.subjectId] ??
                packInfo?.active_task ??
                null;
              const inFlight = Boolean(
                task && !isAtlasPackTaskTerminal(task.status),
              );
              const needsDownload = Boolean(packInfo && !packInfo.installed);
              const kcCount = packInfo?.kc_count ?? subject.kcCount;
              const editionCount = packInfo?.edition_count ?? 0;
              const sizeBytes = packInfo?.size_bytes ?? 0;
              const pct = Math.min(
                100,
                Math.max(0, Math.round(task?.progress_pct ?? 0)),
              );
              return (
                <article
                  key={`catalog:${subject.subjectId}`}
                  data-testid={`course-hub-stem-${subject.subjectId}`}
                  className={`flex flex-col overflow-hidden rounded-2xl border bg-[var(--card)] ${
                    isHighlighted
                      ? "border-foreground/40"
                      : "border-[var(--border)]"
                  }`}
                >
                  <div
                    className="h-28 w-full overflow-hidden border-b border-[var(--border)]"
                    style={{ backgroundColor: palette.wash }}
                  >
                    <SubjectCoverSvg
                      subjectId={subject.subjectId}
                      title={title}
                      className="h-full w-full object-cover"
                    />
                  </div>
                  <div className="flex flex-1 flex-col p-4">
                    <h3 className="font-serif text-[16px] font-semibold leading-snug text-[var(--foreground)]">
                      {title}
                    </h3>
                    <p className="mt-1 line-clamp-2 text-[12.5px] leading-[1.45] text-[var(--muted-foreground)]">
                      {preview}
                    </p>
                    <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                      {sizeBytes > 0 ? (
                        <span>
                          {editionCount > 0
                            ? t("atlasPacks.metaSummary", {
                                kcs: kcCount,
                                editions: editionCount,
                                size: formatPackSizeMb(sizeBytes),
                              })
                            : t("atlasPacks.metaSummaryNoEditions", {
                                kcs: kcCount,
                                size: formatPackSizeMb(sizeBytes),
                              })}
                        </span>
                      ) : (
                        <>
                          <span>
                            {t("{{count}} modules", {
                              count: subject.moduleCount,
                            })}
                          </span>
                          <span>
                            {kcCount} {t("knowledge points")}
                          </span>
                        </>
                      )}
                    </div>
                    <div className="mt-auto flex flex-col gap-2 pt-4">
                      {inFlight && task ? (
                        <div
                          data-testid={`course-hub-pack-progress-${subject.subjectId}`}
                          className="space-y-1.5"
                        >
                          <div className="flex items-center justify-between text-[12px] tabular-nums text-[var(--muted-foreground)]">
                            <span className="inline-flex items-center gap-1.5">
                              <Loader2
                                size={12}
                                aria-hidden="true"
                                className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                              />
                              <span>
                                {task.status === "downloading"
                                  ? pct === 0 && (task.downloaded_bytes ?? 0) <= 0
                                    ? t("atlasPacks.stage.connecting")
                                    : t("atlasPacks.stage.downloading", { pct })
                                  : t(`atlasPacks.stage.${task.status}`)}
                              </span>
                            </span>
                            <button
                              type="button"
                              onClick={() => void cancelInstall(subject.subjectId)}
                              className="text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                            >
                              {t("atlasPacks.cancelBtn")}
                            </button>
                          </div>
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                            {task.status === "queued" ||
                            (task.status === "downloading" &&
                              pct === 0 &&
                              (task.downloaded_bytes ?? 0) <= 0) ? (
                              <div className="h-full w-1/3 animate-pulse rounded-full bg-[var(--primary)] opacity-70 motion-reduce:animate-none" />
                            ) : (
                              <div
                                className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-150"
                                style={{ width: `${Math.max(4, pct)}%` }}
                              />
                            )}
                          </div>
                        </div>
                      ) : !packInfo ? (
                        <button
                          type="button"
                          disabled={packCatalogRefreshing}
                          aria-busy={packCatalogRefreshing}
                          onClick={() => void loadPackCatalog(false)}
                          className="inline-flex min-h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] hover:bg-[var(--hover)] disabled:text-[var(--muted-foreground)]"
                        >
                          {packCatalogRefreshing ? (
                            <Loader2 size={13} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                          ) : null}
                          <span>
                            {packCatalogRefreshing
                              ? t("atlasPacks.checkingCourse")
                              : t("atlasPacks.retryCheck")}
                          </span>
                        </button>
                      ) : needsDownload ? (
                        <button
                          type="button"
                          data-testid={`course-hub-download-pack-${subject.subjectId}`}
                          disabled={packInfo?.compatible === false}
                          onClick={() => {
                            void startInstall(subject.subjectId).catch((err) => {
                              notify(
                                t("atlasPacks.installFailed", {
                                  subject: title,
                                  reason:
                                    err instanceof Error
                                      ? err.message
                                      : t("atlasPacks.stage.failed"),
                                }),
                                { tone: "error" },
                              );
                            });
                          }}
                          className="inline-flex min-h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                        >
                          <Download size={13} aria-hidden="true" />
                          <span>
                            {packInfo?.compatible === false
                              ? t("atlasPacks.statusIncompatible", {
                                  version: packInfo.min_app_version,
                                })
                              : t("atlasPacks.downloadBtn", {
                                  size: formatPackSizeMb(sizeBytes),
                                })}
                          </span>
                        </button>
                      ) : (
                        <Link
                          href={scopedUrl(
                            `${LEARNING_HUB}/new?stemSubject=${encodeURIComponent(subject.subjectId)}#stem-atlas`,
                          )}
                          data-testid={`course-hub-start-stem-${subject.subjectId}`}
                          className="inline-flex min-h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                        >
                          <BookOpen size={13} aria-hidden="true" />
                          <span>{t("learning.chooseCourse")}</span>
                        </Link>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}
          </section>
        ) : !error ? (
          <div className="mt-6">
            <LearningEmptyState
              icon={<Compass size={28} />}
              title={
                filter === "active"
                  ? t("b2b.courseHub.emptyActiveTitle", {
                      defaultValue: "当前暂无进行中的课程",
                    })
                  : filter === "custom"
                    ? t("b2b.courseHub.emptyCustomTitle", {
                        defaultValue: "还没有自传教材课程",
                      })
                    : t("b2b.courseHub.emptyTitle", {
                        defaultValue: "尚未建立课程，导入教材或选择 10 科标准体系立即开启",
                      })
              }
              description={t(
                "Tell Lucern what you want to learn, mix in your books, notes, and knowledge bases, and it will draft the first outline.",
              )}
              action={
                <div className="flex flex-wrap items-center justify-center gap-2">
                  {filter !== "all" ? (
                    <button
                      type="button"
                      data-testid="course-hub-reset-filter-btn"
                      onClick={() => selectFilter("all")}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                    >
                      <span>{t("b2b.courseHub.showAllCourses", { defaultValue: "查看全部课程" })}</span>
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => setBootstrapOpen(true)}
                    className="inline-flex min-h-9 items-center gap-2 rounded-xl bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)]"
                  >
                    <Sparkles size={14} aria-hidden="true" />
                    <span>
                      {t("b2b.courseHub.importPdf", {
                        defaultValue: "+ 导入 PDF 定制课",
                      })}
                    </span>
                  </button>
                </div>
              }
            />
          </div>
        ) : null}
        </>
        )}
      </LearningShell>

      {packDrawerOpen ? (
        <AtlasPackManagerDrawer
          open={packDrawerOpen}
          catalog={packCatalog}
          tasksBySubject={tasksBySubject}
          refreshing={packCatalogRefreshing}
          onClose={() => setPackDrawerOpen(false)}
          onRefresh={loadPackCatalog}
          onInstall={(subjectId) => startInstall(subjectId, false)}
          onCancel={cancelInstall}
          onUninstalled={() => {
            void loadTopics();
          }}
        />
      ) : null}

      {bootstrapOpen ? (
        <OneStopCourseBootstrapModal
          open={bootstrapOpen}
          onClose={() => setBootstrapOpen(false)}
        />
      ) : null}

      {wizardOpen ? (
        <CreateTopicWizard
          returnFocusRef={wizardTriggerRef}
          onClose={() => setWizardOpen(false)}
          onCreated={async (topic, selection) => {
            setWizardOpen(false);
            setPendingPrompt(
              masteryOpeningMessage("outline", t),
              MASTERY_OPENING_SCOPE,
            );
            setPendingLLMSelection(
              `mastery.outline.${topic.path_id}`,
              selection,
            );
            router.push(masterySessionRoute(topic.path_id, "outline"));
          }}
        />
      ) : null}
    </>
  );
}

export default function MasteryPathPage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" />
        </div>
      }
    >
      <MasteryPathRoute />
    </Suspense>
  );
}
