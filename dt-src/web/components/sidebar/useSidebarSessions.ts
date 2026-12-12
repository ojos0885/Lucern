"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { notify } from "@/lib/notifications";
import { readClientCache } from "@/lib/client-cache";
import { listSessionPage, sessionWorkspaceId, type SessionIndexPage, type SessionSummary } from "@/lib/session-api";
import type { MasteryTopicLabel } from "@/lib/learning-api";
import type { ReadingCollectionLabel } from "@/lib/reading-workspace-api";

function key(row: SessionSummary) {
  return JSON.stringify([sessionWorkspaceId(row), row.session_id]);
}

export function useSidebarSessions() {
  const { t } = useTranslation();
  const [initial] = useState(() =>
    readClientCache<SessionIndexPage>("sessions:page:account:0", { allowStale: true }),
  );
  const [sessions, setSessions] = useState(initial?.sessions ?? []);
  const [cursor, setCursor] = useState(initial?.next_cursor);
  const [masteryTopics, setMasteryTopics] = useState<MasteryTopicLabel[]>([]);
  const [readingCollections, setReadingCollections] = useState<ReadingCollectionLabel[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(!initial);
  const [loadingMoreSessions, setLoadingMore] = useState(false);
  const hasLoadedSessionsRef = useRef(!!initial);
  const sequence = useRef(0);
  const pending = useRef(false);
  useEffect(() => () => { sequence.current++; }, []);

  // Legacy edit actions still carry a bare id. Never use the first match
  // when a second page contains the same id in a different store.
  const sessionForAction = useCallback((id: string) => {
    const matches = sessions.filter(row => row.session_id === id);
    if (matches.length === 1) return matches[0];
    notify([t("Workspace"), t(matches.length ? "Ambiguous" : "Currently unavailable")].join(" · "), {
      tone: "error",
    });
    return undefined;
  }, [sessions, t]);

  const refreshSessions = useCallback(async (force = false) => {
    const seq = ++sequence.current;
    pending.current = true;
    if (!hasLoadedSessionsRef.current) setLoadingSessions(true);
    setLoadingMore(false);
    // Headings are optional. A slow or offline label source must not delay page one.
    void import("@/lib/learning-api")
      .then((mod) => mod.fetchMasteryTopicIndex())
      .then((labels) => { if (seq === sequence.current) setMasteryTopics(labels); })
      .catch(() => {});
    void import("@/lib/reading-workspace-api")
      .then((mod) => mod.fetchReadingCollectionIndex())
      .then((labels) => { if (seq === sequence.current) setReadingCollections(labels); })
      .catch(() => {});
    try {
      const page = await listSessionPage(undefined, force);
      if (seq !== sequence.current) return;
      setSessions(page.sessions);
      setCursor(page.next_cursor);
      hasLoadedSessionsRef.current = true;
    } catch (error) {
      if (seq === sequence.current) console.error("Failed to load sessions", error);
    } finally {
      if (seq === sequence.current) {
        pending.current = false;
        setLoadingSessions(false);
      }
    }
  }, []);

  const loadMore = useCallback(async () => {
    if (!cursor || pending.current) return;
    const seq = sequence.current;
    pending.current = true;
    setLoadingMore(true);
    try {
      const page = await listSessionPage(cursor, true);
      if (seq !== sequence.current) return;
      setSessions((previous) => {
        const seen = new Set(previous.map(key));
        return [...previous, ...page.sessions.filter((row) => !seen.has(key(row)))];
      });
      setCursor(page.next_cursor);
    } catch (error) {
      if (seq === sequence.current) console.error("Failed to load more sessions", error);
    } finally {
      if (seq === sequence.current) {
        pending.current = false;
        setLoadingMore(false);
      }
    }
  }, [cursor]);

  return {
    sessions, setSessions, sessionForAction, masteryTopics, readingCollections, hasLoadedSessionsRef,
    refreshSessions, loadingSessions, loadingMoreSessions, onLoadMoreSessions: cursor ? loadMore : undefined,
  };
}
