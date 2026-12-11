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
        probe: isLocal ? "探测本地离线 /pyodide/ 资产" : "校验安全镜像源",
        runtime: isLocal ? "从本地隔离桥加载 Pyodide WASM" : "拉取 Pyodide WASM 运行时",
        packages: `加载科学计算包 (${packages.join(", ") || "stdlib"})`,
        execute: "在隔离 Worker 中执行脚本",
        stop: "停止",
        retry: "重试",
      }
    : {
        probe: isLocal ? "Probe local offline /pyodide/ assets" : "Verify allowlisted mirror",
        runtime: isLocal ? "Load Pyodide WASM via offline bridge" : "Fetch Pyodide WASM runtime",
        packages: `Load scientific packages (${packages.join(", ") || "stdlib"})`,
        execute: "Execute script in isolated Worker",
        stop: "Stop",
        retry: "Retry",
      };

  const order = ["probe_source", "fetch_runtime", "init_wasm", "load_packages", "execute", "done"] as const;
  const idx = order.indexOf(stage as (typeof order)[number]);

  const statusFor = (stepIdx: number): ProgressStepItem["status"] => {
    if (stage === "paused") {
      return stepIdx === 0 ? "done" : stepIdx === 1 ? "paused" : "pending";
    }
    if (stage === "error") {
      return stepIdx === 0 ? "done" : stepIdx === 1 ? "failed" : "pending";
    }
    if (stage === "done") return "done";
    if (idx < 0) return "pending";
    if (idx > stepIdx) return "done";
    if (idx === stepIdx) return "in_progress";
    return "pending";
  };

  const pauseReasonCode: ProgressPauseReasonCode | undefined =
    stage === "paused"
      ? pressureLevel === "SUSPENDED"
        ? "power_suspended"
        : pressureLevel === "CRITICAL"
          ? "memory_critical"
          : "memory_pressure"
      : undefined;

  const runtimeStepStatus: ProgressStepItem["status"] =
    stage === "fetch_runtime" || stage === "init_wasm"
      ? "in_progress"
      : stage === "paused"
        ? "paused"
        : stage === "error"
          ? "failed"
          : idx > 2 || stage === "done"
            ? "done"
            : "pending";

  const steps: ProgressStepItem[] = [
    {
      id: "probe",
      title: titles.probe,
      status: statusFor(0),
    },
    {
      id: "runtime",
      title: titles.runtime,
      status: runtimeStepStatus,
      reason: stage === "error" || stage === "paused" ? errorMessage || event.detail : undefined,
      actions:
        runtimeStepStatus === "in_progress"
          ? [{ kind: "cancel_job", label: titles.stop }]
          : runtimeStepStatus === "failed" || runtimeStepStatus === "paused"
            ? [{ kind: "retry_step", label: titles.retry, primary: true }]
            : undefined,
    },
  ];

  if (needsPackages) {
    const pkgStatus =
      stage === "load_packages"
        ? "in_progress"
        : idx > 3 || stage === "done"
          ? "done"
          : "pending";
    steps.push({
      id: "packages",
      title: titles.packages,
      status: pkgStatus,
      actions:
        pkgStatus === "in_progress"
          ? [{ kind: "cancel_job", label: titles.stop }]
          : undefined,
    });
  }

  const execStatus =
    stage === "execute" ? "in_progress" : stage === "done" ? "done" : "pending";
  steps.push({
    id: "execute",
    title: titles.execute,
    status: execStatus,
    actions:
      execStatus === "in_progress"
        ? [{ kind: "cancel_job", label: titles.stop }]
        : undefined,
  });

  return {
    visible: true,
    isIndeterminate: true,
    pauseReasonCode,
    steps,
  };
}
