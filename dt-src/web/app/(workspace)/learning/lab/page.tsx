"use client";

import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import { FlaskConical } from "lucide-react";
import { useTranslation } from "react-i18next";
import { LearningShell } from "@/components/learning/LearningShell";
import { notify } from "@/lib/notifications";
import { notifySnapshotSaved } from "@/features/lab/components/notify-snapshot-saved";
import {
  abortCurrentPyodideRun,
  resetPyodideWorker,
  subscribePyodideKernelState,
  type PyodideKernelState,
} from "@/lib/pyodide-runtime";
import { LabWorkspaceShell } from "@/features/lab/components/LabWorkspaceShell";

function OfflineSympyVerifierSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="h-[140px] rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="mb-2.5 h-4 w-1/3 rounded bg-[var(--secondary)]" />
      <div className="h-[80px] rounded-lg bg-[var(--secondary)]" />
    </div>
  );
}

const OfflineSympyVerifierCard = dynamic(
  () =>
    import("@/features/lab/components/OfflineSympyVerifierCard").then(
      (mod) => mod.OfflineSympyVerifierCard,
    ),
  { ssr: false, loading: () => <OfflineSympyVerifierSkeleton /> },
);
import type {
  LabLaunchIntent,
  LabMode,
  LabRuntimePressureLevel,
  LabSourceOrigin,
} from "@/features/lab/model/lab-contracts";
import { dispatchLabSocraticFollowup } from "@/features/lab/model/lab-followup";
import {
  buildMathPayloadFromFormula,
  consumeLabLaunchIntent,
} from "@/features/lab/model/lab-intent-bridge";
import {
  createLabSnapshot,
  getLabRuntimeStatus,
  getLabSnapshot,
} from "@/features/lab/transport/lab-client";
import { isLabObject, isMathState, isReactiveState } from "@/features/lab/model/lab-live-store";

const emptyMath = () => ({
  view: { x_min: -5, x_max: 5, y_min: -5, y_max: 5 },
  functions: [],
  params: [],
});

function finiteTree(value: unknown, depth = 1): boolean {
  if (typeof value === "number") return Number.isFinite(value);
  if (!value || typeof value !== "object") return true;
  return depth <= 32 && Object.values(value).every(child => finiteTree(child, depth + 1));
}

function replayIntent(id: string, snap: Awaited<ReturnType<typeof getLabSnapshot>>): LabLaunchIntent {
  if (snap.snapshot_id !== id || typeof snap.title !== "string" || typeof snap.state_json !== "string" ||
      new TextEncoder().encode(snap.state_json).length > 128 * 1024) throw new Error("Invalid snapshot");
  const state: unknown = JSON.parse(snap.state_json);
  if (!isLabObject(state) || !finiteTree(state)) throw new Error("Invalid state");
  const intent: LabLaunchIntent = {
    version: 1,
    mode: snap.mode,
    title: snap.title,
    origin: {
      source: "note_snapshot",
      materialId: snap.origin?.materialId ?? undefined,
      materialTitle: snap.origin?.materialTitle ?? undefined,
      locator: snap.origin?.locator ?? undefined,
      sessionId: snap.origin?.sessionId ?? undefined,
    },
    snapshotId: id,
  };
  if (snap.mode === "math") {
    if (isMathState(state)) return { ...intent, mathPayload: state };
    if (Object.keys(state).length === 1 && typeof state.step === "number") {
      return { ...intent, mathPayload: { ...state, ...emptyMath() } };
    }
  }
  if (snap.mode === "reactive" && isReactiveState(state)) {
    return {
      ...intent,
      reactivePayload: {
        ...state,
        cells: state.cells.map(cell => ({
          ...cell, title: cell.title ?? cell.outputVar, code: cell.code ?? cell.pyCode ?? cell.expr,
          expr: cell.expr ?? "",
        })),
      },
    };
  }
  if (snap.mode === "pyodide" && typeof state.code === "string") {
    return { ...intent, pyodide: { code: state.code, autoRun: false } };
  }
  throw new Error("Invalid snapshot mode or data");
}

export default function LabPage() {
  return <Suspense fallback={null}><LabPageContent /></Suspense>;
}

interface Replay {
  id: string | null;
  status: "ready" | "loading" | "failed";
  savedId?: string;
}

function openReplay(id: string | null): Replay {
  if (id === null) return { id, status: "ready" };
  return { id, status: /^lab_[0-9A-HJKMNP-TV-Z]{26}$/.test(id) ? "loading" : "failed" };
}

function LabPageContent() {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const target = useSearchParams()?.get("snapshot") ?? null;
  const [replay, setReplay] = useState(() => openReplay(target));
  const lifetime = useRef<AbortSignal | null>(null);
  const zh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");
  const [pressureLevel, setPressureLevel] = useState<LabRuntimePressureLevel>("NORMAL");
  const [restoredIntent, setRestoredIntent] = useState<LabLaunchIntent | null>(() =>
    target === null ? consumeLabLaunchIntent() : null,
  );
  const [intentKey, setIntentKey] = useState<string>(() =>
    restoredIntent ? `intent-${Date.now()}` : "default",
  );

  useEffect(() => {
    if (target !== null || !restoredIntent?.rawLatexExpr || restoredIntent.mathPayload) return;
    let active = true;
    void buildMathPayloadFromFormula(restoredIntent.rawLatexExpr).then((mathPayload) => {
      if (!active) return;
      setRestoredIntent((prev) => (prev ? { ...prev, mathPayload } : prev));
      setIntentKey(`intent-${Date.now()}`);
    });
    return () => {
      active = false;
    };
  }, [target, restoredIntent?.rawLatexExpr, restoredIntent?.mathPayload]);
  const [kernelActive, setKernelActive] = useState<boolean>(false);

  const [offlineAvailable, setOfflineAvailable] = useState<boolean>();
  const statusRequest = useRef(0);
  const refreshRuntime = useCallback(async () => {
    const request = ++statusRequest.current;
    try {
      const status = await getLabRuntimeStatus();
      if (request !== statusRequest.current) return false;
      setOfflineAvailable(status.local_pyodide_hint);
      setPressureLevel(status.pressure_level);
      if (status.pressure_level === "CRITICAL" || status.pressure_level === "SUSPENDED") {
        abortCurrentPyodideRun();
        resetPyodideWorker();
      }
      return true;
    } catch {
      // Retain the last measured pressure when the service is unavailable.
      return false;
    }
  }, []);
  useEffect(() => () => { statusRequest.current++; }, []);

  useEffect(() => {
    return subscribePyodideKernelState((state: PyodideKernelState) => {
      setKernelActive(state.status !== "idle");
    });
  }, []);

  // A critical sample releases the kernel. Observe recovery until the guard
  // clears it, then return to zero requests while idle.
  const recovering = pressureLevel !== "NORMAL";
  useEffect(() => {
    if (!kernelActive && !recovering) return;
    let active = true;
    let timer: number;
    const schedule = () => {
      timer = window.setTimeout(poll, document.hidden ? 60_000 : 15_000);
    };
    async function poll() {
      await refreshRuntime();
      if (active) schedule();
    }
    if (kernelActive) void poll();
    else schedule();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [kernelActive, recovering, refreshRuntime]);

  // Reconcile the URL before committing children. A save updates the address
  // of the current workspace without replacing edits made during the POST.
  if (replay.id !== target) {
    if (target === replay.savedId) {
      setReplay({ id: target, status: "ready" });
    } else {
      setReplay(openReplay(target));
      if (target === null && restoredIntent?.snapshotId) setRestoredIntent(null);
    }
  }

  // A save belongs to a location, not to its loading/ready phase. The
  // workspace can accept a click as soon as the first slider is committed.
  useLayoutEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller.signal;
    return () => controller.abort();
  }, [target]);

  useEffect(() => {
    const controller = new AbortController();
    if (target && replay.status === "loading") {
      void getLabSnapshot(target)
        .then(snap => {
          if (controller.signal.aborted) return;
          setRestoredIntent(replayIntent(target, snap));
          setIntentKey(target);
          setReplay({ id: target, status: "ready" });
        })
        .catch(() => {
          if (!controller.signal.aborted) setReplay({ id: target, status: "failed" });
        });
    }
    return () => controller.abort();
  }, [target, replay.status]);

  const startBlank = () => {
    setRestoredIntent({
      version: 1, mode: "math", title: t("lab.modes.math"),
      origin: { source: "direct" }, mathPayload: emptyMath(),
    });
    setIntentKey("blank");
    router.replace("/learning/lab");
  };

  const handleSaveSnapshot = useCallback(
    async (snap: {
      mode: LabMode;
      title: string;
      origin: LabSourceOrigin;
      stateJson: string;
      summaryMetrics: Array<{ label: string; value: string }>;
      stdoutExcerpt: string;
      svgPreview: string;
    }) => {
      try {
        const signal = lifetime.current;
        const created = await createLabSnapshot({
          mode: snap.mode,
          title: snap.title,
          origin: snap.origin,
          state_json: snap.stateJson,
          summary_metrics: snap.summaryMetrics,
          stdout_excerpt: snap.stdoutExcerpt,
          svg_preview: snap.svgPreview,
        });
        notifySnapshotSaved(t, created.snapshot_id);
        if (typeof window !== "undefined" && signal && !signal.aborted) {
          setReplay(prev => ({ ...prev, savedId: created.snapshot_id }));
          setRestoredIntent(prev => prev && { ...prev, snapshotId: created.snapshot_id });
          window.history.replaceState(null, "", created.replay_url);
        }
        return created.snapshot_id;
      } catch (err) {
        notify(
          isLabObject(err) && err.status === 409
            ? t("lab.snapshot.quota")
            : err instanceof Error ? err.message : t("lab.snapshot.saveFailedToast"),
          { tone: "error" },
        );
        return null;
      }
    },
    [t],
  );

  const handleAskTutor = useCallback(
    (packet: {
      mode: LabMode;
      title: string;
      summaryLines: string[];
      socraticAntiSpoiler: boolean;
      origin: LabSourceOrigin;
      promptText: string;
    }) => {
      dispatchLabSocraticFollowup(
        {
          mode: packet.mode,
          title: packet.title,
          summaryLines: packet.summaryLines,
          socraticAntiSpoiler: packet.socraticAntiSpoiler,
          origin: packet.origin,
          snapshotId: restoredIntent?.snapshotId,
          hostSurface: "lab",
        },
        {
          promptOverride: packet.promptText,
          zh,
          navigate: (href) => router.push(href),
        },
      );
    },
    [restoredIntent?.snapshotId, router, zh],
  );

  return (
    <LearningShell
      back={false}
      title={t("studio.learningLab")}
      subtitle={null}
      icon={FlaskConical}
      className="dt-lab-page [&_[data-page-container]]:max-w-[1440px] [&_[data-page-container]]:px-4 [&_[data-page-container]]:py-2.5 [&_[data-page-container]]:md:px-6 [&_[data-page-container]]:lg:py-3 [&_[data-page-header]]:mb-0"
    >
      <div
        data-testid="interactive-math-lab-page"
        className="space-y-2.5"
      >
        {replay.status === "failed" ? (
          <div role="alert" className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
            <p className="text-sm text-[var(--foreground)]">{t("lab.snapshot.restoreFailed")}</p>
            <button
              type="button"
              className="min-h-10 rounded-lg border border-[var(--border)] px-3 text-sm font-medium hover:bg-[var(--accent)]"
              onClick={startBlank}
            >
              {t("lab.snapshot.startBlank")}
            </button>
          </div>
        ) : replay.status === "loading" ? (
          <p role="status" className="p-4 text-sm text-[var(--muted-foreground)]">{t("Loading")}</p>
        ) : (
          <LabWorkspaceShell
            key={intentKey}
            initialIntent={restoredIntent}
            pressureLevel={pressureLevel}
            offlineAvailable={offlineAvailable}
            onRefreshRuntime={refreshRuntime}
            offlineSympySlot={
              <OfflineSympyVerifierCard
                initialExprA={restoredIntent?.pyodide?.verifyPair?.exprA}
                initialExprB={restoredIntent?.pyodide?.verifyPair?.exprB}
              />
            }
            onSaveSnapshot={handleSaveSnapshot}
            onAskTutor={handleAskTutor}
          />
        )}
      </div>
    </LearningShell>
  );
}
