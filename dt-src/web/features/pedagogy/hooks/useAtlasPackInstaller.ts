"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelAtlasPackTask,
  fetchAtlasPackTask,
  installAtlasPack,
  isAtlasPackTaskTerminal,
  type AtlasPackTask,
} from "@/features/pedagogy/transport/atlas-packs-api";

const MAX_CONSECUTIVE_POLL_ERRORS = 5;

export interface UseAtlasPackInstallerOptions {
  pollIntervalMs?: number;
  onTaskTerminal?: (task: AtlasPackTask) => void;
}

export function useAtlasPackInstaller(
  options: UseAtlasPackInstallerOptions = {},
) {
  const { pollIntervalMs = 350, onTaskTerminal } = options;
  const [tasksBySubject, setTasksBySubject] = useState<
    Record<string, AtlasPackTask>
  >({});
  const tasksRef = useRef<Record<string, AtlasPackTask>>({});
  const activeTaskIdRef = useRef<Map<string, string>>(new Map());
  const timersRef = useRef<Map<string, number>>(new Map());
  const aliveRef = useRef(true);
  const terminalCbRef = useRef(onTaskTerminal);

  useEffect(() => {
    terminalCbRef.current = onTaskTerminal;
  }, [onTaskTerminal]);

  const setSubjectTask = useCallback((subjectId: string, task: AtlasPackTask) => {
    tasksRef.current = { ...tasksRef.current, [subjectId]: task };
    setTasksBySubject((prev) => ({ ...prev, [subjectId]: task }));
  }, []);

  const stopPolling = useCallback((subjectId: string) => {
    const id = timersRef.current.get(subjectId);
    if (id !== undefined) {
      window.clearTimeout(id);
      timersRef.current.delete(subjectId);
    }
  }, []);

  useEffect(() => {
    aliveRef.current = true;
    const timers = timersRef.current;
    return () => {
      aliveRef.current = false;
      for (const timerId of timers.values()) {
        window.clearTimeout(timerId);
      }
      timers.clear();
    };
  }, []);

  const pollTask = useCallback(
    (subjectId: string, taskId: string) => {
      activeTaskIdRef.current.set(subjectId, taskId);
      let consecutiveErrors = 0;

      const scheduleNext = (delayMs = pollIntervalMs) => {
        stopPolling(subjectId);
        const timerId = window.setTimeout(async () => {
          timersRef.current.delete(subjectId);
          if (!aliveRef.current) return;
          if (activeTaskIdRef.current.get(subjectId) !== taskId) return;
          try {
            const latest = await fetchAtlasPackTask(taskId);
            if (!aliveRef.current) return;
            if (activeTaskIdRef.current.get(subjectId) !== taskId) return;
            consecutiveErrors = 0;
            setSubjectTask(subjectId, latest);
            if (isAtlasPackTaskTerminal(latest.status)) {
              activeTaskIdRef.current.delete(subjectId);
              terminalCbRef.current?.(latest);
              return;
            }
            scheduleNext();
          } catch (err) {
            if (!aliveRef.current) return;
            if (activeTaskIdRef.current.get(subjectId) !== taskId) return;
            consecutiveErrors += 1;
            if (consecutiveErrors >= MAX_CONSECUTIVE_POLL_ERRORS) {
              activeTaskIdRef.current.delete(subjectId);
              const existing = tasksRef.current[subjectId];
              const failedTask: AtlasPackTask = {
                task_id: taskId,
                subject_id: subjectId,
                target_version: existing?.target_version ?? "",
                status: "failed",
                stage_message: "Polling failed",
                downloaded_bytes: existing?.downloaded_bytes ?? 0,
                total_bytes: existing?.total_bytes ?? 0,
                progress_pct: existing?.progress_pct ?? 0,
                source_used: existing?.source_used ?? "",
                error_code: "poll_failed",
                error_message:
                  err instanceof Error
                    ? err.message
                    : "Lost connection while checking pack install status",
                started_at: existing?.started_at ?? 0,
                updated_at: Date.now() / 1000,
              };
              setSubjectTask(subjectId, failedTask);
              terminalCbRef.current?.(failedTask);
              return;
            }
            scheduleNext();
          }
        }, delayMs);
        timersRef.current.set(subjectId, timerId);
      };
      scheduleNext(Math.min(120, pollIntervalMs));
    },
    [pollIntervalMs, setSubjectTask, stopPolling],
  );

  const startInstall = useCallback(
    async (subjectId: string, refresh = false): Promise<AtlasPackTask | null> => {
      const task = await installAtlasPack(subjectId, refresh);
      if (!aliveRef.current) return task;
      setSubjectTask(subjectId, task);
      if (isAtlasPackTaskTerminal(task.status)) {
        activeTaskIdRef.current.delete(subjectId);
        terminalCbRef.current?.(task);
      } else {
        pollTask(subjectId, task.task_id);
      }
      return task;
    },
    [pollTask, setSubjectTask],
  );

  const cancelInstall = useCallback(
    async (subjectId: string, explicitTaskId?: string) => {
      const taskId =
        explicitTaskId ||
        activeTaskIdRef.current.get(subjectId) ||
        tasksRef.current[subjectId]?.task_id;
      if (!taskId) return null;
      // Invalidate any in-flight poll response for this subject immediately
      activeTaskIdRef.current.delete(subjectId);
      stopPolling(subjectId);
      const cancelled = await cancelAtlasPackTask(taskId);
      if (!aliveRef.current) return cancelled;
      setSubjectTask(subjectId, cancelled);
      terminalCbRef.current?.(cancelled);
      return cancelled;
    },
    [setSubjectTask, stopPolling],
  );

  const trackActiveTask = useCallback(
    (subjectId: string, task: AtlasPackTask | null | undefined) => {
      if (!task) return;
      const existing = tasksRef.current[subjectId];
      if (
        !(
          existing?.task_id === task.task_id &&
          (existing.updated_at ?? 0) >= (task.updated_at ?? 0)
        )
      ) {
        setSubjectTask(subjectId, task);
      }
      if (!isAtlasPackTaskTerminal(task.status) && !timersRef.current.has(subjectId)) {
        pollTask(subjectId, task.task_id);
      }
    },
    [pollTask, setSubjectTask],
  );

  return {
    tasksBySubject,
    startInstall,
    cancelInstall,
    trackActiveTask,
  };
}
