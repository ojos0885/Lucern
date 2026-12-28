/**
 * Maps Pyodide runtime lifecycle events & `ResourceGuard` pressure levels into
 * `ProgressStepItem[]` for the shared `<LiveProgressChecklist />` primitive.
 *
 * Guarantees:
 * - Zero fabricated percentages (`isIndeterminate` when byte size is unknown).
 * - Honest pause/error reasons with actionable recovery actions (`cancel_job`, `retry_step`).
 * - Warm cached runs (<1s, no cold boot) should NOT render this multi-step checklist.
 */

import type {
  ProgressPauseReasonCode,
  ProgressStepItem,
} from "@/shared/ui/progress-checklist-types";
import type { AllowedPyodidePackage, PyodideStageEvent } from "@/lib/pyodide-runtime";
import type { LabRuntimePressureLevel } from "./lab-contracts";

export interface PyodideChecklistState {
  visible: boolean;
  isIndeterminate: boolean;
  pauseReasonCode?: ProgressPauseReasonCode;
  steps: ProgressStepItem[];
}

export function buildPyodideChecklist(params: {
  event: PyodideStageEvent | null;
  packages: AllowedPyodidePackage[];
  pressureLevel?: LabRuntimePressureLevel;
  errorMessage?: string;
  zh: boolean;
}): PyodideChecklistState {
  const { event, packages, pressureLevel, errorMessage, zh } = params;
  if (!event) {
    return { visible: false, isIndeterminate: true, steps: [] };
  }

  const stage = event.stage;
  const isLocal = event.sourceKind === "local";
  const needsPackages = packages.length > 0;

  const titles = zh
    ? {
        probe: "准备本机演算环境",
        runtime: isLocal ? "加载本机数学引擎" : "获取数学计算引擎",
        packages:
          packages.length > 0
            ? `加载科学计算工具包 (${packages.join(", ")})`
            : "加载标准数学工具包",
        execute: "正在本机安全验算",
        stop: "停止",
        retry: "重试",
      }
    : {
        probe: "Preparing local math environment",
        runtime: isLocal ? "Loading local math runtime" : "Loading math runtime",
        packages:
          packages.length > 0
            ? `Loading scientific packages (${packages.join(", ")})`
            : "Loading standard math packages",
        execute: "Running calculation locally",
        stop: "Stop",
        retry: "Retry",
      };

  const pauseReasonCode: ProgressPauseReasonCode | undefined =
    stage === "paused"
      ? pressureLevel === "SUSPENDED"
        ? "power_suspended"
        : pressureLevel === "CRITICAL"
          ? "memory_critical"
          : "memory_pressure"
      : undefined;

  const point = stage === "error" ? event.failedStage : stage;
  const current = point === "execute" ? "execute"
    : point === "load_packages" && needsPackages ? "packages"
    : point === "probe_source" ? "probe" : "runtime";
  const order = needsPackages ? (["probe", "runtime", "packages", "execute"] as const)
    : (["probe", "runtime", "execute"] as const);
  const currentIndex = order.findIndex(id => id === current);
  const steps: ProgressStepItem[] = order.map((id, index) => {
    const status: ProgressStepItem["status"] =
      stage === "done" || index < currentIndex ? "done"
        : index > currentIndex ? "pending"
        : stage === "paused" ? "paused"
        : stage === "error" ? "failed"
        : "in_progress";
    const blocked = status === "paused" || status === "failed";
    return {
      id,
      title: titles[id],
      status,
      reason: blocked ? errorMessage || event.detail : undefined,
      technicalDetail: blocked && id !== "execute"
        ? (isLocal ? "local /pyodide/ WASM" : "allowlisted mirror")
        : undefined,
      actions: status === "in_progress"
        ? [{ kind: "cancel_job", label: titles.stop }]
        : blocked ? [{ kind: "retry_step", label: titles.retry, primary: true }] : undefined,
    };
  });

  return {
    visible: true,
    isIndeterminate: true,
    pauseReasonCode,
    steps,
  };
}
