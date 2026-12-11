import type {
  ClientCommand,
  ServerEvent,
  StreamEvent,
} from "@/contracts/generated/turn-protocol";
import {
  buildPing,
  buildCancelTurn,
  buildCheckActiveTurn,
  buildResumeTurn,
  newCommandId,
} from "@/contracts/parse/turn-command";
import { parseTurnEvent } from "@/contracts/parse/turn-event";
import { scopedUrl } from "@/lib/workspace-scope";

import {
  browserSocketFactory,
  SOCKET_CONNECTING,
  SOCKET_OPEN,
  type TurnSocket,
  type TurnSocketFactory,
} from "./socket";
import { reconnectDelay, shouldReconnect } from "./reconnect-policy";
import { CommandDeliveryError } from "./command-delivery";

export type RuntimeConnectionState =
  | "idle"
  | "connecting"
  | "connected"
  | "recovering"
  | "paused"
  | "stopped";

export interface RuntimeScheduler {
  setTimeout(callback: () => void, delay: number): unknown;
  clearTimeout(handle: unknown): void;
}

export interface TurnRuntimeClientOptions {
  url?: string;
  socketFactory?: TurnSocketFactory;
  scheduler?: RuntimeScheduler;
  random?: () => number;
  maxBufferedGap?: number;
  replayProbeDelayMs?: number;
  commandAckTimeoutMs?: number;
  /** Coalesce consecutive streaming content/thinking deltas (ms, 0 disables). */
  deltaCoalesceMs?: number;
  onEvent: (event: ServerEvent) => void;
  onStateChange?: (state: RuntimeConnectionState) => void;
  onDiagnostic?: (diagnostic: string) => void;
  onReconcile?: (cursor: { turnId: string; afterSeq: number }) => void;
}

interface PendingCommand {
  command: ClientCommand;
  commandId: string | null;
  requiresAck: boolean;
  acknowledgedAfter: number;
  sentGeneration: number;
  /** Settled with the server's verdict, for callers that await one. */
  settle?: (accepted: boolean) => void;
  fail?: (error: Error) => void;
  timeoutHandle?: unknown;
}

const ACKNOWLEDGED_COMMAND_TYPES = new Set([
  "cancel_turn",
  "submit_user_reply",
  "user_input",
]);

function prepareCommand(command: ClientCommand): {
  command: ClientCommand;
  commandId: string | null;
  requiresAck: boolean;
} {
  const requiresAck =
    typeof command.type === "string" &&
    ACKNOWLEDGED_COMMAND_TYPES.has(command.type);
  if (!requiresAck) return { command, commandId: null, requiresAck: false };
  const record = command as unknown as Record<string, unknown>;
  const existing =
    typeof record.command_id === "string" ? record.command_id.trim() : "";
  const commandId = existing || newCommandId();
  return {
    command: { ...command, command_id: commandId } as ClientCommand,
    commandId,
    requiresAck: true,
  };
}

const defaultScheduler: RuntimeScheduler = {
  setTimeout: (callback, delay) => globalThis.setTimeout(callback, delay),
  clearTimeout: (handle) =>
    globalThis.clearTimeout(handle as ReturnType<typeof setTimeout>),
};

export class TurnRuntimeClient {
  private readonly options: Required<
    Pick<
      TurnRuntimeClientOptions,
      | "url"
      | "socketFactory"
      | "scheduler"
      | "random"
      | "maxBufferedGap"
      | "replayProbeDelayMs"
      | "commandAckTimeoutMs"
    >
  > &
    Omit<
      TurnRuntimeClientOptions,
      | "url"
      | "socketFactory"
      | "scheduler"
      | "random"
      | "maxBufferedGap"
      | "replayProbeDelayMs"
      | "commandAckTimeoutMs"
    >;
  private socket: TurnSocket | null = null;
  private reconnectHandle: unknown = null;
  private replayProbeHandle: unknown = null;
  private reconnectAttempt = 0;
  private generation = 0;
  private stopped = false;
  private pageVisible = true;
  private sessionId: string | null = null;
  private disconnectedSinceMs: number | null = null;
  private turnId: string | null = null;
  private lastSeq = 0;
  private buffered = new Map<number, StreamEvent>();
  private pending: PendingCommand[] = [];
  private connectionState: RuntimeConnectionState = "idle";
  private terminalObserved = false;
  private cancellation: {
    promise: Promise<boolean>;
    resolve: (accepted: boolean) => void;
    reject: (error: Error) => void;
    timer: unknown;
    dispatched: boolean;
  } | null = null;
  private stoppingTurn = false;
  private stoppedFrames: ServerEvent[] = [];
  private readonly deltaCoalesceMs: number;
  private pendingDelta: StreamEvent | null = null;
  private deltaFlushTimer: unknown = null;
  private deltaFlushRaf: number | null = null;
  private lastDeltaFlushMs = 0;

  constructor(options: TurnRuntimeClientOptions) {
    this.options = {
      url: scopedUrl("/ws"),
      socketFactory: browserSocketFactory,
      scheduler: defaultScheduler,
      random: Math.random,
      maxBufferedGap: 32,
      replayProbeDelayMs: 5_000,
      commandAckTimeoutMs: 30_000,
      ...options,
    };
    const defaultCoalesceMs = options.scheduler ? 0 : 33;
    this.deltaCoalesceMs =
      options.deltaCoalesceMs !== undefined
        ? Math.max(0, options.deltaCoalesceMs)
        : defaultCoalesceMs;
  }

  get state(): RuntimeConnectionState {
    return this.connectionState;
  }

  get cursor(): { turnId: string | null; afterSeq: number } {
    return { turnId: this.turnId, afterSeq: this.lastSeq };
  }

  connect(): void {
    if (this.stopped) this.stopped = false;
    if (this.socket && this.socket.readyState <= SOCKET_OPEN) return;
    this.clearReconnect();
    this.setState(this.turnId ? "recovering" : "connecting");
    let socket: TurnSocket;
    try {
      socket = this.options.socketFactory(this.options.url);
    } catch {
      this.socket = null;
      this.clearReplayProbe();
      this.options.onDiagnostic?.(
        "turn socket factory failed; scheduling reconnect",
      );
      this.scheduleReconnect();
      return;
    }
    this.socket = socket;

    socket.addEventListener("open", () => this.handleOpen(socket));
    socket.addEventListener("message", (event) =>
      this.handleMessage(socket, event.data),
    );
    socket.addEventListener("close", () => this.handleClose(socket));
    socket.addEventListener("error", () => {
      if (socket === this.socket)
        this.options.onDiagnostic?.("turn socket error; awaiting close");
    });
  }

  setResumeCursor(turnId: string | null, afterSeq: number): void {
    if (!Number.isInteger(afterSeq) || afterSeq < 0)
      throw new TypeError("afterSeq is invalid");
    const nextTurnId = turnId?.trim() || null;
    if (nextTurnId !== this.turnId) {
      this.flushPendingDelta();
      this.clearReplayProbe();
      this.turnId = nextTurnId;
      this.lastSeq = afterSeq;
      this.buffered.clear();
      this.terminalObserved = false;
      return;
    }
    // React state can trail the socket by one render. Never rewind a live
    // transport cursor from that stale snapshot or already-consumed events
    // (including DONE) can be replayed into a new UI state.
    if (afterSeq <= this.lastSeq) return;
    this.lastSeq = afterSeq;
    for (const seq of this.buffered.keys()) {
      if (seq <= afterSeq) this.buffered.delete(seq);
    }
  }

  setSessionId(sessionId: string | null): void {
    this.sessionId = sessionId?.trim() || null;
  }

  setPageVisible(visible: boolean): void {
    this.pageVisible = visible;
    if (visible && !this.stopped && (!this.socket || this.connectionState === "paused")) {
      this.manualRetry({ force: true });
    }
  }

  send(command: ClientCommand, options: { durable?: boolean } = {}): void {
    const durable = options.durable ?? command.type !== "ping";
    if (!durable) {
      this.sendNow(command);
      return;
    }
    this.enqueue(command);
  }

  /**
   * Send a command and resolve with the server's verdict on it.
   *
   * A command the server declines — a reply for a turn that is no longer
   * waiting, most often because the backend restarted since the question was
   * asked — is otherwise only a console diagnostic, which leaves whatever UI
   * is waiting on it pending forever. Resolves ``false`` for a rejection and
   * throws a delivery error when no acknowledgement arrives; a command
   * type the protocol never acknowledges resolves ``true`` on dispatch.
   */
  sendAwaitingAck(command: ClientCommand): Promise<boolean> {
    return new Promise<boolean>((resolve, reject) => {
      const prepared = prepareCommand(command);
      const pending: PendingCommand = {
        ...prepared,
        acknowledgedAfter: this.lastSeq,
        sentGeneration: -1,
        settle: resolve,
        fail: reject,
      };
      if (pending.requiresAck) {
        // A live connection can still lose its ACK. Reopen the card without
        // declaring the server's question expired, and don't send a timed-out
        // answer later behind the learner's back (#1648).
        pending.timeoutHandle = this.options.scheduler.setTimeout(() => {
          this.pending = this.pending.filter((item) => item !== pending);
          reject(new CommandDeliveryError());
        }, this.options.commandAckTimeoutMs);
      }
      this.pending.push(pending);
      this.flushPending();
      if (!pending.requiresAck) resolve(true);
    });
  }

  private enqueue(command: ClientCommand): PendingCommand {
    const prepared = prepareCommand(command);
    const pending: PendingCommand = {
      ...prepared,
      acknowledgedAfter: this.lastSeq,
      sentGeneration: -1,
    };
    this.pending.push(pending);
    this.flushPending();
    return pending;
  }

  private clearCommandTimeout(pending: PendingCommand): void {
    if (pending.timeoutHandle === undefined) return;
    this.options.scheduler.clearTimeout(pending.timeoutHandle);
    pending.timeoutHandle = undefined;
  }

  /** Keep admission and the socket alive until cancellation has released ownership. */
  cancelCurrentTurn(): Promise<boolean> {
    if (this.cancellation) return this.cancellation.promise;
    const starts = this.pending.filter(
      (item) =>
        typeof item.command.type === "string" &&
        ["start_turn", "message", "regenerate"].includes(item.command.type),
    );
    if (!this.turnId && !starts.some((item) => item.sentGeneration >= 0)) {
      this.pending = this.pending.filter((item) => !starts.includes(item));
      return Promise.resolve(true);
    }
    this.stoppingTurn = true;
    let resolve!: (accepted: boolean) => void;
    let reject!: (error: Error) => void;
    const promise = new Promise<boolean>((yes, no) => {
      resolve = yes;
      reject = no;
    });
    const flight = {
      promise,
      resolve,
      reject,
      timer: undefined as unknown,
      dispatched: false,
    };
    this.cancellation = flight;
    flight.timer = this.options.scheduler.setTimeout(() => {
      if (this.cancellation !== flight) return;
      this.cancellation = null;
      reject(new CommandDeliveryError());
    }, this.options.commandAckTimeoutMs);
    this.dispatchCancellation();
    return promise;
  }

  private dispatchCancellation(): void {
    const flight = this.cancellation;
    if (!flight || flight.dispatched || !this.turnId) return;
    flight.dispatched = true;
    void this.sendAwaitingAck(buildCancelTurn(this.turnId)).then(
      (accepted) => {
        if (this.cancellation !== flight) return;
        this.finishCancellation(accepted);
      },
      (error) => {
        if (this.cancellation !== flight) return;
        this.options.scheduler.clearTimeout(flight.timer);
        this.cancellation = null;
        flight.reject(error);
      },
    );
  }

  private finishCancellation(accepted: boolean): void {
    const flight = this.cancellation;
    if (!flight) return;
    this.options.scheduler.clearTimeout(flight.timer);
    this.cancellation = null;
    if (accepted) {
      this.stoppingTurn = false;
      for (const event of this.stoppedFrames.splice(0))
        this.options.onEvent(event);
    }
    flight.resolve(accepted);
  }

  cancel(command: ClientCommand): void {
    this.send(command);
  }

  ping(): void {
    this.send(buildPing(), { durable: false });
  }

  manualRetry(options?: { force?: boolean }): void {
    if (this.stopped) return;
    this.reconnectAttempt = 0;
    this.disconnectedSinceMs = null;
    if (!options?.force && this.socket?.readyState === SOCKET_CONNECTING) return;
    const prev = this.socket;
    this.socket = null;
    prev?.close();
    this.connect();
  }

  stop(): void {
    this.flushPendingDelta();
    if (this.cancellation) {
      this.options.scheduler.clearTimeout(this.cancellation.timer);
      this.cancellation.reject(new CommandDeliveryError());
      this.cancellation = null;
    }
    this.stoppingTurn = false;
    this.stoppedFrames = [];
    this.stopped = true;
    this.clearReconnect();
    this.clearReplayProbe();
    const socket = this.socket;
    this.socket = null;
    socket?.close(1000, "client stopped");
    // Nobody is left to acknowledge these, so release their waiters rather
    // than leaving the UI that sent them pending forever.
    for (const pending of this.pending) {
      this.clearCommandTimeout(pending);
      pending.fail?.(new CommandDeliveryError());
    }
    this.pending = [];
    this.buffered.clear();
    this.setState("stopped");
  }

  dispose(): void {
    this.stop();
  }

  private handleOpen(socket: TurnSocket): void {
    if (socket !== this.socket || this.stopped) return;
    this.generation += 1;
    this.reconnectAttempt = 0;
    this.disconnectedSinceMs = null;
    this.setState("connected");
    if (this.turnId) {
      this.sendNow(
        buildResumeTurn({ turnId: this.turnId, afterSeq: this.lastSeq }),
      );
    } else if (
      this.sessionId &&
      this.generation > 1 &&
      this.pending.some((item) => item.sentGeneration >= 0)
    ) {
      // R73 P0-5: If connection dropped after dispatching start_turn/regenerate
      // but before the server echoed turn_id, query active turn on reconnect.
      this.sendNow(buildCheckActiveTurn(this.sessionId));
    }
    this.flushPending();
  }

  private handleMessage(socket: TurnSocket, raw: unknown): void {
    if (socket !== this.socket || this.stopped) return;
    const parsed = parseTurnEvent(raw);
    if (!parsed.ok) {
      if (parsed.reason !== "heartbeat")
        this.options.onDiagnostic?.(parsed.diagnostic);
      return;
    }
    const event = parsed.value;
    if (event.type === "command_ack") {
      this.flushPendingDelta();
      const remaining: PendingCommand[] = [];
      for (const item of this.pending) {
        if (item.commandId === event.command_id) {
          this.clearCommandTimeout(item);
          item.settle?.(event.accepted);
        } else remaining.push(item);
      }
      this.pending = remaining;
      if (!event.accepted) {
        this.options.onDiagnostic?.(
          `turn command rejected; type=${event.command_type}; code=${event.error_code || "rejected"}`,
        );
      }
      this.options.onEvent(event);
      return;
    }
    if (event.type === "protocol_error") {
      this.flushPendingDelta();
      if (!this.turnId && event.error_code === "start_turn_rejected")
        this.finishCancellation(true);
      this.options.onDiagnostic?.(
        `turn protocol error; code=${event.error_code}; retryable=${String(event.retryable)}`,
      );
      this.options.onEvent(event);
      return;
    }
    if (event.type === "active_turn_info") {
      this.flushPendingDelta();
      if (event.turn_id) this.turnId = event.turn_id;
      this.dispatchCancellation();
      this.options.onEvent(event);
      return;
    }
    if (event.type === "pong") return;
    this.acceptStreamEvent(event as StreamEvent);
  }

  private acceptStreamEvent(event: StreamEvent): void {
    if (typeof event.session_id === "string" && event.session_id.trim()) {
      this.sessionId = event.session_id.trim();
    }
    const eventTurnId = event.turn_id?.trim() || null;
    if (eventTurnId && eventTurnId !== this.turnId) {
      this.clearReplayProbe();
      this.turnId = eventTurnId;
      this.lastSeq = 0;
      this.buffered.clear();
      this.terminalObserved = false;
    }
    const seq = event.seq ?? 0;
    if (seq <= this.lastSeq) return;
    const gap = seq - this.lastSeq;
    if (gap > 1) {
      if (gap <= this.options.maxBufferedGap) {
        this.buffered.set(seq, event);
        // WebSockets preserve frame order, so a bounded gap is normally a
        // dropped/rejected frame rather than harmless reordering. Give an
        // in-flight predecessor one tick to arrive, then replay the durable
        // suffix instead of buffering DONE forever.
        this.scheduleReplayProbe(
          Math.min(250, this.options.replayProbeDelayMs),
        );
      } else if (this.turnId) {
        this.options.onDiagnostic?.(
          `turn event gap exceeded buffer; after_seq=${this.lastSeq}`,
        );
        this.requestReplay();
      }
      return;
    }

    this.emitInOrder(event);
    let next = this.buffered.get(this.lastSeq + 1);
    while (next) {
      this.buffered.delete(this.lastSeq + 1);
      this.emitInOrder(next);
      next = this.buffered.get(this.lastSeq + 1);
    }
  }

  private emitInOrder(event: StreamEvent): void {
    this.lastSeq = event.seq ?? this.lastSeq;
    this.pending = this.pending.filter(
      (item) => item.requiresAck || this.lastSeq <= item.acknowledgedAfter,
    );
    if (event.type === "done") {
      this.terminalObserved = true;
      this.clearReplayProbe();
    }
    this.dispatchCancellation();
    if (
      this.stoppingTurn &&
      (event.type === "done" ||
        (event.type === "error" && event.metadata?.turn_terminal === true))
    ) {
      this.flushPendingDelta();
      this.stoppedFrames.push(event);
    } else if (this.isCoalescibleDelta(event)) {
      this.enqueueDelta(event);
    } else {
      this.flushPendingDelta();
      this.options.onEvent(event);
    }
    if (event.type === "done") return;
    if (!this.terminalObserved) this.scheduleReplayProbe();
  }

  private isCoalescibleDelta(event: StreamEvent): boolean {
    if (this.deltaCoalesceMs <= 0 || this.stoppingTurn) return false;
    if (event.type !== "content" && event.type !== "thinking") return false;
    if (typeof event.content !== "string") return false;
    return !event.metadata || Object.keys(event.metadata).length === 0;
  }

  private canMergeDelta(pending: StreamEvent, next: StreamEvent): boolean {
    return (
      pending.type === next.type &&
      (pending.turn_id ?? null) === (next.turn_id ?? null) &&
      (pending.stage ?? "") === (next.stage ?? "") &&
      (pending.source ?? "") === (next.source ?? "")
    );
  }

  private enqueueDelta(event: StreamEvent): void {
    if (this.pendingDelta) {
      if (this.canMergeDelta(this.pendingDelta, event)) {
        this.pendingDelta = {
          ...this.pendingDelta,
          content: `${this.pendingDelta.content ?? ""}${event.content ?? ""}`,
          seq: event.seq ?? this.pendingDelta.seq,
          timestamp: event.timestamp ?? this.pendingDelta.timestamp,
        } as StreamEvent;
        return;
      }
      this.flushPendingDelta();
    }
    this.pendingDelta = { ...event };
    this.scheduleDeltaFlush();
  }

  private scheduleDeltaFlush(): void {
    if (this.deltaFlushTimer !== null || this.deltaFlushRaf !== null) return;
    const elapsed =
      this.lastDeltaFlushMs > 0
        ? Math.max(0, Date.now() - this.lastDeltaFlushMs)
        : this.deltaCoalesceMs;
    const waitMs = Math.max(0, this.deltaCoalesceMs - elapsed);
    const delayMs = waitMs > 0 ? waitMs : this.deltaCoalesceMs;
    this.deltaFlushTimer = this.options.scheduler.setTimeout(() => {
      this.deltaFlushTimer = null;
      this.flushPendingDelta();
    }, delayMs);
    if (waitMs === 0 && typeof globalThis.requestAnimationFrame === "function") {
      this.deltaFlushRaf = globalThis.requestAnimationFrame(() => {
        this.deltaFlushRaf = null;
        this.flushPendingDelta();
      });
    }
  }

  private clearDeltaFlushHandles(): void {
    if (this.deltaFlushTimer !== null) {
      this.options.scheduler.clearTimeout(this.deltaFlushTimer);
      this.deltaFlushTimer = null;
    }
    if (
      this.deltaFlushRaf !== null &&
      typeof globalThis.cancelAnimationFrame === "function"
    ) {
      globalThis.cancelAnimationFrame(this.deltaFlushRaf);
      this.deltaFlushRaf = null;
    }
  }

  flushPendingDelta(): void {
    this.clearDeltaFlushHandles();
    const pending = this.pendingDelta;
    if (!pending) return;
    this.pendingDelta = null;
    this.lastDeltaFlushMs = Date.now();
    this.options.onEvent(pending);
  }

  private handleClose(socket: TurnSocket): void {
    if (socket !== this.socket) return;
    this.flushPendingDelta();
    this.socket = null;
    this.clearReplayProbe();
    if (this.stopped) return;
    if (this.disconnectedSinceMs === null) this.disconnectedSinceMs = Date.now();
    this.setState(this.turnId ? "recovering" : "connecting");
    this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.disconnectedSinceMs === null) this.disconnectedSinceMs = Date.now();
    const elapsedDisconnectedMs = Math.max(0, Date.now() - this.disconnectedSinceMs);
    const hasActiveTurn = Boolean(this.turnId);
    if (
      !shouldReconnect({
        attempt: this.reconnectAttempt,
        activeTurnId: this.turnId,
        pageVisible: this.pageVisible,
        elapsedDisconnectedMs,
      })
    ) {
      this.setState(hasActiveTurn ? "paused" : "idle");
      return;
    }
    const delay = reconnectDelay(this.reconnectAttempt, this.options.random, {
      activeTurn: hasActiveTurn,
    });
    this.reconnectAttempt += 1;
    this.reconnectHandle = this.options.scheduler.setTimeout(() => {
      this.reconnectHandle = null;
      this.connect();
    }, delay);
  }

  private flushPending(): void {
    if (!this.socket || this.socket.readyState !== SOCKET_OPEN) return;
    for (const pending of this.pending) {
      if (pending.sentGeneration === this.generation) continue;
      this.sendNow(pending.command);
      pending.sentGeneration = this.generation;
    }
  }

  private sendNow(command: ClientCommand): void {
    if (!this.socket || this.socket.readyState !== SOCKET_OPEN) return;
    this.socket.send(JSON.stringify(command));
  }

  private clearReconnect(): void {
    if (this.reconnectHandle === null) return;
    this.options.scheduler.clearTimeout(this.reconnectHandle);
    this.reconnectHandle = null;
  }

  private scheduleReplayProbe(delay = this.options.replayProbeDelayMs): void {
    if (!this.turnId || this.terminalObserved || this.stopped) return;
    this.clearReplayProbe();
    this.replayProbeHandle = this.options.scheduler.setTimeout(() => {
      this.replayProbeHandle = null;
      this.requestReplay();
    }, delay);
  }

  private requestReplay(): void {
    if (!this.turnId || this.terminalObserved || this.stopped) return;
    const cursor = { turnId: this.turnId, afterSeq: this.lastSeq };
    this.options.onReconcile?.(cursor);
    this.sendNow(buildResumeTurn(cursor));
  }

  private clearReplayProbe(): void {
    if (this.replayProbeHandle === null) return;
    this.options.scheduler.clearTimeout(this.replayProbeHandle);
    this.replayProbeHandle = null;
  }

  private setState(state: RuntimeConnectionState): void {
    if (this.connectionState === state) return;
    this.connectionState = state;
    this.options.onStateChange?.(state);
  }
}
