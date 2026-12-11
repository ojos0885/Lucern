"use client";

import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiFetch, apiUrl } from "@/lib/api";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";
import { Button, Field, InlineAlert } from "@/shared/ui";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import { classifyProviderProbe } from "./provider-presets";
import { MANUAL_LOCAL_PRESETS, normalizeManualLocalUrl, type ManualLocalPresetId } from "./local-runtime";

const inputStyle = "w-full rounded-lg border border-border bg-background px-3 py-2 text-foreground focus-visible:outline-2 focus-visible:outline-ring forced-colors:outline-[Highlight]";
const nonChat = /(?:embed|bge-|e5-|rerank|nomic-embed)/i;

export function ManualLocalConnection({ onReady }: { onReady: () => void }) {
  const { t } = useTranslation();
  const [id, select] = useState<ManualLocalPresetId>("ollama");
  const preset = MANUAL_LOCAL_PRESETS.find(p => p.id === id)!;
  const [url, setUrl] = useState(preset.baseUrl);
  const [token, setToken] = useState("");
  const [model, setModel] = useState("");
  const [available, setAvailable] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [unverified, setUnverified] = useState(false);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  function changePreset(value: string) {
    const next = MANUAL_LOCAL_PRESETS.find(p => p.id === value);
    if (!next) return;
    select(next.id); setUrl(next.baseUrl); setModel(""); setAvailable([]); setMessage(""); setToken(""); setUnverified(false);
  }
  async function request(action: "list" | "save", skipProbe = false) {
    if (busyRef.current) return;
    setMessage(""); setUnverified(false);
    const base = normalizeManualLocalUrl(url, id);
    const binding = id === "ollama" || /:11434\b/.test(base) ? "ollama" : "openai";
    const profile = { binding, base_url: base, api_key: token.trim() || preset.defaultKey };
    const post = (path: string, body: object) => apiFetch(apiUrl("/api/settings/" + path), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    setUrl(base); busyRef.current = true; setBusy(true);
    try {
      if (action === "list") {
        const response = await post("fetch-models", { service: "llm", ...profile });
        if (!response.ok) throw new Error(t("wizard.localManualFetchFailed"));
        const result: { models?: Array<string | { id?: string; name?: string; model?: string }> } = await response.json();
        const names = [...new Set((result.models || []).map(item => typeof item === "string" ? item : item.id || item.name || item.model || "").filter(name => name && !nonChat.test(name)))];
        setAvailable(names);
        if (!names.includes(model)) setModel(names[0] ?? "");
        setMessage(names.length ? t("wizard.localManualFetchSuccess", {count: names.length}) : t("wizard.localManualFetchEmpty"));
        return;
      }
      if (!model.trim() || nonChat.test(model)) return;
      if (!skipProbe) {
        const response = await post("test-provider", {service: "llm", ...profile});
        const verdict = classifyProviderProbe(response.ok, await response.json().catch(() => ({})), t, t("wizard.localManualProbeFailed"));
        if (verdict.outcome === "unavailable") setUnverified(true);
        if (verdict.outcome === "error" || verdict.outcome === "unavailable") { setMessage(verdict.message); return; }
      }
      const name = model.trim();
      const response = await post("apply/provider", {
        service: "llm", activate: true, active_model_id: "wizard-local-manual-chat",
        profile: { ...profile, id: "wizard-local-" + id, name: preset.label, provider: binding, api_version: "",
          models: [{ id: "wizard-local-manual-chat", name, model: name }] },
      });
      if (!response.ok) throw new Error(t("wizard.applyFailed"));
      invalidateLLMOptionsCache(); onReady();
    } catch (error) { setMessage(error instanceof Error ? error.message : t("wizard.applyFailed")); }
    finally { busyRef.current = false; setBusy(false); }
  }
  return (
    <details data-testid="wizard-local-manual-box" className="rounded-xl border border-border p-3">
      <summary className="cursor-pointer font-medium">{t("wizard.localManualTitle")}</summary>
      <fieldset disabled={busy} className="mt-3 grid gap-3">
        <WarmSelect value={id} onChange={changePreset} ariaLabel={t("r89.wizard.tabLocal")}
          testId="wizard-local-manual-preset" options={MANUAL_LOCAL_PRESETS.map(item => ({ value: item.id, label: item.label }))} />
        <Field label={t("wizard.localManualUrlLabel")}><input data-testid="wizard-local-manual-url" className={inputStyle}
          value={url} onChange={event => { setUrl(event.target.value); setAvailable([]); setUnverified(false); }} /></Field>
        <Field label={t("wizard.localManualKeyLabel")}><input className={inputStyle} autoComplete="off" type="password"
          value={token} onChange={event => { setToken(event.target.value); setUnverified(false); }} /></Field>
        <Button data-testid="wizard-local-fetch-models-btn" variant="secondary" onClick={() => void request("list")}>{t("wizard.localManualFetchBtn")}</Button>
        {available.length > 0 && <WarmSelect value={model} options={available.map(name => ({value: name, label: name}))}
          ariaLabel={t("r89.wizard.slotChat")} onChange={setModel} />}
        <Field label={t("wizard.localManualModelLabel")}><input data-testid="wizard-local-manual-model" className={inputStyle}
          value={model} onChange={event => { setModel(event.target.value); setUnverified(false); }} placeholder={preset.placeholderModel} /></Field>
        <Button data-testid="wizard-local-manual-apply-btn" disabled={!model.trim() || nonChat.test(model)}
          onClick={() => void request("save")}>{t("r89.wizard.bindLocalBtn")}</Button>
        {message && <InlineAlert>{message}</InlineAlert>}
        {unverified && <Button variant="secondary" onClick={() => void request("save", true)}>{t("wizard.saveAnyway")}</Button>}
      </fieldset>
    </details>
  );
}
