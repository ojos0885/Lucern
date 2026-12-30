"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { isApiError } from "@/shared/api/errors";
import {
  expandKnowledgeSheetBranch,
  patchKnowledgeSheetOverrides,
  resolveDetachedOverrides,
  rollbackKnowledgeSheetSnapshot,
} from "./transport/knowledge-sheet-client";
import type {
  ExpandBranchConflict,
  ExpandBranchRequest,
  KnowledgeSheetDeck,
  KnowledgeSheetHeatmapSummary,
  NodePatch,
  SheetNode,
  SheetPatchEnvelope,
  SmallMultiplesSlots,
  SnapshotMetaItem,
  UserOverridesLayer,
} from "./types";

const SLOT_LIMITS: Record<keyof SmallMultiplesSlots, [number, number]> = {
  features: [6, 260],
  laws: [8, 320],
  corollaries: [8, 320],
  specialCases: [6, 320],
  applications: [6, 280],
};

const VALID_PATCH_KEYS: ReadonlyArray<keyof NodePatch> = [
  "titleOverride",
  "subtitleOverride",
  "collapsed",
  "hidden",
  "orderIndex",
  "editedSlots",
  "redlineOverride",
  "customNote",
  "figureOverride",
  "pinnedMistakeIds",
  "migratedFrom",
  "updatedAt",
];

function cloneJson<T>(value: T): T {
  if (typeof structuredClone === "function") {
    return structuredClone(value);
  }
  return JSON.parse(JSON.stringify(value)) as T;
}

export function sanitizeNodePatch(raw: Partial<NodePatch> | null | undefined): NodePatch {
  if (!raw || typeof raw !== "object") return {};
  const clean: NodePatch = {};
  for (const key of VALID_PATCH_KEYS) {
    if (!(key in raw)) continue;
    const val = raw[key];
    if (val === undefined) continue;
    if (key === "titleOverride" && typeof val === "string") {
      clean.titleOverride = val.slice(0, 140);
    } else if (key === "subtitleOverride") {
      clean.subtitleOverride = typeof val === "string" ? val.slice(0, 140) : null;
    } else if (key === "redlineOverride") {
      clean.redlineOverride = typeof val === "string" ? val.slice(0, 280) : null;
    } else if (key === "customNote") {
      clean.customNote = typeof val === "string" ? val.slice(0, 600) : null;
    } else if (key === "pinnedMistakeIds" && Array.isArray(val)) {
      clean.pinnedMistakeIds = val
        .filter((x): x is number => typeof x === "number" && Number.isInteger(x) && x >= 1)
        .slice(0, 10);
    } else {
      (clean as Record<string, unknown>)[key] = cloneJson(val);
    }
  }
  return clean;
}

export function sanitizeUserOverrides(
  raw: UserOverridesLayer | null | undefined,
): UserOverridesLayer {
  const src = raw && typeof raw === "object" ? raw : { version: 1, nodes: {} };
  const nodesOut: Record<string, NodePatch> = {};
  for (const [nid, patch] of Object.entries(src.nodes ?? {})) {
    const cleanId = nid.trim();
    if (!cleanId || !patch || typeof patch !== "object") continue;
    const cleaned = sanitizeNodePatch(patch);
    if (Object.keys(cleaned).length > 0) {
      nodesOut[cleanId] = cleaned;
    }
  }

  const detachedOut = (src.detachedOverrides ?? [])
    .filter((item) => item && typeof item.originalNodeId === "string" && item.originalNodeId.trim())
    .map((item) => ({
      originalNodeId: item.originalNodeId.trim(),
      originalTitle: item.originalTitle || item.originalNodeId.trim(),
      patch: sanitizeNodePatch(item.patch),
      detachedAt: item.detachedAt || new Date().toISOString(),
    }));

  const out: UserOverridesLayer = {
    version: Math.max(1, Number(src.version) || 1),
    nodes: nodesOut,
    detachedOverrides: detachedOut,
  };
  if (Array.isArray(src.pageOrder)) {
    out.pageOrder = src.pageOrder.map((p) => String(p)).filter((p) => p.trim().length > 0);
  }
  return out;
}

/**
 * Pure isomorphic view synthesis matching backend `apply_overrides_to_deck` semantics.
 * Never mutates `aiBase`.
 */
export function applyOverridesToDeck(
  aiBase: KnowledgeSheetDeck,
  userOverrides?: UserOverridesLayer | null,
): KnowledgeSheetDeck {
  const deck = cloneJson(aiBase);
  const cleanOv = sanitizeUserOverrides(userOverrides ?? deck.userOverrides);
  deck.userOverrides = cleanOv;

  let pages = Array.isArray(deck.pages) ? deck.pages : [];
  if (Array.isArray(cleanOv.pageOrder) && cleanOv.pageOrder.length > 0) {
    const byId = new Map(pages.map((p) => [p.pageId, p]));
    const ordered: typeof pages = [];
    const seen = new Set<string>();
    for (const pid of cleanOv.pageOrder) {
      const found = byId.get(pid);
      if (found && !seen.has(pid)) {
        ordered.push(found);
        seen.add(pid);
      }
    }
    for (const page of pages) {
      if (!seen.has(page.pageId)) {
        ordered.push(page);
      }
    }
    ordered.forEach((p, idx) => {
      p.pageOrder = idx;
    });
    deck.pages = ordered;
    pages = ordered;
  }

  const nodePatches = cleanOv.nodes ?? {};
  for (const page of pages) {
    for (const node of page.nodes ?? []) {
      const patch = nodePatches[node.id];
      if (!patch) continue;

      if (typeof patch.titleOverride === "string" && patch.titleOverride.trim()) {
        node.title = patch.titleOverride.trim().slice(0, 140);
      }

      if (patch.subtitleOverride !== undefined && patch.subtitleOverride !== null) {
        const sClean = String(patch.subtitleOverride).trim().slice(0, 140);
        if (sClean) node.subtitle = sClean;
        else delete node.subtitle;
      }

      if (
        typeof patch.orderIndex === "number" &&
        Number.isInteger(patch.orderIndex) &&
        patch.orderIndex >= 0
      ) {
        node.orderIndex = patch.orderIndex;
      }

      if (patch.editedSlots && typeof patch.editedSlots === "object") {
        const sanSlots: SmallMultiplesSlots = {};
        for (const [skey, [maxItems, maxLen]] of Object.entries(SLOT_LIMITS) as Array<
          [keyof SmallMultiplesSlots, [number, number]]
        >) {
          const vals = patch.editedSlots[skey];
          if (Array.isArray(vals)) {
            const cleanedVals = vals
              .map((v) => String(v ?? "").trim().slice(0, maxLen))
              .filter((v) => v.length > 0)
              .slice(0, maxItems);
            if (cleanedVals.length > 0) {
              sanSlots[skey] = cleanedVals;
            }
          }
        }
        if (Object.keys(sanSlots).length > 0) {
          node.slots = sanSlots;
        } else {
          delete node.slots;
        }
      }

      if (patch.redlineOverride !== undefined && patch.redlineOverride !== null) {
        const rlClean = String(patch.redlineOverride).trim().slice(0, 280);
        if (!rlClean) {
          delete node.redline;
        } else {
          const existing = node.redline;
          const label = (existing?.label || "前提红线").slice(0, 32) || "前提红线";
          node.redline = {
            label,
            text: rlClean,
            clozeable: true,
            ...(existing?.latex ? { latex: existing.latex.slice(0, 240) } : {}),
          };
        }
      }

      if (patch.figureOverride && typeof patch.figureOverride === "object" && patch.figureOverride.track) {
        node.figureCrop = cloneJson(patch.figureOverride);
      }

      if (Array.isArray(patch.pinnedMistakeIds)) {
        const cleanedPm = patch.pinnedMistakeIds
          .filter((x) => typeof x === "number" && Number.isInteger(x) && x >= 1)
          .slice(0, 10);
        if (cleanedPm.length > 0) {
          node.pinnedMistakeIds = cleanedPm;
        } else {
          delete node.pinnedMistakeIds;
        }
      }
    }
  }

  return deck;
}

function mergePatchOntoOverrides(
  current: UserOverridesLayer,
  nodeId: string,
  patch: Partial<NodePatch> | null,
): UserOverridesLayer {
  const next = sanitizeUserOverrides(current);
  next.version = (next.version || 1) + 1;
  if (patch === null) {
    delete next.nodes[nodeId];
    return next;
  }
  const curNode: Record<string, unknown> = { ...(next.nodes[nodeId] ?? {}) };
  for (const [k, v] of Object.entries(patch)) {
    if (v === null || v === undefined) {
      delete curNode[k];
    } else {
      curNode[k] = cloneJson(v);
    }
  }
  curNode.updatedAt = new Date().toISOString();
  const cleaned = sanitizeNodePatch(curNode as Partial<NodePatch>);
  if (Object.keys(cleaned).length > 0) {
    next.nodes[nodeId] = cleaned;
  } else {
    delete next.nodes[nodeId];
  }
  return next;
}

function buildDiffForTargetOverrides(
  fromOv: UserOverridesLayer,
  toOv: UserOverridesLayer,
): Record<string, Partial<NodePatch> | null> {
  const diff: Record<string, Partial<NodePatch> | null> = {};
  const allNodeIds = new Set([
    ...Object.keys(fromOv.nodes ?? {}),
    ...Object.keys(toOv.nodes ?? {}),
  ]);
  for (const nid of allNodeIds) {
    const prevPatch = fromOv.nodes?.[nid];
    const targetPatch = toOv.nodes?.[nid];
    if (!targetPatch || Object.keys(targetPatch).length === 0) {
      diff[nid] = null;
      continue;
    }
    const patchDelta: Record<string, unknown> = {};
    for (const key of VALID_PATCH_KEYS) {
      if (key === "updatedAt" || key === "migratedFrom") continue;
      if (targetPatch[key] !== undefined) {
        patchDelta[key] = cloneJson(targetPatch[key]);
      } else if (prevPatch && prevPatch[key] !== undefined) {
        patchDelta[key] = null;
      }
    }
    diff[nid] = patchDelta as Partial<NodePatch>;
  }
  return diff;
}

export interface ProtectedAiSuggestion {
  nodeId: string;
  title?: string;
  redlineText?: string;
  slots?: SmallMultiplesSlots;
}

function sanitizeSuggestionSlots(
  rawSlots: unknown,
): SmallMultiplesSlots | undefined {
  if (!rawSlots || typeof rawSlots !== "object") return undefined;
  const out: SmallMultiplesSlots = {};
  for (const [skey, [maxItems, maxLen]] of Object.entries(SLOT_LIMITS) as Array<
    [keyof SmallMultiplesSlots, [number, number]]
  >) {
    const vals = (rawSlots as Record<string, unknown>)[skey];
    if (!Array.isArray(vals)) continue;
    const cleaned = vals
      .map((v) => String(v ?? "").trim().slice(0, maxLen))
      .filter((v) => v.length > 0)
      .slice(0, maxItems);
    if (cleaned.length > 0) {
      out[skey] = cleaned;
    }
  }
  return Object.keys(out).length > 0 ? out : undefined;
}

export function mergeSlotsPreservingExisting(
  existing: SmallMultiplesSlots | null | undefined,
  incoming: SmallMultiplesSlots | null | undefined,
): SmallMultiplesSlots {
  const merged: SmallMultiplesSlots = {};
  for (const [skey, [maxItems, maxLen]] of Object.entries(SLOT_LIMITS) as Array<
    [keyof SmallMultiplesSlots, [number, number]]
  >) {
    const baseList = Array.isArray(existing?.[skey]) ? existing![skey]! : [];
    const addList = Array.isArray(incoming?.[skey]) ? incoming![skey]! : [];
    const seen = new Set<string>();
    const combined: string[] = [];
    for (const raw of [...baseList, ...addList]) {
      const clean = String(raw ?? "").trim().slice(0, maxLen);
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        combined.push(clean);
      }
      if (combined.length >= maxItems) break;
    }
    if (combined.length > 0) {
      merged[skey] = combined;
    }
  }
  return merged;
}

export function extractProtectedSuggestions(
  envelope: SheetPatchEnvelope,
): Record<string, ProtectedAiSuggestion> {
  const out: Record<string, ProtectedAiSuggestion> = {};
  const protectedSet = new Set(envelope.protected_override_ids ?? []);
  if (protectedSet.size === 0) return out;

  const mergeEntry = (
    nodeId: string,
    title?: string,
    redlineText?: string,
    slots?: SmallMultiplesSlots,
  ) => {
    const cleanTitle = typeof title === "string" && title.trim() ? title.trim() : undefined;
    const cleanRedline =
      typeof redlineText === "string" && redlineText.trim() ? redlineText.trim() : undefined;
    const cleanSlots = sanitizeSuggestionSlots(slots);
    if (!cleanTitle && !cleanRedline && !cleanSlots) return;

    const prev = out[nodeId];
    const nextSlots =
      prev?.slots || cleanSlots
        ? mergeSlotsPreservingExisting(prev?.slots, cleanSlots)
        : undefined;
    out[nodeId] = {
      nodeId,
      ...(cleanTitle || prev?.title ? { title: cleanTitle || prev?.title } : {}),
      ...(cleanRedline || prev?.redlineText
        ? { redlineText: cleanRedline || prev?.redlineText }
        : {}),
      ...(nextSlots && Object.keys(nextSlots).length > 0 ? { slots: nextSlots } : {}),
    };
  };

  for (const op of envelope.ops ?? []) {
    if (op.op === "update_node_slots" && op.node_id && protectedSet.has(op.node_id)) {
      const sp = (op.slot_patch ?? {}) as Record<string, unknown>;
      const rl = sp.redline as Record<string, unknown> | undefined;
      mergeEntry(
        op.node_id,
        undefined,
        rl && typeof rl.text === "string" ? rl.text : undefined,
        sp.slots as SmallMultiplesSlots | undefined,
      );
    } else if (op.op === "upsert_node" && op.node) {
      const rawNode = op.node as Partial<SheetNode>;
      if (rawNode.id && protectedSet.has(rawNode.id)) {
        mergeEntry(
          rawNode.id,
          rawNode.title,
          rawNode.redline?.text,
          rawNode.slots,
        );
      }
    }
  }
  return out;
}

function parseConflictRev(error: unknown, fallbackClientRev: number): ExpandBranchConflict | null {
  if (isApiError(error) && error.status === 409) {
    const match = /(?:active_ai_rev|current_ai_rev)\s*=\s*(\d+)/.exec(error.message);
    const currentRev = match ? Number(match[1]) : fallbackClientRev + 1;
    return {
      code: "ai_rev_conflict",
      message: error.message,
      client_ai_rev: fallbackClientRev,
      current_ai_rev: currentRev,
    };
  }
  if (error && typeof error === "object" && "status" in error && (error as { status?: number }).status === 409) {
    const rec = error as { message?: string; current_ai_rev?: number };
    const msg = rec.message || "AI base revision conflict";
    const match = /(?:active_ai_rev|current_ai_rev)\s*=\s*(\d+)/.exec(msg);
    const currentRev =
      typeof rec.current_ai_rev === "number"
        ? rec.current_ai_rev
        : match
          ? Number(match[1])
          : fallbackClientRev + 1;
    return {
      code: "ai_rev_conflict",
      message: msg,
      client_ai_rev: fallbackClientRev,
      current_ai_rev: currentRev,
    };
  }
  return null;
}

export interface UseSheetOverridesOptions {
  materialId: string;
  initialDeck?: KnowledgeSheetDeck | null;
  initialSnapshots?: SnapshotMetaItem[];
  examDate?: string | null;
  onHeatmapSummary?: (summary: KnowledgeSheetHeatmapSummary) => void;
  onError?: (message: string) => void;
  onNotice?: (message: string) => void;
}

const MAX_UNDO_STACK = 30;

export function useSheetOverrides({
  materialId,
  initialDeck = null,
  initialSnapshots = [],
  onHeatmapSummary,
  onError,
  onNotice,
}: UseSheetOverridesOptions) {
  const [aiBase, setAiBase] = useState<KnowledgeSheetDeck | null>(initialDeck);
  const [userOverrides, setUserOverrides] = useState<UserOverridesLayer>(() =>
    sanitizeUserOverrides(initialDeck?.userOverrides),
  );
  const [snapshots, setSnapshots] = useState<SnapshotMetaItem[]>(initialSnapshots);
  const [undoStack, setUndoStack] = useState<UserOverridesLayer[]>([]);
  const [redoStack, setRedoStack] = useState<UserOverridesLayer[]>([]);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState<ExpandBranchConflict | null>(null);
  const [protectedSuggestions, setProtectedSuggestions] = useState<
    Record<string, ProtectedAiSuggestion>
  >({});

  const deck = useMemo(
    () => (aiBase ? applyOverridesToDeck(aiBase, userOverrides) : null),
    [aiBase, userOverrides],
  );

  // Compare against the last committed layer, never a speculative undo stack entry.
  const confirmed = useRef(initialDeck);
  const pending = useRef(0);
  const accept = useCallback((next: KnowledgeSheetDeck) => {
    const last = confirmed.current;
    if (!last || last.deckId !== next.deckId || (next.aiBaseRev ?? 1) < (last.aiBaseRev ?? 1) ||
        (next.aiBaseRev === last.aiBaseRev && (next.userOverrides?.version ?? 1) <= (last.userOverrides?.version ?? 1))) {
      return false;
    }
    confirmed.current = next;
    return true;
  }, []);
  const syncFromServer = useCallback(
    (
      nextDeck: KnowledgeSheetDeck | null,
      nextSnapshots?: SnapshotMetaItem[],
      options?: { preserveHistory?: boolean },
    ) => {
      const prior = confirmed.current;
      if (prior && nextDeck && prior.deckId === nextDeck.deckId &&
          ((nextDeck.aiBaseRev ?? 1) < (prior.aiBaseRev ?? 1) || (nextDeck.aiBaseRev === prior.aiBaseRev &&
            (nextDeck.userOverrides?.version ?? 1) < (prior.userOverrides?.version ?? 1)))) return;
      confirmed.current = nextDeck;
      setAiBase(nextDeck);
      setUserOverrides(sanitizeUserOverrides(nextDeck?.userOverrides));
      if (nextSnapshots) {
        setSnapshots(nextSnapshots);
      }
      if (!options?.preserveHistory) {
        setUndoStack([]);
        setRedoStack([]);
        setConflict(null);
      }
    },
    [],
  );

  const updateStreamedBase = useCallback(
    (updater: (prev: KnowledgeSheetDeck | null) => KnowledgeSheetDeck | null) => {
      setAiBase((prev) => updater(prev));
    },
    [],
  );

  const applyNodePatch = useCallback(
    async (
      nodeId: string,
      patch: Partial<NodePatch> | null,
      label = "manual_edit",
    ) => {
      if (!aiBase) return;
      const prevOv = sanitizeUserOverrides(userOverrides);
      const nextOv = mergePatchOntoOverrides(prevOv, nodeId, patch);

      setUndoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), prevOv]);
      setRedoStack([]);
      setUserOverrides(nextOv);

      if (!materialId || !aiBase.deckId) return;
      pending.current += 1;
      setSaving(true);
      try {
        const res = await patchKnowledgeSheetOverrides(materialId, aiBase.deckId, {
          nodes: { [nodeId]: patch },
          expected_version: prevOv.version,
          label,
        });
        if (!accept(res.deck)) return;
        setAiBase(res.deck);
        setUserOverrides(sanitizeUserOverrides(res.user_overrides));
        setSnapshots(res.snapshots ?? []);
        if (res.heatmap_summary) onHeatmapSummary?.(res.heatmap_summary);
      } catch (err) {
        if (confirmed.current !== aiBase) return;
        // Revert optimistic update on failure
        setUndoStack(undoStack);
        setRedoStack(redoStack);
        setUserOverrides(prevOv);
        onError?.(err instanceof Error ? err.message : String(err));
      } finally {
        if (--pending.current === 0) setSaving(false);
      }
    },
    [aiBase, userOverrides, materialId, onHeatmapSummary, onError, undoStack, redoStack, accept],
  );

  const undo = useCallback(async () => {
    if (!aiBase || undoStack.length === 0) return;
    const prevUndoStack = undoStack;
    const prevRedoStack = redoStack;
    const prevOv = undoStack[undoStack.length - 1];
    const curOv = sanitizeUserOverrides(userOverrides);

    setUndoStack((prev) => prev.slice(0, -1));
    setRedoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), curOv]);
    setUserOverrides(prevOv);

    if (!materialId || !aiBase.deckId) return;
    pending.current += 1;
    setSaving(true);
    try {
      const diffNodes = buildDiffForTargetOverrides(curOv, prevOv);
      const res = await patchKnowledgeSheetOverrides(materialId, aiBase.deckId, {
        nodes: diffNodes,
        expected_version: curOv.version,
        detached_overrides: prevOv.detachedOverrides ?? [],
        page_order: prevOv.pageOrder ?? [],
        label: "undo",
      });
      if (!accept(res.deck)) return;
      setAiBase(res.deck);
      setUserOverrides(sanitizeUserOverrides(res.user_overrides));
      setSnapshots(res.snapshots ?? []);
      if (res.heatmap_summary) onHeatmapSummary?.(res.heatmap_summary);
    } catch (err) {
      if (confirmed.current !== aiBase) return;
      setUndoStack(prevUndoStack);
      setRedoStack(prevRedoStack);
      setUserOverrides(curOv);
      onError?.(err instanceof Error ? err.message : String(err));
    } finally {
      if (--pending.current === 0) setSaving(false);
    }
  }, [aiBase, undoStack, redoStack, userOverrides, materialId, onHeatmapSummary, onError, accept]);

  const redo = useCallback(async () => {
    if (!aiBase || redoStack.length === 0) return;
    const prevUndoStack = undoStack;
    const prevRedoStack = redoStack;
    const nextOv = redoStack[redoStack.length - 1];
    const curOv = sanitizeUserOverrides(userOverrides);

    setRedoStack((prev) => prev.slice(0, -1));
    setUndoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), curOv]);
    setUserOverrides(nextOv);

    if (!materialId || !aiBase.deckId) return;
    pending.current += 1;
    setSaving(true);
    try {
      const diffNodes = buildDiffForTargetOverrides(curOv, nextOv);
      const res = await patchKnowledgeSheetOverrides(materialId, aiBase.deckId, {
        nodes: diffNodes,
        expected_version: curOv.version,
        detached_overrides: nextOv.detachedOverrides ?? [],
        page_order: nextOv.pageOrder ?? [],
        label: "redo",
      });
      if (!accept(res.deck)) return;
      setAiBase(res.deck);
      setUserOverrides(sanitizeUserOverrides(res.user_overrides));
      setSnapshots(res.snapshots ?? []);
      if (res.heatmap_summary) onHeatmapSummary?.(res.heatmap_summary);
    } catch (err) {
      if (confirmed.current !== aiBase) return;
      setUndoStack(prevUndoStack);
      setRedoStack(prevRedoStack);
      setUserOverrides(curOv);
      onError?.(err instanceof Error ? err.message : String(err));
    } finally {
      if (--pending.current === 0) setSaving(false);
    }
  }, [aiBase, undoStack, redoStack, userOverrides, materialId, onHeatmapSummary, onError, accept]);

  const rollbackToSnapshot = useCallback(
    async (snapshotId: string) => {
      if (!aiBase || !materialId || !aiBase.deckId) return;
      const snapshot = snapshots.find(item => item.snapshot_id === snapshotId);
      if (!snapshot) return;
      const curOv = sanitizeUserOverrides(userOverrides);
      pending.current += 1;
      setSaving(true);
      try {
        const res = await rollbackKnowledgeSheetSnapshot(
          materialId,
          aiBase.deckId,
          { snapshot_id: snapshotId, expected_seq: snapshot.seq, expected_version: curOv.version },
        );
        if (!accept(res.deck)) return;
        setUndoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), curOv]);
        setRedoStack([]);
        setAiBase(res.deck);
        setUserOverrides(sanitizeUserOverrides(res.user_overrides));
        setSnapshots(res.snapshots ?? []);
        if (res.heatmap_summary) onHeatmapSummary?.(res.heatmap_summary);
        onNotice?.(snapshotId);
      } catch (err) {
        onError?.(err instanceof Error ? err.message : String(err));
      } finally {
        if (--pending.current === 0) setSaving(false);
      }
    },
    [aiBase, snapshots, materialId, userOverrides, onHeatmapSummary, onError, onNotice, accept],
  );

  const restoreDetached = useCallback(
    async (originalNodeId: string, targetNodeId: string) => {
      if (!aiBase || !materialId || !aiBase.deckId) return;
      const curOv = sanitizeUserOverrides(userOverrides);
      pending.current += 1;
      setSaving(true);
      try {
        const res = await resolveDetachedOverrides(materialId, aiBase.deckId, {
          action: "restore",
          original_node_id: originalNodeId,
          target_node_id: targetNodeId,
        }, { expectedVersion: curOv.version });
        if (!accept(res.deck)) return;
        setUndoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), curOv]);
        setRedoStack([]);
        setAiBase(res.deck);
        setUserOverrides(sanitizeUserOverrides(res.user_overrides));
        setSnapshots(res.snapshots ?? []);
        if (res.heatmap_summary) onHeatmapSummary?.(res.heatmap_summary);
      } catch (err) {
        onError?.(err instanceof Error ? err.message : String(err));
      } finally {
        if (--pending.current === 0) setSaving(false);
      }
    },
    [aiBase, materialId, userOverrides, onHeatmapSummary, onError, accept],
  );

  const clearDetached = useCallback(
    async (originalNodeId: string) => {
      if (!aiBase || !materialId || !aiBase.deckId) return;
      const curOv = sanitizeUserOverrides(userOverrides);
      pending.current += 1;
      setSaving(true);
      try {
        const res = await resolveDetachedOverrides(materialId, aiBase.deckId, {
          action: "clear",
          original_node_id: originalNodeId,
        }, { expectedVersion: curOv.version });
        if (!accept(res.deck)) return;
        setUndoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), curOv]);
        setRedoStack([]);
        setAiBase(res.deck);
        setUserOverrides(sanitizeUserOverrides(res.user_overrides));
        setSnapshots(res.snapshots ?? []);
      } catch (err) {
        onError?.(err instanceof Error ? err.message : String(err));
      } finally {
        if (--pending.current === 0) setSaving(false);
      }
    },
    [aiBase, materialId, userOverrides, onError, accept],
  );

  const clearAllDetached = useCallback(async () => {
    if (!aiBase || !materialId || !aiBase.deckId) return;
    const curOv = sanitizeUserOverrides(userOverrides);
    pending.current += 1;
    setSaving(true);
    try {
      const res = await resolveDetachedOverrides(materialId, aiBase.deckId, {
        action: "clear_all",
      }, { expectedVersion: curOv.version });
      if (!accept(res.deck)) return;
      setUndoStack((prev) => [...prev.slice(-(MAX_UNDO_STACK - 1)), curOv]);
      setRedoStack([]);
      setAiBase(res.deck);
      setUserOverrides(sanitizeUserOverrides(res.user_overrides));
      setSnapshots(res.snapshots ?? []);
    } catch (err) {
      onError?.(err instanceof Error ? err.message : String(err));
    } finally {
      if (--pending.current === 0) setSaving(false);
    }
  }, [aiBase, materialId, userOverrides, onError, accept]);

  const expandBranch = useCallback(
    async (
      req: ExpandBranchRequest,
    ): Promise<
      | { ok: true; envelope: SheetPatchEnvelope }
      | { ok: false; conflict: ExpandBranchConflict }
      | { ok: false; error: string }
    > => {
      if (!aiBase || !materialId || !aiBase.deckId) {
        return { ok: false, error: "Deck not loaded" };
      }
      pending.current += 1;
      setSaving(true);
      setConflict(null);
      try {
        const envelope = await expandKnowledgeSheetBranch(
          materialId,
          aiBase.deckId,
          req,
        );
        if (!accept(envelope.deck)) return { ok: false, error: "Stale expansion response" };
        setAiBase(envelope.deck);
        setUserOverrides(sanitizeUserOverrides(envelope.deck.userOverrides));
        if (envelope.heatmap_summary) onHeatmapSummary?.(envelope.heatmap_summary);
        const extracted = extractProtectedSuggestions(envelope);
        if (Object.keys(extracted).length > 0) {
          setProtectedSuggestions((prev) => ({ ...prev, ...extracted }));
        }
        return { ok: true, envelope };
      } catch (err) {
        const occ = parseConflictRev(err, req.client_ai_rev);
        if (occ) {
          setConflict(occ);
          return { ok: false, conflict: occ };
        }
        const msg = err instanceof Error ? err.message : String(err);
        onError?.(msg);
        return { ok: false, error: msg };
      } finally {
        if (--pending.current === 0) setSaving(false);
      }
    },
    [accept, aiBase, materialId, onHeatmapSummary, onError],
  );

  const dismissProtectedSuggestion = useCallback((nodeId: string) => {
    setProtectedSuggestions((prev) => {
      if (!(nodeId in prev)) return prev;
      const next = { ...prev };
      delete next[nodeId];
      return next;
    });
  }, []);

  const adoptProtectedSuggestion = useCallback(
    async (nodeId: string) => {
      const suggestion = protectedSuggestions[nodeId];
      if (!suggestion) return;
      const patch: Partial<NodePatch> = {};
      if (suggestion.title) patch.titleOverride = suggestion.title;
      if (suggestion.redlineText) patch.redlineOverride = suggestion.redlineText;
      if (suggestion.slots) {
        let existingSlots: SmallMultiplesSlots | undefined =
          userOverrides.nodes?.[nodeId]?.editedSlots ?? undefined;
        if (!existingSlots && deck) {
          for (const page of deck.pages) {
            const found = page.nodes.find((n) => n.id === nodeId);
            if (found?.slots) {
              existingSlots = found.slots;
              break;
            }
          }
        }
        const merged = mergeSlotsPreservingExisting(existingSlots, suggestion.slots);
        if (Object.keys(merged).length > 0) {
          patch.editedSlots = merged;
        }
      }
      if (Object.keys(patch).length > 0) {
        await applyNodePatch(nodeId, patch, "adopt_ai_suggestion");
      }
      dismissProtectedSuggestion(nodeId);
    },
    [protectedSuggestions, userOverrides, deck, applyNodePatch, dismissProtectedSuggestion],
  );

  return {
    aiBase,
    deck,
    userOverrides,
    snapshots,
    detachedOverrides: userOverrides.detachedOverrides ?? [],
    canUndo: undoStack.length > 0,
    canRedo: redoStack.length > 0,
    saving,
    conflict,
    protectedSuggestions,
    syncFromServer,
    updateStreamedBase,
    applyNodePatch,
    undo,
    redo,
    rollbackToSnapshot,
    restoreDetached,
    clearDetached,
    clearAllDetached,
    expandBranch,
    clearConflict: () => setConflict(null),
    dismissProtectedSuggestion,
    adoptProtectedSuggestion,
  };
}
