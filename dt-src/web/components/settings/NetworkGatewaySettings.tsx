"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import QuietLoading from "@/components/common/QuietLoading";
import { apiFetch, apiUrl } from "@/lib/api";
import { useGatewayCopy } from "./network-gateway-copy";
import { registryButton, registryPrimary } from "./RegistryControls";
import { inputClass } from "./shared";

const modes = {
  inherit: "Keep existing connection",
  direct: "Direct connection",
  local_proxy: "Local proxy mode",
  smart_domestic_direct: "Smart domestic direct",
} as const;
type Mode = keyof typeof modes;
type Gateway = { revision: string; mode: Mode; local_proxy_url: string };
type ProxyCandidate = { proxy_url: string; application?: string };

export default function NetworkGatewaySettings() {
  const copy = useGatewayCopy();
  const [saved, setSaved] = useState<Gateway | null>(null);
  const [mode, setMode] = useState<Mode>("inherit");
  const [address, setAddress] = useState("");
  const [choices, setChoices] = useState<ProxyCandidate[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const active = useRef<AbortController | null>(null);
  const sync = useCallback((state: Gateway) => {
    setSaved(state);
    setMode(state.mode);
    setAddress(state.local_proxy_url || "");
  }, []);

  const load = useCallback(async () => {
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(apiUrl("/api/settings/network/gateway"), { signal: request.signal });
      if (!response.ok) throw new Error();
      const state = await response.json();
      if (!request.signal.aborted) sync(state);
    } catch {
      if (!request.signal.aborted) setError("Setup request failed");
    } finally {
      if (!request.signal.aborted) setBusy(false);
    }
  }, [sync]);

  useEffect(() => {
    void load();
    return () => active.current?.abort();
  }, [load]);

  async function update(scan: boolean) {
    if (!saved || busy) return;
    const request = new AbortController();
    active.current = request;
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const response = scan
        ? await apiFetch(apiUrl("/api/settings/network/local-proxies"), {
            method: "POST",
            signal: request.signal,
          })
        : await apiFetch(apiUrl("/api/settings/network/gateway"), {
            method: "PUT",
            signal: request.signal,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              revision: saved.revision,
              mode,
              onboarding: "done",
              ...(mode === "local_proxy" || mode === "smart_domestic_direct"
                ? { local_proxy_url: address.trim() }
                : {}),
              smart_domestic_direct: mode === "smart_domestic_direct",
            }),
          });
      const result = await response.json();
      if (request.signal.aborted) return;
      if (!response.ok) {
        setError(typeof result.detail === "string" ? result.detail : "Setup request failed");
      } else if (scan) {
        const candidates = Array.isArray(result.candidates) ? result.candidates : [];
        setChoices(candidates);
        if (candidates.length === 0) setNotice("No local proxy found");
      } else {
        sync(result);
        setNotice("Change saved");
      }
    } catch {
      if (!request.signal.aborted) setError("Setup request failed");
    } finally {
      if (!request.signal.aborted) setBusy(false);
    }
  }

  return (
    <section
      id="integrated-connection"
      aria-label={copy("Integrated connection")}
      data-network-gateway
      className="mb-8 space-y-4 border-b border-border pb-6"
    >
      {!saved && busy ? <QuietLoading /> : null}
      {saved ? (
        <>
          <p>
            {copy("Current connection")} · <strong>{copy(modes[saved.mode])}</strong>
          </p>
          <fieldset disabled={busy} className="space-y-3">
            <legend className="pb-2 font-medium">{copy("Choose connection")}</legend>
            {Object.entries(modes).map(([value, label]) => (
              <label key={value} className="flex min-h-10 items-center gap-2">
                <input
                  type="radio"
                  name="gateway-mode"
                  checked={mode === value}
                  onChange={() => {
                    setMode(value as Mode);
                    setChoices([]);
                    setError("");
                    setNotice("");
                  }}
                />
                {copy(label)}
              </label>
            ))}
            {mode === "smart_domestic_direct" ? (
              <p className="text-sm text-muted-foreground">{copy("Smart domestic direct help")}</p>
            ) : null}
            {mode === "local_proxy" || mode === "smart_domestic_direct" ? (
              <>
                <label className="block text-sm">
                  {copy("Local proxy address")}
                  <input
                    className={inputClass}
                    type="url"
                    value={address}
                    placeholder="http://127.0.0.1:7897"
                    onChange={(event) => setAddress(event.target.value)}
                  />
                </label>
                <button type="button" className={registryButton} onClick={() => void update(true)}>
                  {copy("Scan local proxy")}
                </button>
                {choices.map((candidate) => (
                  <button
                    type="button"
                    className={registryButton}
                    key={candidate.proxy_url}
                    onClick={() => {
                      setAddress(candidate.proxy_url);
                      setChoices([]);
                    }}
                  >
                    {candidate.application} {candidate.proxy_url}
                  </button>
                ))}
              </>
            ) : null}
            <button
              type="button"
              className={registryPrimary}
              disabled={mode === "local_proxy" && !address.trim()}
              onClick={() => void update(false)}
            >
              {copy("Use selected connection")}
            </button>
          </fieldset>
        </>
      ) : null}
      {error ? (
        <div role="alert">
          {copy(error)}{" "}
          <button disabled={busy} onClick={() => void load()}>
            {copy("Reload settings")}
          </button>
        </div>
      ) : null}
      {notice ? <p role="status">{copy(notice)}</p> : null}
    </section>
  );
}
