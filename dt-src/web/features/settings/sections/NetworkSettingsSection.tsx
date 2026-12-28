"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ModelNetworkOverview } from "@/components/settings/ModelNetworkEditor";
import NetworkGatewaySettings from "@/components/settings/NetworkGatewaySettings";
import { useGatewayCopy } from "@/components/settings/network-gateway-copy";
import { ChevronDown, Loader2, ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";

import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
  inputClass,
} from "@/components/settings/shared";
import { useSettings } from "@/features/settings/store/SettingsStore";
import {
  fetchNetworkSettings,
  saveNetworkSettings,
  type NetworkSettings,
  type NetworkSettingsPayload,
} from "@/features/settings/transport/network-settings-client";

function splitOrigins(value: string): string[] {
  return value
    .split(/[,;\n]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function splitWhitelistEntries(value: string): string[] {
  return value
    .split(/[,;\s]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function normalizeDraft(payload: NetworkSettingsPayload): NetworkSettings {
  return {
    backend_port: payload.settings.backend_port,
    frontend_port: payload.settings.frontend_port,
    public_api_base: payload.settings.public_api_base || "",
    cors_origins: payload.settings.cors_origins || [],
    ssrf_allow_proxy_fake_ip: Boolean(payload.settings.ssrf_allow_proxy_fake_ip),
    ssrf_lan_whitelist: payload.settings.ssrf_lan_whitelist || [],
  };
}

function DetailTile({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: string;
  tone?: "neutral" | "ok" | "warn";
}) {
  const dot =
    tone === "ok"
      ? "bg-success"
      : tone === "warn"
        ? "bg-warning"
        : "bg-[var(--border)]";
  return (
    <div className="rounded-xl border border-border/60 bg-[var(--card)] px-4 py-3">
      <div className="flex items-center gap-2 text-[11px] font-medium text-[var(--muted-foreground)]">
        <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
        {label}
      </div>
      <div
        className="mt-2 truncate text-[13px] font-medium text-[var(--foreground)]"
        title={value}
      >
        {value || "-"}
      </div>
    </div>
  );
}

export default function NetworkSettingsPage() {
  const { t } = useTranslation();
  const copy = useGatewayCopy();
  const { registerExtension, pendingExtensionPayload, draftRevision, saving, applying } =
    useSettings();
  const apiBasePlaceholder = "https://api.example.com";
  const corsPlaceholder = "https://learn.example.com\nhttp://10.0.0.5:3782";
  const lanWhitelistPlaceholder = "192.168.1.0/24\n10.0.0.5\n172.16.0.0/12";
  const [payload, setPayload] = useState<NetworkSettingsPayload | null>(null);
  const [draft, setDraft] = useState<NetworkSettings | null>(null);
  const [corsText, setCorsText] = useState("");
  const [lanWhitelistText, setLanWhitelistText] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const next = await fetchNetworkSettings(
          t("Failed to load network settings."),
        );
        if (cancelled) return;
        setPayload(next);
        const pending = pendingExtensionPayload("network") as
          NetworkSettings | undefined;
        const resolved = pending ?? normalizeDraft(next);
        setDraft(resolved);
        setCorsText((resolved.cors_origins || []).join("\n"));
        setLanWhitelistText((resolved.ssrf_lan_whitelist || []).join("\n"));
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [draftRevision, pendingExtensionPayload, t]);

  const dirty = useMemo(() => {
    if (!payload || !draft) return false;
    const current = normalizeDraft(payload);
    return (
      current.backend_port !== draft.backend_port ||
      current.frontend_port !== draft.frontend_port ||
      current.public_api_base !== draft.public_api_base ||
      current.ssrf_allow_proxy_fake_ip !== draft.ssrf_allow_proxy_fake_ip ||
      JSON.stringify(current.cors_origins) !==
        JSON.stringify(splitOrigins(corsText)) ||
      JSON.stringify(current.ssrf_lan_whitelist) !==
        JSON.stringify(splitWhitelistEntries(lanWhitelistText))
    );
  }, [corsText, draft, lanWhitelistText, payload]);

  // The existing PUT covers the whole network form, including advanced server
  // settings. The local and global actions share a single in-flight request.
  const [networkSaving, setNetworkSaving] = useState(false);
  const [applied, setApplied] = useState(false);
  const inFlight = useRef<Promise<void> | null>(null);
  const locked = networkSaving || saving || applying;
  useEffect(() => { if (dirty) setApplied(false); }, [dirty]);
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const corsRef = useRef(corsText);
  corsRef.current = corsText;
  const lanWhitelistRef = useRef(lanWhitelistText);
  lanWhitelistRef.current = lanWhitelistText;
  const persistNetwork = useCallback(async () => {
    const current = draftRef.current;
    if (!current) return;
    setError(null);
    try {
      const next = await saveNetworkSettings(
        {
          ...current,
          cors_origins: splitOrigins(corsRef.current),
          ssrf_allow_proxy_fake_ip: Boolean(current.ssrf_allow_proxy_fake_ip),
          ssrf_lan_whitelist: splitWhitelistEntries(lanWhitelistRef.current),
        },
        t("Failed to save network settings."),
      );
      setPayload(next);
      const normalized = normalizeDraft(next);
      setApplied(true);
      setDraft(normalized);
      setCorsText((normalized.cors_origins || []).join("\n"));
      setLanWhitelistText((normalized.ssrf_lan_whitelist || []).join("\n"));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      throw err;
    }
  }, [t]);

  const save = useCallback(() => {
    if (inFlight.current) return inFlight.current;
    setNetworkSaving(true);
    const job = persistNetwork().finally(() => {
      setNetworkSaving(false);
      inFlight.current = null;
    });
    inFlight.current = job;
    return job;
  }, [persistNetwork]);

  useEffect(() => {
    registerExtension("network", {
      dirty,
      save,
      payload: draft
        ? {
            ...draft,
            cors_origins: splitOrigins(corsText),
            ssrf_lan_whitelist: splitWhitelistEntries(lanWhitelistText),
          }
        : null,
    });
    return () => registerExtension("network", null);
  }, [dirty, draft, corsText, lanWhitelistText, save, registerExtension]);

  return (
    <div data-tour="tour-network">
      <SettingsPageHeader
        title={copy('Network connections')}
        description={copy('Connection overview')}
      />

      <NetworkGatewaySettings />
      <ModelNetworkOverview />

      <section
        aria-labelledby="network-ssrf-guard-heading"
        className="mt-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-5 py-5"
      >
        <div className="mb-4">
          <h2
            id="network-ssrf-guard-heading"
            className="text-sm font-semibold text-[var(--foreground)]"
          >
            {t("networkSsrf.sectionTitle")}
          </h2>
          <p className="mt-1 max-w-prose text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t("networkSsrf.sectionDescription")}
          </p>
        </div>

        {loading && (
          <div className="flex items-center gap-2 text-[13px] text-[var(--muted-foreground)]">
            <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
            {t("Loading network settings...")}
          </div>
        )}

        {!loading && error && (
          <div className="mb-4 rounded-xl border border-[color-mix(in_srgb,var(--destructive)_30%,transparent)] bg-[color-mix(in_srgb,var(--destructive)_10%,transparent)] px-4 py-3 text-[13px] text-[var(--destructive)]">
            {error}
          </div>
        )}

        {!loading && draft && (
          <fieldset className="min-w-0 space-y-4" disabled={locked}>
            <SettingRow
              title={t("networkSsrf.fakeIpTitle")}
              description={t("networkSsrf.fakeIpDescription")}
              control={
                <label className="inline-flex cursor-pointer items-center gap-2.5">
                  <input
                    type="checkbox"
                    role="switch"
                    aria-label={t("networkSsrf.fakeIpTitle")}
                    checked={draft.ssrf_allow_proxy_fake_ip}
                    onChange={(event) =>
                      setDraft((current) =>
                        current
                          ? {
                              ...current,
                              ssrf_allow_proxy_fake_ip: event.target.checked,
                            }
                          : current,
                      )
                    }
                    className="h-4 w-4 accent-[var(--primary)]"
                  />
                  <span className="text-[12.5px] font-medium text-[var(--foreground)]">
                    {draft.ssrf_allow_proxy_fake_ip
                      ? t("networkSsrf.enabled")
                      : t("networkSsrf.disabled")}
                  </span>
                </label>
              }
            />

            <div className="border-t border-border/60 pt-4">
              <label
                htmlFor="network-ssrf-lan-whitelist"
                className="block text-[13px] font-medium text-[var(--foreground)]"
              >
                {t("networkSsrf.lanWhitelistTitle")}
              </label>
              <p className="mt-1 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
                {t("networkSsrf.lanWhitelistDescription")}
              </p>
              <textarea
                id="network-ssrf-lan-whitelist"
                className={`${inputClass} mt-2.5 min-h-24 resize-y font-mono text-[12.5px] leading-relaxed`}
                placeholder={lanWhitelistPlaceholder}
                value={lanWhitelistText}
                onChange={(event) => setLanWhitelistText(event.target.value)}
              />
              <p className="mt-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
                {t("networkSsrf.lanWhitelistHint")}
              </p>
            </div>

            <div className="flex items-start gap-2.5 rounded-xl border border-[var(--dt-color-warn,var(--border))] bg-[color-mix(in_srgb,var(--dt-color-warn,var(--muted))_12%,transparent)] px-4 py-3 text-xs leading-relaxed text-[var(--foreground)]">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[var(--dt-color-warn,var(--primary))]" aria-hidden="true" />
              <span>{t("networkSsrf.metadataHardBlockNotice")}</span>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-3">
              <span role="status" className="text-xs text-muted-foreground">
                {applied && !dirty ? t("Saved") : null}
              </span>
              <Button type="button" variant="secondary" disabled={!dirty || locked}
                data-testid="network-apply" loading={networkSaving}
                onClick={() => void save().catch(() => { /* persistent error above */ })}>
                {t("networkSsrf.apply")}
              </Button>
            </div>
          </fieldset>
        )}
      </section>

      <details className="group mt-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-5 py-4">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 py-1 text-sm font-semibold text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
          <span>{copy('Advanced server settings')}</span>
          <ChevronDown size={16} className="shrink-0 text-[var(--muted-foreground)] transition-transform group-open:rotate-180" />
        </summary>
        <fieldset className="mt-4 min-w-0 border-t border-border/60 pt-4" disabled={locked}>
          <p className="mb-3 max-w-prose text-sm leading-6 text-[var(--muted-foreground)]">{copy('Advanced server explanation')}</p>
          <p className="mb-6 text-[12px] text-[var(--muted-foreground)]">
            {t("Network changes take effect after restart.")}
          </p>

      {loading && (
        <div className="flex items-center gap-2 text-[13px] text-[var(--muted-foreground)]">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("Loading network settings...")}
        </div>
      )}

      {!loading && error && (
        <div className="rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-[13px] text-destructive">
          {error}
        </div>
      )}

      {!loading && payload && draft && (
        <>
          <div className="mb-7 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
            <DetailTile
              label={t("Browser API")}
              value={payload.effective.browser_api_base}
              tone="ok"
            />
            <DetailTile
              label={t("CORS mode")}
              value={
                payload.effective.cors_mode === "permissive"
                  ? t("Permissive until auth is enabled")
                  : t("Explicit origins required")
              }
              tone={
                payload.effective.cors_mode === "permissive" ? "ok" : "warn"
              }
            />
            <DetailTile
              label={t("Auth cookie")}
              value={`${payload.auth.cookie_samesite}${
                payload.auth.cookie_secure ? " + Secure" : ""
              }`}
              tone={
                !payload.auth.enabled || payload.auth.cross_site_cookie_ready
                  ? "ok"
                  : "warn"
              }
            />
            <DetailTile
              label={t("Restart")}
              value={t("Required after save")}
              tone="warn"
            />
          </div>

          <SettingSection
            title={t("Runtime ports")}
            description={t(
              "These ports are read during startup. Docker port mappings must match the container-side values.",
            )}
          >
            <SettingRow
              title={t("Backend port")}
              description={t("FastAPI listens on this port.")}
              control={
                <input
                  className={`${inputClass} w-28`}
                  type="number"
                  min={1}
                  max={65535}
                  value={draft.backend_port}
                  onChange={(event) =>
                    setDraft((current) =>
                      current
                        ? {
                            ...current,
                            backend_port: Number(event.target.value),
                          }
                        : current,
                    )
                  }
                />
              }
            />
            <SettingRow
              title={t("Frontend port")}
              description={t("Next.js serves the Web UI on this port.")}
              control={
                <input
                  className={`${inputClass} w-28`}
                  type="number"
                  min={1}
                  max={65535}
                  value={draft.frontend_port}
                  onChange={(event) =>
                    setDraft((current) =>
                      current
                        ? {
                            ...current,
                            frontend_port: Number(event.target.value),
                          }
                        : current,
                    )
                  }
                />
              }
            />
          </SettingSection>

          <SettingSection
            title={t("Browser API base")}
            description={t(
              "Set this when the browser cannot reach the backend through localhost, such as remote Docker or a reverse proxy.",
            )}
          >
            <SettingRow
              title={t("Public API base")}
              description={t(
                "Leave blank for local Docker. Use the externally reachable backend URL, including any proxy path.",
              )}
              control={
                <input
                  className={`${inputClass} w-[360px] max-w-[48vw]`}
                  placeholder={apiBasePlaceholder}
                  value={draft.public_api_base}
                  onChange={(event) =>
                    setDraft((current) =>
                      current
                        ? { ...current, public_api_base: event.target.value }
                        : current,
                    )
                  }
                />
              }
            />
          </SettingSection>

          <SettingSection
            title={t("CORS origins")}
            description={t(
              "Only required for authenticated cross-origin deployments. Use frontend origins, not API URLs.",
            )}
          >
            <div className="py-4">
              <textarea
                className={`${inputClass} min-h-28 resize-y font-mono text-[12.5px] leading-relaxed`}
                placeholder={corsPlaceholder}
                value={corsText}
                onChange={(event) => setCorsText(event.target.value)}
              />
              <p className="mt-2 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
                {t(
                  "Comma, semicolon, and newline separators are accepted. Bare host:port values are stored as http://host:port.",
                )}
              </p>
            </div>
          </SettingSection>

          {payload.auth.enabled && !payload.auth.cookie_secure && (
            <div className="rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-[12.5px] leading-relaxed text-warning-foreground">
              {t(
                "Auth is enabled but secure cookies are off. Cross-site HTTPS deployments should set auth.cookie_secure=true and restart so SameSite=None cookies work in modern browsers.",
              )}
            </div>
          )}
        </>
      )}
        </fieldset>
      </details>
    </div>
  );
}
