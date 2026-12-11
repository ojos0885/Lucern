"use client";

import { browserStorage } from "@/shared/storage";

export type FocusRitualPhase = "idle" | "focusing" | "shutdown";

export interface ParkedDistraction {
  id: string;
  text: string;
  createdAt: number;
  resolved: boolean;
}

export interface FocusRitualState {
  phase: FocusRitualPhase;
  goalTitle: string;
  durationMin: number;
  soundPresetId: string;
  startedAt: number | null;
  endedAt: number | null;
  completedSessions: number;
  totalFocusMinutes: number;
  distractions: ParkedDistraction[];
}

const STORAGE_KEY = "dt.focus_ritual.v1";

const DEFAULT_STATE: FocusRitualState = {
  phase: "idle",
  goalTitle: "",
  durationMin: 25,
  soundPresetId: "rainy_night",
  startedAt: null,
  endedAt: null,
  completedSessions: 0,
  totalFocusMinutes: 0,
  distractions: [],
};

let state: FocusRitualState = loadInitialState();
const listeners = new Set<() => void>();

function loadInitialState(): FocusRitualState {
  try {
    const raw = browserStorage.readRaw("local", STORAGE_KEY);
    if (!raw) return DEFAULT_STATE;
    const parsed = JSON.parse(raw) as Partial<FocusRitualState>;
    return {
      ...DEFAULT_STATE,
      ...parsed,
      distractions: Array.isArray(parsed.distractions) ? parsed.distractions.slice(0, 30) : [],
    };
  } catch {
    return DEFAULT_STATE;
  }
}

function persistAndNotify(next: FocusRitualState): FocusRitualState {
  state = next;
  try {
    browserStorage.writeRaw("local", STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota errors.
  }
  for (const fn of listeners) {
    try {
      fn();
    } catch {
      // Ignore listener errors.
    }
  }
  return state;
}

export function getFocusRitualSnapshot(): FocusRitualState {
  return state;
}

export function getServerFocusRitualSnapshot(): FocusRitualState {
  return DEFAULT_STATE;
}

export function subscribeFocusRitual(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function computeRemainingSeconds(
  snapshot: FocusRitualState,
  nowMs = Date.now(),
): number {
  if (snapshot.phase !== "focusing" || !snapshot.startedAt) {
    return snapshot.durationMin * 60;
  }
  const elapsedSec = Math.max(0, Math.floor((nowMs - snapshot.startedAt) / 1000));
  return Math.max(0, snapshot.durationMin * 60 - elapsedSec);
}

export function computeElapsedMinutes(
  snapshot: FocusRitualState,
  nowMs = Date.now(),
): number {
  if (!snapshot.startedAt) return 0;
  const end = snapshot.endedAt ?? nowMs;
  return Math.max(1, Math.round(Math.max(0, end - snapshot.startedAt) / 60000));
}

export function startFocusRitual(input: {
  goalTitle: string;
  durationMin?: number;
  soundPresetId?: string;
}): FocusRitualState {
  const durationMin = Math.max(5, Math.min(120, Math.round(input.durationMin ?? 25)));
  return persistAndNotify({
    ...state,
    phase: "focusing",
    goalTitle: input.goalTitle.trim() || "沉浸研习一轮",
    durationMin,
    soundPresetId: input.soundPresetId ?? state.soundPresetId,
    startedAt: Date.now(),
    endedAt: null,
  });
}

export function captureDistractionNote(text: string): FocusRitualState {
  const cleaned = text.trim();
  if (!cleaned) return state;
  const entry: ParkedDistraction = {
    id: `dist-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    text: cleaned.slice(0, 160),
    createdAt: Date.now(),
    resolved: false,
  };
  return persistAndNotify({
    ...state,
    distractions: [entry, ...state.distractions].slice(0, 30),
  });
}

export function toggleDistractionResolved(id: string): FocusRitualState {
  return persistAndNotify({
    ...state,
    distractions: state.distractions.map((item) =>
      item.id === id ? { ...item, resolved: !item.resolved } : item,
    ),
  });
}

export function finishFocusRitual(nowMs = Date.now()): FocusRitualState {
  const elapsedMin = computeElapsedMinutes(state, nowMs);
  return persistAndNotify({
    ...state,
    phase: "shutdown",
    endedAt: nowMs,
    completedSessions: state.completedSessions + 1,
    totalFocusMinutes: state.totalFocusMinutes + elapsedMin,
  });
}

export function completeShutdownCeremony(): FocusRitualState {
  return persistAndNotify({
    ...state,
    phase: "idle",
    startedAt: null,
    endedAt: null,
  });
}

export function resetFocusRitualForTests(): void {
  state = { ...DEFAULT_STATE, distractions: [] };
}
