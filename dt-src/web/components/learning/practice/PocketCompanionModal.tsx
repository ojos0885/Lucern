"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, Cloud, Copy, Eye, HelpCircle, Loader2, Network, PowerOff, RefreshCw, ShieldCheck, Smartphone, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  probeLocalRuntime,
  type LocalRuntimeProbeResponse,
} from "@/components/chat/home/onboarding/local-runtime";
import { getSelectedPartnerId } from "@/lib/feedback-experience";
import { ApiError } from "@/lib/api";
import {
  getPocketCompanionStatus,
  pollPocketScratchpads,
  startPocketCompanion,
  stopPocketCompanion,
  type PocketScratchpadShot,
  type PocketStatusResponse,
} from "@/lib/practice-export-api";

const LLAMA_SERVER_VISION_CMD =
  "llama-server -m lucern-vl-8b-v2-Q4_K_M.gguf --mmproj lucern-vl-8b-v2-mmproj-f16.gguf --port 8080";

type ProbedModelWithVision = LocalRuntimeProbeResponse["runtimes"][number]["models"][number] & {
  mmproj_loaded?: boolean | null;
};

type RecommendedWithVision = LocalRuntimeProbeResponse["recommended"] & {
  vision_mmproj_loaded?: boolean | null;
};

export interface PocketCompanionModalProps {
  open: boolean;
  onClose: (disconnected?: boolean) => void;
  workspaceId?: string;
  onScratchpadReceived?: (shot: PocketScratchpadShot) => void;
}

/**
 * Lucern Pocket — On-Demand Isolated LAN Mobile Review Modal (Phase 2 · Batch 2.3).
 */
export function PocketCompanionModal({
  open,
  onClose,
  workspaceId,
  onScratchpadReceived,
}: PocketCompanionModalProps) {
  const { t, i18n } = useTranslation();
  const [status, setStatus] = useState<PocketStatusResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [conflictActive, setConflictActive] = useState(false);
  const [nowSec, setNowSec] = useState(() => Math.floor(Date.now() / 1000));
  const [visionProbe, setVisionProbe] = useState<LocalRuntimeProbeResponse | null>(null);
  const [visionProbeLoading, setVisionProbeLoading] = useState(false);
  const [visionProbeError, setVisionProbeError] = useState("");
  const [cmdCopied, setCmdCopied] = useState(false);

  const bootOrRefresh = useCallback(
    async (forceNewQr = false, preferredIp = "", forceTakeover = false) => {
      setBusy(true);
      setError("");
      setConflictActive(false);
      try {
        if (!forceNewQr && !preferredIp && !forceTakeover) {
          const existing = await getPocketCompanionStatus(workspaceId, { includeQr: true });
          if (existing.running) {
            setStatus(existing);
            return;
          }
        }
        const lang = (i18n.language || "zh").startsWith("zh") ? "zh" : "en";
        const started = await startPocketCompanion(lang, workspaceId, preferredIp, {
          partnerId: getSelectedPartnerId(),
          forceTakeover,
        });
        setStatus(started);
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setConflictActive(true);
        }
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy(false);
      }
    },
    [i18n.language, workspaceId],
  );

  useEffect(() => {
    if (!open) return;
    void bootOrRefresh(false);
  }, [open, bootOrRefresh]);

  useEffect(() => {
    if (!open || !status?.running) return;
    let active = true;
    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      setNowSec(Math.floor(Date.now() / 1000));
      void getPocketCompanionStatus(workspaceId, { includeQr: false })
        .then((next) => {
          if (!active) return;
          setStatus((prev) => ({
            ...next,
            qr_svg: next.qr_svg ?? (next.paired ? null : prev?.qr_svg ?? null),
          }));
        })
        .catch(() => {});
      if (onScratchpadReceived) {
        void pollPocketScratchpads(workspaceId)
          .then((res) => {
            if (!active) return;
            for (const item of res.items || []) {
              onScratchpadReceived(item);
            }
          })
          .catch(() => {});
      }
    }, 2000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [open, status?.running, workspaceId, onScratchpadReceived]);

  const handleDisconnect = async () => {
    setBusy(true);
    try {
      const stopped = await stopPocketCompanion(workspaceId);
      setStatus(stopped);
      onClose(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const refreshVisionProbe = useCallback(async () => {
    setVisionProbeLoading(true);
    setVisionProbeError("");
    try {
      const probed = await probeLocalRuntime();
      setVisionProbe(probed);
    } catch (err) {
      setVisionProbeError(
        err instanceof Error ? err.message : t("Could not probe local vision runtimes."),
      );
    } finally {
      setVisionProbeLoading(false);
    }
  }, [t]);

  const handleCopyLlamaCommand = async () => {
    try {
      await navigator.clipboard.writeText(LLAMA_SERVER_VISION_CMD);
    } catch {
      // Clipboard may be unavailable in headless test environments
    }
    setCmdCopied(true);
    window.setTimeout(() => setCmdCopied(false), 2000);
  };

  if (!open) return null;

  const remainingMinutes = status?.expires_at
    ? Math.max(0, Math.ceil((status.expires_at - nowSec) / 60))
    : 30;

  const llamaRuntime = visionProbe?.runtimes.find(
    (rt) => rt.id === "llamacpp" || rt.binding === "llama_cpp",
  );
  const llamaVisionModel = (llamaRuntime?.models as ProbedModelWithVision[] | undefined)?.find((m) =>
    m.slots.includes("vision"),
  );
  const recVision = visionProbe?.recommended as RecommendedWithVision | undefined;
  const mmprojLoaded =
    llamaVisionModel?.mmproj_loaded ??
    (recVision?.runtime === "llamacpp" ? recVision.vision_mmproj_loaded : undefined);

  const l1State = !visionProbe
    ? t("Open drawer to probe")
    : llamaRuntime?.reachable && llamaVisionModel
      ? mmprojLoaded === false
        ? t("Missing --mmproj · {{model}}", { model: llamaVisionModel.name })
        : t("Ready · {{model}} (mmproj OK)", { model: llamaVisionModel.name })
      : llamaRuntime?.reachable
        ? t("Running (no vision model)")
        : t("Offline");

  const l2Runtime = visionProbe?.runtimes.find(
    (rt) =>
      (rt.id === "ollama" || rt.id === "lmstudio") &&
      rt.reachable &&
      rt.models.some((m) => m.slots.includes("vision")),
  );
  const l2State = !visionProbe
    ? t("Open drawer to probe")
    : l2Runtime
      ? t("Ready · {{label}}", { label: l2Runtime.label })
      : t("Offline");

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("pocket_modal_title", { defaultValue: "Lucern Pocket · 手机传稿" })}
      data-testid="pocket-companion-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]"
    >
      <div className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 text-[var(--foreground)] shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]">
              <Smartphone size={18} />
            </div>
            <div>
              <h2 className="text-sm font-semibold">
                {t("pocket_modal_title", { defaultValue: "Lucern Pocket · 手机传稿" })}
              </h2>
              <p className="text-[11.5px] text-[var(--muted-foreground)]">
                {t("pocket_modal_subtitle", {
                  defaultValue: "从手机传送照片或草稿到这台电脑。",
                })}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label={t("Close")}
            onClick={() => onClose()}
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={15} />
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--destructive)] bg-[color-mix(in_srgb,var(--destructive)_8%,transparent)] px-3 py-2 text-xs text-[var(--destructive)]"
          >
            <span>{error}</span>
            {conflictActive && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void bootOrRefresh(true, "", true)}
                className="rounded-lg border border-[var(--destructive)] bg-[var(--background)] px-2.5 py-1 text-[11px] font-semibold text-[var(--destructive)] hover:opacity-90"
              >
                {t("pocket_force_takeover", { defaultValue: "接管到当前空间" })}
              </button>
            )}
          </div>
        )}

        <div className="mt-4 flex flex-col items-center rounded-2xl border border-[var(--border)] bg-[var(--background)] p-4 text-center">
          {busy && !status ? (
            <div className="flex h-44 items-center justify-center">
              <Loader2 size={22} className="animate-spin text-[var(--primary)]" />
            </div>
          ) : status?.paired ? (
            <div data-testid="pocket-paired-badge" className="py-6">
              <div className="mx-auto mb-2 flex h-11 w-11 items-center justify-center rounded-full bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)]">
                <ShieldCheck size={22} />
              </div>
              <p className="text-sm font-semibold">
                {t("pocket_paired_title", { defaultValue: "手机已安全配对连接" })}
              </p>
              <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                {t("pocket_paired_hint", {
                  defaultValue: "一次性二维码已自动销毁。在手机上拍照上传手写草稿，将自动填入当前题目！",
                })}
              </p>
            </div>
          ) : status?.qr_svg ? (
            <>
              <div
                data-testid="pocket-qr-svg"
                className="flex h-48 w-48 items-center justify-center rounded-xl bg-white p-2 [&_svg]:h-full [&_svg]:w-full"
                dangerouslySetInnerHTML={{ __html: status.qr_svg }}
              />
              {status.pair_url && (
                <p className="mt-2.5 max-w-full truncate font-mono text-[11px] text-[var(--muted-foreground)]">
                  {status.pair_url}
                </p>
              )}
            </>
          ) : null}

          <div className="mt-3 flex flex-wrap items-center justify-center gap-2 text-[11px] text-[var(--muted-foreground)]">
            <span>
              {t("pocket_ttl_badge", {
                minutes: remainingMinutes,
                defaultValue: `闲置 ${remainingMinutes} 分钟自动关闭`,
              })}
            </span>
            <span>·</span>
            <span>
              {t("pocket_security_badge", {
                defaultValue: "物理路由隔离 · 严禁访问设置与 API 密钥",
              })}
            </span>
          </div>

          <div
            data-testid="pocket-https-webdav-callout"
            className="mt-2.5 flex w-full items-start gap-2 rounded-xl border border-primary/25 bg-primary/6 px-3 py-2 text-left text-[11px] leading-relaxed"
          >
            <Cloud size={14} className="mt-0.5 shrink-0 text-[var(--primary)]" />
            <div className="min-w-0 flex-1">
              <p className="font-semibold text-[var(--foreground)]">
                {t("pocket_https_standalone_title")}
              </p>
              <p className="text-[var(--muted-foreground)]">
                {t("pocket_https_standalone_desc")}
              </p>
              <Link
                href="/settings/sync"
                onClick={() => onClose()}
                className="mt-1 inline-block font-medium text-[var(--primary)] underline underline-offset-2"
              >
                {t("pocket_https_standalone_cta")}
              </Link>
            </div>
          </div>

          {status?.available_ips && status.available_ips.length > 0 && !status.paired && (
            <label className="mt-3 flex w-full items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-left text-[11.5px]">
              <Network size={13} className="shrink-0 text-[var(--primary)]" />
              <span className="shrink-0 text-[var(--muted-foreground)]">
                {t("pocket_nic_label", { defaultValue: "局域网网卡" })}
              </span>
              <select
                data-testid="pocket-nic-select"
                disabled={busy}
                value={status.lan_ip || status.available_ips[0]?.ip || ""}
                onChange={(e) => void bootOrRefresh(true, e.target.value)}
                className="min-w-0 flex-1 bg-transparent font-mono text-[11.5px] text-[var(--foreground)] outline-none"
              >
                {status.available_ips.map((cand) => (
                  <option key={cand.ip} value={cand.ip}>
                    {cand.ip} · {cand.label}
                    {cand.recommended ? " ★" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        <details
          data-testid="pocket-troubleshoot-drawer"
          className="mt-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs"
        >
          <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
            <HelpCircle size={13} className="shrink-0 text-[var(--primary)]" />
            <span>{t("pocket_troubleshoot_title", { defaultValue: "手机扫码连不上？3 步快速排查" })}</span>
          </summary>
          <ol className="mt-2 list-decimal space-y-1 pl-4 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            <li>
              {t("pocket_troubleshoot_step1", {
                defaultValue: "确认手机与电脑连在同一 Wi-Fi（校园网/公共网若开启 AP 隔离会拦截局域网直连）。",
              })}
            </li>
            <li>
              {t("pocket_troubleshoot_step2", {
                defaultValue: "若电脑开了代理 TUN（198.18.*）或 WSL/Docker 网卡，请在上方「局域网网卡」切换为 192.168.* 物理 Wi-Fi 地址。",
              })}
            </li>
            <li>
              {t("pocket_troubleshoot_step3", {
                defaultValue: "Windows 环境下，将当前 Wi-Fi 设为「专用网络」并在 Defender 防火墙放行 Python 入站即可。",
              })}
            </li>
          </ol>
        </details>

        <details
          data-testid="pocket-local-vision-drawer"
          onToggle={(e) => {
            if (e.currentTarget.open && !visionProbe && !visionProbeLoading) {
              void refreshVisionProbe();
            }
          }}
          className="mt-2.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs"
        >
          <summary className="flex cursor-pointer list-none items-center justify-between gap-1.5 font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
            <span className="flex items-center gap-1.5">
              <Eye size={13} className="shrink-0 text-[var(--primary)]" />
              <span>{t("Local & Cloud Vision Channels")}</span>
            </span>
            {visionProbeLoading && (
              <Loader2 size={12} className="animate-spin text-[var(--primary)]" aria-hidden="true" />
            )}
          </summary>

          <div className="mt-2.5 space-y-2 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium text-[var(--foreground-secondary)]">
                {t("Handwriting recognition fallback chain")}
              </span>
              <button
                type="button"
                data-testid="pocket-vision-reprobe-btn"
                disabled={visionProbeLoading}
                onClick={() => void refreshVisionProbe()}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-50"
              >
                <RefreshCw size={11} className={visionProbeLoading ? "animate-spin" : ""} aria-hidden="true" />
                <span>{t("Re-probe")}</span>
              </button>
            </div>

            {visionProbeError && (
              <p role="alert" className="text-[11px] text-[var(--destructive)]">
                {visionProbeError}
              </p>
            )}

            <ul className="space-y-1 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2.5 text-[11px]">
              <li className="flex items-center justify-between gap-2">
                <span className="font-medium text-[var(--foreground)]">{t("llama.cpp Local Vision")}</span>
                <span className={mmprojLoaded === false ? "text-[var(--warning)]" : "text-[var(--muted-foreground)]"}>
                  {l1State}
                </span>
              </li>
              <li className="flex items-center justify-between gap-2">
                <span className="font-medium text-[var(--foreground)]">{t("Ollama / LM Studio")}</span>
                <span>{l2State}</span>
              </li>
              <li className="flex items-center justify-between gap-2">
                <span className="font-medium text-[var(--foreground)]">{t("Cloud Vision Service")}</span>
                <span>{t("Configured in Settings")}</span>
              </li>
              <li className="flex items-center justify-between gap-2">
                <span className="font-medium text-[var(--foreground)]">{t("Formula Expression Check")}</span>
                <span className="text-[var(--dt-state-verified)]">{t("Always ready")}</span>
              </li>
            </ul>

            <div className="space-y-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-medium text-[var(--foreground-secondary)]">
                  {t("Standard llama-server launch command")}
                </span>
                <button
                  type="button"
                  data-testid="pocket-copy-llama-cmd-btn"
                  onClick={() => void handleCopyLlamaCommand()}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  {cmdCopied ? (
                    <Check size={11} className="text-[var(--dt-state-verified)]" aria-hidden="true" />
                  ) : (
                    <Copy size={11} aria-hidden="true" />
                  )}
                  <span>{cmdCopied ? t("Copied") : t("Copy command")}</span>
                </button>
              </div>
              <pre className="overflow-x-auto rounded border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 font-mono text-[10.5px] text-[var(--foreground)]">
                <code>{LLAMA_SERVER_VISION_CMD}</code>
              </pre>
            </div>
          </div>
        </details>

        <div className="mt-4 flex items-center justify-between gap-2">
          <button
            type="button"
            data-testid="pocket-rotate-qr-btn"
            disabled={busy}
            onClick={() => void bootOrRefresh(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs font-medium hover:bg-[var(--muted)] disabled:opacity-50"
          >
            <RefreshCw size={13} />
            {t("pocket_refresh_qr", { defaultValue: "重置配对码" })}
          </button>

          <button
            type="button"
            data-testid="pocket-disconnect-btn"
            disabled={busy || !status?.running}
            onClick={() => void handleDisconnect()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--destructive)] bg-[color-mix(in_srgb,var(--destructive)_10%,transparent)] px-3 py-2 text-xs font-semibold text-[var(--destructive)] hover:opacity-90 disabled:opacity-45"
          >
            <PowerOff size={13} />
            {t("pocket_disconnect", { defaultValue: "立即关闭局域网连接" })}
          </button>
        </div>
      </div>
    </div>
  );
}
