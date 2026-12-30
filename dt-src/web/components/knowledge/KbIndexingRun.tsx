"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "@/shared/api/client";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from "@/lib/recovery-principal";

const subscribeOwner = (changed: () => void) => {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, changed);
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, changed);
};

interface Run {
  task_id: string;
  state: string;
  phase: string;
  started_at: number;
  finished_at?: number;
  last_activity_at: number;
  last_progress_at: number;
  phase_current?: number;
  phase_total?: number;
  current_document?: string;
  activity?: string;
  usable_version?: string;
  cancel_requested: boolean;
  recovery: string;
  error?: string;
  documents: Record<string, { status: string; reason?: string; detail?: string; parse_reused: boolean }>;
}

export default function KbIndexingRun({ kbName, readOnly = false }: { kbName: string; readOnly?: boolean }) {
  const { t } = useTranslation();
  const workspace = activeWorkspaceId();
  const owner = useSyncExternalStore(subscribeOwner, recoveryPrincipal, () => null);
  const identity = JSON.stringify([owner, workspace, kbName]);
  const busy = useRef(new Set<string>());
  const revealed = useRef<string | undefined>(undefined);
  const [open, setOpen] = useState(false);
  const [snapshot, setSnapshot] = useState<{
    key: string;
    run: Run | null;
    actionError?: "cancel" | "resume";
  }>();
  const [readError, setReadError] = useState<string>();
  const [now, setNow] = useState(Date.now() / 1000);
  const [cancelling, setCancelling] = useState<string>();
  const [resuming, setResuming] = useState<string>();
  const run = snapshot?.key === identity ? snapshot.run : undefined;
  const runKey = JSON.stringify([identity, run?.task_id]);
  // Poll live runs even when details are collapsed. A failed read is unknown,
  // never "no run", and a stale reply cannot undo accepted cancellation.
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      let live = false;
      const request = new AbortController();
      const abort = () => request.abort();
      controller.signal.addEventListener("abort", abort, { once: true });
      const timeout = setTimeout(abort, 15_000);
      try {
        const response = await apiFetch(scopedUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/indexing-run`, workspace), {
          signal: request.signal, cache: "no-store", skipAuthRedirect: true,
        });
        if (!response.ok) throw new Error(String(response.status));
        const data = await response.json() as { run: Run | null };
        if (controller.signal.aborted) return;
        if (!("run" in data)) throw new Error("Missing run receipt");
        live = data.run?.state === "running";
        setSnapshot(previous => {
          const current = data.run;
          if (!current) return { key: identity, run: null };
          const sameTask = previous?.key === identity && previous.run?.task_id === current.task_id;
          const pending = current.cancel_requested || Boolean(sameTask && previous.run?.cancel_requested);
          // Reading status successfully does not acknowledge an earlier command.
          // Preserve that failure until retry, a state transition or a new task.
          const actionError = sameTask && previous.run?.state === current.state &&
            !(previous.actionError === "cancel" && pending) ? previous.actionError : undefined;
          return { key: identity, run: { ...current, cancel_requested: pending }, actionError };
        });
        setReadError(undefined);
        setNow(Date.now() / 1000);
        const runIdentity = JSON.stringify([identity, data.run?.task_id]);
        if (revealed.current !== runIdentity && (live || (data.run && (["interrupted", "partial", "failed", "cancelled"].includes(data.run.state)
          || Object.values(data.run.documents || {}).some(doc => ["failed", "unknown", "excluded"].includes(doc.status)))))) {
          revealed.current = runIdentity;
          setOpen(true);
        }
      } catch {
        if (!controller.signal.aborted) { setReadError(identity); setOpen(true); }
        live = true; // retry the state read, never the indexing job
      } finally {
        clearTimeout(timeout);
        controller.signal.removeEventListener("abort", abort);
      }
      if (!controller.signal.aborted && (open || live)) timer = setTimeout(() => void poll(), 3000);
    };
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [kbName, workspace, identity, open]);
  useEffect(() => {
    if (run?.state !== "running") return;
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [run?.state]);
  const mutate = async (action: "cancel" | "resume") => {
    if (!run) throw new Error("No active task");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15_000);
    try {
      const response = await apiFetch(scopedUrl(`/api/knowledge-bases/${encodeURIComponent(kbName)}/indexing-run/${encodeURIComponent(run.task_id)}/${action}`, workspace), {
        method: "POST", signal: controller.signal, skipAuthRedirect: true,
      });
      if (!response.ok) throw new Error(String(response.status));
      return await response.json();
    } finally { clearTimeout(timeout); }
  };
  const reportActionFailure = (action: "cancel" | "resume") => {
    if (!run) return;
    setSnapshot(previous =>
      previous?.key === identity && previous.run?.task_id === run.task_id &&
        previous.run.state === run.state && !(action === "cancel" && previous.run.cancel_requested)
        ? { ...previous, actionError: action }
        : previous
    );
  };
  const cancel = async () => {
    if (!run || busy.current.has(runKey)) return;
    busy.current.add(runKey);
    setCancelling(runKey);
    try {
      const receipt = await mutate("cancel");
      if (receipt.cancel_requested !== true) throw new Error("Cancellation not acknowledged");
      setSnapshot(previous => previous?.key === identity && previous.run?.task_id === run.task_id
        ? { ...previous, actionError: undefined, run: { ...previous.run, cancel_requested: true } }
        : previous);
    } catch { reportActionFailure("cancel"); }
    finally { busy.current.delete(runKey); setCancelling(previous => previous === runKey ? undefined : previous); }
  };
  const resume = async () => {
    if (!run || busy.current.has(runKey)) return;
    busy.current.add(runKey);
    setResuming(runKey);
    try {
      const body = await mutate("resume") as { resumed?: boolean; remaining?: number; task_id?: string };
      setSnapshot(previous => previous?.key === identity && previous.run?.task_id === run.task_id
        ? {
            ...previous,
            run: body.resumed && body.task_id
              ? { ...previous.run, task_id: body.task_id, state: "running", cancel_requested: false }
              : previous.run,
          }
        : previous);
    } catch { reportActionFailure("resume"); }
    finally { busy.current.delete(runKey); setResuming(previous => previous === runKey ? undefined : previous); }
  };
  const documents = run ? Object.entries(run.documents || {}) : [];
  const unfinished = documents.filter(([, doc]) => !["completed", "excluded"].includes(doc.status));
  const counts = {
    completed: documents.filter(([, doc]) => doc.status === "completed").length,
    failed: documents.filter(([, doc]) => doc.status === "failed").length,
    unknown: documents.filter(([, doc]) => doc.status === "unknown").length,
    pending: documents.filter(([, doc]) => ["pending", "parsing", "parsed", "embedding", "prepared"].includes(doc.status)).length,
    excluded: documents.filter(([, doc]) => doc.status === "excluded").length,
  };
  const hasKnownProgress = Number.isFinite(run?.phase_total) && Number.isFinite(run?.phase_current)
    && (run?.phase_total ?? 0) > 0 && (run?.phase_current ?? -1) >= 0 && (run?.phase_current ?? 0) <= (run?.phase_total ?? 0);
  const canResume = !readOnly && !!run && run.state !== "running" && unfinished.length > 0;
  return <details open={open} className="shrink-0 border-b border-[var(--border)] px-6 py-2 text-xs" data-indexing-run={run?.state || ""}>
    <summary className="cursor-pointer" onClick={(event) => { event.preventDefault(); setOpen((value) => !value); }}>{t("Indexing recovery details")}</summary>
    {open && <div className="max-h-56 space-y-2 overflow-auto py-2">
      {readError === identity && <p role="alert">{t("Could not read indexing state. Refresh and retry.")}</p>}
      {snapshot?.key === identity && snapshot.actionError && (
        <p role="alert" className="rounded border-l-2 border-[var(--primary)] bg-[var(--accent)] px-3 py-2 text-[var(--foreground)]">
          {snapshot.actionError === "cancel" ? t("kbIndex.cancelUnconfirmed") : t("kbIndex.resumeUnconfirmed")}
        </p>
      )}
      {run ? <>
        {run.state === "running" && <p>{t("You can leave this page. Keep DeepTutor running and return to continue the same task.")}</p>}
        <p className="font-medium text-[var(--foreground)]">{t("Run state")}: {t(`indexingState.${run.state}`, { defaultValue: run.state })} · {t("Current phase")}: {t(`indexingPhase.${run.phase}`, { defaultValue: run.phase })}</p>
        <p>{t("Runtime")}: {t("units.secondsShort", { value: Math.max(0, Math.floor((run.finished_at || now) - run.started_at)) })} · {t("Since activity")}: {t("units.secondsShort", { value: Math.max(0, Math.floor(now - run.last_activity_at)) })} · {t("Since measurable progress")}: {t("units.secondsShort", { value: Math.max(0, Math.floor(now - run.last_progress_at)) })}</p>
        <p>{hasKnownProgress ? `${run.phase_current}/${run.phase_total}` : t("Phase progress is indeterminate.")} {t("Phase completion does not mean the whole index is ready.")}</p>
        {run.current_document && <p className="break-words">{t("Document")}: {run.current_document}</p>}
        {run.activity && <p className="break-words">{t("Activity")}: {run.activity}</p>}
        {run.usable_version && <p>{t("Verified index version")}: {run.usable_version}</p>}
        <p>{t("Retry reuses validated parser outputs. Interrupted embedding stages restart.")}</p>
        {/* T16: each document gets its own line, always, so a batch upload never
            reports one aggregate "done" over a partial failure. */}
        <p data-document-summary={counts.completed}>
          {t("Document results")}: {t("indexingDocument.completed")} {counts.completed} · {t("indexingDocument.failed")} {counts.failed} ·{" "}
          {t("indexingDocument.unknown")} {counts.unknown} · {t("kbIndex.working")} {counts.pending} · {t("indexingDocument.excluded")} {counts.excluded}
        </p>
        <ul data-document-results="1" className="space-y-1">
          {documents.map(([name, doc]) => (
            <li className="break-words" key={name} data-document-status={doc.status}>
              {name}: {t(`indexingDocument.${doc.status}`, { defaultValue: doc.status })}
              {doc.parse_reused ? ` · ${t("Parse cache reused")}` : ""}
              {doc.reason ? ` · ${doc.reason}` : ""}
              {doc.detail ? ` · ${doc.detail}` : ""}
            </li>
          ))}
        </ul>
        {run.error && <p role="alert">{run.error}</p>}
        {canResume && (
          <button
            className="rounded border border-[var(--border)] px-2 py-1 underline"
            data-indexing-resume="1"
            disabled={resuming === runKey}
            onClick={() => void resume()}
          >
            {resuming === runKey
              ? t("Resuming…")
              : t("Continue from the checkpoint ({{count}} left)", { count: unfinished.length })}
          </button>
        )}
        {!readOnly && run.state === "running" && <button className="underline" disabled={cancelling === runKey || run.cancel_requested} onClick={() => void cancel()}>{run.cancel_requested ? t("Cancellation pending at a safe boundary") : t("Cancel indexing")}</button>}
      </> : readError === identity ? null : <p>{run === null ? t("No durable indexing run recorded yet.") : t("Loading...")}</p>}
    </div>}
  </details>;
}
