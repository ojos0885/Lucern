"use client";

import { useEffect, useMemo, useState } from "react";
import { RotateCw } from "lucide-react";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { buildVisiblePath } from "@/lib/message-branches";
import { videoAnswerContent, videoTaskKind } from "@/features/chat/messages/video-task";
import { getVideoStudyResult, type VideoStudyResult } from "@/lib/reading-workspace-api";
import AssistantResponse from "@/components/common/AssistantResponse";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";

function messageTurnId(
  reply?: { trace?: { turn_id?: string | null }; events?: Array<{ turn_id?: string | null }> },
): string {
  if (reply?.trace?.turn_id) return reply.trace.turn_id;
  const ev = reply?.events?.find((item) => typeof item.turn_id === "string" && item.turn_id);
  return ev?.turn_id || "";
}

export function VideoStudyResults({
  materialId,
  linkedSessionIds = [],
  currentRevision,
}: {
  materialId: string;
  linkedSessionIds?: string[];
  currentRevision?: number;
}) {
  const { state, cancelStreamingTurn, sendMessage } = useChatStateAdapter();
  const text = useVideoLearningText();
  const [choice, setChoice] = useState("");
  const [receipt, setReceipt] = useState<{ turnId: string; value: VideoStudyResult | null } | null>(null);

  const rows = useMemo(() => {
    const path = buildVisiblePath(state.messages, state.selectedBranches).messages;
    const items: { user: (typeof path)[number]; reply?: (typeof path)[number]; kind: string; key: string }[] = [];
    for (const [i, user] of path.entries()) {
      const kind = videoTaskKind(user);
      if (
        user.role !== "user" ||
        !kind ||
        (user.requestSnapshot?.readingMaterialId &&
          user.requestSnapshot.readingMaterialId !== materialId)
      ) {
        continue;
      }
      const next = path[i + 1];
      items.push({
        user,
        reply: next?.role === "assistant" ? next : undefined,
        kind,
        key: String(user.id ?? i),
      });
    }
    return items;
  }, [state.messages, state.selectedBranches, materialId]);

  const latest = rows.at(-1);
  const result = rows.find((row) => row.key === choice) ?? latest;
  const running = Boolean(
    result &&
      state.isStreaming &&
      result === latest &&
      (result.reply === state.messages.at(-1) || !result.reply),
  );
  const turnId = result ? messageTurnId(result.reply) : "";

  useEffect(() => {
    if (!turnId || running) return;
    const controller = new AbortController();
    void getVideoStudyResult(materialId, turnId, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) {
          setReceipt({ turnId, value });
        }
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [materialId, running, turnId]);

  const serverReceipt = receipt && receipt.turnId === turnId ? receipt.value : null;

  if (!result) return null;

  const cancelledReceipt = serverReceipt?.status === "cancelled";
  const answer = running
    ? ""
    : cancelledReceipt
      ? ""
      : (serverReceipt ? serverReceipt.answer : "") ||
        videoAnswerContent(result.reply?.content ?? "", result.reply?.events ?? []);

  const effectiveCurrentRevision = Math.max(
    currentRevision ?? 0,
    serverReceipt?.current_revision ?? 0,
  );
  const revisionMismatch = Boolean(
    serverReceipt && effectiveCurrentRevision > 0 && serverReceipt.revision !== effectiveCurrentRevision,
  );
  const coverageNotice =
    cancelledReceipt && serverReceipt?.coverage
      ? serverReceipt.coverage.total_segments !== null &&
        serverReceipt.coverage.total_segments > 0
        ? text("study_coverage_partial", {
            complete: serverReceipt.coverage.complete_segments,
            total: serverReceipt.coverage.total_segments,
          })
        : text("study_coverage_unknown")
      : "";

  const canRegenerate = !running && result === latest && !answer;

  function regenerateTask() {
    if (!result || running || state.isStreaming) return;
    // Explicit regeneration after cancellation starts a new submission (fresh client_submission_id).
    const prompt = result.user.content || text(`prompt_${result.kind}`);
    void sendMessage(
      prompt,
      undefined,
      { video_study_task: result.kind },
      undefined,
      linkedSessionIds,
    );
  }

  return (
    <section data-video-results className="my-4 border-y border-[var(--border)] py-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{text(result.kind)}</h2>
        {rows.length > 1 && (
          <select
            aria-label={text("study_results")}
            className="max-w-full rounded border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-sm"
            value={result.key}
            onChange={(e) => setChoice(e.target.value)}
          >
            {[...rows].reverse().map((row, i) => (
              <option key={row.key} value={row.key}>
                {text(row.kind)} · {rows.length - i}
              </option>
            ))}
          </select>
        )}
      </div>

      {revisionMismatch && serverReceipt && !running && (
        <p
          role="status"
          data-video-revision-notice="true"
          className="mb-3 rounded-lg bg-[var(--muted)] px-3 py-1.5 text-xs text-[var(--muted-foreground)]"
        >
          {text("study_revision_outdated", {
            revision: serverReceipt.revision,
            current: effectiveCurrentRevision,
          })}
        </p>
      )}

      {running ? (
        <div role="status" className="flex items-center gap-3 text-sm">
          <span className="size-4 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--primary)] motion-reduce:animate-none" />
          {text("working_video")}
          <button onClick={() => void cancelStreamingTurn()} className="underline">
            {text("stop_answer")}
          </button>
        </div>
      ) : answer ? (
        <AssistantResponse
          content={answer}
          events={result.reply?.events}
          readingMaterialId={materialId}
          readingMaterialRevision={
            serverReceipt?.revision ?? result.user.requestSnapshot?.readingMaterialRevision
          }
          language={state.language}
        />
      ) : (
        <div className="flex flex-wrap items-center gap-3 text-sm text-[var(--muted-foreground)]">
          <p role="status">{coverageNotice || text("no_video_answer")}</p>
          {canRegenerate && (
            <button
              type="button"
              onClick={regenerateTask}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-md border border-[var(--border)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              <RotateCw size={12} aria-hidden="true" />
              {text("regenerate_result")}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
