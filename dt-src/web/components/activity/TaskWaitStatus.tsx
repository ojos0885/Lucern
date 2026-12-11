"use client";

import { useEffect, useState } from "react";
import { CircleAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ChatState } from "@/features/chat/ChatStateAdapter";
import { taskWaitSnapshot } from "@/lib/task-wait";
import styles from "./TaskWaitStatus.module.css";

const QUIET_WAIT_SECONDS = 60;
const DISCONNECT_RECOVERY_MS = 12_000;

export function TaskWaitStatus({
  state,
  onCancel,
  onReconnect,
  onAbandonAndResend,
}: {
  state: ChatState;
  onCancel: () => void;
  onReconnect?: () => void;
  onAbandonAndResend?: () => void | Promise<void>;
}) {
  const { t } = useTranslation();
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [timedOutDisconnectKey, setTimedOutDisconnectKey] = useState<string | null>(null);
  const message = state.messages.at(-1);
  const events = message?.events;
  const progress = taskWaitSnapshot(events ?? []);
  const lastActivity = progress.lastProgressAt ?? message?.trace?.started_at;
  const disconnected =
    state.connectionState === "recovering" ||
    state.connectionState === "connecting" ||
    state.connectionState === "paused";
  const paused = state.connectionState === "paused";
  const disconnectKey =
    state.isStreaming && disconnected && !paused
      ? `${state.sessionKey}:${state.connectionState}`
      : null;

  useEffect(() => {
    if (!state.isStreaming) return;
    if (lastActivity == null) return;
    const untilQuiet = (lastActivity + QUIET_WAIT_SECONDS) * 1000 - Date.now();
    const timer = window.setTimeout(() => setNow(Date.now() / 1000), Math.max(0, untilQuiet));
    return () => window.clearTimeout(timer);
  }, [state.isStreaming, state.sessionKey, lastActivity]);

  // Independent disconnectedAt clock: show 1-click recovery controls after 12s disconnected (or immediately when paused).
  useEffect(() => {
    if (!disconnectKey) return;
    const timer = window.setTimeout(() => setTimedOutDisconnectKey(disconnectKey), DISCONNECT_RECOVERY_MS);
    return () => window.clearTimeout(timer);
  }, [disconnectKey]);

  const disconnectActionReady =
    paused || (disconnectKey !== null && timedOutDisconnectKey === disconnectKey);

  if (!state.isStreaming) return null;
  const cancel = state.cancellationState;
  const quiet = lastActivity != null && now - lastActivity >= QUIET_WAIT_SECONDS;
  const label = cancel === "waiting" ? "Stop requested; waiting for task confirmation"
    : cancel === "requesting" ? "Sending stop request"
    : cancel === "accepted" ? "Stop accepted; waiting for the task to finish"
    : cancel === "unconfirmed" ? "Stop has not been confirmed. Reconnect or retry."
    : paused ? "Connection paused after retries. Reconnect or resend."
    : disconnected ? "Reconnecting to the same task"
    : quiet && progress.label !== "Waiting for your reply" ? "Still waiting for a task update" : progress.label;
  const attention = Boolean(cancel) || disconnected || quiet || progress.label === "Waiting for your reply";
  if (!attention) return <span role="status" className="sr-only">{t(label)}</span>;
  const showDisconnectControls = !cancel && disconnected && disconnectActionReady && (onReconnect || onAbandonAndResend);
  return <section data-task-wait="true" className={styles.root}>
    <div className={styles.row}>
      <CircleAlert size={16} aria-hidden="true" className="shrink-0" />
      <span role="status" className={styles.notice}>{t(label)}</span>
      {cancel === "unconfirmed" && <button type="button" className={styles.retry} onClick={onCancel}>{t("Retry stop")}</button>}
      {showDisconnectControls && onReconnect && (
        <button type="button" data-testid="task-wait-reconnect-btn" className={styles.retry} onClick={onReconnect}>
          {t("Reconnect now", { defaultValue: "立即重连" })}
        </button>
      )}
      {showDisconnectControls && onAbandonAndResend && (
        <button type="button" data-testid="task-wait-abandon-resend-btn" className={styles.retry} onClick={() => void onAbandonAndResend()}>
          {t("Abandon & resend", { defaultValue: "放弃并重发" })}
        </button>
      )}
    </div>
  </section>;
}
