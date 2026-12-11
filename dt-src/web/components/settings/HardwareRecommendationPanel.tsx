"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { requestJson } from "@/shared/api/client";
import { selectClass, selectOptionClass, subPanelClass } from "./shared";
import {
  officialModelUrl, validateHardwareReport,
  type HardwareProfile, type HardwareReport,
} from "@/features/settings/hardware-report";

type Preference = "balanced" | "speed" | "quality";
const buttonClass = "min-h-10 rounded-lg border border-[var(--border)] px-4 py-2 text-sm font-medium text-[var(--foreground)] hover:bg-[var(--muted)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:cursor-wait disabled:opacity-60";

export function HardwareRecommendationPanel() {
  const { t, i18n } = useTranslation();
  const [report, setReport] = useState<HardwareReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [preference, setPreference] = useState<Preference>("balanced");
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);

  async function detect(nextPreference = preference, refresh = true) {
    controller.current?.abort();
    const active = new AbortController();
    controller.current = active;
    setLoading(true); setFailed(false);
    try {
      const result = await requestJson<unknown>(
        `/api/system/model-recommendations?refresh=${refresh}&preference=${nextPreference}`,
        { signal: active.signal, skipAuthRedirect: true },
      );
      if (!active.signal.aborted) setReport(validateHardwareReport(result));
    } catch {
      if (!active.signal.aborted) setFailed(true);
    } finally {
      if (!active.signal.aborted) setLoading(false);
    }
  }

  const formatMemory = (bytes: number | null | undefined) => typeof bytes === "number"
    ? `${new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 }).format(bytes / 1024 ** 3)} GiB`
    : t("Not detected");
  const issueText = (code: string) => {
    if (code.includes("available_ram_insufficient")) return t("Close other memory-heavy tasks before testing this model.");
    if (code.includes("available_vram_insufficient")) return t("Free GPU memory before testing; avoid running OCR at the same time.");
    if (code.includes("disk_space_insufficient")) return t("More free storage is needed for model files and indexes.");
    if (code.includes("on_battery")) return t("Battery power detected. A lighter model can reduce power use.");
    if (code.includes("boundary") || code.includes("tolerance")) return t("Capacity is near a tier boundary; confirm it with a local test.");
    if (code.includes("below_local_minimum")) return t("Local model capacity is below the minimum tier. Keyword search and cloud models remain options.");
    if (code.includes("capacity_and_runtime") || code.includes("current_resources")) return t("Current free resources limit the models available for testing.");
    if (code.includes("unknown") || code.includes("unavailable")) return t("Some hardware or available-resource information could not be detected.");
    return null;
  };

  function profileCard(profile: HardwareProfile, primary: boolean) {
    const issues = [...new Set(profile.reasons.map(issueText).filter(Boolean))];
    const url = officialModelUrl(profile.embedding.source);
    return (
      <article key={profile.profile_id} className={`${subPanelClass} min-w-0 p-4`}>
        <p className="text-xs text-[var(--muted-foreground)]">
          {primary ? t("Recommended for local testing") : t("Alternative for local testing")} · {profile.tier} · {profile.backend.toUpperCase()}
        </p>
        <h4 className="mt-2 break-words text-sm font-semibold">{profile.embedding.model}</h4>
        <p className="mt-1 break-words text-sm text-[var(--muted-foreground)]">
          {t("Reranking")}: {profile.reranker?.model ?? t("Off")}
        </p>
        <p className="mt-2 text-xs text-[var(--muted-foreground)]">
          {t("{{count}} dimensions", { count: profile.embedding.dimensions })} · {t("Input limit: {{count}} tokens", { count: profile.embedding.max_input_tokens })}
        </p>
        <p className="mt-2 text-sm">
          {profile.readiness === "insufficient_resources" ? t("Not enough free resources now")
            : profile.readiness === "resources_unknown" ? t("Available resources need confirmation")
              : t("Needs a local performance and quality test")}
        </p>
        {issues.map((issue) => <p key={issue} className="mt-2 text-sm text-[var(--muted-foreground)]">{issue}</p>)}
        {url ? <a href={url} target="_blank" rel="noopener noreferrer" className="mt-3 inline-block text-sm text-[var(--primary)] underline underline-offset-4">{t("Official model details")}</a> : null}
      </article>
    );
  }

  const warnings = report ? [...new Set(report.warnings.map(({ code }) => issueText(code)).filter(Boolean))] : [];
  return (
    <section aria-labelledby="hardware-recommendation-title" className="mb-6 rounded-2xl border border-border/75 bg-card/75 p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <h3 id="hardware-recommendation-title" className="text-base font-semibold">{t("Models for this device")}</h3>
          <p className="mt-1 text-sm text-[var(--muted-foreground)]">{t("Check the computer running DeepTutor to find model candidates. Your current models and learning data stay unchanged.")}</p>
        </div>
        <button type="button" className={buttonClass} onClick={() => void detect()} disabled={loading}>
          {loading ? t("Detecting hardware…") : report ? t("Refresh detection") : t("Detect hardware and recommend")}
        </button>
      </div>
      <p role="status" className="mt-3 text-sm text-[var(--muted-foreground)]">
        {loading ? t("Reading device information locally. This may take a few seconds.") : t("Detection does not upload documents, download models, or change API spending preferences.")}
      </p>
      {failed ? <p role="alert" className="mt-3 text-sm text-[var(--destructive)]">{t("Hardware detection failed. Check your connection and sign-in, then retry. Any result below is from the previous detection.")}</p> : null}
      {report ? <div className="mt-4 space-y-4" aria-busy={loading}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="font-medium">{t("Capacity tier")}: {report.capacity.highest_tier ?? t("Not determined")}</p>
            <p className="mt-1 text-xs text-[var(--muted-foreground)]">{t("Detected at {{time}}", { time: new Date(report.observed_at).toLocaleString(i18n.language) })}</p>
          </div>
          <label className="block w-full text-sm sm:w-56">
            <span className="mb-1 block">{t("Recommendation preference")}</span>
            <select className={selectClass} value={preference} disabled={loading} onChange={(event) => {
              const next = event.target.value as Preference; setPreference(next); void detect(next, false);
            }}>
              <option value="balanced" className={selectOptionClass}>{t("Balanced")}</option>
              <option value="speed" className={selectOptionClass}>{t("Prefer lower resource use")}</option>
              <option value="quality" className={selectOptionClass}>{t("Explore higher-capacity models")}</option>
            </select>
          </label>
        </div>
        <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
          <div><dt className="text-[var(--muted-foreground)]">{t("Processor")}</dt><dd className="break-words">{report.hardware.cpu.name ?? t("Not detected")}</dd></div>
          <div><dt className="text-[var(--muted-foreground)]">{t("Memory / currently available")}</dt><dd>{formatMemory(report.hardware.memory.installed_bytes ?? report.hardware.memory.total_bytes)} / {formatMemory(report.hardware.memory.available_bytes)}</dd></div>
          {report.hardware.gpus.map((gpu, index) => <div key={`${gpu.name}-${index}`}><dt className="text-[var(--muted-foreground)]">{gpu.name ?? t("Graphics device")}</dt><dd>{gpu.memory_kind === "dedicated" ? t("Dedicated GPU memory / available") : t("GPU memory type not confirmed")}: {formatMemory(gpu.total_bytes)} / {formatMemory(gpu.available_bytes)}</dd></div>)}
          <div><dt className="text-[var(--muted-foreground)]">{t("Available storage")}</dt><dd>{formatMemory(report.hardware.disk.available_bytes)}</dd></div>
        </dl>
        {report.current_configuration?.embedding?.model ? <div className="space-y-1 break-words text-sm">
          <p>{t("Current embedding model")}: <strong>{report.current_configuration.embedding.model}</strong></p>
          <p className="text-[var(--muted-foreground)]">{t("Current configuration: {{dimensions}} dimensions · batch {{batch}}", {
            dimensions: report.current_configuration.embedding.dimensions ?? t("Not detected"),
            batch: report.current_configuration.embedding.batch_size ?? t("Not detected"),
          })}</p>
        </div> : <p className="text-sm text-[var(--muted-foreground)]">{t("Current model configuration could not be read. Your saved configuration is unchanged.")}</p>}
        {warnings.length ? <div className="space-y-1 border-l-2 border-[var(--warning)] pl-3 text-sm">{warnings.map((warning) => <p key={warning}>{warning}</p>)}</div> : null}
        {report.recommended ? profileCard(report.recommended, true) : <p className={subPanelClass + " p-4 text-sm"}>{t("No model candidate fits the detected free resources. Keep the current configuration and retry after freeing resources.")}</p>}
        {report.alternatives.length ? <details><summary className="cursor-pointer text-sm font-medium">{t("Compare alternatives")}</summary><div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-2">{report.alternatives.map((profile) => profileCard(profile, false))}</div></details> : null}
        <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">{t("These are capacity-based candidates, not measured quality rankings. Download size and local performance still need verification. Switching embedding models requires a compatible, separately validated index.")}</p>
      </div> : null}
    </section>
  );
}
