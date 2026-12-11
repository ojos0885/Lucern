const BASE_DELAY_MS = 250;
const MAX_DELAY_MS = 8_000;
const IDLE_ATTEMPT_LIMIT = 5;
const ACTIVE_TURN_LADDER_MS = [1_000, 2_000, 4_000, 8_000, 15_000, 30_000] as const;
export const ACTIVE_TURN_PAUSE_MS = 60_000;

export function reconnectDelay(
  attempt: number,
  random: () => number = Math.random,
  options?: { activeTurn?: boolean },
): number {
  const idx = Math.max(0, attempt);
  const base = options?.activeTurn
    ? ACTIVE_TURN_LADDER_MS[Math.min(idx, ACTIVE_TURN_LADDER_MS.length - 1)]
    : Math.min(MAX_DELAY_MS, BASE_DELAY_MS * 2 ** idx);
  const jitter = 0.8 + Math.min(1, Math.max(0, random())) * 0.4;
  return Math.round(base * jitter);
}

export function shouldReconnect(input: {
  attempt: number;
  activeTurnId: string | null;
  pageVisible: boolean;
  elapsedDisconnectedMs?: number;
}): boolean {
  if (!input.pageVisible && !input.activeTurnId) return false;
  if (input.activeTurnId) {
    if (
      typeof input.elapsedDisconnectedMs === "number" &&
      input.elapsedDisconnectedMs >= ACTIVE_TURN_PAUSE_MS
    ) {
      return false;
    }
    return input.attempt < ACTIVE_TURN_LADDER_MS.length;
  }
  return input.attempt < IDLE_ATTEMPT_LIMIT;
}
