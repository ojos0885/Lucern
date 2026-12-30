"use client";

import { createReadingLocator } from "./reading-locator";
import { readingCollectionRoute, readingMaterialRoute, readingSessionRoute, masteryTopicRoute } from "@/lib/learning-routes";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import * as authLib from "@/lib/auth";
import { useRecoveryPrincipal } from "@/hooks/useRecoveryPrincipal";
import { activeWorkspaceId, navigateTask } from "@/lib/workspace-scope";
import { completeBackgroundTask, decodeTaskPathname, registerBackgroundTask } from "@/lib/background-tasks";
import { useReading } from "@/context/ReadingContext";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { courseSessionConfiguration } from "@/lib/course-session-scope";
import {
  ReadingApiError,
  addBookmark,
  deleteBookmark,
  getReadingTranscript,
  getReadingTranscriptPage,
  listBookmarks,
  type ReadingBookmark,
} from "@/lib/reading-api";
import {
  clearTranscriptCache,
  createPlaceholderTranscript,
  getCachedTranscript,
  isLocatorRangeLoaded,
  mergeTranscriptRanges,
  nextMissingLocator,
  setCachedTranscript,
  transcriptCacheKey,
} from "@/lib/transcript-cache";
import {
  READER_ACTION_EVENT,
  type ReaderActionPayload,
} from "@/lib/reading-reader-action";
import { setReadingWorkspace } from "@/lib/reading-turn-state";
import { READING_WORKSPACE_MODE } from "@/lib/workspace-mode";
import {
  activateReadingMaterial,
  generateMasteryPathFromReading,
  getReadingWorkspace,
  linkReadingConversation,
  listReadingConversations,
  organizeReadingNotes,
  removeReadingWorkspaceMaterial,
  unlinkReadingConversation,
  updateReadingWorkspace,
  type OrganizedReadingNotes,
  type ReadingConversation,
  type ReadingLibraryMaterial,
  type ReadingWorkspace,
  type SubtitleCueDetail,
} from "@/lib/reading-workspace-api";
import type { TranscriptRow } from "./types";

/**
 * Everything the reading workspace needs from the network, in one place.
 *
 * The page component owns only what the reader touches directly — selection,
 * composer text, which panels are open. Hydration, polling, conversation
 * bootstrapping and the source lifecycle live here so the view stays readable
 * and each effect has one obvious owner.
 */
/** Stable empty list, so a material with no bookmarks is not a new array
 *  identity on every render. */
const NO_BOOKMARKS: ReadingBookmark[] = [];

export function useReadingWorkspace(
  workspaceId: string,
  sessionIdParam: string | null,
  courseId = "",
  requestedMaterial = "",
) {
  const router = useRouter();
  const owner = useRecoveryPrincipal();
  const transcriptScope = owner ? JSON.stringify([owner, activeWorkspaceId()]) : null;
  const { t } = useTranslation();
  const {
    material,
    annotations,
    openMaterial,
    refreshMaterial,
    closeMaterial,
    updateMaterialRevision,
    reportViewport,
  } = useReading();
  const {
    state,
    configureSession,
    loadSession,
    newSession,
  } = useChatStateAdapter();

  const [workspace, setWorkspace] = useState<ReadingWorkspace | null>(null);
  const [conversations, setConversations] = useState<ReadingConversation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [transcriptState, setTranscriptState] = useState<{
    key: string;
    rows: TranscriptRow[];
    loaded: number;
    total: number;
    loadingMore: boolean;
  }>({ key: "", rows: [], loaded: 0, total: 0, loadingMore: false });
  const transcriptBufferRef = useRef<{
    key: string;
    materialId: string;
    revision: number;
    unitCount: number;
    rows: TranscriptRow[];
    ranges: Array<[number, number]>;
    inFlight: Set<number>;
    controller: AbortController | null;
  } | null>(null);
  const [organizedNotes, setOrganizedNotes] =
    useState<OrganizedReadingNotes | null>(null);
  const sessionBootRef = useRef("");
  const refreshVersion = useRef(0);
  const appliedResumeMaterial = useRef("");
  const recordedVisit = useRef("");
  const sessionIdParamRef = useRef(sessionIdParam);
  sessionIdParamRef.current = sessionIdParam;
  const [bootedRoute, setBootedRoute] = useState("");
  const routeKey = `${workspaceId}:${sessionIdParam ?? "new"}:${courseId.trim()}`;
  // The conversation that was open when this collection started a new one; it
  // belongs to wherever the learner came from, never to this collection.
  const inheritedSessionRef = useRef<string | null>(null);
  const transcriptRequestRef = useRef(0);

  const refreshConversations = useCallback(async () => {
    const result = await listReadingConversations(workspaceId);
    setConversations(result);
    return result;
  }, [workspaceId]);

  const refresh = useCallback(async () => {
    const version = ++refreshVersion.current;
    const visitKey = workspaceId + ":" + requestedMaterial;
    const studyVideo = recordedVisit.current === visitKey ? "" : requestedMaterial || "@active";
    const [result, sessionRows] = await Promise.all([
      getReadingWorkspace(workspaceId, studyVideo), listReadingConversations(workspaceId),
    ]);
    if (version === refreshVersion.current) {
      recordedVisit.current = visitKey;
      const targetKey = `${workspaceId}:${sessionIdParamRef.current ?? ""}:${requestedMaterial}`;
      const applyingResume = requestedMaterial && appliedResumeMaterial.current !== targetKey;
      if (applyingResume) {
        if (!result.workspace.tabs.some(tab => tab.material.material_id === requestedMaterial))
          throw new Error(t("The saved chapter material is no longer in this collection."));
        // Resume selects its source locally. A different window's active tab
        // must not redirect this task to another textbook.
        result.workspace = {...result.workspace, active_material_id: requestedMaterial};
        appliedResumeMaterial.current = targetKey;
      }
      setWorkspace(previous =>
        !applyingResume &&
        previous?.workspace_id === workspaceId &&
        previous.active_material_id &&
        result.workspace.tabs.some(tab => tab.material.material_id === previous.active_material_id)
          ? { ...result.workspace, active_material_id: previous.active_material_id }
          : result.workspace,
      );
      setConversations(sessionRows);
      setError("");
    }
    return { workspace: result.workspace, sessions: sessionRows };
  }, [workspaceId, requestedMaterial, t]);

  useEffect(() => {
    let cancelled = false;
    // The async refresh owns the initial network hydration for this route.
    void refresh()
      .catch((caught) => {
        if (!cancelled)
          setError(
            caught instanceof Error
              ? caught.message
              : t("This collection could not be opened."),
          );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      refreshVersion.current += 1;
    };
  }, [refresh, t]);

  useEffect(() => {
    setReadingWorkspace(workspaceId);
    return () => {
      setReadingWorkspace(null);
      closeMaterial();
    };
  }, [closeMaterial, workspaceId]);

  const sessionConfiguration = useMemo(
    () => ({ workspaceMode: READING_WORKSPACE_MODE }),
    [],
  );

  const activeTab = useMemo(
    () =>
      workspace?.tabs.find(
        (tab) => tab.material.material_id === workspace.active_material_id,
      ) ??
      workspace?.tabs[0] ??
      null,
    [workspace],
  );

  const activeMaterialId = activeTab?.material.material_id ?? null;
  const locator = useMemo(
    () => createReadingLocator(workspaceId, activeMaterialId),
    [workspaceId, activeMaterialId],
  );
  const setActiveLocator = locator.set;

  const activeTabMaterialId = activeTab?.material?.material_id;
  const activeTabMaterialStatus = activeTab?.material?.status;
  const activeTabMaterialUpdatedAt = activeTab?.material?.updated_at;

  useLayoutEffect(() => {
    if (!activeTabMaterialId || activeTabMaterialStatus !== "ready") {
      closeMaterial();
      return;
    }
    // Let ReadingContext own the request from its first tick. Prefetching the
    // detail here left `loading` false until that fetch completed, so the
    // reader briefly rendered its unavailable state between workspace and
    // material hydration (most visibly in Safari).
    void openMaterial(activeTabMaterialId);
  }, [
    activeTabMaterialId,
    activeTabMaterialStatus,
    activeTabMaterialUpdatedAt,
    closeMaterial,
    openMaterial,
  ]);

  // Poll while anything is still being processed, backing off as the wait
  // grows. A flat 2.5s forever means a source wedged in "processing" quietly
  // hammers the API for as long as the tab stays open.
  useEffect(() => {
    if (
      !workspace?.tabs.some(
        (tab) =>
          tab.material.status === "processing" ||
          tab.material.status === "queued",
      )
    )
      return;
    let attempt = 0;
    let timer = 0;
    let stopped = false;
    const tick = () => {
      attempt += 1;
      void refresh().catch(() => {
        if (!stopped) setNotice(t("This collection could not be opened."));
      }).finally(() => {
        if (stopped) return;
        timer = window.setTimeout(
          tick,
          Math.min(2500 * 2 ** Math.floor(attempt / 4), 30_000),
        );
      });
    };
    timer = window.setTimeout(tick, 2500);
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [refresh, t, workspace]);

  useEffect(() => {
    if (!workspace || workspace.workspace_id !== workspaceId || loading) return;
    const bootKey = `${workspaceId}:${sessionIdParam ?? "new"}:${courseId.trim()}`;
    if (sessionBootRef.current === bootKey) return;
    sessionBootRef.current = bootKey;

    // The URL catching up with the session the first turn just created is not
    // a request to open a different conversation — the transcript on screen
    // already IS that conversation. Reloading it here would swap a streaming
    // answer for whatever partial row the backend has written so far.
    if (sessionIdParam && sessionIdParam === state.sessionId) return;
    const controller = new AbortController();
    let completed = false;

    void (async () => {
      try {
        // The URL is the truth about which conversation is open, the same
        // rule /chat follows: `/reading/<ws>/sessions/<id>` opens that conversation,
        // `/reading/<ws>` is a *new* one. This used to reopen the most recent
        // conversation instead, so arriving from the library — which links to
        // the bare collection URL — dropped the reader into an old transcript
        // they had not asked for.
        //
        // A conversation with nothing in it is a local draft, never a row:
        // the backend attaches the session to this workspace when the first
        // turn runs (see `turn_runtime`), so opening a collection and walking
        // away no longer litters it with empty conversations.
        const scopedSessionConfiguration = courseSessionConfiguration(
          sessionConfiguration,
          courseId,
        );
        if (sessionIdParam) {
          await loadSession(sessionIdParam, { signal: controller.signal });
          if (controller.signal.aborted) return;
          configureSession(scopedSessionConfiguration, sessionIdParam);
        } else {
          inheritedSessionRef.current = state.sessionId;
          newSession({ ...sessionConfiguration, capability: null });
        }
        completed = true;
        setBootedRoute(bootKey);
      } catch (caught) {
        if (controller.signal.aborted) return;
        sessionBootRef.current = "";
        setError(
          caught instanceof Error
            ? caught.message
            : t("The reading conversation could not be loaded."),
        );
      }
    })();
    return () => {
      controller.abort();
      if (!completed && sessionBootRef.current === bootKey) sessionBootRef.current = "";
    };
  }, [
    configureSession,
    courseId,
    loadSession,
    loading,
    newSession,
    sessionIdParam,
    sessionConfiguration,
    state.sessionId,
    t,
    workspace,
    workspaceId,
  ]);

  const transcriptKey =
    transcriptScope && material?.unit === "segment"
      ? transcriptCacheKey(transcriptScope, material.material_id, material.revision ?? 1)
      : "";
  const cachedTranscript = useMemo(
    () =>
      transcriptScope && material?.unit === "segment"
        ? getCachedTranscript(transcriptScope, material.material_id, material.revision ?? 1)
        : null,
    [transcriptScope, material?.material_id, material?.revision, material?.unit],
  );
  const transcript =
    material?.unit !== "segment"
      ? []
      : transcriptState.key === transcriptKey
        ? transcriptState.rows
        : cachedTranscript?.rows ?? [];
  const transcriptProgress =
    material?.unit !== "segment"
      ? { loaded: 0, total: 0, loadingMore: false }
      : transcriptState.key === transcriptKey
        ? {
            loaded: transcriptState.loaded,
            total: transcriptState.total,
            loadingMore: transcriptState.loadingMore,
          }
        : cachedTranscript
          ? {
              loaded: cachedTranscript.unitCount,
              total: cachedTranscript.unitCount,
              loadingMore: false,
            }
          : {
              loaded: 0,
              total: material?.unit_count ?? 0,
              loadingMore: false,
            };

  const countLoadedRanges = useCallback(
    (ranges: ReadonlyArray<readonly [number, number]>) =>
      ranges.reduce((sum, [a, b]) => sum + Math.max(0, b - a + 1), 0),
    [],
  );

  const ensureTranscriptRange = useCallback(
    async (firstLocator: number, count = 200) => {
      const buf = transcriptBufferRef.current;
      if (!transcriptScope || !buf || !material || material.unit !== "segment") return;
      const key = transcriptCacheKey(transcriptScope, material.material_id, material.revision ?? 1);
      if (buf.key !== key || buf.controller?.signal.aborted) return;
      const safeFirst = Math.max(1, Math.min(firstLocator, Math.max(1, buf.unitCount)));
      const safeLast = Math.min(buf.unitCount, safeFirst + Math.min(500, Math.max(1, count)) - 1);
      if (buf.unitCount <= 0 || isLocatorRangeLoaded(buf.ranges, safeFirst, safeLast)) return;
      if (buf.inFlight.has(safeFirst)) return;
      buf.inFlight.add(safeFirst);
      try {
        const page = await getReadingTranscriptPage(buf.materialId, buf.revision, {
          first: safeFirst,
          limit: Math.min(500, Math.max(1, count)),
          signal: buf.controller?.signal,
        });
        if (buf.key !== key || buf.controller?.signal.aborted) return;
        for (const seg of page.segments) {
          if (seg.text === "[Transcript unavailable for this video.]") continue;
          const idx = seg.locator - 1;
          if (idx >= 0 && idx < buf.rows.length) {
            buf.rows[idx] = {
              locator: seg.locator,
              title: seg.title || `${seg.locator}`,
              text: seg.text,
              sourceHref: seg.source_href,
              loaded: true,
            };
          }
        }
        const pageEnd = page.segments.length
          ? page.segments[page.segments.length - 1].locator
          : safeFirst;
        buf.ranges = mergeTranscriptRanges(buf.ranges, [page.first_locator, pageEnd]);
        const nextMissing = nextMissingLocator(buf.ranges, buf.unitCount);
        const loadedCount = countLoadedRanges(buf.ranges);
        const nextRows = buf.rows.filter(
          (row) => row.loaded !== false || buf.unitCount > 80,
        );
        if (nextMissing === null) {
          setCachedTranscript({
            scope: transcriptScope,
            materialId: buf.materialId,
            revision: buf.revision,
            unitCount: buf.unitCount,
            rows: nextRows,
            loadedRanges: buf.ranges,
            complete: true,
          });
        }
        setTranscriptState({
          key,
          rows: [...nextRows],
          loaded: loadedCount,
          total: buf.unitCount,
          loadingMore: nextMissing !== null,
        });
      } catch {
        // Handled by main loader / aborted cleanly on leave.
      } finally {
        buf.inFlight.delete(safeFirst);
      }
    },
    [countLoadedRanges, material, transcriptScope],
  );

  const materialUnitRefs = material?.unit_refs;
  const segMaterialId = material?.material_id ?? "";
  const segUnit = material?.unit;
  const segRevision = material?.revision ?? 1;
  useEffect(() => {
    if (!transcriptScope || !segMaterialId || segUnit !== "segment") return;
    const revision = segRevision;
    const key = transcriptCacheKey(transcriptScope, segMaterialId, revision);
    const cached = getCachedTranscript(transcriptScope, segMaterialId, revision);
    if (cached?.complete) return;

    const requestId = ++transcriptRequestRef.current;
    const controller = new AbortController();
    const materialIdSnapshot = segMaterialId;
    const unitRefsSnapshot = materialUnitRefs ?? [];

    const run = async () => {
      try {
        if (typeof getReadingTranscriptPage !== "function") {
          throw { fallbackLegacy: true };
        }
        const firstPage = await getReadingTranscriptPage(materialIdSnapshot, revision, {
          first: 1,
          limit: 200,
          signal: controller.signal,
        });
        if (controller.signal.aborted || transcriptRequestRef.current !== requestId) return;
        const unitCount = Math.max(firstPage.unit_count, firstPage.segments.length);
        const rows: TranscriptRow[] = createPlaceholderTranscript(unitCount, unitRefsSnapshot);
        for (const seg of firstPage.segments) {
          if (seg.text === "[Transcript unavailable for this video.]") continue;
          const idx = seg.locator - 1;
          if (idx >= 0 && idx < rows.length) {
            rows[idx] = {
              locator: seg.locator,
              title: seg.title || `${seg.locator}`,
              text: seg.text,
              sourceHref: seg.source_href,
              loaded: true,
            };
          }
        }
        const firstEnd = firstPage.segments.length
          ? firstPage.segments[firstPage.segments.length - 1].locator
          : 0;
        let ranges: Array<[number, number]> = firstEnd >= firstPage.first_locator
          ? [[firstPage.first_locator, firstEnd]]
          : [];
        const buf = {
          key,
          materialId: materialIdSnapshot,
          revision,
          unitCount,
          rows,
          ranges,
          inFlight: new Set<number>(),
          controller,
        };
        transcriptBufferRef.current = buf;

        const publish = (loadingMore: boolean) => {
          const filtered = buf.unitCount > 80
            ? buf.rows
            : buf.rows.filter((row) => row.loaded !== false);
          if (!loadingMore) {
            setCachedTranscript({
              scope: transcriptScope,
              materialId: materialIdSnapshot,
              revision,
              unitCount: buf.unitCount,
              rows: filtered,
              loadedRanges: buf.ranges,
              complete: true,
            });
          }
          setTranscriptState({
            key,
            rows: [...filtered],
            loaded: countLoadedRanges(buf.ranges),
            total: buf.unitCount,
            loadingMore,
          });
        };

        const initialNext = nextMissingLocator(buf.ranges, unitCount);
        publish(initialNext !== null);

        const resumedLocator = locator.get();
        if (
          resumedLocator > 200 &&
          resumedLocator <= unitCount &&
          !isLocatorRangeLoaded(buf.ranges, resumedLocator, resumedLocator)
        ) {
          const priorityFirst = Math.max(1, resumedLocator - 50);
          const priorityPage = await getReadingTranscriptPage(materialIdSnapshot, revision, {
            first: priorityFirst,
            limit: 200,
            signal: controller.signal,
          });
          if (controller.signal.aborted || transcriptRequestRef.current !== requestId) return;
          for (const seg of priorityPage.segments) {
            if (seg.text === "[Transcript unavailable for this video.]") continue;
            const idx = seg.locator - 1;
            if (idx >= 0 && idx < buf.rows.length) {
              buf.rows[idx] = {
                locator: seg.locator,
                title: seg.title || `${seg.locator}`,
                text: seg.text,
                sourceHref: seg.source_href,
                loaded: true,
              };
            }
          }
          if (priorityPage.segments.length) {
            const pEnd = priorityPage.segments[priorityPage.segments.length - 1].locator;
            buf.ranges = mergeTranscriptRanges(buf.ranges, [priorityPage.first_locator, pEnd]);
            publish(nextMissingLocator(buf.ranges, unitCount) !== null);
          }
        }

        let batchCounter = 0;
        let cursor = nextMissingLocator(buf.ranges, unitCount);
        while (cursor !== null) {
          await new Promise<void>((resolve) => {
            const timer = window.setTimeout(resolve, 0);
            controller.signal.addEventListener(
              "abort",
              () => {
                window.clearTimeout(timer);
                resolve();
              },
              { once: true },
            );
          });
          if (controller.signal.aborted || transcriptRequestRef.current !== requestId) return;

          const page = await getReadingTranscriptPage(materialIdSnapshot, revision, {
            first: cursor,
            limit: 500,
            signal: controller.signal,
          });
          if (controller.signal.aborted || transcriptRequestRef.current !== requestId) return;
          if (!page.segments.length) break;
          for (const seg of page.segments) {
            if (seg.text === "[Transcript unavailable for this video.]") continue;
            const idx = seg.locator - 1;
            if (idx >= 0 && idx < buf.rows.length) {
              buf.rows[idx] = {
                locator: seg.locator,
                title: seg.title || `${seg.locator}`,
                text: seg.text,
                sourceHref: seg.source_href,
                loaded: true,
              };
            }
          }
          const pageEnd = page.segments[page.segments.length - 1].locator;
          ranges = mergeTranscriptRanges(buf.ranges, [page.first_locator, pageEnd]);
          buf.ranges = ranges;
          cursor = nextMissingLocator(buf.ranges, unitCount, pageEnd + 1);
          batchCounter += 1;
          if (cursor === null || batchCounter % 2 === 0) {
            publish(cursor !== null);
          }
        }
      } catch (caught) {
        if (controller.signal.aborted || transcriptRequestRef.current !== requestId) return;
        if (caught instanceof ReadingApiError && caught.status === 409) {
          clearTranscriptCache(transcriptScope, materialIdSnapshot);
          void refresh();
          return;
        }
        const shouldFallback =
          (typeof caught === "object" && caught !== null && "fallbackLegacy" in caught) ||
          (caught instanceof ReadingApiError && (caught.status === 404 || caught.status === 405));
        if (shouldFallback) {
          try {
            const payload = await getReadingTranscript(materialIdSnapshot, {
              signal: controller.signal,
            });
            if (controller.signal.aborted || transcriptRequestRef.current !== requestId) return;
            const rows: TranscriptRow[] = payload.segments
              .filter((row) => row.text !== "[Transcript unavailable for this video.]")
              .map((row) => ({
                locator: row.locator,
                title: row.title || `${row.locator}`,
                text: row.text,
                sourceHref: row.source_href,
                loaded: true,
              }));
            setCachedTranscript({
              scope: transcriptScope,
              materialId: materialIdSnapshot,
              revision,
              unitCount: rows.length,
              rows,
              loadedRanges: rows.length ? [[1, rows.length]] : [],
              complete: !payload.truncated,
            });
            setTranscriptState({
              key,
              rows,
              loaded: rows.length,
              total: rows.length,
              loadingMore: false,
            });
            return;
          } catch {
            // Fall through to notice below.
          }
        }
        if (transcriptRequestRef.current === requestId && !controller.signal.aborted) {
          setTranscriptState({
            key,
            rows: [],
            loaded: 0,
            total: 0,
            loadingMore: false,
          });
          setNotice(t("This transcript could not be loaded."));
        }
      }
    };

    void run();
    return () => {
      controller.abort();
      if (transcriptBufferRef.current?.controller === controller) {
        transcriptBufferRef.current = null;
      }
    };
  }, [countLoadedRanges, locator, materialUnitRefs, refresh, segMaterialId, segRevision, segUnit, transcriptScope, t]);

  const activeConversation = useMemo(
    () =>
      conversations.find((row) => row.session_id === state.sessionId) ??
      conversations.find((row) => row.session_id === sessionIdParam) ??
      null,
    [conversations, sessionIdParam, state.sessionId],
  );

  const linkedSessionIds = useMemo(
    () => activeConversation?.linked_session_ids ?? [],
    [activeConversation],
  );

  /* ── Bookmarks ────────────────────────────────────────────────────────
     Kept here rather than inside the reader because two surfaces read them:
     the reader's own toolbar (is *this* page kept?) and the outline panel
     (the list, and jumping to one). Two copies would drift the moment either
     one added a bookmark. */
  const materialId = material?.material_id ?? "";
  const [loadedBookmarks, setLoadedBookmarks] = useState<{
    materialId: string;
    rows: ReadingBookmark[];
  }>({ materialId: "", rows: [] });
  // Derived rather than stored: switching material has to drop the previous
  // one's bookmarks in the same render it switches, and an effect that called
  // setState to clear them would both show the wrong list for a frame and
  // trip the compiler's set-state-in-effect rule.
  const bookmarks =
    loadedBookmarks.materialId === materialId
      ? loadedBookmarks.rows
      : NO_BOOKMARKS;

  useEffect(() => {
    if (!materialId) return;
    let cancelled = false;
    void listBookmarks(materialId)
      .then((rows) => {
        if (!cancelled) setLoadedBookmarks({ materialId, rows });
      })
      .catch(() => {
        if (!cancelled) setLoadedBookmarks({ materialId, rows: [] });
      });
    return () => {
      cancelled = true;
    };
  }, [materialId]);

  // One control, both directions: the toolbar button reads "is this page
  // kept?" off the same list it writes to, so pressing it again removes what
  // the last press added.
  const toggleBookmark = useCallback(
    async (locator: number, label = "") => {
      if (!materialId) return;
      const existing = bookmarks.find((row) => row.locator === locator);
      try {
        if (existing) {
          await deleteBookmark(materialId, existing.bookmark_id);
        } else {
          await addBookmark(materialId, locator, label);
        }
        setLoadedBookmarks({
          materialId,
          rows: await listBookmarks(materialId),
        });
      } catch (caught) {
        setNotice(
          caught instanceof Error
            ? caught.message
            : t("That bookmark could not be saved."),
        );
      }
    },
    [bookmarks, materialId, t],
  );

  const removeBookmark = useCallback(
    async (bookmarkId: string) => {
      if (!materialId) return;
      try {
        await deleteBookmark(materialId, bookmarkId);
        setLoadedBookmarks({
          materialId,
          rows: await listBookmarks(materialId),
        });
      } catch (caught) {
        setNotice(
          caught instanceof Error
            ? caught.message
            : t("That bookmark could not be removed."),
        );
      }
    },
    [materialId, t],
  );

  const switchMaterial = useCallback(
    async (candidate: ReadingLibraryMaterial) => {
      if (!workspace || candidate.material_id === workspace.active_material_id)
        return;
      try {
        const updated = await activateReadingMaterial(
          workspace.workspace_id,
          candidate.material_id,
        );
        setWorkspace(updated);

      } catch (caught) {
        // Without this the tab click is a no-op with no explanation, which is
        // indistinguishable from the click not registering at all.
        setNotice(
          caught instanceof Error
            ? caught.message
            : t("This material could not be opened."),
        );
      }
    },
    [t, workspace],
  );

  useEffect(() => {
    const onReaderAction = (event: Event) => {
      const detail = (event as CustomEvent<ReaderActionPayload>).detail;
      if (detail?.reader_action !== "switch_tab" || !detail.material_id) return;
      const candidate = workspace?.tabs.find(
        (tab) => tab.material.material_id === detail.material_id,
      )?.material;
      if (candidate) void switchMaterial(candidate);
    };
    window.addEventListener(READER_ACTION_EVENT, onReaderAction);
    return () =>
      window.removeEventListener(READER_ACTION_EVENT, onReaderAction);
  }, [switchMaterial, workspace?.tabs]);

  const removeMaterial = useCallback(
    async (candidate: ReadingLibraryMaterial) => {
      if (!workspace) return;
      setWorkspace(
        await removeReadingWorkspaceMaterial(
          workspace.workspace_id,
          candidate.material_id,
        ),
      );
    },
    [workspace],
  );

  // The same gesture /chat's "new chat" makes: reset to a local draft and
  // navigate to the URL that *means* "new". No row is written until the
  // learner actually says something, and the title is then the one the model
  // writes from that first turn rather than a placeholder every conversation
  // shares.
  //
  // Deliberately does not cancel the streaming turn. It used to, copying
  // /chat — and copying its bug: the turn being cancelled belongs to the
  // conversation being navigated *away* from, so starting a new one killed
  // the previous answer mid-flight.
  const newConversation = useCallback(() => {
    if (!workspace) return;
    newSession({ ...sessionConfiguration, capability: null });
    const nextRoute = workspace.active_material_id
      ? readingMaterialRoute(workspace.workspace_id, workspace.active_material_id)
      : readingCollectionRoute(workspace.workspace_id);
    router.push(nextRoute);
  }, [
    newSession,
    router,
    sessionConfiguration,
    workspace,
  ]);

  // When the first turn assigns a session id, put it in the URL and let the
  // conversation menu see the row the backend just attached. Without it a
  // draft conversation would stay on the bare collection URL and a refresh
  // would silently start over.
  //
  // The URL is written with the native history API rather than `router.replace`
  // on purpose. `/reading/<ws>` and `/reading/<ws>/sessions/<id>` are different
  // route matches, and App Router treats moving between them — even within one
  // catch-all segment, which was tried — as a navigation: it unmounted the
  // whole workspace and mounted it again mid-answer. Measured, that meant the
  // reader's subtree left the DOM, "Opening collection…" painted for a frame,
  // the material was re-fetched and the page the learner was on reset to 1.
  // Asking the first question of a conversation blinked the entire screen.
  //
  // Nothing about that navigation was real: the learner stayed exactly where
  // they were and the conversation they are watching stream is the one being
  // named. So the address bar is corrected in place and `usePathname` — which
  // does follow the native API — keeps `sessionIdParam` honest for refreshes,
  // links and the back button.
  //
  // Only once this collection has started its own draft. Until the boot above
  // runs, `state.sessionId` is still whatever conversation was open before the
  // learner came here (a /chat thread, say); naming it in the URL made the boot
  // take it for this collection's conversation and keep it, so the reader's
  // questions went to that unrelated thread without the page or selection.
  useEffect(() => {
    if (!state.sessionId || sessionIdParam || bootedRoute !== routeKey) return;
    let active = true;
    if (state.sessionId === inheritedSessionRef.current) return;
    const baseSessionUrl = readingSessionRoute(workspaceId, state.sessionId);
    const activeMat = requestedMaterial || workspace?.active_material_id || "";
    const nextUrl = (() => {
      if (typeof window === "undefined") return baseSessionUrl;
      const target = new URL(baseSessionUrl, window.location.origin);
      const existing = new URLSearchParams(window.location.search);
      for (const [k, v] of existing.entries()) {
        if (!target.searchParams.has(k)) target.searchParams.set(k, v);
      }
      if (activeMat && !target.searchParams.has("material")) {
        target.searchParams.set("material", activeMat);
      }
      return `${target.pathname}${target.search}${target.hash}`;
    })();
    window.history.replaceState(null, "", nextUrl);
    void listReadingConversations(workspaceId)
      .then(rows => { if (active) setConversations(rows); })
      .catch(() => {});
    return () => { active = false; };
  }, [
    bootedRoute,
    requestedMaterial,
    routeKey,
    sessionIdParam,
    state.sessionId,
    workspace?.active_material_id,
    workspaceId,
  ]);

  const organizeNotes = useCallback(async () => {
    if (!workspace) return;
    try {
      setNotice(t("Organizing notes…"));
      const notes = await organizeReadingNotes(workspace.workspace_id);
      setOrganizedNotes(notes);
      setNotice(t("Notes organized, each one citing where it came from."));
    } catch (caught) {
      setNotice(
        caught instanceof Error
          ? caught.message
          : t("Could not organize notes."),
      );
    }
  }, [t, workspace]);

  const buildMasteryPath = useCallback(
    async (bookId: string) => {
      if (!workspace) return;
      const cleanBookId = bookId.trim();
      const taskId = `mastery:reading:${workspace.workspace_id}:${cleanBookId || Date.now()}`;
      const label = workspace.title || cleanBookId || t("Mastery Path");
      const targetHref = cleanBookId
        ? masteryTopicRoute(cleanBookId, activeWorkspaceId())
        : "/learning/mastery";
      registerBackgroundTask({
        id: taskId,
        kind: "mastery",
        label,
        href: targetHref,
        workspaceId: activeWorkspaceId() || null,
        startedAt: Date.now(),
        meta: { masteryPathId: cleanBookId || null },
      });
      try {
        setNotice(t("Building Mastery Path…"));
        await generateMasteryPathFromReading(
          workspace.workspace_id,
          cleanBookId,
        );
        setNotice(t("Mastery Path created. Open Learning Space to begin."));
        completeBackgroundTask(taskId, {
          status: "completed",
          label,
          href: targetHref,
          message: t("studio.taskMasteryCompletedNotice", {
            title: label,
            defaultValue: 'Study path "{{title}}" is ready',
          }),
          actionLabel: t("studio.taskCompletedReturnBtn"),
          isViewing:
            typeof window !== "undefined" &&
            decodeTaskPathname(window.location.pathname) === decodeTaskPathname(targetHref),
          onNavigate: (href) => navigateTask(href, router.push),
        });
      } catch (caught) {
        const msg =
          caught instanceof Error
            ? caught.message
            : t("Mastery Path creation failed.");
        setNotice(msg);
        completeBackgroundTask(taskId, {
          status: "error",
          label,
          href: readingCollectionRoute(workspace.workspace_id),
          message: msg,
          actionLabel: t("studio.taskCompletedReturnBtn"),
          isViewing:
            typeof window !== "undefined" &&
            window.location.pathname.includes(workspace.workspace_id),
          onNavigate: (href) => navigateTask(href, router.push),
        });
        throw caught;
      }
    },
    [router, t, workspace],
  );

  const renameWorkspace = useCallback(
    async (title: string) => {
      if (!workspace) return;
      if (!title?.trim() || title.trim() === workspace.title) return;
      setWorkspace(
        await updateReadingWorkspace(workspace.workspace_id, {
          title: title.trim(),
        }),
      );
    },
    [workspace],
  );

  const saveConversationLinks = useCallback(
    async (ids: string[]) => {
      if (!activeConversation) return;
      for (const id of ids) {
        if (!linkedSessionIds.includes(id)) {
          await linkReadingConversation(
            workspaceId,
            activeConversation.session_id,
            id,
          );
        }
      }
      for (const id of linkedSessionIds) {
        if (!ids.includes(id)) {
          await unlinkReadingConversation(
            workspaceId,
            activeConversation.session_id,
            id,
          );
        }
      }
      setConversations(await listReadingConversations(workspaceId));
    },
    [activeConversation, linkedSessionIds, workspaceId],
  );

  const [subtitleEditable, setSubtitleEditable] = useState(() => {
    const policy =
      typeof authLib.cachedAuthStatusSnapshot === "function"
        ? authLib.cachedAuthStatusSnapshot()?.learning_policy
        : null;
    return !(policy && policy.reading?.allow_upload === false);
  });

  useEffect(() => {
    const syncEditable = () => {
      const policy =
        typeof authLib.cachedAuthStatusSnapshot === "function"
          ? authLib.cachedAuthStatusSnapshot()?.learning_policy
          : null;
      setSubtitleEditable(!(policy && policy.reading?.allow_upload === false));
    };
    syncEditable();
    if (typeof window === "undefined") return;
    const eventName =
      authLib.AUTH_STATUS_UPDATED_EVENT ?? "deeptutor:auth-status-updated";
    window.addEventListener(eventName, syncEditable);
    return () => {
      window.removeEventListener(eventName, syncEditable);
    };
  }, [owner]);

  const applySubtitleCueCorrection = useCallback(
    (saved: SubtitleCueDetail) => {
      const prevRevision = material?.material_id === saved.material_id ? (material.revision ?? 1) : saved.revision;
      const newKey = transcriptScope
        ? transcriptCacheKey(transcriptScope, saved.material_id, saved.revision)
        : "";
      const buf = transcriptBufferRef.current;
      let completeRows: TranscriptRow[] | null = null;
      let completeUnitCount = 0;
      let completeRanges: [number, number][] = [];

      if (buf && buf.materialId === saved.material_id) {
        const idx = saved.locator - 1;
        if (idx >= 0 && idx < buf.rows.length && buf.rows[idx]) {
          buf.rows[idx] = { ...buf.rows[idx], text: saved.text };
        } else {
          const pos = buf.rows.findIndex((row) => row.locator === saved.locator);
          if (pos >= 0) buf.rows[pos] = { ...buf.rows[pos], text: saved.text };
        }
        buf.revision = saved.revision;
        if (newKey) buf.key = newKey;
        if (nextMissingLocator(buf.ranges, buf.unitCount) === null) {
          completeRows = buf.rows
            .filter((row) => row.loaded !== false || buf.unitCount > 80)
            .map((row) => (row.locator === saved.locator ? { ...row, text: saved.text } : row));
          completeUnitCount = buf.unitCount;
          completeRanges = buf.ranges.map(([start, end]) => [start, end]);
        }
      } else if (transcriptScope) {
        const prevCached = getCachedTranscript(transcriptScope, saved.material_id, prevRevision);
        if (prevCached?.complete) {
          completeRows = prevCached.rows.map((row) =>
            row.locator === saved.locator ? { ...row, text: saved.text } : row,
          );
          completeUnitCount = prevCached.unitCount;
          completeRanges = prevCached.loadedRanges.map(([start, end]) => [start, end]);
        }
      }

      if (transcriptScope && saved.revision !== prevRevision) {
        clearTranscriptCache(transcriptScope, saved.material_id);
      }
      if (transcriptScope && completeRows) {
        setCachedTranscript({
          scope: transcriptScope,
          materialId: saved.material_id,
          revision: saved.revision,
          unitCount: completeUnitCount,
          rows: completeRows,
          loadedRanges: completeRanges,
          complete: true,
        });
      }

      setTranscriptState((prev) => {
        const source = completeRows
          ? completeRows
          : prev.rows.map((row) =>
              row.locator === saved.locator ? { ...row, text: saved.text } : row,
            );
        return {
          key: newKey || prev.key,
          rows: source,
          loaded: completeRows ? completeRows.length : prev.loaded,
          total: completeRows ? completeUnitCount : prev.total,
          loadingMore: completeRows ? false : prev.loadingMore,
        };
      });

      updateMaterialRevision?.(saved.material_id, saved.revision);
    },
    [material?.material_id, material?.revision, transcriptScope, updateMaterialRevision],
  );

  return {
    workspace,
    setWorkspace,
    conversations,
    setConversations,
    loading,
    error,
    notice,
    refreshConversations,
    setNotice,
    material,
    annotations,
    activeTab,
    activeConversation,
    linkedSessionIds,
    locator,
    setActiveLocator,
    bookmarks,
    toggleBookmark,
    removeBookmark,
    transcript,
    transcriptProgress,
    ensureTranscriptRange,
    subtitleEditable,
    applySubtitleCueCorrection,
    organizedNotes,
    setOrganizedNotes,
    refresh,
    refreshMaterial,
    switchMaterial,
    removeMaterial,
    newConversation,
    organizeNotes,
    buildMasteryPath,
    renameWorkspace,
    saveConversationLinks,
    reportViewport,
  };
}
