type OutcomeEvent = { type?: string; metadata?: Record<string, unknown> };

/** Terminal turn evidence outranks individual failed attempts that may be retried. */
export function terminalTurnOutcome(
  events: readonly OutcomeEvent[],
): "completed" | "failed" | "cancelled" | null {
  let terminal: "completed" | "failed" | "cancelled" | null = null;
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const event = events[index];
    const meta = event.metadata ?? {};
    if (event.type === "cancelled") return "cancelled";
    if (event.type === "done" || (event.type === "error" && meta.turn_terminal === true)) {
      if (meta.status === "cancelled") return "cancelled";
      if (event.type === "error" || meta.status === "failed" || meta.status === "rejected") return "failed";
      terminal = "completed";
      break;
    }
  }
  // A transport can finish normally while the capability reports failure.
  // Only the latest final result counts; an earlier retried failure does not.
  for (let index = events.length - 1; index >= 0; index -= 1) {
    if (events[index].type !== "result") continue;
    const meta = events[index].metadata ?? {};
    const summary = meta.summary as Record<string, unknown> | undefined;
    if (meta.status === "cancelled") return "cancelled";
    if (meta.status === "failed" || meta.status === "rejected" || summary?.success === false) return "failed";
    break;
  }
  return terminal;
}
