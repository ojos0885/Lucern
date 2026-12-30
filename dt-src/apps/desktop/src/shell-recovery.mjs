import { supervisorRequest } from './backup-host.mjs';
import { registerLogSecret } from './log-redactor.mjs';

// One click can trigger focus, tray and second-instance. Consume the retry
// before invoking boot, and only rearm it on a subsequent error.
export function createForegroundRetry(boot, now = Date.now) {
  let retryAt;
  return {
    record(phase) {
      if (phase) retryAt = phase === 'error' ? now() + 30_000 : undefined;
    },
    reopen({ phase, busy, quitting, restartReserved }) {
      if (phase !== 'error' || busy || quitting || restartReserved ||
          retryAt === undefined || now() < retryAt) return;
      retryAt = undefined;
      return boot();
    },
  };
}

// A screen lock can span sleep. Wait for both to end before resuming.
export function updatePowerPause(reasons, reason, active) {
  const wasPaused = reasons.size > 0;
  if (active) reasons.add(reason);
  else reasons.delete(reason);
  return wasPaused !== (reasons.size > 0);
}

export function createHostMetricsPoller({ readyWorker, getMetrics, onSnapshot }) {
  const paused = new Set();
  let inFlight;
  function cancel() {
    const previous = inFlight;
    inFlight = undefined;
    previous?.controller.abort();
  }
  return {
    cancel,
    pause(reason, active) {
      if (!updatePowerPause(paused, reason, active)) return false;
      if (active) cancel();
      return true;
    },
    async poll() {
      if (paused.size) return;
      const owner = readyWorker();
      if (inFlight) {
        if (owner?.connected && inFlight.owner === owner) return;
        cancel();
      }
      if (!owner?.connected) return;
      const current = { owner, controller: new AbortController() };
      inFlight = current;
      try {
        const metrics = getMetrics();
        const snap = await supervisorRequest(owner, 'host-metrics', {
          total_private_bytes: metrics.reduce((sum, item) => sum + (item.memory?.privateBytes ?? item.memory?.workingSetSize ?? 0) * 1024, 0),
          total_working_set_bytes: metrics.reduce((sum, item) => sum + (item.memory?.workingSetSize ?? 0) * 1024, 0),
          process_count: metrics.length,
        }, current.controller.signal);
        if (inFlight === current && owner === readyWorker() && owner.connected) onSnapshot(snap);
      } catch {
        // Sampling is best-effort. A timeout must not block subsequent ticks.
      } finally {
        if (inFlight === current) inFlight = undefined;
      }
    },
  };
}

// Join the same queue as interactive vault changes, then recheck ownership.
export async function restoreBackendVault(owner, generation, vault, current, signal) {
  if (!Number.isSafeInteger(generation) || generation <= (owner.backendGeneration ?? 0) ||
      !vault || !current()) return;
  owner.backendGeneration = generation;
  await vault.perform(async () => {
    if (!current() || !owner.connected || owner.backendGeneration !== generation ||
        vault.status().status !== 'unlocked') return;
    const frame = vault.bootstrap();
    const payload = { kid: frame.kid, kek_b64: frame.kek_b64, source: frame.source };
    try {
      registerLogSecret(payload.kek_b64);
      await supervisorRequest(owner, 'vault-unlock', payload, signal, generation);
    } finally {
      delete frame.kek_b64;
      delete payload.kek_b64;
    }
  });
}
