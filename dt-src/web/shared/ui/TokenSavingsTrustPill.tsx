"use client";

import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { Cpu, Feather, Layers } from "lucide-react";
import { useTranslation } from "react-i18next";
import { browserStorage } from "@/shared/storage";

export type TokenSavingsMode = "local_zero_token" | "cache_hit" | "compact_turn";

export interface TokenSavingsSummaryData {
  mode: TokenSavingsMode;
  cache_hit_ratio?: number;
  estimated_tokens_saved?: number;
  human_label_zh?: string;
  human_label_en?: string;
  detail_zh?: string;
  detail_en?: string;
  engine_label?: string;
}

export const TOKEN_TELEMETRY_PREF_KEY = "lucern.show_token_telemetry";

export function readTokenTelemetryPreference(): boolean {
  if (typeof window === "undefined") return false;
  return browserStorage.readRaw("local", TOKEN_TELEMETRY_PREF_KEY) === "1";
}

export function writeTokenTelemetryPreference(enabled: boolean): void {
  if (typeof window === "undefined") return;
  browserStorage.writeRaw("local", TOKEN_TELEMETRY_PREF_KEY, enabled ? "1" : "0");
  try {
    window.dispatchEvent(new CustomEvent("lucern:token-telemetry-changed", { detail: enabled }));
  } catch {
    // Ignore event dispatch failures
  }
}

function subscribeTokenTelemetry(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener("lucern:token-telemetry-changed", callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener("lucern:token-telemetry-changed", callback);
    window.removeEventListener("storage", callback);
  };
}

function getServerTokenTelemetry(): boolean {
  return false;
}

export interface TokenSavingsTrustPillProps {
  summary?: TokenSavingsSummaryData | null;
  mode?: TokenSavingsMode;
  cacheHitRatio?: number;
  estimatedTokensSaved?: number;
  engineLabel?: string;
  defaultOpen?: boolean;
  /** Horizontal anchor for the expandable details popover (use `"right"` near right viewport edges). */
  align?: "left" | "right";
  /** Hide by default in regular learning areas unless opted in via Settings -> Usage. */
  surface?: "learning" | "settings";
  className?: string;
}

function ModeIcon({ mode }: { mode: TokenSavingsMode }) {
  if (mode === "local_zero_token") {
    return <Cpu size={12} aria-hidden="true" className="shrink-0" />;
  }
  if (mode === "cache_hit") {
    return <Layers size={12} aria-hidden="true" className="shrink-0" />;
  }
  return <Feather size={12} aria-hidden="true" className="shrink-0" />;
}

/**
 * Quiet, zero-anxiety Token Savings Trust Pill (Lucern v1.4.0 Boost #7C).
 *
 * Iron Rule #2: Strictly calm, low-saturation warm-gray capsule. Never displays
 * red warnings, account balances, top-up nudges, or credit countdown anxiety.
 */
export function TokenSavingsTrustPill({
  summary,
  mode,
  cacheHitRatio,
  estimatedTokensSaved,
  engineLabel,
  defaultOpen = false,
  align = "left",
  surface = "settings",
  className = "",
}: TokenSavingsTrustPillProps) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("en");
  const detailsId = useId();

  const prefEnabled = useSyncExternalStore(
    subscribeTokenTelemetry,
    readTokenTelemetryPreference,
    getServerTokenTelemetry,
  );
  const telemetryEnabled = surface === "settings" ? true : prefEnabled;
  const [pinnedOpen, setPinnedOpen] = useState(defaultOpen);
  const [hovered, setHovered] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!pinnedOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (rootRef.current && event.target instanceof Node && !rootRef.current.contains(event.target)) {
        setPinnedOpen(false);
        setHovered(false);
      }
    };
    document.addEventListener("pointerdown", handlePointerDown);
    return () => document.removeEventListener("pointerdown", handlePointerDown);
  }, [pinnedOpen]);

  const resolvedMode: TokenSavingsMode =
    mode ?? summary?.mode ?? "local_zero_token";
  const resolvedRatio =
    typeof cacheHitRatio === "number" && Number.isFinite(cacheHitRatio)
      ? Math.max(0, Math.min(1, cacheHitRatio))
      : typeof summary?.cache_hit_ratio === "number" && Number.isFinite(summary.cache_hit_ratio)
        ? Math.max(0, Math.min(1, summary.cache_hit_ratio))
        : resolvedMode === "local_zero_token"
          ? 1
          : 0;
  const rawSaved =
    typeof estimatedTokensSaved === "number" && Number.isFinite(estimatedTokensSaved)
      ? estimatedTokensSaved
      : typeof summary?.estimated_tokens_saved === "number" &&
          Number.isFinite(summary.estimated_tokens_saved)
        ? summary.estimated_tokens_saved
        : 0;
  const resolvedSaved = Math.max(0, Math.round(rawSaved));
  const pct = Math.round(resolvedRatio * 100);
  const engine = (engineLabel ?? summary?.engine_label ?? "SymPy").trim() || "SymPy";

  const pillLabel =
    (isEn ? summary?.human_label_en : summary?.human_label_zh) ||
    (resolvedMode === "local_zero_token"
      ? t("boost7c.tokenPill.localLabel", {
          engine,
          defaultValue: isEn ? `Local ${engine} · Zero tokens` : `本机计算 · 不消耗额度`,
        })
      : resolvedMode === "cache_hit"
        ? t("boost7c.tokenPill.cacheLabel", {
            pct,
            defaultValue: isEn
              ? `Saved ~${pct}% quota`
              : `本次省下约 ${pct}% 额度`,
          })
        : resolvedSaved > 0
          ? t("boost7c.tokenPill.compactLabel", {
              saved: resolvedSaved,
              defaultValue: isEn
                ? `Saved ~${resolvedSaved} tokens`
                : `本次约省 ${resolvedSaved} 额度`,
            })
          : t("boost7c.tokenPill.modeCompact", {
              defaultValue: isEn ? "Compact reply" : "精简对话",
            }));

  const detailCopy =
    (isEn ? summary?.detail_en : summary?.detail_zh) ||
    (resolvedMode === "local_zero_token"
      ? t("boost7c.tokenPill.localDetail", {
          engine,
          defaultValue: isEn
            ? `Computed locally with ${engine} — no cloud quota used.`
            : `本机直接算完，不消耗额度。`,
        })
      : resolvedMode === "cache_hit"
        ? t("boost7c.tokenPill.cacheDetail", {
            pct,
            saved: resolvedSaved,
            defaultValue: isEn
              ? `Reused recent context (${pct}%), saving about ${resolvedSaved} tokens.`
              : `已复用上下文（${pct}%），本次约省 ${resolvedSaved} Token。`,
          })
        : t("boost7c.tokenPill.compactDetail", {
            saved: resolvedSaved,
            defaultValue: isEn
              ? `Short follow-up saved roughly ${resolvedSaved} tokens.`
              : `简短追问本次约省 ${resolvedSaved} Token。`,
          }));

  const modeTitle =
    resolvedMode === "local_zero_token"
      ? t("boost7c.tokenPill.modeLocal", {
          defaultValue: isEn ? "Local compute" : "本机计算",
        })
      : resolvedMode === "cache_hit"
        ? t("boost7c.tokenPill.modeCache", {
            defaultValue: isEn ? "Context reuse" : "上下文复用",
          })
        : t("boost7c.tokenPill.modeCompact", {
            defaultValue: isEn ? "Compact reply" : "精简对话",
          });

  const isExpanded = pinnedOpen || hovered;
  const headerMetricTag =
    resolvedMode === "local_zero_token"
      ? t("boost7c.tokenPill.zeroCostTag", {
          defaultValue: isEn ? "0 tok" : "零消耗",
        })
      : resolvedMode === "cache_hit" || pct > 0
        ? `${pct}%`
        : resolvedSaved > 0
          ? `-${resolvedSaved} tok`
          : null;

  function handleTriggerClick() {
    if (pinnedOpen) {
      setPinnedOpen(false);
      setHovered(false);
    } else {
      setPinnedOpen(true);
    }
  }

  if (surface === "learning" && !telemetryEnabled) {
    return null;
  }

  return (
    <div
      ref={rootRef}
      data-testid="token-savings-trust-pill"
      data-savings-mode={resolvedMode}
      data-anxiety-free="true"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onKeyDown={(e) => {
        if (e.key === "Escape" && (pinnedOpen || hovered)) {
          setPinnedOpen(false);
          setHovered(false);
        }
      }}
      className={`relative inline-block max-w-full ${className}`}
    >
      <button
        type="button"
        data-testid="token-savings-trust-trigger"
        aria-expanded={isExpanded}
        aria-controls={detailsId}
        onClick={handleTriggerClick}
        className="inline-flex min-h-7 max-w-full items-center gap-1.5 rounded-full border border-border bg-secondary px-2.5 py-0.5 text-xs font-medium text-muted-foreground transition-colors duration-short hover:bg-muted hover:text-foreground motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
      >
        <ModeIcon mode={resolvedMode} />
        <span className="truncate">{pillLabel}</span>
      </button>

      {isExpanded ? (
        <div
          id={detailsId}
          role="region"
          data-testid="token-savings-trust-details"
          data-popover-align={align}
          aria-label={t("boost7c.tokenPill.detailsAria", {
            defaultValue: isEn ? "Token savings details" : "静默省流明细",
          })}
          className={`absolute top-full z-popover mt-1.5 w-64 max-w-[85vw] rounded-xl border border-border bg-popover p-3 text-xs text-popover-foreground before:absolute before:-top-2 before:inset-x-0 before:h-2 before:content-[''] ${
            align === "right" ? "right-0" : "left-0"
          }`}
          style={{ boxShadow: "var(--shadow-raised)" }}
        >
          <div className="flex items-center justify-between gap-2 border-b border-border pb-1.5">
            <span className="font-medium text-foreground">{modeTitle}</span>
            {headerMetricTag ? (
              <span className="font-mono tabular-nums text-muted-foreground">
                {headerMetricTag}
              </span>
            ) : null}
          </div>
          <p className="mt-2 leading-relaxed text-muted-foreground">{detailCopy}</p>
          {resolvedSaved > 0 ? (
            <div className="mt-2 flex items-center justify-between rounded-lg bg-secondary px-2.5 py-1.5 text-xs">
              <span className="text-muted-foreground">
                {t("boost7c.tokenPill.savedStatLabel", {
                  defaultValue: isEn ? "Estimated saved" : "本轮约节省",
                })}
              </span>
              <span className="font-mono font-medium tabular-nums text-foreground">
                {`${resolvedSaved} tok`}
              </span>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export default TokenSavingsTrustPill;
