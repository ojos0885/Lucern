import { newCommandId } from "@/contracts/parse/turn-command";
import { recoveryPrincipal } from "./recovery-principal";
import { browserStorage } from "@/shared/storage";

export type CancellationState = "waiting" | "requesting" | "accepted" | "unconfirmed";

export function cancellationStorageKey(workspace: string, turnId: string): string | null {
  const owner = recoveryPrincipal();
  return owner ? `dt:cancel:v1:${JSON.stringify([owner, workspace, turnId])}` : null;
}

export function pendingCancellation(workspace: string, turnId: string): string | null {
  const key = cancellationStorageKey(workspace, turnId);
  if (!key) return null;
  try { return browserStorage.readRaw("local", key); } catch { return null; }
}

/** An accepted command is still pending until the same turn reports DONE. */
export class TurnCancellation {
  readonly commandId: string;
  private turnId: string | null = null;
  private storageKey: string | null = null;
  private inFlight = false;
  private finished = false;
  private accepted = false;

  constructor(private readonly options: {
    workspace: string;
    commandId?: string;
    send: (turnId: string, commandId: string) => Promise<boolean>;
    onState: (state: CancellationState) => void;
    onUnconfirmed: () => void;
  }) { this.commandId = options.commandId || newCommandId(); }

  bind(turnId: string): void {
    if (this.finished || this.turnId) return;
    this.turnId = turnId;
    // Capture ownership once: an old account's late ACK must not remove a
    // new account's recovery record.
    this.storageKey = cancellationStorageKey(this.options.workspace, turnId);
    void this.request();
  }

  async request(): Promise<void> {
    if (this.finished || this.inFlight || this.accepted) return;
    if (!this.turnId) { this.options.onState("waiting"); return; }
    if (this.storageKey) {
      try { browserStorage.writeRaw("local", this.storageKey, this.commandId); } catch { /* live intent remains */ }
    }
    this.inFlight = true;
    this.options.onState("requesting");
    try {
      const accepted = await this.options.send(this.turnId, this.commandId);
      if (this.finished) return;
      this.accepted = accepted;
      this.options.onState(accepted ? "accepted" : "unconfirmed");
      if (!accepted) this.options.onUnconfirmed();
    } catch {
      if (this.finished) return;
      this.options.onState("unconfirmed");
      this.options.onUnconfirmed();
    } finally { this.inFlight = false; }
  }

  finish(): void {
    this.finished = true;
    if (this.storageKey) {
      try {
        if (browserStorage.readRaw("local", this.storageKey) === this.commandId) {
          browserStorage.removeRaw("local", this.storageKey);
        }
      } catch { /* a terminal replay will reconcile it again */ }
    }
  }
}
