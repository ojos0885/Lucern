/**
 * Stratified backoff & crash-loop circuit breaker for Desktop process resilience (ADR-A2 §6.2).
 */
export class CrashLoopBreaker {
  constructor({
    windowMs = 180_000,
    maxFailures = 4,
    backoffsMs = [1000, 2000, 5000, 10000],
    fastExitMs = 10_000,
    maxConsecutiveFastExits = 2,
    healthyResetMs = 120_000,
    clock = () => Date.now(),
  } = {}) {
    this.windowMs = windowMs;
    this.maxFailures = maxFailures;
    this.backoffsMs = backoffsMs;
    this.fastExitMs = fastExitMs;
    this.maxConsecutiveFastExits = maxConsecutiveFastExits;
    this.healthyResetMs = healthyResetMs;
    this.clock = clock;
    this.failures = [];
    this.consecutiveFastExits = 0;
    this.lastStartedAt = 0;
    this.tripped = false;
  }

  markStarted() {
    this.lastStartedAt = this.clock();
  }

  checkHealthyReset() {
    const now = this.clock();
    if (this.lastStartedAt > 0 && now - this.lastStartedAt >= this.healthyResetMs) {
      this.reset();
    }
  }

  reset() {
    this.failures = [];
    this.consecutiveFastExits = 0;
    this.tripped = false;
  }

  recordFailure({ countFastExit = true } = {}) {
    const now = this.clock();
    this.failures = this.failures.filter(ts => now - ts <= this.windowMs);
    this.failures.push(now);

    if (countFastExit && this.lastStartedAt > 0 && now - this.lastStartedAt < this.fastExitMs) {
      this.consecutiveFastExits += 1;
    } else {
      this.consecutiveFastExits = 0;
    }

    const fastExits = this.maxConsecutiveFastExits > 0 && this.consecutiveFastExits >= this.maxConsecutiveFastExits;
    if (this.failures.length >= this.maxFailures || fastExits) {
      this.tripped = true;
      return { allowRestart: false, delayMs: 0, failuresInWindow: this.failures.length, tripped: true,
        reason: fastExits ? 'fast-exits' : 'failure-window' };
    }
    const idx = Math.min(this.failures.length - 1, this.backoffsMs.length - 1);
    return {
      allowRestart: true,
      delayMs: this.backoffsMs[idx] ?? 1000,
      failuresInWindow: this.failures.length,
      tripped: false,
    };
  }
}

/**
 * Resolve single-instance `--quit-if-running` decision without pre-setting `quitting`
 * (ADR-A2 §0 Trap #2: pre-setting `quitting = true` deadlocks Electron `before-quit`!).
 */
export function resolveQuitFlagAction({ hasSingleInstanceLock, argv = process.argv }) {
  const quitOnly = Array.isArray(argv) && argv.includes('--quit-if-running');
  if (hasSingleInstanceLock && quitOnly) {
    return 'exit-immediately';
  }
  if (!hasSingleInstanceLock) {
    return 'delegate-to-primary';
  }
  return 'normal-boot';
}

export function isQuitSignalArgv(argv) {
  return Array.isArray(argv) && argv.includes('--quit-if-running');
}
