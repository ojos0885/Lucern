"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import QuietLoading from "@/components/common/QuietLoading";
import {
  fetchGateway,
  saveGateway,
  scanLocalProxies,
  type Gateway,
  type ProxyCandidate,
} from "@/features/settings/transport/network-settings-client";
import { useGatewayCopy } from "./network-gateway-copy";
import { registryButton, registryPrimary } from "./RegistryControls";
import { inputClass } from "./shared";

const modes = {
  inherit: "Keep existing connection",
  direct: "Direct connection",
  local_proxy: "Local proxy mode",
  smart_domestic_direct: "Smart domestic direct",
} as const satisfies Record<Gateway["mode"], string>;
type Mode = keyof typeof modes;
const proxyExample = "http://127.0.0.1:7897";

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
      const state = await fetchGateway(request.signal);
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

  const usesAddress = mode === "local_proxy" || mode === "smart_domestic_direct";
  const changed = saved && (
    mode !== saved.mode ||
    (usesAddress && address.trim() !== (saved.local_proxy_url || "").trim())
  );

  function editAddress(value: string) {
    setAddress(value);
    setNotice("");
    setError("");
  }

  async function update(scan: boolean) {
    if (!saved || busy) return;
    const request = new AbortController();
    active.current = request;
    setError("");
    setNotice("");
    setBusy(true);
    try {
      if (scan) {
        const candidates = await scanLocalProxies(request.signal);
        if (request.signal.aborted) return;
        setChoices(candidates);
        if (candidates.length === 0) setNotice("No local proxy found");
      } else {
        const result = await saveGateway({
          revision: saved.revision,
          mode,
          onboarding: "done",
          ...(usesAddress ? { local_proxy_url: address.trim() } : {}),
          smart_domestic_direct: mode === "smart_domestic_direct",
        }, request.signal);
        if (request.signal.aborted) return;
        sync(result);
        setChoices([]);
        setNotice("Change saved");
      }
    } catch (error) {
      if (!request.signal.aborted) {
        setError(error instanceof Error ? error.message : "Setup request failed");
      }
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
            {usesAddress ? (
              <>
                <label className="block text-sm">
                  {copy("Local proxy address")}
                  <input
                    className={inputClass}
                    type="url"
                    value={address}
                    placeholder={proxyExample}
                    onChange={(event) => editAddress(event.target.value)}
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
                      editAddress(candidate.proxy_url);
                      setChoices([]);
                    }}
                  >
                    {candidate.application} {candidate.proxy_url}
                  </button>
                ))}
              </>
            ) : null}
            {changed || saved.needs_setup ? (
              <button
                type="button"
                className={registryPrimary}
                disabled={mode === "local_proxy" && !address.trim()}
                onClick={() => void update(false)}
              >
                {copy(changed ? "Use selected connection" : "Confirm current connection")}
              </button>
            ) : null}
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
