"use client";

import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import { normalizeSelectedPresets } from "../model/analogy-bridge-presets";
import { resolveEffectiveUiPreset } from "../model/surface-visibility";
import type {
  AnalogyPreferenceTelemetry,
  AnalogyStrength,
  CognitiveBand,
  CognitiveSubBand,
  LearningProfileResponse,
  LearningProfileSummary,
  LearningProfileUpdate,
  UiSurfacePreset,
  WorldviewPreset,
} from "../model/types";
import {
  fetchLearningProfile,
  saveLearningProfile,
} from "../transport/learning-profile-api";
import {
  DEFAULT_LOCAL_SCHOLAR_AVATAR,
  getLocalScholarAvatarMarker,
  getLocalScholarName,
  setLocalScholarAvatarMarker,
  setLocalScholarName,
} from "@/lib/scholar-avatar-marker";

interface StoreSnapshot {
  data: LearningProfileResponse | null;
  summary: LearningProfileSummary | null;
  loading: boolean;
  saving: boolean;
  error: string | null;
  attempted: boolean;
}

interface StoreEntry {
  snapshot: StoreSnapshot;
  inFlight: Promise<void> | null;
  mutationSeq: number;
  inFlightMutations: number;
}

const DEFAULT_SNAPSHOT: StoreSnapshot = Object.freeze({
  data: null,
  summary: null,
  loading: false,
  saving: false,
  error: null,
  attempted: false,
});

const storeEntries = new Map<string, StoreEntry>();
const listeners = new Set<() => void>();

function scopeKeyFor(workspaceId?: string): string {
  const trimmed = workspaceId?.trim();
  return trimmed ? trimmed : "__active__";
}

function getOrCreateEntry(key: string): StoreEntry {
  let entry = storeEntries.get(key);
  if (!entry) {
    entry = {
      snapshot: DEFAULT_SNAPSHOT,
      inFlight: null,
      mutationSeq: 0,
      inFlightMutations: 0,
    };
    storeEntries.set(key, entry);
  }
  return entry;
}

function emit(): void {
  for (const listener of listeners) {
    listener();
  }
}

function patchEntry(key: string, partial: Partial<StoreSnapshot>): void {
  const entry = getOrCreateEntry(key);
  entry.snapshot = {
    ...entry.snapshot,
    ...partial,
  };
  emit();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function syncLocalMirrorFromProfile(
  preferredName?: string | null,
  localAvatar?: string | null,
): void {
  if (typeof window === "undefined") return;
  const remoteName = (preferredName ?? "").trim();
  if (remoteName && !getLocalScholarName()) {
    setLocalScholarName(remoteName);
  }
  const remoteAvatar = (localAvatar ?? "").trim();
  const currentLocal = getLocalScholarAvatarMarker();
  if (
    remoteAvatar &&
    remoteAvatar !== "icon:sparkles:storybook" &&
    !currentLocal.startsWith("local-img:") &&
    currentLocal === DEFAULT_LOCAL_SCHOLAR_AVATAR
  ) {
    setLocalScholarAvatarMarker(remoteAvatar);
  }
}

function summaryFromResponse(
  response: LearningProfileResponse,
): LearningProfileSummary {
  const eff = response.effective;
  return {
    initialized: eff.initialized ?? false,
    cognitive_band: eff.cognitive_band ?? "undergrad_exam",
    sub_band: eff.sub_band ?? "default",
    ui_surface_preset: resolveEffectiveUiPreset(eff),
    show_all_pro_tools: false,
    focus_spoiler_lock: eff.focus_spoiler_lock ?? false,
    auto_adapt_mastery: eff.auto_adapt_mastery ?? true,
    preferred_name: eff.preferred_name ?? "",
    use_name_in_tutor: eff.use_name_in_tutor ?? true,
    study_goal: eff.study_goal ?? "",
    local_avatar: eff.local_avatar ?? "",
    has_workspace_override: eff.has_workspace_override ?? false,
    source_scope: eff.source_scope ?? "default",
  };
}

export function hydrateLearningProfileFromSummary(
  summary?: LearningProfileSummary | null,
  workspaceId?: string,
): void {
  if (!summary) return;
  const key = scopeKeyFor(workspaceId);
  const entry = getOrCreateEntry(key);
  const existingData = entry.snapshot.data;
  const nextData = existingData
    ? {
        ...existingData,
        effective: {
          ...existingData.effective,
          ...summary,
        },
      }
    : null;
  patchEntry(key, {
    summary,
    ...(nextData ? { data: nextData } : {}),
  });
  syncLocalMirrorFromProfile(summary.preferred_name, summary.local_avatar);
}

export async function refreshLearningProfile(
  workspaceId?: string,
): Promise<void> {
  const key = scopeKeyFor(workspaceId);
  const entry = getOrCreateEntry(key);
  if (entry.inFlight) {
    return entry.inFlight;
  }

  const seqAtStart = entry.mutationSeq;
  patchEntry(key, { loading: true, error: null });
  const request = fetchLearningProfile("effective", workspaceId)
    .then((response) => {
      const currentEntry = getOrCreateEntry(key);
      if (
        currentEntry.mutationSeq !== seqAtStart ||
        currentEntry.inFlightMutations > 0
      ) {
        patchEntry(key, { loading: false, attempted: true });
        return;
      }
      const nextSummary = summaryFromResponse(response);
      patchEntry(key, {
        data: response,
        summary: nextSummary,
        loading: false,
        error: null,
        attempted: true,
      });
      syncLocalMirrorFromProfile(nextSummary.preferred_name, nextSummary.local_avatar);
    })
    .catch((err) => {
      const currentEntry = getOrCreateEntry(key);
      if (
        currentEntry.mutationSeq !== seqAtStart ||
        currentEntry.inFlightMutations > 0
      ) {
        patchEntry(key, { loading: false, attempted: true });
        return;
      }
      patchEntry(key, {
        loading: false,
        error:
          err instanceof Error
            ? err.message
            : "Failed to load learning profile.",
        attempted: true,
      });
    })
    .finally(() => {
      const current = storeEntries.get(key);
      if (current && current.inFlight === request) {
        current.inFlight = null;
      }
    });

  entry.inFlight = request;
  return request;
}

async function mutateLearningProfile(
  scope: "account" | "workspace",
  patch: Partial<LearningProfileUpdate>,
  workspaceId?: string,
): Promise<LearningProfileResponse | null> {
  const key = scopeKeyFor(workspaceId);
  const entry = getOrCreateEntry(key);
  entry.mutationSeq += 1;
  entry.inFlightMutations += 1;
  const mySeq = entry.mutationSeq;
  patchEntry(key, { saving: true, error: null });
  try {
    const response = await saveLearningProfile({ ...patch, scope }, workspaceId);
    entry.inFlightMutations = Math.max(0, entry.inFlightMutations - 1);
    const stillSaving = entry.inFlightMutations > 0;
    if (mySeq !== entry.mutationSeq) {
      patchEntry(key, { saving: stillSaving });
      return response;
    }
    patchEntry(key, {
      data: response,
      summary: summaryFromResponse(response),
      saving: stillSaving,
      error: null,
      attempted: true,
    });
    if (scope === "account") {
      for (const [otherKey, otherEntry] of storeEntries.entries()) {
        if (otherKey !== key) {
          otherEntry.snapshot = { ...otherEntry.snapshot, attempted: false };
        }
      }
    } else if (key !== "__active__") {
      const active = storeEntries.get("__active__");
      if (active) active.snapshot = { ...active.snapshot, attempted: false };
    }
    emit();
    return response;
  } catch (err) {
    entry.inFlightMutations = Math.max(0, entry.inFlightMutations - 1);
    const stillSaving = entry.inFlightMutations > 0;
    if (mySeq !== entry.mutationSeq) {
      patchEntry(key, { saving: stillSaving });
      return null;
    }
    patchEntry(key, {
      saving: stillSaving,
      error: err instanceof Error ? err.message : "Failed to save learning profile.",
    });
    return null;
  }
}

export function updateAccountLearningProfile(
  patch: Partial<LearningProfileUpdate>,
  workspaceId?: string,
): Promise<LearningProfileResponse | null> {
  return mutateLearningProfile("account", patch, workspaceId);
}

export function updateWorkspaceLearningProfile(
  patch: Partial<LearningProfileUpdate>,
  workspaceId?: string,
): Promise<LearningProfileResponse | null> {
  return mutateLearningProfile("workspace", patch, workspaceId);
}

export async function clearWorkspaceLearningOverride(
  workspaceId?: string,
): Promise<LearningProfileResponse | null> {
  return updateWorkspaceLearningProfile({ clear: true }, workspaceId);
}

export function subscribeLearningProfile(listener: () => void): () => void {
  return subscribe(listener);
}

export function getEffectiveSurfaceFlags(workspaceId?: string): {
  effectiveUiPreset: UiSurfacePreset;
} {
  const entry = getOrCreateEntry(scopeKeyFor(workspaceId));
  const eff = entry.snapshot.data?.effective ?? entry.snapshot.summary ?? null;
  return {
    effectiveUiPreset: resolveEffectiveUiPreset({
      cognitive_band: eff?.cognitive_band ?? "undergrad_exam",
      ui_surface_preset: eff?.ui_surface_preset ?? null,
    }),
  };
}

export function hasAttemptedLearningProfile(workspaceId?: string): boolean {
  const entry = getOrCreateEntry(scopeKeyFor(workspaceId));
  return entry.snapshot.attempted || entry.inFlight !== null;
}

export interface UseCognitiveProfileResult {
  data: LearningProfileResponse | null;
  loading: boolean;
  saving: boolean;
  error: string | null;
  initialized: boolean;
  effectiveBand: CognitiveBand;
  effectiveSubBand: CognitiveSubBand;
  effectiveUiPreset: UiSurfacePreset;
  focusSpoilerLock: boolean;
  autoAdaptMastery: boolean;
  preferredName: string;
  useNameInTutor: boolean;
  studyGoal: string;
  localAvatar: string;
  worldviewPresets: WorldviewPreset[];
  worldviewCustomDomain: string;
  analogyStrength: AnalogyStrength;
  analogyTelemetry: AnalogyPreferenceTelemetry;
  refresh: () => Promise<void>;
  hydrateFromSummary: (
    summary?: LearningProfileSummary | null,
    targetWorkspaceId?: string,
  ) => void;
  updateAccount: (
    patch: Partial<LearningProfileUpdate>,
  ) => Promise<LearningProfileResponse | null>;
  updateWorkspace: (
    patch: Partial<LearningProfileUpdate>,
    targetWorkspaceId?: string,
  ) => Promise<LearningProfileResponse | null>;
  clearWorkspaceOverride: (
    targetWorkspaceId?: string,
  ) => Promise<LearningProfileResponse | null>;
}

export function useCognitiveProfile(
  workspaceId?: string,
): UseCognitiveProfileResult {
  const key = scopeKeyFor(workspaceId);

  const snapshot = useSyncExternalStore(
    subscribe,
    () => getOrCreateEntry(key).snapshot,
    () => DEFAULT_SNAPSHOT,
  );

  useEffect(() => {
    const entry = getOrCreateEntry(key);
    if (!entry.snapshot.attempted && !entry.inFlight) {
      void refreshLearningProfile(workspaceId);
    }
  }, [key, workspaceId]);

  const refresh = useCallback(
    () => refreshLearningProfile(workspaceId),
    [workspaceId],
  );

  const hydrateFromSummary = useCallback(
    (summary?: LearningProfileSummary | null, targetWorkspaceId?: string) => {
      hydrateLearningProfileFromSummary(
        summary,
        targetWorkspaceId ?? workspaceId,
      );
    },
    [workspaceId],
  );

  const updateAccount = useCallback(
    (patch: Partial<LearningProfileUpdate>) =>
      updateAccountLearningProfile(patch, workspaceId),
    [workspaceId],
  );

  const updateWorkspace = useCallback(
    (patch: Partial<LearningProfileUpdate>, targetWorkspaceId?: string) =>
      updateWorkspaceLearningProfile(patch, targetWorkspaceId ?? workspaceId),
    [workspaceId],
  );

  const clearWorkspaceOverride = useCallback(
    (targetWorkspaceId?: string) =>
      clearWorkspaceLearningOverride(targetWorkspaceId ?? workspaceId),
    [workspaceId],
  );

  return useMemo(() => {
    const effective = snapshot.data?.effective ?? snapshot.summary ?? null;
    const effectiveBand: CognitiveBand =
      effective?.cognitive_band ?? "undergrad_exam";
    const effectiveSubBand: CognitiveSubBand =
      effective?.sub_band ?? "default";
    const effectiveUiPreset = resolveEffectiveUiPreset({
      cognitive_band: effectiveBand,
      ui_surface_preset: effective?.ui_surface_preset ?? null,
    });

    const worldview =
      snapshot.data?.account?.learning_worldview ??
      snapshot.data?.effective?.learning_worldview ??
      null;
    const worldviewPresets = normalizeSelectedPresets(worldview);
    const worldviewCustomDomain = (worldview?.custom_domain ?? "").trim();
    const analogyStrength: AnalogyStrength =
      worldview?.analogy_strength === "off" ||
      worldview?.analogy_strength === "frequent"
        ? worldview.analogy_strength
        : "auto";
    const analogyTelemetry: AnalogyPreferenceTelemetry =
      worldview?.analogy_telemetry ?? {};

    return {
      data: snapshot.data,
      loading: snapshot.loading,
      saving: snapshot.saving,
      error: snapshot.error,
      initialized: Boolean(effective?.initialized),
      effectiveBand,
      effectiveSubBand,
      effectiveUiPreset,
      focusSpoilerLock: Boolean(effective?.focus_spoiler_lock),
      autoAdaptMastery: effective?.auto_adapt_mastery ?? true,
      preferredName: (effective?.preferred_name ?? "").trim(),
      useNameInTutor: effective?.use_name_in_tutor ?? true,
      studyGoal: (effective?.study_goal ?? "").trim(),
      localAvatar: (effective?.local_avatar ?? "").trim(),
      worldviewPresets,
      worldviewCustomDomain,
      analogyStrength,
      analogyTelemetry,
      refresh,
      hydrateFromSummary,
      updateAccount,
      updateWorkspace,
      clearWorkspaceOverride,
    };
  }, [
    snapshot,
    refresh,
    hydrateFromSummary,
    updateAccount,
    updateWorkspace,
    clearWorkspaceOverride,
  ]);
}
