"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelAtlasPackTask,
  fetchAtlasPackTask,
  installAtlasPack,
  isAtlasPackTaskTerminal,
  type AtlasPackTask,
} from "@/features/pedagogy/transport/atlas-packs-api";

export interface UseAtlasPackInstallerOptions {
  pollIntervalMs?: number;
  onTaskTerminal?: (task: AtlasPackTask) => void;
}

export function useAtlasPackInstaller(
  options: UseAtlasPackInstallerOptions = {},
) {
  const { pollIntervalMs = 450, onTaskTerminal } = options;
  const [tasksBySubject, setTasksBySubject] = useState<
    Record<string, AtlasPackTask>
  >({});
  const timersRef = useRef<Map<string, number>>(new Map());
  const aliveRef = useRef(true);
  const terminalCbRef = useRef(onTaskTerminal);

  useEffect(() => {
    terminalCbRef.current = onTaskTerminal;
  }, [onTaskTerminal]);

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
      const scheduleNext = () => {
        stopPolling(subjectId);
        const timerId = window.setTimeout(async () => {
          timersRef.current.delete(subjectId);
          if (!aliveRef.current) return;
          try {
            const latest = await fetchAtlasPackTask(taskId);
            if (!aliveRef.current) return;
            setTasksBySubject((prev) => ({ ...prev, [subjectId]: latest }));
            if (isAtlasPackTaskTerminal(latest.status)) {
              terminalCbRef.current?.(latest);
              return;
            }
            scheduleNext();
          } catch {
            if (!aliveRef.current) return;
            // Transient polling error: retry once more on next interval
            scheduleNext();
          }
        }, pollIntervalMs);
        timersRef.current.set(subjectId, timerId);
      };
      scheduleNext();
    },
    [pollIntervalMs, stopPolling],
  );

  const startInstall = useCallback(
    async (subjectId: string, refresh = false): Promise<AtlasPackTask | null> => {
      const task = await installAtlasPack(subjectId, refresh);
      if (!aliveRef.current) return task;
      setTasksBySubject((prev) => ({ ...prev, [subjectId]: task }));
      if (isAtlasPackTaskTerminal(task.status)) {
        terminalCbRef.current?.(task);
      } else {
        pollTask(subjectId, task.task_id);
      }
      return task;
    },
    [pollTask],
  );

  const cancelInstall = useCallback(
    async (subjectId: string) => {
      const current = tasksBySubject[subjectId];
      if (!current) return null;
      stopPolling(subjectId);
      const cancelled = await cancelAtlasPackTask(current.task_id);
      if (!aliveRef.current) return cancelled;
      setTasksBySubject((prev) => ({ ...prev, [subjectId]: cancelled }));
      terminalCbRef.current?.(cancelled);
      return cancelled;
    },
    [stopPolling, tasksBySubject],
  );

  const trackActiveTask = useCallback(
    (subjectId: string, task: AtlasPackTask | null | undefined) => {
      if (!task) return;
      setTasksBySubject((prev) => {
        const existing = prev[subjectId];
        if (
          existing?.task_id === task.task_id &&
          (existing.updated_at ?? 0) >= (task.updated_at ?? 0)
        ) {
          return prev;
        }
        return { ...prev, [subjectId]: task };
      });
      if (!isAtlasPackTaskTerminal(task.status) && !timersRef.current.has(subjectId)) {
        pollTask(subjectId, task.task_id);
      }
    },
    [pollTask],
  );

  return {
    tasksBySubject,
    startInstall,
    cancelInstall,
    trackActiveTask,
  };
}
