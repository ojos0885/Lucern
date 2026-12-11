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
  FileUp,
  Loader2,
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
  type SubjectCoverId,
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
import { QuickIntakeCard } from "@/features/pedagogy/components/QuickIntakeCard";
import {
  fetchInternationalCatalog,
  type InternationalCatalogResponse,
  type InternationalKcCatalogItem,
} from "@/features/whiteboard/transport/enrichment-api";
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
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";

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

const WhiteboardLectureStage = dynamic(
  () =>
    import("@/features/whiteboard/components/WhiteboardLectureStage").then(
      (mod) => mod.WhiteboardLectureStage,
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="flex min-h-[420px] flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="h-5 w-48 animate-pulse rounded bg-[var(--secondary)] motion-reduce:animate-none" />
        <div className="flex-1 animate-pulse rounded-xl bg-[var(--muted)] motion-reduce:animate-none" />
      </div>
    ),
  },
);

type CourseHubFilter = "all" | "active" | "standard" | "custom" | "international";

function formatIntlKcForInlineMath(raw: string): string {
  const s = (raw || "").trim();
  if (!s || s.includes("$") || s.includes("\\")) return s;
  if (
    !/[\^_{}]/.test(s) &&
    !/(?<![A-Za-z])(?:Lambda|Sigma|omega|sigma|eps0|eps)(?![A-Za-z])/.test(s)
  ) {
    return s;
  }

  const normalized = s
    .replace(/(?<![A-Za-z\\])eps0(?![A-Za-z0-9])/g, "\\varepsilon_0")
    .replace(/(?<![A-Za-z\\])eps(?![A-Za-z0-9])/g, "\\varepsilon")
    .replace(/(?<![A-Za-z\\])Lambda(?![A-Za-z])/g, "\\Lambda")
    .replace(/(?<![A-Za-z\\])Sigma(?![A-Za-z])/g, "\\Sigma")
    .replace(/(?<![A-Za-z\\])omega(?![A-Za-z])/g, "\\omega")
    .replace(/(?<![A-Za-z\\])sigma_max(?![A-Za-z])/g, "\\sigma_{\\max}")
    .replace(/(?<![A-Za-z\\])sigma_min(?![A-Za-z])/g, "\\sigma_{\\min}")
    .replace(/(?<![A-Za-z\\])sigma(?![A-Za-z_])/g, "\\sigma")
    .replace(/(?<![A-Za-z\\])I_cm(?![A-Za-z])/g, "I_{\\mathrm{cm}}")
    .replace(/(?<![A-Za-z\\])x_hat(?![A-Za-z])/g, "\\hat{x}");

  // Token-run grouper: merges adjacent math tokens (`S`, `\Lambda`, `S^{-1}`, `=`, `A^T`, `b`, etc.)
  // and wraps each math run ONCE in `$...$` (never nesting `$`).
  const PROSE_2CHAR = new Set(["on", "of", "is", "as", "to", "in", "by", "at", "or", "an"]);
  const isHyphenWord = (tok: string) => /^[A-Za-z]{2,}(?:-[A-Za-z]{2,})+$/.test(tok);
  const hasMathCore = (tok: string) =>
    !isHyphenWord(tok) && /[\\^_{}]/.test(tok);
  const isMathOpOrVar = (tok: string) =>
    !isHyphenWord(tok) &&
    !PROSE_2CHAR.has(tok.toLowerCase()) &&
    (/^[=+\-*/0-9/()[\]]+$/.test(tok) ||
      (/^[A-Za-z0-9(),[\]]+$/.test(tok) && tok.length <= 2) ||
      /^[A-Za-z]\([A-Za-z0-9,]+\)$/.test(tok) ||
      /^-?[A-Za-z]+\/[A-Za-z]+$/.test(tok) ||
      /^(?:Var|MSE|Bias|E\[|1\/2)/.test(tok));

  // Protect braced groups with spaces like `A(A^T A)^{-1}A^T` from splitting mid-paren
  const parts: string[] = [];
  let cur = "";
  let parenDepth = 0;
  let braceDepth = 0;
  for (let i = 0; i < normalized.length; i += 1) {
    const ch = normalized[i];
    if (ch === "(") parenDepth += 1;
    else if (ch === ")" && parenDepth > 0) parenDepth -= 1;
    else if (ch === "{") braceDepth += 1;
    else if (ch === "}" && braceDepth > 0) braceDepth -= 1;
    if (/\s/.test(ch) && parenDepth === 0 && braceDepth === 0) {
      if (cur) parts.push(cur);
      parts.push(ch);
      cur = "";
    } else {
      cur += ch;
    }
  }
  if (cur) parts.push(cur);

  // Build spans of non-space tokens
  const isMathSpanToken = (tok: string) => hasMathCore(tok);
  const out: string[] = [];
  let i = 0;
  while (i < parts.length) {
    const tok = parts[i];
    if (/^\s+$/.test(tok)) {
      out.push(tok);
      i += 1;
      continue;
    }
    // Check if this token starts a math run (either core math token or single-var/LHS before `=` / core)
    const nextTok = parts[i + 2] ?? "";
    const startsRun =
      isMathSpanToken(tok) ||
      (isMathOpOrVar(tok) &&
        parts[i + 1] &&
        /^\s+$/.test(parts[i + 1]) &&
        (nextTok === "=" || isMathSpanToken(nextTok)));
    if (!startsRun) {
      out.push(tok);
      i += 1;
      continue;
    }

    // Expand run right as long as we have math tokens, operators, or short variables
    let end = i;
    let hasCore = isMathSpanToken(tok);
    let j = i + 1;
    while (j + 1 < parts.length && /^\s+$/.test(parts[j])) {
      const cand = parts[j + 1];
      if (isMathSpanToken(cand) || isMathOpOrVar(cand)) {
        if (isMathSpanToken(cand)) hasCore = true;
        end = j + 1;
        j += 2;
      } else {
        break;
      }
    }

    if (!hasCore) {
      out.push(tok);
      i += 1;
      continue;
    }

    // Trim trailing plain non-math single-letter connector? Keep short vars when preceded by `=` or operator or `A^T`
    let runStr = parts.slice(i, end + 1).join("");
    let prefix = "";
    let suffix = "";
    if (runStr.startsWith("(") && !runStr.includes(")")) {
      prefix = "(";
      runStr = runStr.slice(1);
    }
    if (runStr.endsWith(",") || runStr.endsWith(".")) {
      suffix = runStr.slice(-1);
      runStr = runStr.slice(0, -1);
    }
    if (runStr.endsWith(")") && !runStr.includes("(")) {
      suffix = ")" + suffix;
      runStr = runStr.slice(0, -1);
    }
    out.push(`${prefix}$${runStr}$${suffix}`);
    i = end + 1;
  }

  return out.join("");
}

function formatIntlKcPlainTitle(raw: string): string {
  const s = (raw || "").trim();
  if (!s) return "";
  const pre = s
    .replace(/(?<![A-Za-z])eps0(?![A-Za-z0-9])/g, "ε₀")
    .replace(/(?<![A-Za-z])eps(?![A-Za-z0-9])/g, "ε")
    .replace(/(?<![A-Za-z])Lambda(?![A-Za-z])/g, "Λ")
    .replace(/(?<![A-Za-z])Sigma(?![A-Za-z])/g, "Σ")
    .replace(/(?<![A-Za-z])omega(?![A-Za-z])/g, "ω")
    .replace(/(?<![A-Za-z])sigma(?![A-Za-z_]*[A-Za-z]{2,}|[A-Za-z])/g, "σ")
    .replace(/(?<![A-Za-z])sigma(?=_)/g, "σ")
    .replace(/\^\{-1\}/g, "⁻¹")
    .replace(/\^T\b/g, "ᵀ")
    .replace(/\^k\b/g, "ᵏ")
    .replace(/\^([0-9])/g, (_m, d: string) => "⁰¹²³⁴⁵⁶⁷⁸⁹"[Number(d)] ?? d)
    .replace(/\^\{([^}]+)\}/g, "^($1)")
    .replace(/_\{([^}]+)\}/g, "_$1");
  return stripMathDelimitersToPlainText(pre);
}

function resolveIntlCourseMeta(courseId: string): {
  coverId: SubjectCoverId;
  badge: "AP" | "MIT" | "INTL";
} {
  const lower = courseId.toLowerCase();
  if (lower.includes("ap_calc") || lower.includes("calc")) {
    return { coverId: "u_calc", badge: "AP" };
  }
  if (lower.includes("ap_phys") || lower.includes("phys")) {
    return { coverId: "h_phys", badge: "AP" };
  }
  if (lower.includes("mit_linalg") || lower.includes("linalg")) {
    return { coverId: "u_linalg", badge: "MIT" };
  }
  if (lower.includes("mit_prob") || lower.includes("prob")) {
    return { coverId: "u_prob", badge: "MIT" };
  }
  return {
    coverId: "general",
    badge: lower.includes("_ap_") ? "AP" : lower.includes("_mit_") ? "MIT" : "INTL",
  };
}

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
  const [filter, setFilter] = useState<CourseHubFilter>(() =>
    requestedSubject ? "standard" : "all",
  );
  const [bootstrapOpen, setBootstrapOpen] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(requestedLearningCreation);
  const [dismissedIntakePathIds, setDismissedIntakePathIds] = useState<
    Record<string, boolean>
  >({});
  const [intlCatalog, setIntlCatalog] = useState<InternationalCatalogResponse | null>(
    null,
  );
  const [intlLoading, setIntlLoading] = useState(false);
  const [intlError, setIntlError] = useState<string | null>(null);
  const [expandedIntlCourses, setExpandedIntlCourses] = useState<
    Record<string, boolean>
  >({});
  const [activeIntlKc, setActiveIntlKc] =
    useState<InternationalKcCatalogItem | null>(null);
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

  useEffect(() => {
    void loadTopics();
  }, [loadTopics]);

  const loadInternationalCatalog = useCallback(() => {
    if (intlLoading) return;
    setIntlLoading(true);
    setIntlError(null);
    void Promise.resolve(fetchInternationalCatalog())
      .then((res) => {
        setIntlCatalog(res);
      })
      .catch((reason) => {
        setIntlError(
          reason instanceof Error
            ? reason.message
            : t("b2b.courseHub.internationalLoadError", {
                defaultValue: "Could not load international open-core courses.",
              }),
        );
      })
      .finally(() => {
        setIntlLoading(false);
      });
  }, [intlLoading, t]);

  useEffect(() => {
    if (filter === "international" && !intlCatalog && !intlLoading && !intlError) {
      loadInternationalCatalog();
    }
  }, [filter, intlCatalog, intlError, intlLoading, loadInternationalCatalog]);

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
      return scopedTopics.filter(
        (topic) =>
          topic.session_count > 0 || (topic.map?.counts?.mastered ?? 0) > 0,
      );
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

  const primaryRecentPathId = useMemo(() => {
    if (filteredTopics.length === 0) return null;
    const studied = filteredTopics.filter(
      (item) =>
        item.session_count > 0 ||
        (item.map?.counts?.mastered ?? 0) > 0 ||
        (item.map?.counts?.learning ?? 0) > 0,
    );
    const pool = studied.length > 0 ? studied : filteredTopics;
    const tsOf = (item: MasteryTopic) =>
      Math.max(
        item.updated_at ?? 0,
        item.metadata?.updated_at ?? 0,
        item.metadata?.created_at ?? 0,
      );
    let best = pool[0];
    for (const item of pool) {
      if (tsOf(item) > tsOf(best)) best = item;
    }
    return best?.path_id ?? null;
  }, [filteredTopics]);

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
      id: "international",
      label: t("b2b.courseHub.filterInternational", {
        defaultValue: "国际公开课 (AP · MIT)",
      }),
    },
  ];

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
        }
      >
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
                  onClick={() => setFilter(item.id)}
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
                    setFilter(nextFilter);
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

        {filter === "international" ? (
          <section
            data-testid="course-hub-international-section"
            aria-label={t("b2b.courseHub.filterInternational", {
              defaultValue: "国际公开课 (AP · MIT)",
            })}
            className="mt-6 space-y-4 pb-10"
          >
            {intlLoading && !intlCatalog ? (
              <LearningSkeleton count={4} />
            ) : intlError ? (
              <LearningErrorState
                message={intlError}
                onRetry={loadInternationalCatalog}
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {(intlCatalog?.courses ?? []).map((course) => {
                  const isOpen = Boolean(expandedIntlCourses[course.course_id]);
                  const courseKcs =
                    course.kcs && course.kcs.length > 0
                      ? course.kcs
                      : (course.units ?? []).flatMap((u) => u.kcs ?? []);
                  const intlMeta = resolveIntlCourseMeta(course.course_id);
                  const palette = SUBJECT_COVER_TOKEN_MAP[intlMeta.coverId];
                  const intlTitle = isZh
                    ? course.course_zh || course.course_en
                    : course.course_en || course.course_zh;
                  const badgeLabel =
                    intlMeta.badge === "AP"
                      ? t("v1_1_polish_a.trackC.intlBadgeAp", { defaultValue: "AP" })
                      : intlMeta.badge === "MIT"
                        ? t("v1_1_polish_a.trackC.intlBadgeMit", { defaultValue: "MIT" })
                        : t("v1_1_polish_a.trackC.intlBadgeGeneral", { defaultValue: "Intl" });
                  return (
                    <article
                      key={course.course_id}
                      data-testid={`intl-course-card-${course.course_id}`}
                      className="flex flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--card)]"
                    >
                      <div
                        className="h-28 w-full overflow-hidden border-b border-[var(--border)]"
                        style={{ backgroundColor: palette.wash }}
                      >
                        <SubjectCoverSvg
                          subjectId={intlMeta.coverId}
                          title={intlTitle}
                          className="h-full w-full object-cover"
                        />
                      </div>
                      <div className="flex flex-1 flex-col gap-3 p-4">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                data-testid={`intl-badge-${course.course_id}`}
                                className="inline-flex items-center rounded-full px-2.5 py-0.5 text-[12px] font-semibold"
                                style={{
                                  backgroundColor: palette.wash,
                                  color: palette.ink,
                                }}
                              >
                                {badgeLabel}
                              </span>
                              <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                                {t("b2b.courseHub.intlKcCount", {
                                  count: course.kc_count,
                                  defaultValue: "{{count}} concepts",
                                })}
                              </span>
                            </div>
                            <h3 className="mt-1.5 font-serif text-[16px] font-semibold text-[var(--foreground)]">
                              {intlTitle}
                            </h3>
                            {course.course_zh && course.course_en ? (
                              <p className="text-[12.5px] text-[var(--muted-foreground)]">
                                {isZh ? course.course_en : course.course_zh}
                              </p>
                            ) : null}
                          </div>
                          <button
                            type="button"
                            data-testid={`intl-course-toggle-${course.course_id}`}
                            aria-expanded={isOpen}
                            onClick={() =>
                              setExpandedIntlCourses((prev) => ({
                                ...prev,
                                [course.course_id]: !prev[course.course_id],
                              }))
                            }
                            className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-[12.5px] font-medium text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                          >
                            {isOpen
                              ? t("b2b.courseHub.intlCollapse", { defaultValue: "Collapse" })
                              : t("b2b.courseHub.intlBrowse", { defaultValue: "Browse KCs" })}
                          </button>
                        </div>

                        {isOpen && courseKcs.length > 0 ? (
                          <ul className="max-h-72 space-y-1.5 overflow-y-auto border-t border-[var(--border)] pt-2.5">
                            {courseKcs.map((kc) => (
                              <li
                                key={kc.kc_id}
                                className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px]"
                              >
                                <div className="min-w-0 flex-1">
                                  <div className="truncate font-medium text-[var(--foreground)]">
                                    <InlineMathText
                                      text={formatIntlKcForInlineMath(
                                        isZh ? kc.kc_zh || kc.kc_en : kc.kc_en || kc.kc_zh,
                                      )}
                                      inlineDisplayMath
                                    />
                                  </div>
                                  <div className="truncate text-[12px] text-[var(--muted-foreground)]">
                                    <InlineMathText
                                      text={formatIntlKcForInlineMath(
                                        isZh ? kc.unit_zh || kc.unit_en : kc.unit_en || kc.unit_zh,
                                      )}
                                      inlineDisplayMath
                                    />
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  data-testid={`intl-open-wb-${kc.kc_id}`}
                                  onClick={() => setActiveIntlKc(kc)}
                                  className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12px] font-medium text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                                >
                                  <Play size={11} aria-hidden="true" />
                                  <span>
                                    {t("Whiteboard Lesson", { defaultValue: "Whiteboard" })}
                                  </span>
                                </button>
                              </li>
                            ))}
                          </ul>
                        ) : null}

                        {course.license ? (
                          <div className="mt-auto border-t border-[var(--border)] pt-2 text-[12px] text-[var(--muted-foreground)]">
                            {course.license}
                          </div>
                        ) : null}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>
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
            {filteredTopics.map((topic) => {
              const displayName = topicDisplayName(topic, t);
              const atlasSubject = findStemAtlasSubject(topic.atlas_subject_id);
              const rawTotal = topic.map?.counts?.total ?? 0;
              const total = atlasSubject
                ? Math.max(rawTotal, atlasSubject.kcCount)
                : rawTotal;
              const mastered = topic.map?.counts?.mastered ?? 0;
              const learningCount = topic.map?.counts?.learning ?? 0;
              const isZeroProgress =
                mastered === 0 && learningCount === 0 && topic.session_count === 0;
              const isPrimaryCourse = topic.path_id === primaryRecentPathId;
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
                    {topic.metadata?.description || topic.metadata?.goal ? (
                      <p className="mt-1 line-clamp-2 text-[12.5px] leading-[1.45] text-[var(--muted-foreground)]">
                        {topic.metadata.description || topic.metadata.goal}
                      </p>
                    ) : null}

                    <div className="mt-3">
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
                    </div>

                    <div className="mt-4 flex flex-wrap items-center gap-2 pt-1">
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
                    </div>
                  </div>
                </article>
              );
            })}

            {catalogSubjects.map((subject) => {
              const title = isZh ? subject.nameZh : subject.nameEn;
              const preview = isZh ? subject.previewZh : subject.previewEn;
              const palette = SUBJECT_COVER_TOKEN_MAP[subject.subjectId];
              const isHighlighted = requestedSubject === subject.subjectId;
              return (
                <article
                  key={`catalog:${subject.subjectId}`}
                  data-testid={`course-hub-stem-${subject.subjectId}`}
                  className={`flex flex-col overflow-hidden rounded-2xl border bg-[var(--card)] ${
                    isHighlighted
                      ? "border-[var(--primary)] ring-2 ring-[var(--ring)]"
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
                    <div className="mt-3 flex items-center gap-3 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                      <span>{t("{{count}} modules", { count: subject.moduleCount })}</span>
                      <span>
                        {subject.kcCount} {t("knowledge points")}
                      </span>
                    </div>
                    <div className="mt-4 flex items-center gap-2 pt-1">
                      <Link
                        href={scopedUrl(
                          `${LEARNING_HUB}/new?stemSubject=${encodeURIComponent(subject.subjectId)}#stem-atlas`,
                        )}
                        data-testid={`course-hub-start-stem-${subject.subjectId}`}
                        className="inline-flex min-h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                      >
                        <BookOpen size={13} aria-hidden="true" />
                        <span>
                          {t("v1_1_polish_a.trackC.startWhiteboardLesson", {
                            defaultValue: "开始白板课",
                          })}
                        </span>
                      </Link>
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
              title={t("b2b.courseHub.emptyTitle", {
                defaultValue: "尚未建立课程，导入教材或选择 10 科标准体系立即开启",
              })}
              description={t(
                "Tell DeepTutor what you want to learn, mix in your books, notes, and knowledge bases, and it will draft the first outline.",
              )}
              action={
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
              }
            />
          </div>
        ) : null}
          </>
        )}
      </LearningShell>

      <Dialog
        open={Boolean(activeIntlKc)}
        title={
          activeIntlKc
            ? formatIntlKcPlainTitle(
                isZh
                  ? activeIntlKc.kc_zh || activeIntlKc.kc_en
                  : activeIntlKc.kc_en || activeIntlKc.kc_zh,
              )
            : ""
        }
        size="xl"
        closeLabel={t("Close")}
        onClose={() => setActiveIntlKc(null)}
      >
        {activeIntlKc ? (
          <div className="h-[72vh] min-h-[420px]">
            <WhiteboardLectureStage
              internationalMode
              pathId=""
              kpId={activeIntlKc.kc_id}
              kpTitle={formatIntlKcForInlineMath(
                isZh ? activeIntlKc.kc_zh || activeIntlKc.kc_en : activeIntlKc.kc_en,
              )}
              language={isZh ? "zh" : "en"}
            />
          </div>
        ) : null}
      </Dialog>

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
          <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
        </div>
      }
    >
      <MasteryPathRoute />
    </Suspense>
  );
}
