import type { StreamEvent } from "@/features/chat/model/protocol";

/** Derive progress solely from real turn events. Heartbeats aren't progress. */
export function taskWaitSnapshot(events: StreamEvent[]) {
  const meaningful = events.filter((event) =>
    ["stage_start", "stage_end", "progress", "thinking", "content", "tool_call", "tool_result", "result", "wait_for_input"].includes(event.type),
  );
  const latest = meaningful.at(-1);
  let label = "Waiting for model output";
  if (!latest) label = "Waiting for the server";
  else if (latest.type === "wait_for_input") label = "Waiting for your reply";
  else if (latest.type === "content" || latest.type === "result") label = "Generating an answer";
  else if (latest.type === "tool_call") label = "Working with tools";
  else if (latest.stage === "exploring" || latest.stage === "retrieving") label = "Reading source material";
  const lastProgressAt = meaningful.reduce<number | null>((latest, event) =>
    Number.isFinite(event.timestamp) && event.timestamp > 0 ? Math.max(latest ?? 0, event.timestamp) : latest, null);
  return { label, lastProgressAt };
}
