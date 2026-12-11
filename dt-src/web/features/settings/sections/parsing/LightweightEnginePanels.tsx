"use client";

import { useState } from "react";
import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  SettingRow,
  SettingSection,
  inputClass,
  selectClass,
  selectOptionClass,
} from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { apiFetch, apiUrl } from "@/lib/api";
import { type Readiness } from "./engine-options";
import { ReadinessNotice } from "./ParsingReadiness";
import { NotInstalledSection } from "./ParsingJobs";

const DEFAULT_TIKA_URL = "http://localhost:9998";

export function TikaPanel({
  slice,
  readiness,
  busy,
  onSave,
}: {
  slice: Record<string, unknown>;
  readiness?: Readiness;
  busy: boolean;
  onSave: (patch: Record<string, unknown>) => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const draftUrl = String(slice.server_url ?? "");
  const setDraftUrl = (server_url: string) => {
    void onSave({ server_url });
  };
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  async function testConnection() {
    setTesting(true);
    setTestResult(null);
    try {
      const response = await apiFetch(apiUrl("/api/settings/document-parsing/tika/test"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          server_url: draftUrl.trim() || DEFAULT_TIKA_URL,
        }),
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

  return (
    <SettingSection
      title={t("Tika")}
      description={t(
        "Point at an Apache Tika server (e.g. the apache/tika docker image). No local install or models needed.",
      )}
    >
      <ReadinessNotice readiness={readiness} />
      <SettingRow
        title={t("Server base URL")}
        control={
          <input
            className={`${inputClass} w-[320px] max-w-[48vw] font-mono text-[12px]`}
            placeholder={DEFAULT_TIKA_URL}
            value={draftUrl}
            onChange={(e) => {
              setDraftUrl(e.target.value);
              setTestResult(null);
            }}
          />
        }
      />
      <SettingRow
        title={t("Test connection")}
        description={t("Pings the server /version endpoint.")}
        control={
          <div className="flex items-center gap-3">
            {testResult && (
              <span
                className={`inline-flex max-w-[40vw] items-center gap-1 text-[12px] ${
                  testResult.ok ? "text-emerald-600 dark:text-emerald-400" : "text-red-600 dark:text-red-400"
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
  );
}

export function MarkItDownPanel({
  slice,
  available,
  busy,
  onInstalled,
  onSave,
}: {
  slice: Record<string, unknown>;
  available: boolean;
  busy: boolean;
  onInstalled: () => Promise<boolean>;
  onSave: (patch: Record<string, unknown>) => void;
}) {
  const { t } = useTranslation();
  const llmImages = Boolean(slice.enable_llm_image_description);

  if (!available) {
    return <NotInstalledSection engineId="markitdown" title={t("markitdown")} onInstalled={onInstalled} />;
  }

  return (
    <SettingSection
      title={t("markitdown")}
      description={t("Lightweight Markdown conversion with broad format support. No model downloads.")}
    >
      <SettingRow
        title={t("Describe images with the vision model")}
        description={t("Reserved — uses DeepTutor's vision model to caption images during conversion.")}
        control={
          <Toggle
            checked={llmImages}
            disabled={busy}
            onChange={(v) => onSave({ enable_llm_image_description: v })}
          />
        }
      />
    </SettingSection>
  );
}

export function LiteParsePanel({
  slice,
  available,
  busy,
  onInstalled,
  onSave,
}: {
  slice: Record<string, unknown>;
  available: boolean;
  busy: boolean;
  onInstalled: () => Promise<boolean>;
  onSave: (patch: Record<string, unknown>) => void;
}) {
  const { t } = useTranslation();
  const imageMode = typeof slice.image_mode === "string" ? slice.image_mode : "placeholder";
  const extractLinks = slice.extract_links !== false;
  const extractImages = Boolean(slice.extract_images);
  const maxPages = typeof slice.max_pages === "number" ? slice.max_pages : 0;

  if (!available) {
    return <NotInstalledSection engineId="liteparse" title={t("LiteParse")} onInstalled={onInstalled} />;
  }

  return (
    <SettingSection
      title={t("LiteParse")}
      description={t(
        "Fast Rust-backed PDF/Office/image parser from LlamaIndex. Markdown output, no model downloads.",
      )}
    >
      <SettingRow
        title={t("Image mode")}
        description={t("How images are represented in the output.")}
        control={
          <select
            className={selectClass + " w-32"}
            value={imageMode}
            disabled={busy}
            onChange={(e) => onSave({ image_mode: e.target.value })}
          >
            {["placeholder", "off", "embed"].map((m) => (
              <option key={m} className={selectOptionClass} value={m}>
                {m}
              </option>
            ))}
          </select>
        }
      />
      <SettingRow
        title={t("Extract links")}
        description={t("Render [text](url) links in markdown output.")}
        control={
          <Toggle checked={extractLinks} disabled={busy} onChange={(v) => onSave({ extract_links: v })} />
        }
      />
      <SettingRow
        title={t("Extract images")}
        description={t("Save embedded images alongside the parsed Markdown.")}
        control={
          <Toggle checked={extractImages} disabled={busy} onChange={(v) => onSave({ extract_images: v })} />
        }
      />
      <SettingRow
        title={t("Max pages")}
        description={t("0 = unlimited. Limit pages parsed per document.")}
        control={
          <input
            type="number"
            min={0}
            step={1}
            value={maxPages}
            disabled={busy}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (Number.isFinite(v) && v >= 0) onSave({ max_pages: v });
            }}
            className="w-24 rounded-lg border border-[var(--border)] bg-transparent px-2 py-1 text-[12px] text-[var(--foreground)]"
          />
        }
      />
    </SettingSection>
  );
}
