"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { browserStorage } from "@/shared/storage";
import type { FastAskTurn } from "@/lib/reading-fast-ask";
import {
  DRILL_FORMULA_STEP_EVENT,
  DRILL_SELECTION_BRANCH_EVENT,
  type DrillBudgetInfo,
  type DrillExportResult,
  type DrillFormulaStepDetail,
  type DrillNodeRequestInput,
  type DrillSelectionBranchDetail,
  type DrillTreeNode,
  type DrillViewMode,
} from "../model/types";
import {
  buildChildrenMap,
  buildClientFallbackMarkdown,
  fastTurnToRootNode,
  parseFormulaStepEvent,
  resolveReadingDrillScope,
  triggerMarkdownDownload,
} from "../model/tree-utils";
import {
  clearDrillTreeSession,
  deleteDrillTreeNode,
  DrillApiError,
  exportDrillTreeMarkdownApi,
  fetchDrillTree,
  streamDrillNode,
  upsertDrillNode,
} from "../transport/drill-tree-api";

const VIEW_MODE_STORAGE_KEY = "dt.reading.drillViewMode.v1";
const PROVISIONAL_SESSION_PREFIX = "reading-drill:";

const locationListeners = new Set<() => void>();
let origPushState: History["pushState"] | null = null;
let origReplaceState: History["replaceState"] | null = null;
let historyHookRefCount = 0;

function notifyLocationListeners(): void {
  for (const listener of locationListeners) listener();
}

function subscribeBrowserLocation(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  locationListeners.add(listener);
  const onNav = () => listener();
  window.addEventListener("popstate", onNav);
  window.addEventListener("hashchange", onNav);
  if (historyHookRefCount === 0) {
    origPushState = window.history.pushState;
    origReplaceState = window.history.replaceState;
    window.history.pushState = function patchedPushState(...args) {
      const ret = origPushState!.apply(this, args);
      notifyLocationListeners();
      return ret;
    };
    window.history.replaceState = function patchedReplaceState(...args) {
      const ret = origReplaceState!.apply(this, args);
      notifyLocationListeners();
      return ret;
    };
  }
  historyHookRefCount += 1;
  return () => {
    locationListeners.delete(listener);
    window.removeEventListener("popstate", onNav);
    window.removeEventListener("hashchange", onNav);
    historyHookRefCount = Math.max(0, historyHookRefCount - 1);
    if (historyHookRefCount === 0 && origPushState && origReplaceState) {
      window.history.pushState = origPushState;
      window.history.replaceState = origReplaceState;
      origPushState = null;
      origReplaceState = null;
    }
  };
}

function getBrowserLocationSnapshot(): string {
  if (typeof window === "undefined") return "";
  return `${window.location?.pathname || ""}::${window.location?.search || ""}`;
}

function readStoredViewMode(): DrillViewMode {
  const raw = browserStorage.readRaw("local", VIEW_MODE_STORAGE_KEY);
  return raw === "timeline" ? "timeline" : "tree";
}

interface ScopedDrillState {
  sessionId: string;
  workspaceId: string;
  nodes: DrillTreeNode[];
  collapsedIds: Set<string>;
  activeSiblingByParent: Record<string, string>;
  expandedAllSiblingsByParent: Record<string, boolean>;
  focusedNodeId: string | null;
  lastBudget: DrillBudgetInfo | null;
}

function createEmptyScopedState(sessionId: string, workspaceId = ""): ScopedDrillState {
  return {
    sessionId,
    workspaceId,
    nodes: [],
    collapsedIds: new Set(),
    activeSiblingByParent: {},
    expandedAllSiblingsByParent: {},
    focusedNodeId: null,
    lastBudget: null,
  };
}

function isProvisionalRebind(
  prevSessionId: string,
  prevWorkspaceId: string,
  nextSessionId: string,
  nextWorkspaceId: string,
): boolean {
  if (!prevSessionId || !nextSessionId || prevSessionId === nextSessionId) return false;
  if (!prevSessionId.startsWith(PROVISIONAL_SESSION_PREFIX)) return false;
  if (prevWorkspaceId !== nextWorkspaceId) return false;
  if (!nextSessionId.startsWith(PROVISIONAL_SESSION_PREFIX)) return true;
  // Also allow refining reading-drill:<workspaceId|default> -> reading-drill:<materialId>
  return (
    prevSessionId === `${PROVISIONAL_SESSION_PREFIX}${prevWorkspaceId}` ||
    prevSessionId === `${PROVISIONAL_SESSION_PREFIX}default`
  );
}

function ensureScopedBase(
  prev: ScopedDrillState,
  sessionId: string,
  workspaceId = "",
): ScopedDrillState {
  if (prev.sessionId === sessionId) return prev;
  if (
    prev.nodes.length > 0 &&
    isProvisionalRebind(prev.sessionId, prev.workspaceId, sessionId, workspaceId)
  ) {
    return {
      ...prev,
      sessionId,
      workspaceId,
      nodes: prev.nodes.map((n) => ({ ...n, session_id: sessionId })),
    };
  }
  return createEmptyScopedState(sessionId, workspaceId);
}

export interface UseDrillTreeOptions {
  turns: FastAskTurn[];
  language: "zh" | "en";
  sessionId?: string;
  workspaceId?: string;
  materialId?: string;
  enableDrillTree?: boolean;
  rateLimitedMessage: string;
  networkErrorMessage: string;
  genericErrorMessage: string;
}

export function useDrillTree(options: UseDrillTreeOptions) {
  const {
    turns,
    language,
    sessionId: explicitSessionId,
    workspaceId: explicitWorkspaceId,
    materialId: explicitMaterialId,
    enableDrillTree,
    rateLimitedMessage,
    networkErrorMessage,
    genericErrorMessage,
  } = options;

  const locationSnapshot = useSyncExternalStore(
    subscribeBrowserLocation,
    getBrowserLocationSnapshot,
    () => "",
  );
  const [locPathname, locSearch] = useMemo(() => {
    if (!locationSnapshot) return [undefined, undefined] as const;
    const sep = locationSnapshot.indexOf("::");
    if (sep === -1) return [locationSnapshot, ""] as const;
    return [locationSnapshot.slice(0, sep), locationSnapshot.slice(sep + 2)] as const;
  }, [locationSnapshot]);

  const fallbackMaterialId = turns.find((t) => t.anchor?.materialId)?.anchor?.materialId ?? "";
  const scope = useMemo(
    () =>
      resolveReadingDrillScope({
        sessionId: explicitSessionId,
        workspaceId: explicitWorkspaceId,
        materialId: explicitMaterialId,
        enableDrillTree,
        fallbackMaterialId,
        pathname: locPathname,
        search: locSearch,
      }),
    [
      enableDrillTree,
      explicitMaterialId,
      explicitSessionId,
      explicitWorkspaceId,
      fallbackMaterialId,
      locPathname,
      locSearch,
    ],
  );

  const [scopedState, setScopedState] = useState<ScopedDrillState>(() =>
    createEmptyScopedState(scope.sessionId, scope.workspaceId),
  );
  const currentScoped = useMemo(
    () => ensureScopedBase(scopedState, scope.sessionId, scope.workspaceId),
    [scope.sessionId, scope.workspaceId, scopedState],
  );

  const drillNodes = currentScoped.nodes;
  const collapsedIds = currentScoped.collapsedIds;
  const activeSiblingByParent = currentScoped.activeSiblingByParent;
  const expandedAllSiblingsByParent = currentScoped.expandedAllSiblingsByParent;
  const focusedNodeId = currentScoped.focusedNodeId;
  const lastBudget = currentScoped.lastBudget;

  const [viewMode, setViewModeState] = useState<DrillViewMode>(() => readStoredViewMode());
  const [exportStatus, setExportStatus] = useState<{
    kind: "idle" | "exporting" | "exported" | "saved" | "error";
    detail?: string;
  }>({ kind: "idle" });

  const syncedTurnIdsRef = useRef<Set<string>>(new Set());
  const syncPromiseByTurnRef = useRef<Map<string, Promise<void>>>(new Map());
  const inFlightNaturalKeysRef = useRef<Map<string, string>>(new Map());
  const abortByNodeRef = useRef<Map<string, AbortController>>(new Map());
  const activeSessionRef = useRef<{ sessionId: string; workspaceId: string }>({
    sessionId: scope.sessionId,
    workspaceId: scope.workspaceId,
  });
  const exportTimerRef = useRef<number | null>(null);
  const seqRef = useRef(0);

  const scheduleExportStatusIdle = useCallback(() => {
    if (typeof window === "undefined") return;
    if (exportTimerRef.current !== null) {
      window.clearTimeout(exportTimerRef.current);
    }
    exportTimerRef.current = window.setTimeout(() => {
      exportTimerRef.current = null;
      setExportStatus({ kind: "idle" });
    }, 2600);
  }, []);

  // Sync external AbortControllers when session switches; preserve & rebind provisional reading-drill trees
  useEffect(() => {
    const prev = activeSessionRef.current;
    activeSessionRef.current = { sessionId: scope.sessionId, workspaceId: scope.workspaceId };
    if (prev.sessionId !== scope.sessionId) {
      const rebinding = isProvisionalRebind(
        prev.sessionId,
        prev.workspaceId,
        scope.sessionId,
        scope.workspaceId,
      );
      if (rebinding) {
        const persistedChild = drillNodes.find((n) => !n.node_id.startsWith("dn_tmp_"));
        const completedRootTurn = !persistedChild
          ? turns.find((t) => !t.streaming && t.status === "ok" && t.answer.trim())
          : undefined;
        const anchorNode =
          persistedChild ??
          (completedRootTurn
            ? fastTurnToRootNode(
                completedRootTurn,
                scope.sessionId,
                scope.workspaceId,
                scope.materialId,
              )
            : undefined);
        if (scope.active && scope.sessionId && anchorNode) {
          void upsertDrillNode({
            sessionId: scope.sessionId,
            workspaceId: scope.workspaceId,
            materialId: anchorNode.material_id || scope.materialId,
            parentId: anchorNode.parent_id,
            nodeId: anchorNode.node_id,
            anchorQuote: anchorNode.anchor_quote,
            pageNumber: anchorNode.page_number,
            question: anchorNode.question,
            answerMarkdown: anchorNode.answer_markdown || anchorNode.question,
            actionKind: anchorNode.action_kind,
            prereqConcepts: anchorNode.prereq_concepts,
            status: anchorNode.status,
            source: anchorNode.source,
            language,
          }).catch(() => {
            // Rebind will also happen automatically on next drill request.
          });
        }
      } else {
        for (const ctrl of abortByNodeRef.current.values()) ctrl.abort();
        abortByNodeRef.current.clear();
        syncedTurnIdsRef.current.clear();
        syncPromiseByTurnRef.current.clear();
        inFlightNaturalKeysRef.current.clear();
      }
    }
  }, [drillNodes, language, scope.active, scope.materialId, scope.sessionId, scope.workspaceId, turns]);

  useEffect(() => {
    const controllers = abortByNodeRef.current;
    return () => {
      for (const ctrl of controllers.values()) ctrl.abort();
      controllers.clear();
      if (exportTimerRef.current !== null && typeof window !== "undefined") {
        window.clearTimeout(exportTimerRef.current);
        exportTimerRef.current = null;
      }
    };
  }, []);

  // Hydrate persisted SQLite drill-tree nodes when active reading scope is available
  useEffect(() => {
    if (!scope.active || !scope.sessionId) return;
    let cancelled = false;
    const targetSession = scope.sessionId;
    const controller = new AbortController();

    void fetchDrillTree({
      sessionId: targetSession,
      workspaceId: scope.workspaceId,
      materialId: scope.materialId || undefined,
      signal: controller.signal,
    })
      .then((res) => {
        if (cancelled) return;
        const incoming = Array.isArray(res.nodes) ? res.nodes : [];
        if (!incoming.length) return;
        setScopedState((prev) => {
          const base = ensureScopedBase(prev, targetSession, scope.workspaceId);
          const map = new Map<string, DrillTreeNode>();
          for (const item of incoming) map.set(item.node_id, item);
          for (const item of base.nodes) {
            if (!map.has(item.node_id) || item.streaming) {
              map.set(item.node_id, item);
            }
          }
          return { ...base, nodes: Array.from(map.values()) };
        });
      })
      .catch(() => {
        // Offline / unmounted backend: keep local state gracefully without errors.
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [scope.active, scope.materialId, scope.sessionId, scope.workspaceId]);

  // Mirror completed FastAskTurn root answers idempotently to SQLite when active
  useEffect(() => {
    if (!scope.active || !scope.sessionId) return;
    for (const turn of turns) {
      if (turn.streaming || turn.status !== "ok" || !turn.answer.trim()) continue;
      if (syncedTurnIdsRef.current.has(turn.id) || syncPromiseByTurnRef.current.has(turn.id)) continue;
      const syncPromise = upsertDrillNode({
        sessionId: scope.sessionId,
        workspaceId: scope.workspaceId,
        materialId: turn.anchor?.materialId || scope.materialId,
        parentId: null,
        nodeId: turn.id,
        anchorQuote: turn.contextExcerpt || turn.anchor?.quote || "",
        pageNumber: turn.locator || null,
        question: turn.question,
        answerMarkdown: turn.answer,
        actionKind: "root",
        prereqConcepts: turn.prereqConcepts,
        status: "ok",
        source: turn.source ?? "llm",
        idempotencyKey: `fast-turn:${turn.id}`,
        language,
      })
        .then(() => {
          syncedTurnIdsRef.current.add(turn.id);
        })
        .catch(() => {
          syncedTurnIdsRef.current.delete(turn.id);
        })
        .finally(() => {
          if (syncPromiseByTurnRef.current.get(turn.id) === syncPromise) {
            syncPromiseByTurnRef.current.delete(turn.id);
          }
        });
      syncPromiseByTurnRef.current.set(turn.id, syncPromise);
    }
  }, [language, scope.active, scope.materialId, scope.sessionId, scope.workspaceId, turns]);

  // Merge live FastAskTurn roots + persisted/local drillNodes into unified ordered list
  const allNodes = useMemo<DrillTreeNode[]>(() => {
    const map = new Map<string, DrillTreeNode>();
    for (const persisted of drillNodes) {
      map.set(persisted.node_id, persisted);
    }
    for (const turn of turns) {
      const existing = map.get(turn.id);
      const rootNode = fastTurnToRootNode(
        turn,
        scope.sessionId || "local",
        scope.workspaceId,
        scope.materialId,
      );
      if (existing) {
        map.set(turn.id, {
          ...existing,
          ...rootNode,
          prereq_concepts:
            turn.prereqConcepts.length > 0 ? turn.prereqConcepts : existing.prereq_concepts,
          backing_turn: turn,
        });
      } else {
        map.set(turn.id, rootNode);
      }
    }
    return Array.from(map.values());
  }, [drillNodes, scope.materialId, scope.sessionId, scope.workspaceId, turns]);

  const allNodesRef = useRef<DrillTreeNode[]>(allNodes);
  useEffect(() => {
    allNodesRef.current = allNodes;
  }, [allNodes]);

  const childrenMap = useMemo(() => buildChildrenMap(allNodes), [allNodes]);

  const setViewMode = useCallback((next: DrillViewMode) => {
    setViewModeState(next);
    browserStorage.writeRaw("local", VIEW_MODE_STORAGE_KEY, next);
  }, []);

  const toggleViewMode = useCallback(() => {
    setViewModeState((prev) => {
      const next: DrillViewMode = prev === "tree" ? "timeline" : "tree";
      browserStorage.writeRaw("local", VIEW_MODE_STORAGE_KEY, next);
      return next;
    });
  }, []);

  const toggleCollapse = useCallback(
    (nodeId: string) => {
      const sid = scope.sessionId;
      const ws = scope.workspaceId;
      setScopedState((prev) => {
        const base = ensureScopedBase(prev, sid, ws);
        const next = new Set(base.collapsedIds);
        if (next.has(nodeId)) next.delete(nodeId);
        else next.add(nodeId);
        return { ...base, collapsedIds: next };
      });
    },
    [scope.sessionId, scope.workspaceId],
  );

  const selectSibling = useCallback(
    (parentId: string, childId: string) => {
      const sid = scope.sessionId;
      const ws = scope.workspaceId;
      setScopedState((prev) => {
        const base = ensureScopedBase(prev, sid, ws);
        return {
          ...base,
          activeSiblingByParent: { ...base.activeSiblingByParent, [parentId]: childId },
        };
      });
    },
    [scope.sessionId, scope.workspaceId],
  );

  const toggleExpandAllSiblings = useCallback(
    (parentId: string) => {
      const sid = scope.sessionId;
      const ws = scope.workspaceId;
      setScopedState((prev) => {
        const base = ensureScopedBase(prev, sid, ws);
        return {
          ...base,
          expandedAllSiblingsByParent: {
            ...base.expandedAllSiblingsByParent,
            [parentId]: !base.expandedAllSiblingsByParent[parentId],
          },
        };
      });
    },
    [scope.sessionId, scope.workspaceId],
  );

  const focusNode = useCallback(
    (nodeId: string) => {
      const sid = scope.sessionId;
      const ws = scope.workspaceId;
      const byId = new Map(allNodesRef.current.map((n) => [n.node_id, n]));
      const ancestorsToOpen: string[] = [];
      const siblingUpdates: Record<string, string> = {};
      let cur = byId.get(nodeId);
      let safety = 0;
      while (cur && cur.parent_id && safety < 16) {
        ancestorsToOpen.push(cur.parent_id);
        siblingUpdates[cur.parent_id] = cur.node_id;
        cur = byId.get(cur.parent_id);
        safety += 1;
      }

      setScopedState((prev) => {
        const base = ensureScopedBase(prev, sid, ws);
        const nextCollapsed = new Set(base.collapsedIds);
        for (const ancId of ancestorsToOpen) nextCollapsed.delete(ancId);
        return {
          ...base,
          focusedNodeId: nodeId,
          collapsedIds: nextCollapsed,
          activeSiblingByParent: { ...base.activeSiblingByParent, ...siblingUpdates },
        };
      });

      if (typeof document !== "undefined") {
        const escapedId =
          typeof CSS !== "undefined" && typeof CSS.escape === "function"
            ? CSS.escape(nodeId)
            : nodeId.replace(/["\\]/g, "\\$&");
        const selector = `[data-drill-card-id="${escapedId}"]`;
        const scrollToCard = () => {
          const el = document.querySelector<HTMLElement>(selector);
          if (el && typeof el.scrollIntoView === "function") {
            el.scrollIntoView({ behavior: "smooth", block: "nearest" });
            return true;
          }
          return false;
        };
        if (!scrollToCard() && typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
          window.requestAnimationFrame(() => {
            scrollToCard();
          });
        }
      }
    },
    [scope.sessionId, scope.workspaceId],
  );

  const drillFromNode = useCallback(
    async (input: DrillNodeRequestInput) => {
      const cleanQuestion = input.question.trim();
      if (!cleanQuestion) return;

      const scopedSessionKey = scope.sessionId;
      const effectiveSessionId =
        scope.sessionId || `reading-drill:${scope.materialId || scope.workspaceId || "local"}`;
      const effectiveWorkspaceId = scope.workspaceId;
      const effectiveMaterialId = scope.materialId;

      const parentNode = input.parentId
        ? allNodesRef.current.find((n) => n.node_id === input.parentId) ?? null
        : null;

      const trimmedAnchor = (input.anchorQuote ?? "").trim();
      const naturalKey = !input.allowDuplicate
        ? `${effectiveSessionId}::${parentNode ? parentNode.node_id : ""}::${input.actionKind}::${cleanQuestion}::${trimmedAnchor}`
        : null;
      if (naturalKey) {
        const existingInFlightId = inFlightNaturalKeysRef.current.get(naturalKey);
        if (existingInFlightId) {
          focusNode(existingInFlightId);
          return;
        }
      }

      // Ensure backing FastAskTurn parent exists in SQLite before streaming its child
      // (awaiting any in-flight background sync from the mirror effect so we never race with 404).
      if (parentNode && parentNode.backing_turn) {
        const inFlightSync = syncPromiseByTurnRef.current.get(parentNode.node_id);
        if (inFlightSync) {
          await inFlightSync;
        }
        if (!syncedTurnIdsRef.current.has(parentNode.node_id)) {
          const syncPromise = upsertDrillNode({
            sessionId: effectiveSessionId,
            workspaceId: effectiveWorkspaceId,
            materialId: parentNode.material_id || effectiveMaterialId,
            parentId: null,
            nodeId: parentNode.node_id,
            anchorQuote: parentNode.anchor_quote,
            pageNumber: parentNode.page_number,
            question: parentNode.question,
            answerMarkdown: parentNode.answer_markdown || parentNode.question,
            actionKind: "root",
            prereqConcepts: parentNode.prereq_concepts,
            status: "ok",
            source: parentNode.source,
            idempotencyKey: `fast-turn:${parentNode.node_id}`,
            language,
          })
            .then(() => {
              syncedTurnIdsRef.current.add(parentNode.node_id);
            })
            .catch(() => {
              // Proceed cleanly; stream call will report accurate error if backend is unavailable.
            })
            .finally(() => {
              if (syncPromiseByTurnRef.current.get(parentNode.node_id) === syncPromise) {
                syncPromiseByTurnRef.current.delete(parentNode.node_id);
              }
            });
          syncPromiseByTurnRef.current.set(parentNode.node_id, syncPromise);
          await syncPromise;
        }
      }

      // Re-check in-flight dedupe after awaiting root sync (covers double-clicks during initial sync)
      if (naturalKey) {
        const existingInFlightId = inFlightNaturalKeysRef.current.get(naturalKey);
        if (existingInFlightId) {
          focusNode(existingInFlightId);
          return;
        }
      }

      const seq = ++seqRef.current;
      const tempId = `dn_tmp_${Date.now().toString(36)}_${seq}`;
      const depth = parentNode ? parentNode.depth + 1 : 0;
      const nowIso = new Date().toISOString();
      if (naturalKey) {
        inFlightNaturalKeysRef.current.set(naturalKey, tempId);
      }

      const optimistic: DrillTreeNode = {
        node_id: tempId,
        parent_id: parentNode ? parentNode.node_id : null,
        session_id: effectiveSessionId,
        workspace_id: effectiveWorkspaceId,
        material_id: parentNode?.material_id || effectiveMaterialId,
        anchor_quote: trimmedAnchor,
        page_number: input.pageNumber ?? parentNode?.page_number ?? null,
        question: cleanQuestion,
        answer_markdown: "",
        depth,
        action_kind: input.actionKind,
        prereq_concepts: [],
        status: "streaming",
        source: "llm",
        created_at: nowIso,
        updated_at: nowIso,
        streaming: true,
        retry_payload: input,
      };

      setScopedState((prev) => {
        const base = ensureScopedBase(prev, scopedSessionKey, effectiveWorkspaceId);
        const nextCollapsed = new Set(base.collapsedIds);
        if (parentNode) nextCollapsed.delete(parentNode.node_id);
        return {
          ...base,
          nodes: [...base.nodes, optimistic],
          collapsedIds: nextCollapsed,
          activeSiblingByParent: parentNode
            ? { ...base.activeSiblingByParent, [parentNode.node_id]: tempId }
            : base.activeSiblingByParent,
          focusedNodeId: tempId,
        };
      });

      const controller = new AbortController();
      abortByNodeRef.current.set(tempId, controller);
      let currentId = tempId;
      let skipReplayDeltas = false;
      let coalescedToExistingStream = false;

      const patchNode = (
        targetId: string,
        updater: (node: DrillTreeNode) => DrillTreeNode,
        nextBudget?: DrillBudgetInfo | null,
      ) => {
        setScopedState((prev) => {
          const matchesActive =
            prev.sessionId === scopedSessionKey ||
            isProvisionalRebind(scopedSessionKey, effectiveWorkspaceId, prev.sessionId, prev.workspaceId);
          if (!matchesActive) return prev;
          return {
            ...prev,
            nodes: prev.nodes.map((item) => (item.node_id === targetId ? updater(item) : item)),
            lastBudget: nextBudget !== undefined ? nextBudget : prev.lastBudget,
          };
        });
      };

      try {
        await streamDrillNode(
          {
            session_id: effectiveSessionId,
            workspace_id: effectiveWorkspaceId,
            material_id: parentNode?.material_id || effectiveMaterialId,
            parent_id: parentNode ? parentNode.node_id : null,
            anchor_quote: optimistic.anchor_quote,
            page_number: optimistic.page_number,
            question: cleanQuestion,
            context_excerpt: input.contextExcerpt ?? null,
            action_kind: input.actionKind,
            language,
            idempotency_key: input.idempotencyKey ?? null,
            allow_duplicate: Boolean(input.allowDuplicate),
          },
          {
            signal: controller.signal,
            onMeta: (meta) => {
              if (controller.signal.aborted) return;
              const serverId = meta.node_id || currentId;
              const oldId = currentId;
              if (serverId !== oldId) {
                const existingOwner = abortByNodeRef.current.get(serverId);
                if (meta.reused && existingOwner && existingOwner !== controller) {
                  // Another live local stream already owns serverId: drop this redundant card
                  // without overwriting the active AbortController or doubling live deltas.
                  coalescedToExistingStream = true;
                  skipReplayDeltas = true;
                  if (abortByNodeRef.current.get(oldId) === controller) {
                    abortByNodeRef.current.delete(oldId);
                  }
                  setScopedState((prev) => {
                    const matchesActive =
                      prev.sessionId === scopedSessionKey ||
                      isProvisionalRebind(scopedSessionKey, effectiveWorkspaceId, prev.sessionId, prev.workspaceId);
                    if (!matchesActive) return prev;
                    return {
                      ...prev,
                      nodes: prev.nodes.filter((n) => n.node_id !== oldId),
                      focusedNodeId: prev.focusedNodeId === oldId ? serverId : prev.focusedNodeId,
                    };
                  });
                  controller.abort();
                  return;
                }
                currentId = serverId;
                if (naturalKey && inFlightNaturalKeysRef.current.get(naturalKey) === oldId) {
                  inFlightNaturalKeysRef.current.set(naturalKey, serverId);
                }
                if (abortByNodeRef.current.get(oldId) === controller) {
                  abortByNodeRef.current.delete(oldId);
                }
                abortByNodeRef.current.set(serverId, controller);
              }
              const existingComplete =
                meta.reused && serverId !== oldId
                  ? allNodesRef.current.find(
                      (n) =>
                        n.node_id === serverId &&
                        n.status === "ok" &&
                        Boolean(n.answer_markdown.trim()),
                    )
                  : undefined;
              if (existingComplete) {
                skipReplayDeltas = true;
              }
              setScopedState((prev) => {
                const matchesActive =
                  prev.sessionId === scopedSessionKey ||
                  isProvisionalRebind(scopedSessionKey, effectiveWorkspaceId, prev.sessionId, prev.workspaceId);
                if (!matchesActive) return prev;
                let nextNodes = prev.nodes;
                if (serverId !== oldId) {
                  const alreadyExists = prev.nodes.some(
                    (n) => n.node_id === serverId && n.node_id !== oldId,
                  );
                  nextNodes = alreadyExists
                    ? prev.nodes
                        .filter((n) => n.node_id !== oldId)
                        .map((n) => {
                          if (n.node_id !== serverId) return n;
                          const isCompleteReuse = Boolean(
                            meta.reused && n.status === "ok" && n.answer_markdown.trim(),
                          );
                          return isCompleteReuse
                            ? {
                                ...n,
                                streaming: false,
                                error_message: undefined,
                              }
                            : {
                                ...n,
                                answer_markdown: "",
                                status: "streaming",
                                streaming: true,
                                error_message: undefined,
                                rate_limited: false,
                              };
                        })
                    : prev.nodes.map((n) =>
                        n.node_id === oldId
                          ? {
                              ...n,
                              node_id: serverId,
                              depth: meta.depth,
                              page_number: meta.page_number ?? n.page_number,
                            }
                          : n,
                      );
                }
                const nextActiveSib =
                  parentNode && serverId !== oldId && prev.activeSiblingByParent[parentNode.node_id] === oldId
                    ? { ...prev.activeSiblingByParent, [parentNode.node_id]: serverId }
                    : prev.activeSiblingByParent;
                return {
                  ...prev,
                  nodes: nextNodes,
                  activeSiblingByParent: nextActiveSib,
                  focusedNodeId: prev.focusedNodeId === oldId ? serverId : prev.focusedNodeId,
                  lastBudget: meta.budget ?? prev.lastBudget,
                };
              });
            },
            onDelta: (_nodeId, chunk) => {
              if (controller.signal.aborted || skipReplayDeltas) return;
              patchNode(currentId, (item) => ({
                ...item,
                answer_markdown: item.answer_markdown + chunk,
              }));
            },
            onDone: (done) => {
              if (controller.signal.aborted || coalescedToExistingStream) return;
              if (abortByNodeRef.current.get(currentId) === controller) {
                abortByNodeRef.current.delete(currentId);
              }
              patchNode(
                currentId,
                (item) => ({
                  ...item,
                  ...(done.node ?? {}),
                  answer_markdown: done.node?.answer_markdown || item.answer_markdown,
                  prereq_concepts: Array.isArray(done.prereq_concepts)
                    ? done.prereq_concepts
                    : done.node?.prereq_concepts ?? item.prereq_concepts,
                  status: done.status,
                  source: done.source,
                  copyable_prompt: done.copyable_prompt || undefined,
                  streaming: false,
                  error_message: undefined,
                  rate_limited: false,
                }),
                done.budget,
              );
            },
            onError: (message, copyablePrompt) => {
              if (controller.signal.aborted || coalescedToExistingStream) return;
              if (abortByNodeRef.current.get(currentId) === controller) {
                abortByNodeRef.current.delete(currentId);
              }
              patchNode(currentId, (item) => ({
                ...item,
                streaming: false,
                status: "error",
                error_message: message || genericErrorMessage,
                copyable_prompt: copyablePrompt,
              }));
            },
          },
        );
      } catch (err) {
        if (abortByNodeRef.current.get(currentId) === controller) {
          abortByNodeRef.current.delete(currentId);
        }
        if (coalescedToExistingStream) {
          return;
        }
        if (controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) {
          patchNode(currentId, (item) => ({
            ...item,
            streaming: false,
            status: item.answer_markdown ? "ok" : "error",
          }));
          return;
        }
        const isRateLimited = err instanceof DrillApiError && err.isRateLimited;
        const isNet = err instanceof DrillApiError && err.isNetworkError;
        const friendlyMsg = isRateLimited
          ? rateLimitedMessage
          : isNet
            ? networkErrorMessage
            : genericErrorMessage;
        // Canvas protection: NEVER delete or corrupt existing nodes; show inline retry on this node only
        patchNode(currentId, (item) => ({
          ...item,
          streaming: false,
          status: "error",
          rate_limited: isRateLimited,
          error_message: friendlyMsg,
        }));
      } finally {
        if (naturalKey) {
          const tracked = inFlightNaturalKeysRef.current.get(naturalKey);
          if (tracked === tempId || tracked === currentId) {
            inFlightNaturalKeysRef.current.delete(naturalKey);
          }
        }
      }
    },
    [
      focusNode,
      genericErrorMessage,
      language,
      networkErrorMessage,
      rateLimitedMessage,
      scope.materialId,
      scope.sessionId,
      scope.workspaceId,
    ],
  );

  const stopNodeStream = useCallback(
    (nodeId: string) => {
      const ctrl = abortByNodeRef.current.get(nodeId);
      if (ctrl) {
        ctrl.abort();
        abortByNodeRef.current.delete(nodeId);
      }
      const sid = scope.sessionId;
      setScopedState((prev) => {
        if (prev.sessionId !== sid) return prev;
        return {
          ...prev,
          nodes: prev.nodes.map((item) =>
            item.node_id === nodeId
              ? {
                  ...item,
                  streaming: false,
                  status: item.answer_markdown ? "ok" : "error",
                }
              : item,
          ),
        };
      });
    },
    [scope.sessionId],
  );

  const retryFailedNode = useCallback(
    (nodeId: string) => {
      const target = allNodesRef.current.find((n) => n.node_id === nodeId);
      if (!target) return;
      const retryPayload: DrillNodeRequestInput = target.retry_payload ?? {
        parentId: target.parent_id,
        question: target.question,
        anchorQuote: target.anchor_quote,
        pageNumber: target.page_number,
        actionKind: target.action_kind,
      };
      const sid = scope.sessionId;
      const isPersistedFailed = !nodeId.startsWith("dn_tmp_");
      setScopedState((prev) => {
        if (prev.sessionId !== sid) return prev;
        return { ...prev, nodes: prev.nodes.filter((n) => n.node_id !== nodeId) };
      });
      if (isPersistedFailed && retryPayload.allowDuplicate && scope.active && scope.sessionId) {
        void deleteDrillTreeNode({
          nodeId,
          sessionId: scope.sessionId,
          workspaceId: scope.workspaceId,
        }).catch(() => {});
      }
      // For server-persisted failed nodes with default deduplication, retry IN-PLACE on the same
      // idempotency key (zero zombie error rows in SQLite); for pre-request failures (429/offline),
      // issue a fresh retry attempt cleanly.
      void drillFromNode(
        isPersistedFailed && !retryPayload.allowDuplicate
          ? {
              ...retryPayload,
              allowDuplicate: false,
            }
          : {
              ...retryPayload,
              idempotencyKey: `retry-${Date.now().toString(36)}`,
              allowDuplicate: true,
            },
      );
    },
    [drillFromNode, scope.active, scope.sessionId, scope.workspaceId],
  );

  const dismissFailedNode = useCallback(
    (nodeId: string) => {
      const sid = scope.sessionId;
      setScopedState((prev) => {
        if (prev.sessionId !== sid) return prev;
        return { ...prev, nodes: prev.nodes.filter((n) => n.node_id !== nodeId) };
      });
      if (scope.active && scope.sessionId && !nodeId.startsWith("dn_tmp_")) {
        void deleteDrillTreeNode({
          nodeId,
          sessionId: scope.sessionId,
          workspaceId: scope.workspaceId,
        }).catch(() => {
          // Local dismissal already succeeded; ignore offline deletion errors.
        });
      }
    },
    [scope.active, scope.sessionId, scope.workspaceId],
  );

  const deleteSubtree = useCallback(
    (nodeId: string) => {
      const toRemove = new Set<string>([nodeId]);
      let grew = true;
      while (grew) {
        grew = false;
        for (const n of allNodesRef.current) {
          if (n.parent_id && toRemove.has(n.parent_id) && !toRemove.has(n.node_id)) {
            toRemove.add(n.node_id);
            grew = true;
          }
        }
      }
      for (const remId of toRemove) {
        const ctrl = abortByNodeRef.current.get(remId);
        if (ctrl) {
          ctrl.abort();
          abortByNodeRef.current.delete(remId);
        }
      }
      const sid = scope.sessionId;
      setScopedState((prev) => {
        if (prev.sessionId !== sid) return prev;
        return { ...prev, nodes: prev.nodes.filter((n) => !toRemove.has(n.node_id)) };
      });
      if (scope.active && scope.sessionId && !nodeId.startsWith("dn_tmp_")) {
        void deleteDrillTreeNode({
          nodeId,
          sessionId: scope.sessionId,
          workspaceId: scope.workspaceId,
        }).catch(() => {
          // Local deletion already succeeded; ignore offline deletion errors.
        });
      }
    },
    [scope.active, scope.sessionId, scope.workspaceId],
  );

  const clearDrillTree = useCallback(() => {
    for (const ctrl of abortByNodeRef.current.values()) ctrl.abort();
    abortByNodeRef.current.clear();
    syncedTurnIdsRef.current.clear();
    syncPromiseByTurnRef.current.clear();
    inFlightNaturalKeysRef.current.clear();
    setScopedState(createEmptyScopedState(scope.sessionId, scope.workspaceId));
    if (scope.active && scope.sessionId) {
      void clearDrillTreeSession({
        sessionId: scope.sessionId,
        workspaceId: scope.workspaceId,
      }).catch(() => {
        // Ignore offline clear error.
      });
    }
  }, [scope.active, scope.sessionId, scope.workspaceId]);

  const exportMarkdown = useCallback(
    async (opts?: { rootNodeId?: string | null; saveToNotebook?: boolean; download?: boolean }) => {
      const nodesSnapshot = allNodesRef.current;
      if (!nodesSnapshot.length) return null;

      setExportStatus({ kind: "exporting" });
      const effectiveSessionId = scope.sessionId || "local";
      const shouldDownload = opts?.download !== false && !opts?.saveToNotebook;

      try {
        if (scope.active && scope.sessionId) {
          // Wait for any in-flight root mirror upserts, then persist any remaining completed roots
          if (syncPromiseByTurnRef.current.size > 0) {
            await Promise.allSettled(Array.from(syncPromiseByTurnRef.current.values()));
          }
          const unsyncedRoots = turns.filter(
            (t) => !t.streaming && t.status === "ok" && t.answer.trim() && !syncedTurnIdsRef.current.has(t.id),
          );
          if (unsyncedRoots.length > 0) {
            await Promise.allSettled(
              unsyncedRoots.map(async (turn) => {
                await upsertDrillNode({
                  sessionId: scope.sessionId,
                  workspaceId: scope.workspaceId,
                  materialId: turn.anchor?.materialId || scope.materialId,
                  parentId: null,
                  nodeId: turn.id,
                  anchorQuote: turn.contextExcerpt || turn.anchor?.quote || "",
                  pageNumber: turn.locator || null,
                  question: turn.question,
                  answerMarkdown: turn.answer,
                  actionKind: "root",
                  prereqConcepts: turn.prereqConcepts,
                  status: "ok",
                  source: turn.source ?? "llm",
                  idempotencyKey: `fast-turn:${turn.id}`,
                  language,
                });
                syncedTurnIdsRef.current.add(turn.id);
              }),
            );
          }
          const result: DrillExportResult = await exportDrillTreeMarkdownApi({
            sessionId: scope.sessionId,
            workspaceId: scope.workspaceId,
            rootNodeId: opts?.rootNodeId ?? null,
            language,
            saveToNotebook: Boolean(opts?.saveToNotebook),
          });
          if (shouldDownload) {
            triggerMarkdownDownload(result.filename, result.markdown);
          }
          setExportStatus({
            kind: opts?.saveToNotebook ? "saved" : "exported",
            detail: opts?.saveToNotebook
              ? result.notebook_save?.notebook_name || result.filename
              : result.filename,
          });
          scheduleExportStatusIdle();
          return result;
        }
      } catch {
        if (opts?.saveToNotebook) {
          setExportStatus({ kind: "error" });
          scheduleExportStatusIdle();
          return null;
        }
      }

      const fallback = buildClientFallbackMarkdown({
        nodes: nodesSnapshot,
        rootNodeId: opts?.rootNodeId ?? null,
        sessionId: effectiveSessionId,
        workspaceId: scope.workspaceId,
        language,
      });
      if (shouldDownload) {
        triggerMarkdownDownload(fallback.filename, fallback.markdown);
      }
      setExportStatus({ kind: "exported", detail: fallback.filename });
      scheduleExportStatusIdle();
      return {
        filename: fallback.filename,
        markdown: fallback.markdown,
        node_count: fallback.nodeCount,
        max_depth: fallback.maxDepth,
        concepts: fallback.concepts,
        notebook_save: null,
      } satisfies DrillExportResult;
    },
    [language, scheduleExportStatusIdle, scope.active, scope.materialId, scope.sessionId, scope.workspaceId, turns],
  );

  // Listen to Boost #1 `lucern:drill-formula-step` custom event
  useEffect(() => {
    if (typeof window === "undefined" || !scope.active) return;
    const onFormulaStep = (event: Event) => {
      const detail = (event as CustomEvent<DrillFormulaStepDetail | undefined>).detail;
      const eligibleNodes = allNodesRef.current.filter(
        (n) =>
          !n.node_id.startsWith("dn_tmp_") &&
          !(n.status === "error" && !n.answer_markdown.trim()),
      );
      const defaultParent =
        focusedNodeId && eligibleNodes.some((n) => n.node_id === focusedNodeId)
          ? focusedNodeId
          : eligibleNodes.length > 0
            ? eligibleNodes[eligibleNodes.length - 1].node_id
            : null;
      const parsed = parseFormulaStepEvent(detail, language, defaultParent);
      if (!parsed) return;
      // Signal to Boost #1 `dispatchDrillFormulaStep` that the drill tree handled this event
      // so it skips the reading-composer fallback & displays the drill-tree confirmation toast.
      event.preventDefault();
      const safeParentId =
        parsed.parentId && parsed.parentId.startsWith("dn_tmp_")
          ? defaultParent
          : parsed.parentId;
      void drillFromNode({ ...parsed, parentId: safeParentId });
    };
    window.addEventListener(DRILL_FORMULA_STEP_EVENT, onFormulaStep);
    return () => window.removeEventListener(DRILL_FORMULA_STEP_EVENT, onFormulaStep);
  }, [drillFromNode, focusedNodeId, language, scope.active]);

  // Listen to `AnswerSelectionFollowUpPopover` selection-to-branch custom event
  useEffect(() => {
    if (typeof window === "undefined") return;
    const onSelectionBranch = (event: Event) => {
      const detail = (event as CustomEvent<DrillSelectionBranchDetail | undefined>).detail;
      if (!detail || !detail.question?.trim()) return;
      const parentId =
        detail.parentNodeId && allNodesRef.current.some((n) => n.node_id === detail.parentNodeId)
          ? detail.parentNodeId
          : null;
      void drillFromNode({
        parentId,
        question: detail.question,
        anchorQuote: detail.anchorQuote,
        pageNumber: detail.pageNumber,
        actionKind: detail.actionKind,
      });
    };
    window.addEventListener(DRILL_SELECTION_BRANCH_EVENT, onSelectionBranch);
    return () => window.removeEventListener(DRILL_SELECTION_BRANCH_EVENT, onSelectionBranch);
  }, [drillFromNode]);

  return {
    scope,
    allNodes,
    childrenMap,
    viewMode,
    setViewMode,
    toggleViewMode,
    collapsedIds,
    toggleCollapse,
    activeSiblingByParent,
    selectSibling,
    expandedAllSiblingsByParent,
    toggleExpandAllSiblings,
    focusedNodeId,
    focusNode,
    drillFromNode,
    stopNodeStream,
    retryFailedNode,
    dismissFailedNode,
    deleteSubtree,
    clearDrillTree,
    exportMarkdown,
    exportStatus,
    lastBudget,
  };
}
