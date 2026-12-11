"use client";

import { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { FlaskConical } from "lucide-react";
import { useTranslation } from "react-i18next";
import { LearningShell } from "@/components/learning/LearningShell";
import { notify } from "@/lib/notifications";
import {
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
import type { MathLabPayloadV2 } from "@/lib/math-lab-eval";
import type { ReactiveNotebookPayloadV2 } from "@/lib/reactive-notebook-runtime";

export default function LabPage() {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const zh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");
  const [pressureLevel, setPressureLevel] = useState<LabRuntimePressureLevel>("NORMAL");
  const [restoredIntent, setRestoredIntent] = useState<LabLaunchIntent | null>(() =>
    consumeLabLaunchIntent(),
  );
  const [intentKey, setIntentKey] = useState<string>(() =>
    restoredIntent ? `intent-${Date.now()}` : "default",
  );

  useEffect(() => {
    if (!restoredIntent?.rawLatexExpr || restoredIntent.mathPayload) return;
    let active = true;
    void buildMathPayloadFromFormula(restoredIntent.rawLatexExpr).then((mathPayload) => {
      if (!active) return;
      setRestoredIntent((prev) => (prev ? { ...prev, mathPayload } : prev));
      setIntentKey(`intent-${Date.now()}`);
    });
    return () => {
      active = false;
    };
  }, [restoredIntent?.rawLatexExpr, restoredIntent?.mathPayload]);
  const [kernelActive, setKernelActive] = useState<boolean>(false);

  // Track Pyodide kernel liveness so we poll `/api/lab/runtime-status` ONLY while active (0 req when idle)
  useEffect(() => {
    return subscribePyodideKernelState((state: PyodideKernelState) => {
      setKernelActive(state.status !== "idle");
    });
  }, []);

  useEffect(() => {
    if (!kernelActive) return;
    let active = true;
    let timer: number | null = null;

    const poll = async () => {
      try {
        const st = await getLabRuntimeStatus();
        if (!active) return;
        setPressureLevel(st.pressure_level);
        if (st.pressure_level === "CRITICAL" || st.pressure_level === "SUSPENDED") {
          resetPyodideWorker();
        }
      } catch {
        // non-blocking offline tolerance
      }
      if (!active) return;
      const delay = typeof document !== "undefined" && document.hidden ? 60_000 : 15_000;
      timer = window.setTimeout(() => void poll(), delay);
    };

    void poll();
    return () => {
      active = false;
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [kernelActive]);

  // Restore snapshot from `?snapshot=lab_<ULID>` deep link if present
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const snapId = params.get("snapshot")?.trim();
    if (!snapId || !/^lab_[0-9A-HJKMNP-TV-Z]{26}$/.test(snapId)) return;

    let active = true;
    void getLabSnapshot(snapId)
      .then((snap) => {
        if (!active) return;
        let parsedState: Record<string, unknown> = {};
        try {
          parsedState = JSON.parse(snap.state_json) as Record<string, unknown>;
        } catch {
          parsedState = {};
        }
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
          snapshotId: snap.snapshot_id,
          mathPayload:
            snap.mode === "math"
              ? (parsedState as unknown as MathLabPayloadV2)
              : undefined,
          reactivePayload:
            snap.mode === "reactive"
              ? (parsedState as unknown as ReactiveNotebookPayloadV2)
              : undefined,
          pyodide:
            snap.mode === "pyodide"
              ? { code: String(parsedState.code ?? ""), autoRun: false }
              : undefined,
        };
        setRestoredIntent(intent);
        setIntentKey(snap.snapshot_id);
      })
      .catch(() => {
        // ignore missing snapshot silently; fallback to default preset
      });
    return () => {
      active = false;
    };
  }, []);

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
        const created = await createLabSnapshot({
          mode: snap.mode,
          title: snap.title,
          origin: snap.origin,
          state_json: snap.stateJson,
          summary_metrics: snap.summaryMetrics,
          stdout_excerpt: snap.stdoutExcerpt,
          svg_preview: snap.svgPreview,
        });
        notify(t("lab.snapshot.savedToast", { id: created.snapshot_id }), {
          tone: "success",
        });
        if (typeof window !== "undefined") {
          window.history.replaceState(null, "", created.replay_url);
        }
        return created.snapshot_id;
      } catch (err) {
        notify(
          err instanceof Error ? err.message : t("lab.snapshot.saveFailedToast"),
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
      subtitle={t("studio.learningLabSubtitle")}
      icon={FlaskConical}
      className="dt-lab-page [&_[data-page-container]]:py-3 [&_[data-page-container]]:lg:py-4 [&_[data-testid='learning-workspace-subbar']]:mb-2.5 [&_[data-page-header]>div]:flex [&_[data-page-header]>div]:flex-wrap [&_[data-page-header]>div]:items-baseline [&_[data-page-header]>div]:gap-x-3 [&_[data-page-header]>div]:gap-y-0.5 [&_.dt-page-title]:text-[20px] [&_.dt-page-title]:leading-tight [&_.dt-page-description]:mt-0 [&_.dt-page-description]:text-[13px]"
    >
      <div
        data-testid="interactive-math-lab-page"
        className="space-y-2.5"
      >
        <LabWorkspaceShell
          key={intentKey}
          initialIntent={restoredIntent}
          pressureLevel={pressureLevel}
          offlineSympySlot={
            <OfflineSympyVerifierCard
              initialExprA={restoredIntent?.pyodide?.verifyPair?.exprA}
              initialExprB={restoredIntent?.pyodide?.verifyPair?.exprB}
            />
          }
          onSaveSnapshot={handleSaveSnapshot}
          onAskTutor={handleAskTutor}
        />
      </div>
    </LearningShell>
  );
}
