"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Cpu,
  ExternalLink,
  Globe,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import { inputClass } from "@/components/settings/shared";
import {
  activateLocalDiscoveryRuntime,
  completeOpenRouterOAuth,
  fetchFreeTierReadiness,
  fetchRoutingPolicy,
  fetchSilentLocalDiscovery,
  getOpenRouterOAuthStatus,
  setFreeFailoverEnabled,
  startOpenRouterOAuth,
  type FreeTierCatalogItem,
  type RoutingPolicySnapshot,
  type SilentLocalDiscoveryResponse,
} from "@/features/free-tier-hub/transport/free-tier-client";

export interface FreeTierHubPanelProps {
  onSelectPreset?: (item: FreeTierCatalogItem) => void;
  onProviderConfigured?: () => void;
  onOpenParentSetup?: () => void;
}

export function FreeTierHubPanel({
  onSelectPreset,
  onProviderConfigured,
  onOpenParentSetup,
}: FreeTierHubPanelProps) {
  const { t, i18n } = useTranslation();
  const lang = i18n?.language?.toLowerCase().startsWith("en") ? "en" : "zh";

  const [providers, setProviders] = useState<FreeTierCatalogItem[]>([]);
  const [policy, setPolicy] = useState<RoutingPolicySnapshot | null>(null);
  const [failoverBusy, setFailoverBusy] = useState(false);

  const [discovery, setDiscovery] =
    useState<SilentLocalDiscoveryResponse | null>(null);
  const [rescanBusy, setRescanBusy] = useState(false);
  const [localActivateBusy, setLocalActivateBusy] = useState(false);
  const [localActivatedNote, setLocalActivatedNote] = useState("");

  // OpenRouter PKCE OAuth state
  const [oauthState, setOauthState] = useState("");
  const [oauthPhase, setOauthPhase] = useState<
    "idle" | "waiting" | "completed" | "error"
  >("idle");
  const [oauthError, setOauthError] = useState("");
  const [manualInput, setManualInput] = useState("");
  const [manualBusy, setManualBusy] = useState(false);
  const pollTimerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();
    void fetchFreeTierReadiness(false, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted && mountedRef.current) {
          setProviders(res.beginner_cloud_providers);
        }
      })
      .catch(() => {});
    void fetchRoutingPolicy({ signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted && mountedRef.current) {
          setPolicy(res);
        }
      })
      .catch(() => {});
    void fetchSilentLocalDiscovery(false, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted && mountedRef.current) {
          setDiscovery(res);
        }
      })
      .catch(() => {});

    return () => {
      mountedRef.current = false;
      controller.abort();
      stopPolling();
    };
  }, [stopPolling]);

  const pollOnce = useCallback(
    async (stateToken: string) => {
      try {
        const res = await getOpenRouterOAuthStatus(stateToken);
        if (!mountedRef.current) return;
        if (res.status === "completed") {
          stopPolling();
          setOauthPhase("completed");
          setOauthError("");
          onProviderConfigured?.();
        } else if (res.status === "expired" || res.status === "error") {
          stopPolling();
          setOauthPhase("error");
          setOauthError(
            res.error_code ||
              t("v1_1_p2.openRouterOAuthError", {
                defaultValue: "OpenRouter 授权未完成，请重试或手动粘贴回调码。",
              }),
          );
        }
      } catch {
        // Keep polling transiently until expired or stopped
      }
    },
    [onProviderConfigured, stopPolling, t],
  );

  const handleStartOAuth = async () => {
    stopPolling();
    setOauthError("");
    setOauthPhase("waiting");
    try {
      const started = await startOpenRouterOAuth();
      if (!mountedRef.current) return;
      setOauthState(started.state);
      if (typeof window !== "undefined" && started.authorize_url) {
        window.open(started.authorize_url, "_blank", "noopener,noreferrer");
      }
      pollTimerRef.current = window.setInterval(() => {
        if (!mountedRef.current) {
          stopPolling();
          return;
        }
        void pollOnce(started.state);
      }, 1500);
    } catch (err) {
      if (!mountedRef.current) return;
      setOauthPhase("error");
      setOauthError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.openRouterOAuthError", {
              defaultValue: "OpenRouter 授权未完成，请重试或手动粘贴回调码。",
            }),
      );
    }
  };

  const handleManualComplete = async () => {
    const trimmed = manualInput.trim();
    if (!trimmed || manualBusy) return;
    setManualBusy(true);
    setOauthError("");
    try {
      const isUrl = /^https?:\/\//i.test(trimmed) || trimmed.includes("code=");
      let resolvedState = oauthState;
      if (!resolvedState && isUrl) {
        try {
          const parsed = new URL(
            trimmed.startsWith("http") ? trimmed : `http://127.0.0.1/?${trimmed}`,
          );
          resolvedState = parsed.searchParams.get("state") ?? "";
        } catch {
          // Ignore URL parse error; backend validates state
        }
      }
      await completeOpenRouterOAuth(
        isUrl
          ? { state: resolvedState, callback_url: trimmed }
          : { state: resolvedState, code: trimmed },
      );
      stopPolling();
      setOauthPhase("completed");
      setManualInput("");
      onProviderConfigured?.();
    } catch (err) {
      setOauthPhase("error");
      setOauthError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.openRouterOAuthError", {
              defaultValue: "OpenRouter 授权未完成，请重试或手动粘贴回调码。",
            }),
      );
    } finally {
      setManualBusy(false);
    }
  };

  const handleToggleFailover = async () => {
    if (failoverBusy) return;
    setFailoverBusy(true);
    try {
      const currentlyEnabled = policy?.strategy === "free_failover";
      const updated = await setFreeFailoverEnabled(!currentlyEnabled, policy);
      setPolicy(updated);
    } catch {
      // Keep current state on failure
    } finally {
      setFailoverBusy(false);
    }
  };

  const handleRescanLocal = async () => {
    if (rescanBusy) return;
    setRescanBusy(true);
    setLocalActivatedNote("");
    try {
      const next = await fetchSilentLocalDiscovery(true);
      setDiscovery(next);
    } catch {
      // Keep previous discovery snapshot
    } finally {
      setRescanBusy(false);
    }
  };

  const handleUseLocalRuntime = async () => {
    if (!discovery || localActivateBusy) return;
    const firstReachable = discovery.runtimes.find(
      (r) => r.reachable && r.models.length > 0,
    );
    const runtimeId = discovery.recommended_runtime || firstReachable?.id || "";
    const model =
      discovery.recommended_model || firstReachable?.models?.[0] || "";
    const baseUrl =
      discovery.recommended_base_url || firstReachable?.base_url || "";
    const binding =
      discovery.recommended_binding || firstReachable?.binding || "openai";
    if (!runtimeId || !model || !baseUrl) return;
    setLocalActivateBusy(true);
    try {
      await activateLocalDiscoveryRuntime({
        id: runtimeId,
        label: firstReachable?.label || runtimeId,
        base_url: baseUrl,
        binding,
        model,
      });
      setLocalActivatedNote(
        t("v1_1_p2.silentDiscoveryBanner", {
          runtime: firstReachable?.label || runtimeId,
          model,
          defaultValue: "已发现本机 {{runtime}}（{{model}}），可零费用离线使用",
        }),
      );
      onProviderConfigured?.();
    } catch {
      // Keep silent on error
    } finally {
      setLocalActivateBusy(false);
    }
  };

  const domesticProviders = providers.filter(
    (item) => item.region === "domestic" && item.free_tier,
  );
  const internationalProviders = providers.filter(
    (item) => item.region === "international" && item.free_tier,
  );
  const failoverEnabled = policy?.strategy === "free_failover";
  const reachableRuntimes = (discovery?.runtimes ?? []).filter(
    (r) => r.reachable,
  );

  const allFreeProviders = [...domesticProviders, ...internationalProviders];
  const repeatedDisclaimer = (() => {
    const policyPatterns = [
      /体验额度按厂商现行政策向符合条件的账号发放[。.]?\s*请在控制台确认可用余额[、,]?到期时间与后续计费[。.]?/g,
      /Introductory credits are subject to each provider['’]s current policy\.?\s*Check the provider console for balance,?\s*expiry,?\s*and billing\.?/gi,
    ];
    const rawSummaries = allFreeProviders.map((item) =>
      (lang === "zh"
        ? item.quota_summary_zh || item.cost_hint_zh
        : item.quota_summary_en || item.cost_hint_en
      ).trim(),
    );
    for (const text of rawSummaries) {
      for (const re of policyPatterns) {
        const hit = text.match(re);
        if (hit && hit[0]) return hit[0].trim();
      }
    }
    const counts = new Map<string, number>();
    for (const text of rawSummaries) {
      if (text.length >= 24) counts.set(text, (counts.get(text) ?? 0) + 1);
    }
    return Array.from(counts.entries()).find(([, n]) => n >= 2)?.[0] ?? null;
  })();

  const renderProviderCard = (item: FreeTierCatalogItem) => {
    const title = lang === "zh" ? item.name_zh : item.name_en;
    const badge =
      lang === "zh"
        ? item.badge_zh || item.cost_hint_zh
        : item.badge_en || item.cost_hint_en;
    const rawQuota = (
      lang === "zh"
        ? item.quota_summary_zh || item.cost_hint_zh
        : item.quota_summary_en || item.cost_hint_en
    ).trim();
    const quota = repeatedDisclaimer
      ? rawQuota.replace(repeatedDisclaimer, "").trim()
      : rawQuota;
    const docsHref = item.pricing_url || item.model_url || item.portal_url;

    return (
      <article
        key={item.id}
        data-testid={`free-hub-card-${item.id}`}
        className="flex flex-col justify-between gap-3 rounded-[12px] border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="space-y-2">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h4 className="text-[14px] font-semibold text-[var(--foreground)]">
                {title}
              </h4>
              <p className="font-mono text-[12.5px] text-[var(--muted-foreground)]">
                {item.recommended_model}
              </p>
            </div>
            {badge && (
              <span className="rounded-full bg-[var(--success-surface)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--success-foreground)]">
                {badge}
              </span>
            )}
          </div>

          <div className="flex flex-wrap gap-1.5">
            {!item.requires_credit_card && (
              <span className="rounded-full bg-[var(--muted)] px-2.5 py-0.5 text-[12.5px] text-[var(--foreground)]">
                {t("v1_1_p2.noCreditCardBadge", {
                  defaultValue: "无需信用卡",
                })}
              </span>
            )}
            <span className="rounded-full bg-[var(--muted)] px-2.5 py-0.5 text-[12.5px] text-[var(--muted-foreground)]">
              {t("v1_1_p2.setupMinutesBadge", {
                minutes: item.setup_minutes,
                defaultValue: "约 {{minutes}} 分钟配置",
              })}
            </span>
          </div>

          {quota ? (
            <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
              {quota}
            </p>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          {item.oauth_pkce_supported && (
            <button
              type="button"
              data-testid={`free-hub-card-oauth-${item.id}`}
              onClick={() => void handleStartOAuth()}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-colors hover:brightness-95 focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              <Sparkles size={14} aria-hidden="true" />
              <span>
                {t("v1_1_p2.openRouterOAuthBtn", {
                  defaultValue: "OpenRouter 一键登录（免费层）",
                })}
              </span>
            </button>
          )}
          {item.portal_url && (
            <a
              href={item.portal_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              <span>
                {t("v1_1_p2.openConsoleBtn", {
                  defaultValue: "前往控制台获取 Key",
                })}
              </span>
              <ExternalLink size={13} aria-hidden="true" />
            </a>
          )}
          {docsHref && (
            <a
              href={docsHref}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-[44px] items-center gap-1 rounded-xl px-2.5 py-2 text-[13px] font-medium text-[var(--primary)] hover:underline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              <span>
                {t("v1_1_p2.officialDocsBtn", {
                  defaultValue: "官方配额说明",
                })}
              </span>
            </a>
          )}
          {onSelectPreset && (
            <button
              type="button"
              data-testid={`free-hub-quick-use-${item.id}`}
              onClick={() => onSelectPreset(item)}
              className="inline-flex min-h-[44px] items-center rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              {t("v1_1_p2.quickUseBtn", { defaultValue: "去配置此渠道" })}
            </button>
          )}
        </div>
      </article>
    );
  };

  return (
    <section
      data-testid="free-tier-hub-panel"
      aria-label={t("v1_1_p2.freeHubTitle", {
        defaultValue: "免费模型渠道",
      })}
      className="space-y-5 border-t border-[var(--border)] pt-5"
    >
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h3 className="text-[16px] font-semibold text-[var(--foreground)]">
            {t("v1_1_p2.freeHubTitle", {
              defaultValue: "零门槛免费模型中心",
            })}
          </h3>
          <p className="text-[13px] text-[var(--muted-foreground)]">
            {t("v1_1_p2.freeHubSubtitle", {
              defaultValue:
                "官方免费额度、OpenRouter 一键登录、自动限流切换与本机运行发现。",
            })}
          </p>
        </div>
        {onOpenParentSetup && (
          <button
            type="button"
            data-testid="free-hub-parent-setup-btn"
            onClick={onOpenParentSetup}
            className="inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            <ShieldCheck size={15} aria-hidden="true" />
            <span>
              {t("v1_1_p2.parentSetupTrigger", {
                defaultValue: "使用家长/老师代配口令",
              })}
            </span>
          </button>
        )}
      </div>

      {/* Silent Local Discovery Status Bar */}
      <div
        data-testid="free-hub-silent-discovery"
        className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex items-center gap-2">
            <Cpu size={15} aria-hidden="true" className="text-[var(--primary)]" />
            <span className="text-[14px] font-medium text-[var(--foreground)]">
              {t("v1_1_p2.silentDiscoveryTitle", {
                defaultValue: "本机模型静默发现",
              })}
            </span>
          </div>
          <p className="text-[13px] text-[var(--muted-foreground)]">
            {discovery?.detected_any
              ? t("v1_1_p2.silentDiscoveryFound", {
                  count: reachableRuntimes.length,
                  defaultValue:
                    "检测到 {{count}} 个本机运行服务（Ollama / LM Studio / Jan）。",
                })
              : t("v1_1_p2.silentDiscoveryEmpty", {
                  defaultValue:
                    "未检测到正在运行的本机模型服务（Ollama / LM Studio / Jan）。",
                })}
          </p>
          {reachableRuntimes.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {reachableRuntimes.map((rt) => (
                <span
                  key={rt.id}
                  className="rounded-full bg-[var(--success-surface)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--success-foreground)]"
                >
                  {rt.label} ({rt.models.length})
                </span>
              ))}
            </div>
          )}
          {localActivatedNote && (
            <p
              role="status"
              className="pt-1 text-[12.5px] font-medium text-[var(--success)]"
            >
              {localActivatedNote}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {discovery?.detected_any && discovery.recommended_model && (
            <button
              type="button"
              data-testid="free-hub-use-local-btn"
              disabled={localActivateBusy}
              onClick={() => void handleUseLocalRuntime()}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-colors hover:brightness-95 focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
            >
              {t("v1_1_p2.silentDiscoveryUseBtn", {
                defaultValue: "立即启用本机模型",
              })}
            </button>
          )}
          <button
            type="button"
            data-testid="free-hub-rescan-btn"
            disabled={rescanBusy}
            onClick={() => void handleRescanLocal()}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={rescanBusy ? "animate-spin" : undefined}
            />
            <span>
              {t("v1_1_p2.silentDiscoveryRescan", {
                defaultValue: "重新扫描本机服务",
              })}
            </span>
          </button>
        </div>
      </div>

      {/* FREE_FAILOVER Policy Toggle */}
      <div
        data-testid="free-hub-failover-card"
        className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex items-center gap-2">
            <Zap size={15} aria-hidden="true" className="text-[var(--primary)]" />
            <span className="text-[14px] font-medium text-[var(--foreground)]">
              {t("v1_1_p2.freeFailoverTitle", {
                defaultValue: "免费通道自动切换 (FREE_FAILOVER)",
              })}
            </span>
          </div>
          <p className="text-[13px] text-[var(--muted-foreground)]">
            {t("v1_1_p2.freeFailoverDesc", {
              defaultValue:
                "当免费通道触发 429 限流或短暂超时且尚未输出首字时，自动切换到下一条健康免费通道（输出开始后绝不中途切模型）。",
            })}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={failoverEnabled}
          data-testid="free-hub-failover-toggle"
          disabled={failoverBusy}
          onClick={() => void handleToggleFailover()}
          className={`inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-xl border px-4 py-2 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 ${
            failoverEnabled
              ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success-foreground)]"
              : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-[var(--muted)]"
          }`}
        >
          <span>
            {failoverEnabled
              ? t("v1_1_p2.freeFailoverEnabled", {
                  defaultValue: "已开启自动切换",
                })
              : t("v1_1_p2.freeFailoverDisabled", {
                  defaultValue: "未开启（仅使用主通道）",
                })}
          </span>
        </button>
      </div>

      {/* OpenRouter PKCE OAuth Card + Collapsible Manual Fallback */}
      <div
        data-testid="free-hub-openrouter-oauth"
        className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <KeyRound
              size={15}
              aria-hidden="true"
              className="text-[var(--primary)]"
            />
            <span className="text-[14px] font-medium text-[var(--foreground)]">
              {t("v1_1_p2.openRouterOAuthBtn", {
                defaultValue: "OpenRouter 一键登录（免费层）",
              })}
            </span>
          </div>
          <button
            type="button"
            data-testid="free-hub-openrouter-oauth-btn"
            onClick={() => void handleStartOAuth()}
            className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-[var(--primary)] px-4 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-colors hover:brightness-95 focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            <Sparkles size={14} aria-hidden="true" />
            <span>
              {t("v1_1_p2.openRouterOAuthBtn", {
                defaultValue: "OpenRouter 一键登录（免费层）",
              })}
            </span>
          </button>
        </div>

        {oauthPhase === "waiting" && (
          <p
            role="status"
            data-testid="free-hub-openrouter-waiting"
            className="text-[13px] text-[var(--muted-foreground)]"
          >
            {t("v1_1_p2.openRouterOAuthWaiting", {
              defaultValue: "正在等待浏览器完成 OpenRouter 授权…",
            })}
          </p>
        )}
        {oauthPhase === "completed" && (
          <p
            role="status"
            data-testid="free-hub-openrouter-success"
            className="rounded-xl border border-[var(--success)] bg-[var(--success-surface)] px-3 py-2 text-[13px] font-medium text-[var(--success-foreground)]"
          >
            {t("v1_1_p2.openRouterOAuthSuccess", {
              defaultValue: "OpenRouter 免费层已连接",
            })}
          </p>
        )}
        {oauthPhase === "error" && (
          <p
            role="alert"
            data-testid="free-hub-openrouter-error"
            className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--danger-text)]"
          >
            {oauthError ||
              t("v1_1_p2.openRouterOAuthError", {
                defaultValue: "OpenRouter 授权未完成，请重试或手动粘贴回调码。",
              })}
          </p>
        )}

        <details
          data-testid="free-hub-openrouter-manual-details"
          className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2"
        >
          <summary className="flex min-h-[44px] cursor-pointer list-none items-center text-[13px] font-medium text-[var(--foreground)] select-none">
            {t("v1_1_p2.openRouterManualToggle", {
              defaultValue: "浏览器未自动回跳？手动粘贴回调码",
            })}
          </summary>
          <div className="mt-2 flex flex-wrap items-center gap-2 pb-1">
            <input
              aria-label={t("v1_1_p2.openRouterManualPlaceholder")}
              data-testid="free-hub-openrouter-manual-input"
              type="text"
              autoComplete="off"
              spellCheck={false}
              className={`${inputClass} min-w-[220px] flex-1`}
              value={manualInput}
              onChange={(e) => setManualInput(e.target.value)}
              placeholder={t("v1_1_p2.openRouterManualPlaceholder", {
                defaultValue: "粘贴回调 URL 或授权码 code",
              })}
            />
            <button
              type="button"
              data-testid="free-hub-openrouter-manual-submit"
              disabled={manualBusy || !manualInput.trim()}
              onClick={() => void handleManualComplete()}
              className="inline-flex min-h-[44px] items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
            >
              {t("v1_1_p2.openRouterManualSubmit", {
                defaultValue: "提交授权码",
              })}
            </button>
          </div>
        </details>
      </div>

      {/* Domestic Direct Free-Tier Cards */}
      {domesticProviders.length > 0 && (
        <div className="space-y-3" data-testid="free-hub-domestic-group">
          <h4 className="text-[14px] font-semibold text-[var(--foreground)]">
            {t("v1_1_p2.domesticGroupTitle", {
              defaultValue: "国内直连官方免费层",
            })}
          </h4>
          <div className="grid gap-3 md:grid-cols-2">
            {domesticProviders.map(renderProviderCard)}
          </div>
        </div>
      )}

      {/* International Official Free-Tier Cards */}
      {internationalProviders.length > 0 && (
        <div className="space-y-3" data-testid="free-hub-international-group">
          <div className="space-y-1">
            <h4 className="flex items-center gap-1.5 text-[14px] font-semibold text-[var(--foreground)]">
              <Globe size={15} aria-hidden="true" />
              <span>
                {t("v1_1_p2.internationalGroupTitle", {
                  defaultValue: "国际官方免费层",
                })}
              </span>
            </h4>
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("v1_1_p2.internationalNetworkNote", {
                defaultValue:
                  "提示：部分国际服务在部分网络环境下可能需要合规代理。",
              })}
            </p>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {internationalProviders.map(renderProviderCard)}
          </div>
        </div>
      )}

      {repeatedDisclaimer ? (
        <p
          data-testid="free-hub-quota-footnote"
          className="text-xs leading-relaxed text-[var(--muted-foreground)]"
        >
          {repeatedDisclaimer}
        </p>
      ) : null}
    </section>
  );
}
