type Lane = "canvas" | "text" | "idle";
interface Job {
  priority: number;
  start: () => Promise<void>;
  signal: AbortSignal;
  cancel: () => void;
  fail: (reason: unknown) => void;
}

const DEFAULT_JOB_TIMEOUT_MS = 25_000;
const DEFAULT_ABORT_GRACE_MS = 250;

/** Independent bounds keep selection and citation searches responsive during rasterization. */
export class PdfRenderScheduler {
  private queues: Record<Lane, Job[]> = { canvas: [], text: [], idle: [] };
  private running: Record<Lane, number> = { canvas: 0, text: 0, idle: 0 };
  private pumpTimers: Partial<Record<Lane, ReturnType<typeof setTimeout>>> = {};
  private limits: Record<Lane, number>;
  private readonly jobTimeoutMs: number;
  private readonly abortGraceMs: number;
  private _scrolling = false;

  constructor(
    mobile = typeof window !== "undefined" &&
      window.matchMedia?.("(pointer: coarse)").matches,
    options?: {
      jobTimeoutMs?: number;
      abortGraceMs?: number;
      limits?: Partial<Record<Lane, number>>;
    },
  ) {
    void mobile;
    this.limits = {
      canvas: 1,
      text: 1,
      idle: 1,
      ...options?.limits,
    };
    this.jobTimeoutMs = options?.jobTimeoutMs ?? DEFAULT_JOB_TIMEOUT_MS;
    this.abortGraceMs = options?.abortGraceMs ?? DEFAULT_ABORT_GRACE_MS;
  }

  private schedulePump(lane: Lane): void {
    if (
      lane === "idle" &&
      typeof window !== "undefined" &&
      "requestIdleCallback" in window
    ) {
      window.requestIdleCallback(() => this.pump(lane), { timeout: 150 });
    } else {
      queueMicrotask(() => this.pump(lane));
    }
  }

  setScrolling(scrolling: boolean): void {
    if (this._scrolling === scrolling) return;
    this._scrolling = scrolling;
    if (!scrolling) {
      if (this.queues.canvas.length > 0) this.schedulePump("canvas");
      if (this.queues.text.length > 0) this.schedulePump("text");
      if (this.queues.idle.length > 0) this.schedulePump("idle");
    }
  }

  isScrolling(): boolean {
    return this._scrolling;
  }

  run<T>(
    lane: Lane,
    priority: number,
    signal: AbortSignal,
    work: () => Promise<T>,
  ): Promise<T> {
    if (signal.aborted) return Promise.reject(signal.reason);
    return new Promise((resolve, reject) => {
      let settled = false;
      const finishResolve = (value: T) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      const finishReject = (reason: unknown) => {
        if (settled) return;
        settled = true;
        reject(reason);
      };
      const cancel = () => {
        this.queues[lane] = this.queues[lane].filter(
          candidate => candidate !== job,
        );
        finishReject(signal.reason);
      };
      const job: Job = {
        priority,
        signal,
        cancel,
        fail: finishReject,
        start: async () => {
          try {
            signal.throwIfAborted();
            finishResolve(await work());
          } catch (error) {
            finishReject(error);
          }
        },
      };
      this.queues[lane].push(job);
      this.queues[lane].sort((a, b) => a.priority - b.priority);
      signal.addEventListener("abort", cancel, { once: true });
      this.schedulePump(lane);
    });
  }

  private pump(lane: Lane) {
    if (this._scrolling && (lane === "text" || lane === "idle")) {
      return;
    }
    while (this.running[lane] < this.limits[lane] && this.queues[lane].length) {
      if (
        this._scrolling &&
        lane === "canvas" &&
        this.queues.canvas[0].priority > 0
      ) {
        break;
      }
      const job = this.queues[lane].shift()!;
      job.signal.removeEventListener("abort", job.cancel);
      if (job.signal.aborted) {
        job.fail(job.signal.reason);
        continue;
      }
      this.running[lane]++;
      let released = false;
      let watchdog: ReturnType<typeof setTimeout> | undefined;
      let abortGrace: ReturnType<typeof setTimeout> | undefined;

      const releaseSlot = () => {
        if (released) return;
        released = true;
        if (watchdog !== undefined) clearTimeout(watchdog);
        if (abortGrace !== undefined) clearTimeout(abortGrace);
        job.signal.removeEventListener("abort", onRunningAbort);
        this.running[lane] = Math.max(0, this.running[lane] - 1);
        if (this.queues[lane].length > 0 && this.pumpTimers[lane] === undefined) {
          this.pumpTimers[lane] = globalThis.setTimeout(() => {
            delete this.pumpTimers[lane];
            this.pump(lane);
          }, 0);
        }
      };

      const onRunningAbort = () => {
        // Give cancelled render tasks a short window to reject cleanly; if an
        // embedded browser never settles the promise, reclaim the slot anyway
        // so the singleton scheduler cannot permanently deadlock blank pages.
        if (abortGrace !== undefined) return;
        abortGrace = setTimeout(() => {
          job.fail(job.signal.reason ?? new Error("PDF render aborted"));
          releaseSlot();
        }, this.abortGraceMs);
      };

      job.signal.addEventListener("abort", onRunningAbort, { once: true });
      if (this.jobTimeoutMs > 0) {
        watchdog = setTimeout(() => {
          const timeoutError = new Error(`PDF ${lane} task timed out`);
          timeoutError.name = "PdfRenderTimeoutError";
          job.fail(timeoutError);
          releaseSlot();
        }, this.jobTimeoutMs);
      }

      void job.start().finally(releaseSlot);
    }
  }
}

export const pdfScheduler = new PdfRenderScheduler();
