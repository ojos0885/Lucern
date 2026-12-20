"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Atom,
  Calculator,
  Compass,
  Dna,
  FlaskConical,
  Loader2,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { MASTERY_HOME } from "@/lib/learning-routes";
import type { MasteryTopic } from "@/lib/learning-api";
import { activeWorkspaceId, scopedUrl, selectWorkspace } from "@/lib/workspace-scope";
import {
  findStemAtlasSubject,
  STEM_ATLAS_SUBJECTS,
  STEM_ATLAS_TOTAL_KCS,
  STEM_ATLAS_TOTAL_MODULES,
  STEM_GRADE_BANDS,
  type StemDomainCategory,
  type StemGradeBand,
  type StemSubjectCatalogItem,
} from "../data/stem-atlas-catalog";
import {
  commitStemPlacement,
  fetchStemSubjectOutline,
  type AtlasEditionOutlineResponse,
  type AtlasSubjectOutlineResponse,
  type StemPlacementSummary,
} from "../transport/stem-atlas-api";
import {
  sanitizeEditionSlug,
  writeTextbookEditionPreference,
} from "../model/edition-preference";

const LazyAdaptivePlacementDialog = dynamic(
  () =>
    import("./AdaptivePlacementDialog").then(
      (mod) => mod.AdaptivePlacementDialog,
    ),
  { ssr: false },
);

const CATEGORY_ICONS: Record<StemDomainCategory, LucideIcon> = {
  math: Calculator,
  physics: Atom,
  chemistry: FlaskConical,
  biology: Dna,
};

type StemTopicWithAtlas = MasteryTopic & {
  atlas_subject_id?: string;
};

export interface StemAtlasCatalogPanelProps {
  existingTopics?: readonly MasteryTopic[];
  initialSubjectId?: string | null;
  id?: string;
  className?: string;
}

export function StemAtlasCatalogPanel({
  existingTopics = [],
  initialSubjectId,
  id = "stem-atlas",
  className = "",
}: StemAtlasCatalogPanelProps) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const zh = String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("zh");
  const language: "zh" | "en" = zh ? "zh" : "en";

  const [bandFilter, setBandFilter] = useState<StemGradeBand | "all">("all");
  const [activeSubject, setActiveSubject] =
    useState<StemSubjectCatalogItem | null>(() =>
      findStemAtlasSubject(initialSubjectId) ?? null,
    );
  const [fastStartingId, setFastStartingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expandedOutlineId, setExpandedOutlineId] = useState<string | null>(null);
  const [loadingOutlineId, setLoadingOutlineId] = useState<string | null>(null);
  const [outlineCache, setOutlineCache] = useState<
    Record<string, AtlasSubjectOutlineResponse>
  >({});
  const [selectedEditionBySubject, setSelectedEditionBySubject] = useState<
    Record<string, string>
  >({});
  const [editionOutlineCache, setEditionOutlineCache] = useState<
    Record<string, AtlasEditionOutlineResponse>
  >({});
  const [loadingEditionBySubject, setLoadingEditionBySubject] = useState<
    Record<string, string | null>
  >({});
  const [editionErrorBySubject, setEditionErrorBySubject] = useState<
    Record<string, boolean>
  >({});
  const editionPreviewSeqRef = useRef<Record<string, number>>({});
  const editionAbortControllersRef = useRef<Record<string, AbortController>>(
    {},
  );
  const pendingRedirectRef = useRef<{
    pathId: string;
    workspaceId?: string;
    editionId?: string;
  } | null>(null);

  useEffect(() => {
    const controllers = editionAbortControllersRef.current;
    return () => {
      for (const controller of Object.values(controllers)) {
        controller.abort();
      }
    };
  }, []);

  useEffect(() => {
    const querySubject =
      initialSubjectId ||
      (typeof window !== "undefined"
        ? new URLSearchParams(window.location.search).get("stemSubject")
        : null);
    const matched = findStemAtlasSubject(querySubject);
    if (matched) {
      setActiveSubject(matched);
      setBandFilter(matched.gradeBand);
    }
  }, [initialSubjectId]);

  const existingBySubject = useMemo(() => {
    const map = new Map<string, StemTopicWithAtlas>();
    for (const raw of existingTopics) {
      const topic = raw as StemTopicWithAtlas;
      if (topic.atlas_subject_id && topic.metadata?.status === "active") {
        if (!map.has(topic.atlas_subject_id)) {
          map.set(topic.atlas_subject_id, topic);
        }
      }
    }
    return map;
  }, [existingTopics]);

  const visibleBands = useMemo(
    () =>
      bandFilter === "all"
        ? STEM_GRADE_BANDS
        : STEM_GRADE_BANDS.filter((band) => band.id === bandFilter),
    [bandFilter],
  );

  const navigateToPath = useCallback(
    (pathId: string, workspaceId?: string, editionId?: string) => {
      if (!pathId) return;
      const targetWsId = workspaceId ?? activeWorkspaceId();
      const safeEdition = sanitizeEditionSlug(editionId);
      const baseDest = `${MASTERY_HOME}/${encodeURIComponent(pathId.trim())}`;
      const dest = safeEdition
        ? `${baseDest}?edition=${encodeURIComponent(safeEdition)}`
        : baseDest;
      if (targetWsId !== activeWorkspaceId()) {
        void selectWorkspace(targetWsId, dest);
        return;
      }
      router.push(scopedUrl(dest, targetWsId));
    },
    [router],
  );

  const handleZeroBaseFastStart = useCallback(
    async (subject: StemSubjectCatalogItem) => {
      if (fastStartingId) return;
      setFastStartingId(subject.subjectId);
      setError(null);
      try {
        const summary = (await commitStemPlacement(
          {
            path_id: "",
            subject_id: subject.subjectId,
            zero_base_fast_start: true,
            language,
          },
          activeWorkspaceId() || undefined,
        )) as StemPlacementSummary & { content_workspace_id?: string };
        const targetPathId = summary.path_id || "";
        if (targetPathId) {
          navigateToPath(
            targetPathId,
            summary.content_workspace_id,
            selectedEditionBySubject[subject.subjectId],
          );
        }
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : t("pedagogy.stem.catalogStartError", {
                defaultValue: "Could not initialize STEM path. Please retry.",
              }),
        );
      } finally {
        setFastStartingId(null);
      }
    },
    [fastStartingId, language, navigateToPath, selectedEditionBySubject, t],
  );

  const handlePlacementApplied = useCallback(
    (
      summary: StemPlacementSummary & { content_workspace_id?: string },
    ) => {
      if (summary.path_id) {
        const subjKey = summary.subject_id || activeSubject?.subjectId || "";
        pendingRedirectRef.current = {
          pathId: summary.path_id,
          workspaceId: summary.content_workspace_id,
          editionId: subjKey ? selectedEditionBySubject[subjKey] : undefined,
        };
      }
    },
    [activeSubject?.subjectId, selectedEditionBySubject],
  );

  const handleDialogClose = useCallback(() => {
    const target = pendingRedirectRef.current;
    pendingRedirectRef.current = null;
    setActiveSubject(null);
    if (target?.pathId) {
      navigateToPath(target.pathId, target.workspaceId, target.editionId);
    }
  }, [navigateToPath]);

  const handleToggleOutline = useCallback(
    async (subjectId: string) => {
      if (expandedOutlineId === subjectId) {
        setExpandedOutlineId(null);
        return;
      }
      setExpandedOutlineId(subjectId);
      if (outlineCache[subjectId]) return;
      setLoadingOutlineId(subjectId);
      try {
        const outline = await fetchStemSubjectOutline(subjectId, {
          workspaceId: activeWorkspaceId() || undefined,
        });
        setOutlineCache((prev) => ({ ...prev, [subjectId]: outline }));
      } catch {
        // Outline preview is optional; leave card usable without blocking.
      } finally {
        setLoadingOutlineId((curr) => (curr === subjectId ? null : curr));
      }
    },
    [expandedOutlineId, outlineCache],
  );

  const handleSelectCatalogEdition = useCallback(
    async (subjectId: string, editionId: string) => {
      const safeEdition = sanitizeEditionSlug(editionId);
      editionAbortControllersRef.current[subjectId]?.abort();
      delete editionAbortControllersRef.current[subjectId];

      setSelectedEditionBySubject((prev) => ({
        ...prev,
        [subjectId]: safeEdition,
      }));
      setEditionErrorBySubject((prev) =>
        prev[subjectId] ? { ...prev, [subjectId]: false } : prev,
      );
      if (!safeEdition) {
        editionPreviewSeqRef.current[subjectId] =
          (editionPreviewSeqRef.current[subjectId] ?? 0) + 1;
        setLoadingEditionBySubject((prev) =>
          prev[subjectId] ? { ...prev, [subjectId]: null } : prev,
        );
        return;
      }

      const existingTopic = existingBySubject.get(subjectId);
      const sameWorkspaceExistingPathId =
        existingTopic &&
        (existingTopic.content_workspace_id ?? activeWorkspaceId()) ===
          activeWorkspaceId()
          ? existingTopic.path_id
          : undefined;
      writeTextbookEditionPreference({
        pathId: sameWorkspaceExistingPathId,
        subjectId,
        editionId: safeEdition,
      });

      const cacheKey = `${subjectId}:${safeEdition}`;
      if (editionOutlineCache[cacheKey]) {
        editionPreviewSeqRef.current[subjectId] =
          (editionPreviewSeqRef.current[subjectId] ?? 0) + 1;
        setLoadingEditionBySubject((prev) =>
          prev[subjectId] ? { ...prev, [subjectId]: null } : prev,
        );
        return;
      }

      const reqSeq = (editionPreviewSeqRef.current[subjectId] ?? 0) + 1;
      editionPreviewSeqRef.current[subjectId] = reqSeq;
      const controller = new AbortController();
      editionAbortControllersRef.current[subjectId] = controller;
      setLoadingEditionBySubject((prev) => ({
        ...prev,
        [subjectId]: cacheKey,
      }));
      try {
        const res = await fetchStemSubjectOutline(subjectId, {
          editionId: safeEdition,
          includeUnits: false,
          workspaceId: activeWorkspaceId() || undefined,
          signal: controller.signal,
        });
        if (
          controller.signal.aborted ||
          editionPreviewSeqRef.current[subjectId] !== reqSeq
        ) {
          return;
        }
        if (res.active_edition && res.active_edition.volumes.length > 0) {
          const activeEd = res.active_edition;
          setEditionOutlineCache((prev) => ({
            ...prev,
            [cacheKey]: activeEd,
          }));
        } else {
          setEditionErrorBySubject((prev) => ({ ...prev, [subjectId]: true }));
        }
      } catch {
        if (
          controller.signal.aborted ||
          editionPreviewSeqRef.current[subjectId] !== reqSeq
        ) {
          return;
        }
        setEditionErrorBySubject((prev) => ({ ...prev, [subjectId]: true }));
      } finally {
        if (
          editionAbortControllersRef.current[subjectId] === controller
        ) {
          delete editionAbortControllersRef.current[subjectId];
        }
        if (editionPreviewSeqRef.current[subjectId] === reqSeq) {
          setLoadingEditionBySubject((prev) =>
            prev[subjectId] === cacheKey ? { ...prev, [subjectId]: null } : prev,
          );
        }
      }
    },
    [editionOutlineCache, existingBySubject],
  );

  const activeExisting = activeSubject
    ? existingBySubject.get(activeSubject.subjectId)
    : undefined;

  return (
    <section
      id={id}
      aria-labelledby="stem-atlas-heading"
      data-testid="stem-atlas-catalog-panel"
      className={`rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-5 ${className}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-2xl">
          <h2
            id="stem-atlas-heading"
            className="text-[16px] font-semibold tracking-[-0.01em] text-[var(--foreground)]"
          >
            {t("pedagogy.stem.catalogTitle", {
              defaultValue: "10-Subject STEM Mastery",
            })}
          </h2>
          <p className="mt-1 text-[13px] leading-5 text-[var(--muted-foreground)] tabular-nums">
            {t("pedagogy.stem.catalogSubtitle", {
              subjects: STEM_ATLAS_SUBJECTS.length,
              modules: STEM_ATLAS_TOTAL_MODULES,
              kcs: STEM_ATLAS_TOTAL_KCS,
              defaultValue:
                "Junior High, High School & University curriculum ({{subjects}} subjects, {{modules}} modules, {{kcs}} knowledge points) with adaptive placement and zero-base prerequisite patching.",
            })}
          </p>
        </div>

        <div
          role="tablist"
          aria-label={t("pedagogy.stem.bandFilterLabel", {
            defaultValue: "Study stage",
          })}
          className="inline-flex max-w-full flex-wrap items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] p-0.5"
        >
          <button
            type="button"
            role="tab"
            aria-selected={bandFilter === "all"}
            data-testid="stem-band-tab-all"
            onClick={() => setBandFilter("all")}
            className={`min-h-[32px] whitespace-nowrap rounded-[var(--dt-radius-sm)] px-2.5 text-[12.5px] font-medium transition-colors ${
              bandFilter === "all"
                ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {t("pedagogy.stem.bandAll", {
              count: STEM_ATLAS_SUBJECTS.length,
              defaultValue: "All ({{count}})",
            })}
          </button>
          {STEM_GRADE_BANDS.map((band) => {
            const count = STEM_ATLAS_SUBJECTS.filter(
              (item) => item.gradeBand === band.id,
            ).length;
            const selected = bandFilter === band.id;
            return (
              <button
                key={band.id}
                type="button"
                role="tab"
                aria-selected={selected}
                data-testid={`stem-band-tab-${band.id}`}
                onClick={() => setBandFilter(band.id)}
                className={`min-h-[32px] whitespace-nowrap rounded-[var(--dt-radius-sm)] px-2.5 text-[12.5px] font-medium transition-colors ${
                  selected
                    ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {t(band.labelKey, {
                  defaultValue: zh ? band.defaultLabelZh : band.defaultLabelEn,
                })}{" "}
                <span className="tabular-nums opacity-70">({count})</span>
              </button>
            );
          })}
        </div>
      </div>

      {error ? (
        <div className="mt-4">
          <SemanticCallout tone="danger">{error}</SemanticCallout>
        </div>
      ) : null}

      <div className="mt-5 space-y-5">
        {visibleBands.map((band, bandIndex) => {
          const subjects = STEM_ATLAS_SUBJECTS.filter(
            (item) => item.gradeBand === band.id,
          );
          return (
            <div
              key={band.id}
              data-testid={`stem-band-group-${band.id}`}
              className={
                bandIndex > 0
                  ? "border-t border-border/70 pt-5"
                  : undefined
              }
            >
              <h3 className="mb-3 text-[13px] font-semibold text-[var(--foreground-secondary)]">
                {t(band.labelKey, {
                  defaultValue: zh ? band.defaultLabelZh : band.defaultLabelEn,
                })}
              </h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {subjects.map((subject) => {
                  const Icon = CATEGORY_ICONS[subject.category];
                  const existing = existingBySubject.get(subject.subjectId);
                  const isFastStarting = fastStartingId === subject.subjectId;
                  const subjectName = zh ? subject.nameZh : subject.nameEn;
                  const previewCopy = zh
                    ? subject.previewZh
                    : subject.previewEn;

                  return (
                    <article
                      key={subject.subjectId}
                      data-testid={`stem-subject-card-${subject.subjectId}`}
                      className="flex flex-col justify-between gap-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-4 transition-colors hover:border-primary/35"
                    >
                      <div className="min-w-0 space-y-1.5">
                        <div className="flex items-start gap-2.5">
                          <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--dt-radius-md)] bg-[var(--accent)] text-[var(--primary)]">
                            <Icon size={16} strokeWidth={1.75} aria-hidden="true" />
                          </span>
                          <div className="min-w-0 flex-1">
                            <h4 className="truncate text-[14px] font-semibold text-[var(--foreground)]">
                              {subjectName}
                            </h4>
                            <p className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                              {t("pedagogy.stem.subjectMeta", {
                                modules: subject.moduleCount,
                                kcs: subject.kcCount,
                                defaultValue:
                                  "{{modules}} modules · {{kcs}} concepts",
                              })}
                            </p>
                          </div>
                        </div>
                        <p className="line-clamp-2 text-[12.5px] leading-5 text-[var(--muted-foreground)]">
                          {previewCopy}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        {existing ? (() => {
                          const targetWsId =
                            existing.content_workspace_id ?? activeWorkspaceId();
                          const chosenEdition = sanitizeEditionSlug(
                            selectedEditionBySubject[subject.subjectId],
                          );
                          const baseDest = `${MASTERY_HOME}/${encodeURIComponent(existing.path_id.trim())}`;
                          const dest = chosenEdition
                            ? `${baseDest}?edition=${encodeURIComponent(chosenEdition)}`
                            : baseDest;
                          return (
                            <>
                              <Link
                                href={scopedUrl(dest, targetWsId)}
                                prefetch={false}
                                onClick={(event) => {
                                  if (targetWsId !== activeWorkspaceId()) {
                                    event.preventDefault();
                                    void selectWorkspace(targetWsId, dest);
                                  }
                                }}
                                data-testid={`stem-subject-continue-${subject.subjectId}`}
                                className="inline-flex min-h-[36px] flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--muted)]"
                              >
                                <span>
                                  {t("pedagogy.stem.continueSubject", {
                                    defaultValue: "Continue",
                                  })}
                                </span>
                                <ArrowRight size={14} aria-hidden="true" />
                              </Link>
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                data-testid={`stem-subject-launch-${subject.subjectId}`}
                                onClick={() => setActiveSubject(subject)}
                                className="min-h-[36px] whitespace-nowrap"
                              >
                                {t("pedagogy.stem.reassess", {
                                  defaultValue: "Placement",
                                })}
                              </Button>
                            </>
                          );
                        })() : (
                          <>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              disabled={Boolean(fastStartingId)}
                              data-testid={`stem-subject-launch-${subject.subjectId}`}
                              onClick={() => setActiveSubject(subject)}
                              className="min-h-[36px] flex-1 whitespace-nowrap"
                            >
                              <Compass size={14} aria-hidden="true" />
                              <span>
                                {t("pedagogy.stem.startWithPlacement", {
                                  defaultValue: "Placement & Start",
                                })}
                              </span>
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              disabled={Boolean(fastStartingId)}
                              data-testid={`stem-subject-faststart-${subject.subjectId}`}
                              onClick={() =>
                                void handleZeroBaseFastStart(subject)
                              }
                              className="min-h-[36px] whitespace-nowrap"
                            >
                              {isFastStarting ? (
                                <Loader2
                                  size={14}
                                  className="animate-spin motion-reduce:animate-none"
                                  aria-hidden="true"
                                />
                              ) : (
                                <Zap size={13.5} aria-hidden="true" />
                              )}
                              <span>
                                {t("pedagogy.stem.fastStart", {
                                  defaultValue: "Start with the basics",
                                })}
                              </span>
                            </Button>
                          </>
                        )}
                      </div>

                      <div className="border-t border-[var(--border)] pt-2">
                        <button
                          type="button"
                          data-testid={`stem-subject-outline-toggle-${subject.subjectId}`}
                          aria-expanded={expandedOutlineId === subject.subjectId}
                          onClick={() => void handleToggleOutline(subject.subjectId)}
                          className="text-[12.5px] font-medium text-[var(--primary)] hover:underline"
                        >
                          {expandedOutlineId === subject.subjectId
                            ? t("phase1_ui.catalog.hideUnitsBtn", {
                                defaultValue: "Hide Units",
                              })
                            : t("phase1_ui.catalog.previewUnitsBtn", {
                                defaultValue: "Preview Units",
                              })}
                        </button>
                        {expandedOutlineId === subject.subjectId ? (
                          <div
                            data-testid={`stem-subject-outline-preview-${subject.subjectId}`}
                            className="mt-2 space-y-1.5 text-[12.5px] text-[var(--foreground-secondary)]"
                          >
                            {loadingOutlineId === subject.subjectId ? (
                              <p className="text-[var(--muted-foreground)]">
                                {t("phase1_ui.catalog.loadingUnits", {
                                  defaultValue: "Loading subject outline...",
                                })}
                              </p>
                            ) : outlineCache[subject.subjectId]?.units?.length ? (
                              (() => {
                                const outline = outlineCache[subject.subjectId];
                                const subjectEditions = outline.editions ?? [];
                                const selectedEdId =
                                  selectedEditionBySubject[subject.subjectId] ??
                                  "";
                                const cacheKey = selectedEdId
                                  ? `${subject.subjectId}:${selectedEdId}`
                                  : "";
                                const projectedEdition = cacheKey
                                  ? editionOutlineCache[cacheKey]
                                  : undefined;
                                return (
                                  <div className="space-y-2">
                                    {subjectEditions.length > 0 ? (
                                      <div
                                        role="group"
                                        aria-label={t("Choose textbook")}
                                        data-testid={`stem-catalog-editions-${subject.subjectId}`}
                                        className="flex flex-wrap items-center gap-1"
                                      >
                                        <button
                                          type="button"
                                          aria-pressed={!selectedEdId}
                                          data-testid={`stem-catalog-edition-pill-${subject.subjectId}-canonical`}
                                          onClick={() =>
                                            void handleSelectCatalogEdition(
                                              subject.subjectId,
                                              "",
                                            )
                                          }
                                          className={`rounded-full border px-2 py-0.5 text-[12px] font-medium transition-colors ${
                                            !selectedEdId
                                              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--primary)]"
                                              : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                                          }`}
                                        >
                                          {t("Default order")}
                                        </button>
                                        {subjectEditions.map((ed) => {
                                          const isSelected =
                                            selectedEdId === ed.edition_id;
                                          return (
                                            <button
                                              key={ed.edition_id}
                                              type="button"
                                              aria-pressed={isSelected}
                                              data-testid={`stem-catalog-edition-pill-${subject.subjectId}-${ed.edition_id}`}
                                              onClick={() =>
                                                void handleSelectCatalogEdition(
                                                  subject.subjectId,
                                                  ed.edition_id,
                                                )
                                              }
                                              className={`rounded-full border px-2 py-0.5 text-[12px] font-medium transition-colors ${
                                                isSelected
                                                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--primary)]"
                                                  : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                                              }`}
                                            >
                                              {zh
                                                ? ed.edition_name_zh
                                                : ed.edition_name_en ||
                                                  ed.edition_name_zh}
                                            </button>
                                          );
                                        })}
                                      </div>
                                    ) : null}

                                    {selectedEdId ? (
                                      editionErrorBySubject[
                                        subject.subjectId
                                      ] ? (
                                        <div
                                          data-testid={`stem-catalog-edition-error-${subject.subjectId}`}
                                          className="flex items-center justify-between gap-2 rounded-[var(--dt-radius-sm)] bg-[var(--card)] px-2.5 py-1.5 text-[12px] text-[var(--muted-foreground)]"
                                        >
                                          <span>
                                            {t("The map could not be loaded")}
                                          </span>
                                          <button
                                            type="button"
                                            data-testid={`stem-catalog-edition-retry-${subject.subjectId}`}
                                            onClick={() =>
                                              void handleSelectCatalogEdition(
                                                subject.subjectId,
                                                selectedEdId,
                                              )
                                            }
                                            className="font-medium text-[var(--primary)] hover:underline"
                                          >
                                            {t("Try again")}
                                          </button>
                                        </div>
                                      ) : loadingEditionBySubject[
                                          subject.subjectId
                                        ] === cacheKey ||
                                        !projectedEdition?.volumes?.length ? (
                                        <p
                                          data-testid={`stem-catalog-edition-loading-${subject.subjectId}`}
                                          className="text-[var(--muted-foreground)]"
                                        >
                                          {t("Loading…")}
                                        </p>
                                      ) : (
                                        <ul
                                          data-testid={`stem-catalog-edition-volumes-${subject.subjectId}`}
                                          className="max-h-44 space-y-1.5 overflow-y-auto pr-1"
                                        >
                                          {projectedEdition.volumes.map(
                                            (vol) => (
                                              <li
                                                key={vol.volume_id}
                                                className="rounded-[var(--dt-radius-sm)] bg-[var(--card)] px-2 py-1.5"
                                              >
                                                <div className="flex items-center justify-between gap-2 font-medium text-[var(--foreground)]">
                                                  <span className="truncate">
                                                    <InlineMathText
                                                      text={vol.title_zh}
                                                      inlineDisplayMath
                                                    />
                                                  </span>
                                                  <span className="shrink-0 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                                                    {vol.total_sub_kcs}{" "}
                                                    {t("knowledge points")}
                                                  </span>
                                                </div>
                                                <p className="mt-0.5 line-clamp-2 text-[12px] text-[var(--muted-foreground)]">
                                                  <InlineMathText
                                                    text={vol.chapters
                                                      .map((ch) => ch.title_zh)
                                                      .join(" · ")}
                                                    inlineDisplayMath
                                                  />
                                                </p>
                                              </li>
                                            ),
                                          )}
                                        </ul>
                                      )
                                    ) : (
                                      <ul className="max-h-40 space-y-1 overflow-y-auto pr-1">
                                        {outline.units.map((unit) => (
                                          <li
                                            key={unit.unit_id}
                                            className="flex items-center justify-between gap-2 rounded-[var(--dt-radius-sm)] bg-[var(--card)] px-2 py-1"
                                          >
                                            <span className="min-w-0 truncate text-[var(--foreground)]">
                                              <InlineMathText
                                                text={unit.name_zh}
                                                inlineDisplayMath
                                              />
                                            </span>
                                            <span className="shrink-0 tabular-nums text-[var(--muted-foreground)]">
                                              {t("phase1_ui.catalog.unitMeta", {
                                                topics: unit.topics.length,
                                                hours:
                                                  Math.round(
                                                    unit.recommended_hours * 10,
                                                  ) / 10,
                                                defaultValue:
                                                  "{{topics}} topics · {{hours}}h",
                                              })}
                                            </span>
                                          </li>
                                        ))}
                                      </ul>
                                    )}
                                  </div>
                                );
                              })()
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    </article>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      {activeSubject ? (
        <LazyAdaptivePlacementDialog
          open={Boolean(activeSubject)}
          pathId={activeExisting?.path_id ?? ""}
          subjectId={activeSubject.subjectId}
          workspaceId={
            activeExisting?.content_workspace_id ??
            (activeWorkspaceId() || undefined)
          }
          onClose={handleDialogClose}
          onApplied={handlePlacementApplied}
        />
      ) : null}
    </section>
  );
}
