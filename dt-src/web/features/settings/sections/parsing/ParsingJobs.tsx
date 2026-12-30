"use client";

import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Download, Loader2, XCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SettingRow, SettingSection } from "@/components/settings/shared";
import { apiFetch, apiUrl } from "@/lib/api";

type JobKind = "install" | "models";

type JobStatus = {
  state: "running" | "done" | "failed" | "cancelled" | string;
  kind: JobKind;
  lines: string[];
  message: string;
};

// Shared driver for the page's one-click background jobs (pip install / model
// download). Mirrors the MinerU model-download UI: POST to start → poll a shared
// cursor-based log filtered by `kind` → call onDone once on success. Only one
// job runs server-side at a time, so the kind filter keeps each card's view to
// its own job.
function useBackgroundJob(kind: JobKind, startUrl: string, engineId: string, onDone: () => void) {
  const { t } = useTranslation();
  const [job, setJob] = useState<JobStatus | null>(null);
  const [starting, setStarting] = useState(false);
  const cursor = useRef(0);
  const notifiedDone = useRef(false);

  useEffect(() => {
    if (job?.state !== "running") return;
    const timer = setInterval(async () => {
      try {
        const response = await apiFetch(
          apiUrl(`/api/settings/document-parsing/job/status?cursor=${cursor.current}`),
        );
        if (!response.ok) return;
        const data = (await response.json()) as {
          state?: string;
          kind?: string;
          lines?: string[];
          next_cursor?: number;
          message?: string;
        };
        // A different kind of job is running — leave our view alone.
        if (data.kind && data.kind !== kind) return;
        cursor.current = data.next_cursor ?? cursor.current;
        setJob((current) =>
          current
            ? {
                state: data.state || current.state,
                kind,
                lines: [...current.lines, ...(data.lines || [])].slice(-100),
                message: data.message || "",
              }
            : current,
        );
        if (data.state === "done" && !notifiedDone.current) {
          notifiedDone.current = true;
          onDone();
        }
      } catch {
        // transient network error — keep polling
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [job?.state, kind, onDone]);

  async function start() {
    setStarting(true);
    notifiedDone.current = false;
    try {
      const response = await apiFetch(apiUrl(startUrl), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ engine: engineId }),
      });
      const data = (await response.json().catch(() => ({}))) as {
        ok?: boolean;
        message?: string;
        detail?: string;
      };
      if (!response.ok || !data.ok) {
        setJob({
          state: "failed",
          kind,
          lines: [],
          message: data.message || data.detail || t("Failed."),
        });
        return;
      }
      cursor.current = 0;
      setJob({ state: "running", kind, lines: [], message: "" });
    } finally {
      setStarting(false);
    }
  }

  async function cancel() {
    try {
      await apiFetch(apiUrl("/api/settings/document-parsing/job/cancel"), {
        method: "POST",
      });
    } catch {
      // status polling surfaces the final state either way
    }
  }

  return { job, starting, start, cancel };
}

// Status line + streamed log for a background job, shared by install / download.
function JobLog({
  job,
  runningLabel,
  doneLabel,
}: {
  job: JobStatus | null;
  runningLabel: string;
  doneLabel: string;
}) {
  if (!job) return null;
  return (
    <div className="px-1 pb-1">
      <div
        className={`mb-2 inline-flex items-center gap-1.5 text-[12px] ${
          job.state === "done"
            ? "text-success"
            : job.state === "running"
              ? "text-[var(--muted-foreground)]"
              : "text-destructive"
        }`}
      >
        {job.state === "running" ? (
          <Loader2 className="h-3 w-3 animate-spin" />
        ) : job.state === "done" ? (
          <CheckCircle2 className="h-3.5 w-3.5" />
        ) : (
          <XCircle className="h-3.5 w-3.5" />
        )}
        {job.state === "running" ? runningLabel : job.state === "done" ? doneLabel : job.message || job.state}
      </div>
      {job.lines.length > 0 && (
        <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-lg border border-border/60 bg-[var(--card)] px-3 py-2 font-mono text-[11px] leading-relaxed text-[var(--muted-foreground)]">
          {job.lines.join("\n")}
        </pre>
      )}
    </div>
  );
}

function JobButton({
  running,
  starting,
  label,
  onStart,
  onCancel,
}: {
  running: boolean;
  starting: boolean;
  label: string;
  onStart: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  if (running) {
    return (
      <button
        type="button"
        onClick={onCancel}
        className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-opacity hover:opacity-80"
      >
        {t("Cancel")}
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={onStart}
      disabled={starting}
      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[var(--foreground)] px-3 py-1.5 text-[12px] font-medium text-[var(--background)] transition-opacity hover:opacity-80 disabled:opacity-40"
    >
      {starting ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3" />}
      {label}
    </button>
  );
}

// Packages are installed offline by the operator; this action only reloads metadata.
export function NotInstalledSection({
  engineId,
  title,
  onInstalled,
}: {
  engineId: string;
  title: string;
  onInstalled: () => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState(false);

  async function recheck() {
    setChecking(true);
    setChecked(false);
    try {
      setChecked(await onInstalled());
    } finally {
      setChecking(false);
    }
  }

  const commandClass =
    "mt-1 block whitespace-pre-wrap break-words rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 font-mono text-[11px] text-[var(--foreground)]";

  return (
    <SettingSection
      title={title}
      description={t(
        "This local parser is not installed. Restart Lucern after adding the optional local parser package.",
      )}
    >
      <details className="mb-3 rounded-xl border border-border/70 bg-card/65 px-4 py-3 text-[12px]">
        <summary className="cursor-pointer select-none font-medium text-[var(--foreground)]">
          {t("Server & CLI installation instructions")}
        </summary>
        <div className="mt-3 space-y-4 leading-relaxed text-[var(--muted-foreground)]">
          <div>
            <h3 className="font-medium text-[var(--foreground)]">{t("Docker")}</h3>
            <p>
              {t(
                "Add this optional parser extra in your container deployment configuration, preserving other extras, then recreate the service.",
              )}
            </p>
            <code className={commandClass}>{t("parse-{{engineId}}", { engineId })}</code>
            <p className="mt-1">
              {t(
                "Startup reapplies extras. Installation failures do not stop the server: inspect startup logs, then recheck availability. Data mounts preserve user data, not installed Python packages.",
              )}
            </p>
          </div>
          <div>
            <h3 className="font-medium text-[var(--foreground)]">{t("Source checkout")}</h3>
            <p>
              {t("Stop Lucern, run the extra installer in the server's Python environment, then restart.")}
            </p>
            <code className={commandClass}>{t("python scripts/install_extras.py parse-{{engineId}}", { engineId })}</code>
          </div>
          <div>
            <h3 className="font-medium text-[var(--foreground)]">{t("Wheel installation")}</h3>
            <p>
              {t(
                "Stop Lucern, install the parser module in the server's Python environment, then restart with the same runtime home.",
              )}
            </p>
            <code className={commandClass}>{t("lucern module install parser-{{engineId}}", { engineId })}</code>
          </div>
        </div>
      </details>
      <SettingRow
        title={t("Recheck availability")}
        description={t(
          "After restarting, refresh parser availability here. This does not install packages or apply pending settings.",
        )}
        control={
          <button
            type="button"
            onClick={() => void recheck()}
            disabled={checking}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-opacity hover:opacity-80 disabled:opacity-40"
          >
            {checking && <Loader2 aria-hidden="true" className="h-3 w-3 animate-spin" />}
            {checking ? t("Checking availability…") : t("Recheck availability")}
          </button>
        }
      />
      <p role="status" className="px-1 pb-2 text-[12px] text-[var(--muted-foreground)]">
        {checking
          ? t("Checking availability…")
          : checked
            ? t(
                "Availability refreshed. This parser is still unavailable; check the installation and startup logs, then retry.",
              )
            : ""}
      </p>
    </SettingSection>
  );
}

// One-click model-weight download for an installed engine that still needs its
// models (e.g. Docling). Mirrors MinerU's "Download models"; reloads readiness
// on success so the gate clears.
export function ModelDownloadRow({
  engineId,
  title,
  onDownloaded,
}: {
  engineId: string;
  title: string;
  onDownloaded: () => void;
}) {
  const { t } = useTranslation();
  const { job, starting, start, cancel } = useBackgroundJob(
    "models",
    "/api/settings/document-parsing/models/download",
    engineId,
    onDownloaded,
  );

  return (
    <>
      <SettingRow
        title={t("Download models")}
        description={t("Fetch the model weights onto the server now — no terminal needed.")}
        control={
          <JobButton
            running={job?.state === "running"}
            starting={starting}
            label={t("Download models")}
            onStart={start}
            onCancel={cancel}
          />
        }
      />
      <JobLog
        job={job}
        runningLabel={t("Downloading {{name}} models…", { name: title })}
        doneLabel={t("Downloaded. Reloading…")}
      />
    </>
  );
}
