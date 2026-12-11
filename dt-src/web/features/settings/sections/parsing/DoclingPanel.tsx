"use client";

import { useState } from "react";
import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SettingRow, SettingSection, inputClass } from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { apiFetch, apiUrl } from "@/lib/api";
import { type Readiness } from "./engine-options";
import { ReadinessNotice } from "./ParsingReadiness";
import { NotInstalledSection, ModelDownloadRow } from "./ParsingJobs";

const DOCLING_MODES = ["local", "remote"] as const;

const DEFAULT_DOCLING_URL = "http://localhost:5001";

const TOKEN_MASK = "••••••••••••";

export function DoclingPanel({
  slice,
  readiness,
  available,
  busy,
  tokenSet,
  onInstalled,
  onSave,
}: {
  slice: Record<string, unknown>;
  readiness?: Readiness;
  available: boolean;
  busy: boolean;
  tokenSet: boolean;
  onInstalled: () => Promise<boolean>;
  onSave: (patch: Record<string, unknown>) => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const mode = slice.mode === "remote" ? "remote" : slice.mode === "local" ? "local" : "local";
  const isRemote = mode === "remote";
  const doOcr = Boolean(slice.do_ocr);
  const doTables = slice.do_table_structure !== false;
  const allowDownload = Boolean(slice.allow_local_model_download);

  const remoteDraft = { url: String(slice.api_base_url ?? "") };
  const tokenDraft = String(slice.api_token ?? "");
  const tokenTouched = slice.api_token !== undefined;
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  async function testConnection() {
    setTesting(true);
    setTestResult(null);
    try {
      const body: Record<string, unknown> = {
        api_base_url: remoteDraft.url.trim() || DEFAULT_DOCLING_URL,
      };
      if (tokenTouched) body.api_token = tokenDraft;
      const response = await apiFetch(apiUrl("/api/settings/document-parsing/docling/test"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = (await response.json().catch(() => ({}))) as {
        ok?: boolean;
        message?: string;
        detail?: string;
      };
      if (!response.ok) {
        setTestResult({
          ok: false,
          message: data.detail || t("Connection test failed."),
        });
        return;
      }
      setTestResult({
        ok: Boolean(data.ok),
        message: data.message || (data.ok ? t("Ready to parse.") : t("Connection test failed.")),
      });
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setTesting(false);
    }
  }

  const notInstalled = !available && !isRemote;

  return (
    <>
      <SettingSection
        title={t("Docling backend")}
        description={t(
          "Choose where parsing runs: the in-process docling package (local) or a Docling Serve server (remote).",
        )}
      >
        <SettingRow
          title={t("Mode")}
          description={
            isRemote
              ? t(
                  "Docling Serve returns Markdown only here. Use local Docling for structured table, equation and image blocks.",
                )
              : t("Parsing runs on this machine using the installed docling package.")
          }
          control={
            <div className="inline-flex rounded-lg border border-[var(--border)] p-0.5">
              {DOCLING_MODES.map((m) => (
                <button
                  key={m}
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (m !== mode) {
                      onSave({ mode: m });
                      setTestResult(null);
                    }
                  }}
                  className={`rounded-md px-3 py-1 text-[12px] font-medium transition-colors disabled:opacity-40 ${
                    mode === m
                      ? "bg-[var(--foreground)] text-[var(--background)]"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {m === "local" ? t("Local") : t("Remote server")}
                </button>
              ))}
            </div>
          }
        />
      </SettingSection>

      {isRemote && (
        <SettingSection
          title={t("Remote server")}
          description={t(
            "Point at a Docling Serve server (e.g. `docling serve` or the docker image). No local docling install or models needed.",
          )}
        >
          <SettingRow
            title={t("Server base URL")}
            control={
              <input
                className={`${inputClass} w-[320px] max-w-[48vw] font-mono text-[12px]`}
                placeholder={DEFAULT_DOCLING_URL}
                value={remoteDraft.url}
                onChange={(e) => {
                  void onSave({ api_base_url: e.target.value });
                  setTestResult(null);
                }}
              />
            }
          />
          <SettingRow
            title={t("API key")}
            description={
              tokenSet
                ? t("A key is saved. Type to replace it; leave blank to keep it.")
                : t("Optional. Sent as the X-Api-Key header for a secured server.")
            }
            control={
              <input
                type="password"
                className={`${inputClass} w-[320px] max-w-[48vw]`}
                placeholder={tokenSet ? TOKEN_MASK : t("Optional API key")}
                value={tokenDraft}
                onChange={(e) => {
                  void onSave({ api_token: e.target.value });
                }}
              />
            }
          />
          <SettingRow
            title={t("Test connection")}
            description={t("Pings the server health + version endpoints.")}
            control={
              <div className="flex items-center gap-3">
                {testResult && (
                  <span
                    className={`inline-flex max-w-[40vw] items-center gap-1 text-[12px] ${
                      testResult.ok
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-red-600 dark:text-red-400"
                    }`}
                  >
                    {testResult.ok ? (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 shrink-0" />
                    )}
                    {testResult.message}
                  </span>
                )}
                <button
                  type="button"
                  onClick={testConnection}
                  disabled={testing || busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-opacity hover:opacity-80 disabled:opacity-40"
                >
                  {testing && <Loader2 className="h-3 w-3 animate-spin" />}
                  {t("Test")}
                </button>
              </div>
            }
          />
          <div className="px-1 pb-4">
            <span className="text-[12px] text-[var(--muted-foreground)]">
              {t("Apply pending settings using the bar below.")}
            </span>
          </div>
        </SettingSection>
      )}

      {isRemote && (
        <SettingSection
          title={t("Parsing options")}
          description={t("Forwarded to the Docling server for each document.")}
        >
          <SettingRow
            title={t("Recognize tables")}
            control={
              <Toggle
                checked={doTables}
                disabled={busy}
                onChange={(v) => onSave({ do_table_structure: v })}
              />
            }
          />
          <SettingRow
            title={t("OCR scanned pages")}
            description={t("Slower; enable for image-only PDFs.")}
            control={<Toggle checked={doOcr} disabled={busy} onChange={(v) => onSave({ do_ocr: v })} />}
          />
        </SettingSection>
      )}

      {!isRemote && notInstalled && (
        <NotInstalledSection engineId="docling" title={t("Docling (local)")} onInstalled={onInstalled} />
      )}

      {!isRemote && !notInstalled && (
        <SettingSection
          title={t("Docling (local)")}
          description={t(
            "Structured conversion of PDF/Office/HTML/images. Downloads layout/table models on first run.",
          )}
        >
          <ReadinessNotice readiness={readiness} />
          {readiness && !readiness.ready && (
            <ModelDownloadRow engineId="docling" title={t("Docling")} onDownloaded={onInstalled} />
          )}
          <SettingRow
            title={t("Allow automatic model download")}
            description={t(
              "Off by default. When off, parsing fails with guidance instead of silently downloading models. Or pre-fetch with `docling-tools models download`.",
            )}
            control={
              <Toggle
                checked={allowDownload}
                disabled={busy}
                onChange={(v) => onSave({ allow_local_model_download: v })}
              />
            }
          />
          <SettingRow
            title={t("Recognize tables")}
            control={
              <Toggle
                checked={doTables}
                disabled={busy}
                onChange={(v) => onSave({ do_table_structure: v })}
              />
            }
          />
          <SettingRow
            title={t("OCR scanned pages")}
            description={t("Slower; enable for image-only PDFs.")}
            control={<Toggle checked={doOcr} disabled={busy} onChange={(v) => onSave({ do_ocr: v })} />}
          />
        </SettingSection>
      )}
      <SettingSection
        title={t("Docling enrichments")}
        description={t(
          "Optional Docling models for formulas and pictures. Local mode respects automatic model download settings; prefetch required models when downloads are disabled.",
        )}
      >
        {(
          [
            ["do_formula_enrichment", "Recognize formulas"],
            ["do_picture_classification", "Classify pictures"],
            ["do_picture_description", "Describe pictures with Docling"],
          ] as const
        ).map(([key, label]) => (
          <SettingRow
            key={key}
            title={t(label)}
            control={
              <Toggle
                checked={Boolean(slice[key])}
                disabled={busy}
                onChange={(value) => onSave({ [key]: value })}
              />
            }
          />
        ))}
      </SettingSection>
    </>
  );
}
