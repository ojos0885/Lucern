import { useSyncExternalStore } from "react";
import { apiFetch, apiUrl } from "@/lib/api";
import { invalidateDedupedFetch } from "@/lib/focus-revalidate";
import { browserStorage } from "@/shared/storage";

export type PedagogyMode = "auto" | "direct" | "coach";

export interface TurnGuardRecord {
  turn_id: string;
  session_id: string;
  assistant_message_id: number | null;
  pedagogy_mode: string;
  is_first_turn: boolean;
  student_tried_first: boolean;
  leaked: boolean;
  leak_fold_char_offset: number | null;
  followup_question: string;
  tutor_consistency: "consistent" | "mismatch" | "unchecked" | string;
  student_attempt_graded: boolean;
  student_attempt_correct: boolean | null;
  knowledge_point: string;
  full_content?: string;
}

const ROOT = "/api/question-notebook/practice";
const STORAGE_KEY = "dt_pedagogy_mode_v1";

let currentPedagogy: PedagogyMode = "auto";
let hydratedFromStorage = false;
let fetchedFromServer = false;
const pedagogyListeners = new Set<() => void>();
const closedLoopEventListeners = new Set<() => void>();

export function isValidPedagogyMode(value: unknown): value is PedagogyMode {
  return value === "auto" || value === "direct" || value === "coach";
}

function readInitialPedagogy(): PedagogyMode {
  if (typeof window === "undefined") return "auto";
  if (!hydratedFromStorage) {
    hydratedFromStorage = true;
    const saved = browserStorage.readRaw("local", STORAGE_KEY);
    if (isValidPedagogyMode(saved)) {
      currentPedagogy = saved;
    }
  }
  return currentPedagogy;
}

export function setLocalPedagogy(next: PedagogyMode): void {
  currentPedagogy = next;
  if (typeof window !== "undefined") {
    browserStorage.writeRaw("local", STORAGE_KEY, next);
  }
  for (const listener of pedagogyListeners) listener();
}

export function subscribePedagogyMode(listener: () => void): () => void {
  pedagogyListeners.add(listener);
  if (typeof window !== "undefined" && !fetchedFromServer) {
    fetchedFromServer = true;
    void fetchPedagogyMode().catch(() => {});
  }
  return () => {
    pedagogyListeners.delete(listener);
  };
}

export function getPedagogyModeSnapshot(): PedagogyMode {
  return readInitialPedagogy();
}

export function getServerPedagogyModeSnapshot(): PedagogyMode {
  return "auto";
}

export function usePedagogyMode(): [PedagogyMode, (next: PedagogyMode) => Promise<void>] {
  const mode = useSyncExternalStore(
    subscribePedagogyMode,
    getPedagogyModeSnapshot,
    getServerPedagogyModeSnapshot,
  );
  return [mode, updatePedagogyMode];
}

export function subscribeClosedLoopUpdates(listener: () => void): () => void {
  closedLoopEventListeners.add(listener);
  return () => {
    closedLoopEventListeners.delete(listener);
  };
}

export function notifyClosedLoopUpdated(): void {
  invalidateDedupedFetch("unified-today-queue:");
  for (const listener of closedLoopEventListeners) listener();
}

export async function fetchPedagogyMode(): Promise<PedagogyMode> {
  const response = await apiFetch(apiUrl(`${ROOT}/pedagogy-mode`), {
    skipAuthRedirect: true,
  });
  if (!response.ok) return getPedagogyModeSnapshot();
  const data = (await response.json()) as { mode?: string };
  const resolved: PedagogyMode = isValidPedagogyMode(data.mode) ? data.mode : "auto";
  setLocalPedagogy(resolved);
  return resolved;
}

export async function updatePedagogyMode(mode: PedagogyMode): Promise<void> {
  setLocalPedagogy(mode);
  const response = await apiFetch(apiUrl(`${ROOT}/pedagogy-mode`), {
    method: "PUT",
    skipAuthRedirect: true,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  });
  if (response.ok) {
    const data = (await response.json()) as { mode?: string };
    if (isValidPedagogyMode(data.mode)) {
      setLocalPedagogy(data.mode);
    }
  }
  notifyClosedLoopUpdated();
}

const LIVE_TURN_GUARD_EVENT = "dt:live-turn-guard";

export function emitLiveTurnGuard(guard: TurnGuardRecord): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<TurnGuardRecord>(LIVE_TURN_GUARD_EVENT, { detail: guard }),
  );
}

export function subscribeLiveTurnGuards(
  listener: (guard: TurnGuardRecord) => void,
): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = (ev: Event) => {
    const detail = (ev as CustomEvent<TurnGuardRecord>).detail;
    if (detail && typeof detail === "object") listener(detail);
  };
  window.addEventListener(LIVE_TURN_GUARD_EVENT, handler);
  return () => window.removeEventListener(LIVE_TURN_GUARD_EVENT, handler);
}

let unifiedDueCountState = 0;
const unifiedDueListeners = new Set<() => void>();

export function setUnifiedDueCount(nextCount: number): void {
  const safe = Number.isFinite(nextCount) ? Math.max(0, Math.floor(nextCount)) : 0;
  if (safe === unifiedDueCountState) return;
  unifiedDueCountState = safe;
  for (const listener of unifiedDueListeners) listener();
}

export function subscribeUnifiedDueCount(listener: () => void): () => void {
  unifiedDueListeners.add(listener);
  return () => {
    unifiedDueListeners.delete(listener);
  };
}

export function getUnifiedDueCountSnapshot(): number {
  return unifiedDueCountState;
}

export function getServerUnifiedDueCountSnapshot(): number {
  return 0;
}

export function useUnifiedDueCount(): number {
  return useSyncExternalStore(
    subscribeUnifiedDueCount,
    getUnifiedDueCountSnapshot,
    getServerUnifiedDueCountSnapshot,
  );
}
