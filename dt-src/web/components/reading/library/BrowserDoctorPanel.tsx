"use client";

import Link from "next/link";
import { useEffect } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Loader2,
  RefreshCw,
  RotateCcw,
  Settings2,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import type {
  BrowserDiagnostics,
  BrowserStrategy,
} from "@/lib/learning-browser";

export interface BrowserDoctorPanelProps {
  variant: "popover" | "inline";
  available: boolean | null;
  targetUrl: string;
  errorKey?: string;
  errorDetail?: string;
  diagnostics: BrowserDiagnostics | null;
  checking: boolean;
  repairing: boolean;
  repairBanner: { tone: "ok" | "warn" | "error"; message: string } | null;
  onRunCheck: () => void;
  onRunRepair: (options?: { strategy?: BrowserStrategy; localPort?: number }) => void;
  onResetCache: () => void;
  onClose?: () => void;
}

function StatusIcon({ status }: { status: "ok" | "warn" | "error" | "loading" }) {
  if (status === "loading") {
    return (
      <Loader2
        size={15}
        className="shrink-0 animate-spin text-[var(--primary)] motion-reduce:animate-none"
        aria-hidden="true"
      />
    );
  }
  if (status === "ok") {
    return <CheckCircle2 size={15} className="shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />;
  }
  if (status === "warn") {
    return <AlertTriangle size={15} className="shrink-0 text-amber-600 dark:text-amber-400" aria-hidden="true" />;
  }
  return <XCircle size={15} className="shrink-0 text-[var(--destructive)]" aria-hidden="true" />;
}

export function BrowserDoctorPanel({
  variant,
  available,
  targetUrl,
  errorKey,
  errorDetail,
  diagnostics,
  checking,
  repairing,
  repairBanner,
  onRunCheck,
  onRunRepair,
  onResetCache,
  onClose,
}: BrowserDoctorPanelProps) {
  const text = useVideoLearningText();

  useEffect(() => {
    if (variant !== "popover" || !onClose) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose, variant]);

  const checkMap = new Map(diagnostics?.checks.map((item) => [item.id, item]) ?? []);
  const gatewayCheck = checkMap.get("gateway_service");
  const localCheck = checkMap.get("local_proxy");
  const youtubeCheck = checkMap.get("youtube_reachability");

  const gatewayDesc = (() => {
    if (!gatewayCheck) return text("doctor_checking");
    switch (gatewayCheck.detail_code) {
      case "managed_healthy":
        return text("doctor_step_gateway_managed_ok");
      case "managed_timeout_fallback_active":
      case "gateway_not_running_fallback":
        return text("doctor_step_gateway_fallback");
      case "gateway_not_running":
      case "managed_unreachable":
        return text("doctor_step_gateway_down");
      case "direct_mode":
        return text("doctor_step_gateway_direct");
      default:
        return text("doctor_step_gateway_inherit");
    }
  })();

  const localDesc = (() => {
    if (!localCheck) return text("doctor_checking");
    if (diagnostics?.local_proxy_ports?.length) {
      return text("doctor_step_local_ports", {
        ports: diagnostics.local_proxy_ports.map((p) => `127.0.0.1:${p}`).join(", "),
      });
    }
    if (localCheck.detail_code === "system_proxy_detected") {
      return text("doctor_step_local_sys");
    }
    if (localCheck.detail_code === "tun_or_direct_active") {
      return text("doctor_step_local_tun");
    }
    return text("doctor_step_local_none");
  })();

  const youtubeDesc = (() => {
    if (!youtubeCheck) return text("doctor_checking");
    if (youtubeCheck.status === "ok") {
      return text("doctor_step_youtube_ok", { ms: youtubeCheck.latency_ms ?? diagnostics?.latency_ms ?? 1 });
    }
    return text("doctor_step_youtube_fail", {
      code: diagnostics?.error_code || errorDetail || "timeout",
    });
  })();

  const activeStrategy = diagnostics?.strategy ?? "auto";
  const activePort = diagnostics?.active_port ?? null;
  const safeExternalUrl = targetUrl?.startsWith("https://") ? targetUrl : "https://www.youtube.com/";

  const rows: Array<{
    id: string;
    label: string;
    detail: string;
    status: "ok" | "warn" | "error" | "loading";
  }> = [
    {
      id: "bridge",
      label: text("doctor_step_bridge"),
      detail: available ? text("doctor_step_bridge_ok") : text("doctor_step_bridge_web"),
      status: available === null ? "loading" : available ? "ok" : "warn",
    },
    {
      id: "backend",
      label: text("doctor_step_backend"),
      detail: text("doctor_step_backend_ok"),
      status: checking && !diagnostics ? "loading" : checkMap.get("backend_auth")?.status ?? "ok",
    },
    {
      id: "gateway",
      label: text("doctor_step_gateway"),
      detail: gatewayDesc,
      status: checking && !diagnostics ? "loading" : gatewayCheck?.status ?? "ok",
    },
    {
      id: "local",
      label: text("doctor_step_local"),
      detail: localDesc,
      status: checking && !diagnostics ? "loading" : localCheck?.status ?? "ok",
    },
    {
      id: "youtube",
      label: text("doctor_step_youtube"),
      detail: youtubeDesc,
      status: checking && !diagnostics ? "loading" : youtubeCheck?.status ?? (errorKey ? "error" : "ok"),
    },
  ];

  const isPopover = variant === "popover";

  return (
    <div
      role={isPopover ? "dialog" : "region"}
      aria-modal={isPopover ? "false" : undefined}
      aria-label={text("doctor_title")}
      data-testid={isPopover ? "browser-doctor-panel" : "browser-error-recovery-card"}
      className={
        isPopover
          ? "w-full max-w-xl rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 text-[var(--foreground)] shadow-xl"
          : "mx-auto w-full max-w-2xl rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 text-[var(--foreground)] shadow-sm sm:p-6"
      }
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary/12 text-[var(--primary)]">
              <Activity size={15} aria-hidden="true" />
            </span>
            <h2 className="text-sm font-semibold sm:text-base">{text("doctor_title")}</h2>
            {diagnostics && (
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                  diagnostics.overall === "healthy"
                    ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
                    : diagnostics.overall === "degraded"
                      ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                      : "bg-destructive/12 text-[var(--destructive)]"
                }`}
              >
                {diagnostics.overall === "healthy"
                  ? text("doctor_status_healthy", { ms: diagnostics.latency_ms ?? 1 })
                  : diagnostics.overall === "degraded"
                    ? text("doctor_status_degraded", { ms: diagnostics.latency_ms ?? 1 })
                    : text("doctor_status_unreachable")}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs leading-5 text-[var(--muted-foreground)]">
            {errorKey ? text(errorKey) : text("doctor_subtitle")}
          </p>
          {errorDetail && (
            <p className="mt-0.5 font-mono text-[11px] text-[var(--muted-foreground)]">
              {text("doctor_error_code_label", { detail: errorDetail })}
            </p>
          )}
        </div>

        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label={text("doctor_close")}
            className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={16} aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Repair Feedback Banner */}
      {repairBanner && (
        <div
          role="status"
          className={`mt-3 rounded-xl border px-3 py-2 text-xs leading-5 ${
            repairBanner.tone === "ok"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
              : repairBanner.tone === "warn"
                ? "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-200"
                : "border-destructive/30 bg-destructive/10 text-[var(--destructive)]"
          }`}
        >
          {repairBanner.message}
        </div>
      )}

      {/* 5-Step Diagnostic Checklist */}
      <div className="mt-3.5 divide-y divide-border/60 rounded-xl border border-border/70 bg-background/60">
        {rows.filter((row) => row.id !== "youtube" || !diagnostics || youtubeCheck).map((row) => (
          <div key={row.id} className="flex items-center justify-between gap-3 px-3 py-2 text-xs">
            <div className="flex min-w-0 items-center gap-2">
              <StatusIcon status={row.status} />
              <span className="font-medium text-[var(--foreground)]">{row.label}</span>
            </div>
            <span className="truncate text-right text-[11.5px] text-[var(--muted-foreground)]">
              {row.detail}
            </span>
          </div>
        ))}
      </div>

      {/* Primary 1-Click Auto-Repair CTA + Re-check */}
      <div className="mt-4 flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          data-testid="browser-doctor-repair-btn"
          disabled={repairing}
          onClick={() => onRunRepair()}
          className="inline-flex min-h-9 flex-1 items-center justify-center gap-2 rounded-xl bg-[var(--primary)] px-4 py-2 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-60 sm:text-[13px]"
        >
          {repairing ? (
            <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
          ) : (
            <Wrench size={15} aria-hidden="true" />
          )}
          <span>{text(repairing ? "doctor_repairing" : "doctor_repair_cta")}</span>
        </button>

        <button
          type="button"
          data-testid="browser-doctor-recheck-btn"
          disabled={checking || repairing}
          onClick={onRunCheck}
          className="inline-flex min-h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
        >
          <RefreshCw
            size={13.5}
            className={checking ? "animate-spin motion-reduce:animate-none" : ""}
            aria-hidden="true"
          />
          <span>{text(checking ? "doctor_checking" : "doctor_run_check")}</span>
        </button>
      </div>

      {/* 1-Click Route Mode Selector Pills */}
      <div className="mt-3.5 border-t border-border/60 pt-3">
        <p className="mb-2 text-[11px] font-medium text-[var(--muted-foreground)]">
          {text("doctor_route_section")}
        </p>
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              { strategy: "auto" as const, label: text("doctor_route_auto"), port: undefined },
              { strategy: "direct" as const, label: text("doctor_route_direct"), port: undefined },
              { strategy: "system" as const, label: text("doctor_route_system"), port: undefined },
              ...(diagnostics?.local_proxy_ports ?? []).slice(0, 3).map((port) => ({
                strategy: "local_proxy" as const,
                label: text("doctor_route_local_port", { port }),
                port,
              })),
              { strategy: "app_gateway" as const, label: text("doctor_route_app_gateway"), port: undefined },
            ] as const
          ).map((choice) => {
            const selected =
              choice.strategy === "local_proxy"
                ? activeStrategy === "local_proxy" && activePort === choice.port
                : activeStrategy === choice.strategy;
            return (
              <button
                key={`${choice.strategy}-${choice.port ?? "default"}`}
                type="button"
                disabled={repairing}
                aria-pressed={selected}
                onClick={() => onRunRepair({ strategy: choice.strategy, localPort: choice.port })}
                className={`inline-flex min-h-7 items-center rounded-lg border px-2.5 py-1 text-[11.5px] font-medium transition-colors disabled:opacity-50 ${
                  selected
                    ? "border-primary/45 bg-primary/12 text-[var(--primary)]"
                    : "border-border/70 bg-secondary/40 text-[var(--foreground)] hover:bg-[var(--muted)]"
                }`}
              >
                {choice.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Footer Quick Utilities */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-[11.5px] text-[var(--muted-foreground)]">
        <div className="flex flex-wrap items-center gap-3">
          {available && (
            <button
              type="button"
              onClick={onResetCache}
              className="inline-flex items-center gap-1 hover:text-[var(--foreground)] hover:underline underline-offset-4"
            >
              <RotateCcw size={12.5} aria-hidden="true" />
              <span>{text("doctor_reset_cache")}</span>
            </button>
          )}
          <Link
            href="/settings/network#integrated-connection"
            className="inline-flex items-center gap-1 hover:text-[var(--foreground)] hover:underline underline-offset-4"
          >
            <Settings2 size={12.5} aria-hidden="true" />
            <span>{text("browser_network_settings")}</span>
          </Link>
        </div>

        <a
          href={safeExternalUrl}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline underline-offset-4"
        >
          <span>{text("doctor_open_external")}</span>
          <ExternalLink size={12.5} aria-hidden="true" />
        </a>
      </div>
    </div>
  );
}
