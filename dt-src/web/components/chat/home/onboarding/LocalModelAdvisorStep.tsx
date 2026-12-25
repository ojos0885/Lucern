"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, InlineAlert } from "@/shared/ui";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import { apiUrl } from "@/lib/api";
import { requestJson } from "@/shared/api/client";
import { ApiError } from "@/shared/api/errors";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";
import type { HardwareLocalRec } from "@/lib/onboarding-api";
import { ManualLocalConnection } from "./ManualLocalConnection";
import { bindLocalModels, pullLocalModel, type LocalRuntimeProbeResponse, type LocalSelections } from "./local-runtime";

interface LlamaPackEntry {
  pack_id?: string;
  asset_domain?: string;
  display_name?: { zh?: string; en?: string };
  runtime_state?: {
    status?: string;
    downloaded_bytes?: number;
    error_code?: string | null;
  };
}

interface LocalLlamaStatusResponse {
  hardware?: {
    tier?: number;
    tier_label?: string;
    ram_gb?: number;
    vram_gb?: number;
    avx2?: boolean | null;
    recommended_pack_id?: string | null;
    vlm_capable?: boolean;
  };
  packs?: LlamaPackEntry[];
  supervisor?: {
    status?: "stopped" | "starting" | "ready" | "swapping" | "stopping" | "error" | string;
    pack_id?: string | null;
    model_alias?: string | null;
    port?: number | null;
    active_ctx?: number | null;
    rss_mb?: number | null;
    error_code?: string | null;
    seconds_until_idle_unload?: number | null;
  };
}

const ALLOWED_ERR_CODES = new Set([
  "insufficient_free_ram_close_apps",
  "engine_not_installed",
  "pack_not_installed",
]);

export function recommendedSlots(probe: LocalRuntimeProbeResponse): LocalSelections {
  return { chat: probe.recommended.chat_model, embedding: probe.recommended.embed_model || "", vision: probe.recommended.vision_model || "" };
}

export function LocalModelAdvisorStep({ probe, hardware, refresh, onReady }: {
  probe: LocalRuntimeProbeResponse | null;
  hardware?: HardwareLocalRec;
  refresh: () => Promise<void>;
  onReady: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [selected, setSelected] = useState<LocalSelections>({ chat: "", embedding: "", vision: "" });
  const [busy, setBusy] = useState<"binding" | "pulling" | null>(null);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const [verified, setVerified] = useState("");
  const [llamaStatus, setLlamaStatus] = useState<LocalLlamaStatusResponse | null>(null);
  const [llamaBusy, setLlamaBusy] = useState<"installing" | "starting" | "stopping" | null>(null);
  const [llamaError, setLlamaError] = useState("");
  const active = useRef<AbortController | null>(null);
  const mountedRef = useRef(true);
  const current = probe?.recommended;

  const fetchLlamaStatus = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await requestJson<LocalLlamaStatusResponse>(
        apiUrl("/api/local-llama/status"),
        { signal },
      );
      if (mountedRef.current && data && typeof data === "object") {
        setLlamaStatus(data);
      }
    } catch {
      // Optional built-in supervisor panel degrades silently when mocked or unavailable.
    }
  }, []);

  useEffect(() => { if (probe) setSelected(recommendedSlots(probe)); }, [probe]);
  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();
    void fetchLlamaStatus(controller.signal);
    return () => {
      mountedRef.current = false;
      controller.abort();
      active.current?.abort();
    };
  }, [fetchLlamaStatus]);

  const models = probe?.runtimes.find(runtime => runtime.id === current?.runtime)?.models ?? [];
  const state = probe?.runtime_state;
  const selectedModel = models.find(model => model.name === selected.chat);
  const selectedVerified = selectedModel?.verified_16k === true;
  const lowContext = selectedModel?.low_context_warning ? selectedModel
    : selected.chat === current?.chat_model && current?.low_context_warning ? current : null;
  const pullRecommended = hardware?.recommended_model || "";
  const canDownload = probe?.runtimes.some(runtime => runtime.id === "ollama" && runtime.reachable) && hardware?.disk_sufficient === true;

  const llamaPacks = Array.isArray(llamaStatus?.packs) ? llamaStatus.packs : [];
  const supervisor = llamaStatus?.supervisor;
  const supervisorState = supervisor?.status;
  const llamaHw = llamaStatus?.hardware;
  const hwTier = typeof llamaHw?.tier === "number" ? llamaHw.tier : undefined;
  const recommendedPackId = llamaHw?.recommended_pack_id || "lucern-tutor-4b-v2-q4km";
  const targetPack =
    llamaPacks.find(pack => pack?.pack_id === recommendedPackId) ??
    llamaPacks.find(pack => pack?.asset_domain === "local_llm");
  const targetPackId = targetPack?.pack_id || recommendedPackId;
  const targetPackReady = targetPack?.runtime_state?.status === "ready";
  const isZh = i18n?.language?.startsWith("zh");
  const displayLang: "zh" | "en" = isZh ? "zh" : "en";
  const targetPackLabel =
    targetPack?.display_name?.[displayLang] ||
    targetPack?.display_name?.en ||
    targetPack?.display_name?.zh ||
    targetPackId;

  const mapLlamaError = useCallback((reason: unknown): string => {
    if (reason instanceof ApiError) {
      const code = reason.appError.code;
      if (code && ALLOWED_ERR_CODES.has(code)) {
        return t(`onboarding.localLlama.err.${code}`);
      }
      const detailMsg = reason.appError.message?.trim();
      if (detailMsg && !detailMsg.startsWith("http_") && detailMsg !== "Request failed") {
        return `${t("onboarding.localLlama.actionFailed")} (${detailMsg})`;
      }
    }
    return t("onboarding.localLlama.actionFailed");
  }, [t]);

  async function installBuiltinPack(packId: string) {
    if (llamaBusy !== null) return;
    setLlamaBusy("installing");
    setLlamaError("");
    try {
      const installed = await requestJson<LlamaPackEntry | null>(
        apiUrl(`/api/local-packs/${encodeURIComponent(packId)}/install`),
        { method: "POST" },
      );
      await fetchLlamaStatus();
      const errCode = installed?.runtime_state?.error_code;
      const errStatus = installed?.runtime_state?.status;
      if (mountedRef.current && (errCode || errStatus === "error" || errStatus === "corrupted")) {
        setLlamaError(
          errCode && ALLOWED_ERR_CODES.has(errCode)
            ? t(`onboarding.localLlama.err.${errCode}`)
            : errCode
              ? `${t("onboarding.localLlama.actionFailed")} (${errCode})`
              : t("onboarding.localLlama.actionFailed"),
        );
      }
    } catch (reason) {
      if (mountedRef.current) {
        setLlamaError(mapLlamaError(reason));
      }
    } finally {
      if (mountedRef.current) setLlamaBusy(null);
    }
  }

  async function startBuiltinLlama(packId: string) {
    if (llamaBusy !== null) return;
    setLlamaBusy("starting");
    setLlamaError("");
    try {
      await requestJson<unknown>(apiUrl("/api/local-llama/start"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pack_id: packId, activate_in_catalog: true }),
      });
      invalidateLLMOptionsCache();
      await fetchLlamaStatus();
      onReady();
    } catch (reason) {
      if (mountedRef.current) {
        setLlamaError(mapLlamaError(reason));
      }
    } finally {
      if (mountedRef.current) setLlamaBusy(null);
    }
  }

  async function stopBuiltinLlama() {
    if (llamaBusy !== null) return;
    setLlamaBusy("stopping");
    setLlamaError("");
    try {
      await requestJson<unknown>(apiUrl("/api/local-llama/stop"), { method: "POST" });
      await fetchLlamaStatus();
    } catch (reason) {
      if (mountedRef.current) {
        setLlamaError(mapLlamaError(reason));
      }
    } finally {
      if (mountedRef.current) setLlamaBusy(null);
    }
  }

  async function run(action: "binding" | "pulling") {
    if (active.current || (action === "binding" && (!probe || !selected.chat))) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(action); setError(""); setProgress(""); setVerified("");
    try {
      if (action === "binding" && probe) {
        await bindLocalModels(probe, selected, controller.signal);
        if (!controller.signal.aborted) onReady();
      } else {
        const result = await pullLocalModel(pullRecommended, controller.signal, (kind, data) => {
          if (controller.signal.aborted) return;
          if (kind === "verifying") setProgress(t("onboarding.checkingLocalContext"));
          if (kind === "progress") {
            const percent = data.total && typeof data.completed === "number" ? Math.min(100, Math.floor(100 * data.completed / data.total)) : null;
            setProgress(percent === null ? data.status || "" : t("onboarding.modelDownloadProgress", { percent }));
          }
        });
        if (controller.signal.aborted) return;
        if (result.activated) {
          invalidateLLMOptionsCache();
          if (result.verified_16k) setVerified(result.model || pullRecommended);
          onReady();
        } else await refresh();
      }
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? t(reason.message) : t("wizard.applyFailed"));
    } finally {
      if (!controller.signal.aborted || active.current === controller) { setBusy(null); setProgress(""); }
      active.current = null;
    }
  }

  const selectors = [
    ["chat", "r89.wizard.slotChat", "chat"],
    ["embedding", "r89.wizard.slotEmbed", "embed"],
    ["vision", "r89.wizard.slotVision", "vision"],
  ] as const;

  const knownSupStates = new Set(["stopped", "starting", "ready", "swapping", "stopping", "error"]);
  const supervisorStatusKey =
    supervisorState && knownSupStates.has(supervisorState)
      ? `onboarding.localLlama.status.${supervisorState}`
      : null;

  return <section data-testid="wizard-local-panel" className="grid gap-3">
    <h2 className="font-serif text-lg text-foreground">{t("wizard.localPageTitle")}</h2>

    <div data-testid="wizard-builtin-llama-card" className="grid gap-2.5 rounded-[12px] border border-border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium text-foreground">{t("onboarding.localLlama.title")}</span>
      </div>
      {hwTier !== undefined && hwTier >= 0 && hwTier <= 2 && (
        <p className="text-sm text-muted-foreground">{t(`onboarding.localLlama.tier${hwTier}Hint`)}</p>
      )}
      {hwTier !== 0 && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-2">
            {!targetPackReady && (
              <Button
                data-testid="wizard-llama-install-btn"
                variant="primary"
                size="md"
                className="min-h-[44px]"
                loading={llamaBusy === "installing"}
                disabled={llamaBusy !== null || busy !== null}
                onClick={() => void installBuiltinPack(targetPackId)}
              >
                {llamaBusy === "installing"
                  ? t("onboarding.localLlama.installingPack")
                  : t("onboarding.localLlama.installPack", { pack: targetPackLabel })}
              </Button>
            )}
            {supervisorState !== "ready" ? (
              <Button
                data-testid="wizard-llama-start-btn"
                variant={targetPackReady ? "primary" : "secondary"}
                size="md"
                className="min-h-[44px]"
                loading={llamaBusy === "starting"}
                disabled={!targetPackReady || llamaBusy !== null || busy !== null}
                onClick={() => void startBuiltinLlama(targetPackId)}
              >
                {t("onboarding.localLlama.startEngine")}
              </Button>
            ) : (
              <Button
                data-testid="wizard-llama-stop-btn"
                variant="secondary"
                size="md"
                className="min-h-[44px]"
                loading={llamaBusy === "stopping"}
                disabled={llamaBusy !== null || busy !== null}
                onClick={() => void stopBuiltinLlama()}
              >
                {t("onboarding.localLlama.stopEngine")}
              </Button>
            )}
          </div>
          {!targetPackReady && (
            <p className="text-xs text-[var(--muted-foreground)]">
              {t("onboarding.localLlama.downloadFirstHint", {
                defaultValue: "请先下载本地模型包，下载完成后即可一键启动引擎。",
              })}
            </p>
          )}
        </div>
      )}
      {llamaError && <InlineAlert tone="danger">{llamaError}</InlineAlert>}
    </div>

    {hardware && <p className="text-sm text-muted-foreground">{isZh ? hardware.summary_zh : hardware.summary_en}</p>}
    {state && <p role="status" className="text-sm text-muted-foreground">{t("onboarding.runtime." + state)}</p>}
    {state === "not_installed" && <a href="https://ollama.com/download" target="_blank" rel="noopener noreferrer"
      className="text-sm font-medium text-primary underline">{t("onboarding.zeroKey.downloadOllama")}</a>}
    {state === "installed_stopped" && <p className="text-sm">{t("onboarding.startOllama")}</p>}

    <div className="flex flex-wrap items-center gap-2">
      {current?.chat_model && (
        <Button data-testid="wizard-apply-local-btn" className="min-h-[44px]" disabled={busy !== null || !selected.chat}
          onClick={() => void run("binding")}>{t("r89.wizard.bindLocalBtn")}</Button>
      )}
      {pullRecommended && (state === "running_empty" || state === "running_ready") && (
        <Button className="min-h-[44px]" variant={current?.chat_model ? "secondary" : "primary"} disabled={!canDownload || busy !== null} onClick={() => void run("pulling")}>
          {t("onboarding.pullLocalModel", { model: pullRecommended })}</Button>
      )}
      <Button data-testid="wizard-probe-local-btn" variant="secondary" size="sm" className="min-h-[44px]" disabled={busy !== null}
        onClick={() => {
          void fetchLlamaStatus();
          void refresh().catch(() => setError(t("r89.wizard.localProbeError")));
        }}>{t("r89.wizard.probeLocalBtn")}</Button>
    </div>

    {pullRecommended && (state === "running_empty" || state === "running_ready") && hardware?.disk_sufficient === false && (
      <InlineAlert tone="warning">{t("onboarding.localDiskInsufficient")}</InlineAlert>
    )}
    {lowContext && !selectedVerified && <InlineAlert tone="warning" data-testid="wizard-local-low-ctx-warning">
      <p>{t("r89.wizard.lowCtxTitle", { ctx: lowContext.effective_num_ctx })}</p>
      <p>{t("r89.wizard.lowCtxDesc")}</p>
      {lowContext.ctx_upgrade_hint && <div className="flex flex-wrap items-center gap-2">
        <code>{lowContext.ctx_upgrade_hint}</code>
        <Button size="sm" variant="ghost" className="min-h-[44px]" data-testid="wizard-copy-ctx-btn"
          onClick={() => void navigator.clipboard?.writeText(lowContext.ctx_upgrade_hint).catch(() => {})}>{t("r89.wizard.copyCtxCmd")}</Button>
      </div>}
    </InlineAlert>}
    {selectedVerified || verified ? <InlineAlert tone="success" data-testid="local-16k-verified">{t("onboarding.verified16k")}</InlineAlert> : null}
    {busy === "pulling" && <div role="status">{progress}<Button size="sm" variant="ghost" className="min-h-[44px]" onClick={() => active.current?.abort()}>{t("Cancel")}</Button></div>}
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}

    <details
      data-testid="wizard-local-advanced-details"
      className="rounded-lg border border-border px-3.5 py-2.5"
    >
      <summary className="cursor-pointer text-[13px] font-medium text-muted-foreground hover:text-foreground">
        {t("onboarding.localAdvancedSummary", { defaultValue: "高级设置（硬件信息、模型分配与手动连接）" })}
      </summary>
      <div className="mt-3 grid gap-3 border-t border-border pt-3">
        {(hwTier !== undefined || llamaHw || supervisorStatusKey) && (
          <div className="grid gap-1 text-xs text-muted-foreground">
            {hwTier !== undefined && (
              <span className="w-fit rounded-md border border-border bg-muted px-2 py-0.5 font-medium text-foreground">
                {t("onboarding.localLlama.tierLabel", { tier: hwTier })}
              </span>
            )}
            {llamaHw && (
              <p>
                {t("onboarding.localLlama.hwSummary", {
                  ram: llamaHw.ram_gb ?? 0,
                  vram: llamaHw.vram_gb ?? 0,
                })}
              </p>
            )}
            {supervisorStatusKey && (
              <p role="status" className="font-medium text-foreground">
                {t(supervisorStatusKey, {
                  port: supervisor?.port ?? "",
                  ctx: supervisor?.active_ctx ?? "",
                })}
              </p>
            )}
          </div>
        )}
        {current?.chat_model && (
          <fieldset disabled={busy !== null} className="grid gap-2">
            {selectors.map(([slot, label, id]) => (
              <div key={slot}>
                <span className="mb-1 block text-xs text-muted-foreground">{t(label)}</span>
                <WarmSelect
                  value={selected[slot]}
                  onChange={(name) => setSelected((values) => ({ ...values, [slot]: name }))}
                  testId={"wizard-local-" + id + "-select"}
                  ariaLabel={t(label)}
                  options={[
                    ...(slot === "chat" ? [] : [{ value: "", label: t("r89.wizard.slotNone") }]),
                    ...models
                      .filter((model) => model.slots.includes(slot))
                      .map((model) => ({ value: model.name, label: model.name })),
                  ]}
                />
              </div>
            ))}
          </fieldset>
        )}
        <ManualLocalConnection onReady={onReady} />
      </div>
    </details>
  </section>;
}
