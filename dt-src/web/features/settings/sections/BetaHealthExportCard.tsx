"use client";

import { useState } from "react";
import { Copy, Download, Eye, FileSearch, Trash2, Wrench } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SettingSection } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import type { SchemaBundlePreview } from "@/contracts/generated/components";
import {
  exportDiagnosticsBundle,
  fetchDiagnosticsBundlePreview,
} from "@/features/settings/transport/diagnostics-bundle";
import {
  clearBetaTelemetry,
  recordBetaEvent,
} from "@/lib/beta-telemetry";
import {
  fetchParserPlugins,
  runDoctorSelfHeal,
  type LocalDoctorSnapshot,
  type ParserPluginsResponse,
} from "@/lib/parser-diagnostics";

type BundleOptions = { include_beta_telemetry: boolean; include_logs: boolean };
type DiagnosticsBridge = {
  exportDiagnostics(options: BundleOptions): Promise<{ canceled: boolean }>;
};

const focusClass = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring forced-colors:focus-visible:outline-[Highlight]";

export function BetaHealthExportCard() {
  const { t } = useTranslation();
  const [report, setReport] = useState<SchemaBundlePreview | null>(null);
  const [beta, setBeta] = useState(true);
  const [logs, setLogs] = useState(true);
  const [doctorSnap, setDoctorSnap] = useState<LocalDoctorSnapshot | null>(null);
  const [parserInfo, setParserInfo] = useState<ParserPluginsResponse | null>(null);
  const [busy, setBusy] = useState<"preview" | "download" | "clear" | "doctor" | "parsers" | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function handleDoctorSelfHeal() {
    setBusy("doctor");
    setError("");
    setNotice("");
    try {
      const snap = await runDoctorSelfHeal(true);
      setDoctorSnap(snap);
      setNotice(t("synergy.doctor.healedNotice", { status: snap.overall_status }));
    } catch {
      setError(t("synergy.doctor.failed"));
    } finally {
      setBusy(null);
    }
  }

  async function handleProbeParsers() {
    setBusy("parsers");
    setError("");
    setNotice("");
    try {
      const info = await fetchParserPlugins();
      setParserInfo(info);
    } catch {
      setError(t("synergy.parsers.probeFailed"));
    } finally {
      setBusy(null);
    }
  }

  async function loadPreview() {
    setBusy("preview");
    setError("");
    setNotice("");
    try {
      setReport(
        await fetchDiagnosticsBundlePreview({
          include_beta_telemetry: beta,
          include_logs: logs,
        }),
      );
    } catch {
      setError(t("betaTelemetry.loadFailed"));
    } finally {
      setBusy(null);
    }
  }

  async function handleDownload() {
    setBusy("download");
    setError("");
    setNotice("");
    try {
      const options = { include_beta_telemetry: beta, include_logs: logs };
      const bridge = (window as Window & { desktop?: DiagnosticsBridge }).desktop;
      if (bridge?.exportDiagnostics) {
        if ((await bridge.exportDiagnostics(options)).canceled) return;
      } else {
        const { blob, filename } = await exportDiagnosticsBundle(options);
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        try {
          link.href = url;
          link.download = filename;
          document.body.appendChild(link);
          link.click();
        } finally {
          link.remove();
          URL.revokeObjectURL(url);
        }
      }
      void recordBetaEvent("beta_health_exported", { statusCode: "ok" });
      setNotice(t("betaTelemetry.downloadDone"));
    } catch {
      setError(t("betaTelemetry.loadFailed"));
    } finally {
      setBusy(null);
    }
  }

  async function handleClear() {
    setBusy("clear");
    setError("");
    setNotice("");
    try {
      await clearBetaTelemetry();
      setReport(null);
      setNotice(t("betaTelemetry.clearedNotice"));
    } catch {
      setError(t("betaTelemetry.clearFailed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <SettingSection
      title={t("betaTelemetry.sectionTitle")}
      description={t("betaTelemetry.sectionDesc")}
    >
      <div
        data-testid="beta-health-export-card"
        className="space-y-3 py-3.5 text-xs"
      >
        <InlineAlert>{t("betaTelemetry.privacyNotice")}</InlineAlert>
        <fieldset disabled={busy !== null} className="flex flex-wrap items-center gap-x-5">
          <legend className="font-medium text-foreground">{t("diagnostics.options")}</legend>
          <label className="inline-flex min-h-11 items-center gap-2">
            <input type="checkbox" className={focusClass} checked={logs}
              onChange={(event) => { setLogs(event.target.checked); setReport(null); }} />
            {t("diagnostics.logs")}
          </label>
          <label className="inline-flex min-h-11 items-center gap-2">
            <input type="checkbox" className={focusClass} checked={beta}
              onChange={(event) => { setBeta(event.target.checked); setReport(null); }} />
            {t("diagnostics.telemetry")}
          </label>
        </fieldset>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            className="min-h-11"
            variant="secondary"
            loading={busy === "preview"}
            disabled={busy !== null}
            icon={<Eye className="h-3.5 w-3.5" />}
            onClick={() => void loadPreview()}
            data-testid="beta-health-preview-btn"
          >
            {t("betaTelemetry.previewBtn")}
          </Button>
          <Button
            type="button"
            size="sm"
            className="min-h-11"
            loading={busy === "download"}
            disabled={busy !== null || !report}
            icon={<Download className="h-3.5 w-3.5" />}
            onClick={() => void handleDownload()}
            data-testid="beta-health-download-btn"
          >
            {t("betaTelemetry.downloadBtn")}
          </Button>
          <Button
            type="button"
            size="sm"
            className="min-h-11"
            variant="secondary"
            loading={busy === "doctor"}
            disabled={busy !== null}
            icon={<Wrench className="h-3.5 w-3.5" />}
            onClick={() => void handleDoctorSelfHeal()}
            data-testid="doctor-self-heal-btn"
          >
            {t("synergy.doctor.selfHealBtn")}
          </Button>
          <Button
            type="button"
            size="sm"
            className="min-h-11"
            variant="secondary"
            loading={busy === "parsers"}
            disabled={busy !== null}
            icon={<FileSearch className="h-3.5 w-3.5" />}
            onClick={() => void handleProbeParsers()}
            data-testid="parser-plugins-probe-btn"
          >
            {t("synergy.parsers.probeBtn")}
          </Button>
          <Button
            type="button"
            size="sm"
            className="min-h-11"
            variant="ghost"
            loading={busy === "clear"}
            disabled={busy !== null}
            icon={<Trash2 className="h-3.5 w-3.5" />}
            onClick={() => void handleClear()}
            data-testid="beta-health-clear-btn"
          >
            {t("betaTelemetry.clearBtn")}
          </Button>
        </div>

        {doctorSnap && (
          <div
            data-testid="doctor-self-heal-panel"
            className="space-y-1.5 rounded-xl border border-border/70 bg-secondary/30 p-3 text-xs"
          >
            <div className="font-semibold text-foreground">
              {t("synergy.doctor.snapshotTitle", {
                sqlite: doctorSnap.sqlite.quick_check,
                wal: doctorSnap.sqlite.journal_mode,
              })}
            </div>
            <p className="text-muted-foreground">
              {t("synergy.doctor.healedActions", {
                actions: doctorSnap.healed_actions.join(", ") || "—",
              })}
            </p>
          </div>
        )}

        {parserInfo && (
          <div
            data-testid="parser-plugins-panel"
            className="space-y-2 rounded-xl border border-border/70 bg-secondary/30 p-3 text-xs"
          >
            <div className="font-semibold text-foreground">
              {t("synergy.parsers.panelTitle")}
            </div>
            <ul className="space-y-1.5">
              {parserInfo.plugins.map((plugin) => (
                <li
                  key={plugin.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background px-2.5 py-1.5"
                >
                  <div className="min-w-0 flex-1">
                    <span className="font-medium text-foreground">
                      {t(`synergy.parsers.${plugin.id}.name`, { defaultValue: plugin.name })}
                    </span>
                    <p className="text-xs text-muted-foreground">
                      {t(`synergy.parsers.${plugin.id}.purpose`, { defaultValue: plugin.best_for })}
                    </p>
                  </div>
                  {plugin.installed ? (
                    <span className="rounded-full bg-success-surface px-2 py-0.5 text-xs font-semibold text-success-foreground">
                      {t("synergy.parsers.installedBadge")}
                    </span>
                  ) : (
                    <span className="text-muted-foreground">{t("Not installed")}</span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {notice && (
          <p role="status" className="text-primary">
            {notice}
          </p>
        )}

        {report && (
          <div className="space-y-2 rounded-xl border border-border/70 bg-secondary/35 p-3">
            <Button variant="secondary" className="min-h-11" icon={<Copy size={16} />}
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(Object.entries(report.environment)
                    .map(([key, value]) => `- ${key}: ${value}`).join("\n"));
                  setNotice(t("diagnostics.copied"));
                } catch {
                  setError(t("diagnostics.copyFailed"));
                }
              }}>{t("diagnostics.copy")}</Button>
            {report.members.map((member) => (
              <details key={member.name} className="rounded-lg border border-border bg-background px-3">
                <summary className={`min-h-11 cursor-pointer content-center break-all ${focusClass}`}>
                  {member.name} · {t("diagnostics.bytes", { count: member.size })}
                </summary>
                <p className="break-all font-mono text-xs text-muted-foreground">{t("diagnostics.hash", { hash: member.sha256 })}</p>
                <pre className="max-h-60 overflow-auto whitespace-pre-wrap break-words py-2 text-xs">{member.content}</pre>
              </details>
            ))}
          </div>
        )}
      </div>
    </SettingSection>
  );
}
