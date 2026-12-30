"use client";

import { useSettings } from "@/features/settings/store/SettingsStore";
import { useStagedSettings } from "@/features/settings/store/useStagedSettings";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Check,
  CircleAlert,
  Download,
  Github,
  RefreshCw,
  RotateCw,
  ShieldCheck,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { normalizeLanguage } from "@/i18n/languages";
import { formatDate } from "@/lib/datetime";

import { Toggle } from "@/components/settings/Toggle";
import { BetaHealthExportCard } from "@/features/settings/sections/BetaHealthExportCard";
import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
} from "@/components/settings/shared";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import Button from "@/components/ui/Button";
import {
  abandonDesktopUpdate,
  applyDesktopUpdate,
  desktopReleaseStatus,
  getDesktopUpdateBridge,
  checkAppUpdate,
  appUpdateIndicator,
  desktopUpdateIsActive,
  ensureDesktopRuntimeStaged,
  fetchAppUpdateJob,
  fetchAppUpdateStatus,
  fetchDesktopUpdateStatus,
  openMicrosoftStoreUpdates,
  requestAppUpdate,
  restartDesktopForUpdate,
  subscribeDesktopUpdateState,
  updateJobIsActive,
  type AppUpdateStatus,
  type DesktopUpdateState,
  type DesktopUpdateCapabilities,
  type UpdateRelease,
  type InstallMode,
  type UpdateJob,
  type UpdateJobStatus,
} from "@/lib/app-update";
import {
  brandVersionLabel,
  clientEdition,
  normalizeVersionTag,
  type ClientEdition,
} from "@/lib/version";

const POLL_INTERVAL_MS = 800;
const POLL_TIMEOUT_MS = 120_000;

const INSTALLATION_LABELS: Record<InstallMode, string> = {
  pypi: "PyPI package",
  source: "Source checkout",
  docker: "Docker container",
  unknown: "Unknown installation",
};

function desktopFailureMessage(state: DesktopUpdateState) {
  if (state.error === "runtime_quarantined") return "privateUpdates.quarantined";
  if (state.error === "signature_invalid") return "privateUpdates.signatureInvalid";
  if (state.error === "candidate_conflict") return "privateUpdates.downloadInProgress";
  if (state.error === "disk_or_permission") return "privateUpdates.diskOrPermission";
  if (state.error === "integrity_failed") return "privateUpdates.integrityFailed";
  if (state.strategy === "installer" && state.error === "privateUpdates.stageFailed") {
    return "privateUpdates.launchFailed";
  }
  return state.error.startsWith("privateUpdates.") ? state.error : "privateUpdates.stageFailed";
}

function jobTone(status: UpdateJobStatus) {
  if (status === "failed") return "text-destructive";
  if (status === "succeeded") return "text-success-foreground";
  return "text-info-foreground";
}

export default function AboutSettingsPage() {
  const { t, i18n } = useTranslation();
  const [status, setStatus] = useState<AppUpdateStatus | null>(null);
  const [job, setJob] = useState<UpdateJob | null>(null);
  const [desktopUpdate, setDesktopUpdate] = useState<DesktopUpdateState | null>(null);
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);
  const { applying: savingChecks, draftRevision } = useSettings();
  const [liveChecks, setLiveChecks] = useState({ enabled: false });
  const [checks, setChecks] = useStagedSettings("update-checks", liveChecks, setLiveChecks);
  const [requesting, setRequesting] = useState(false);
  const [restartingDesktop, setRestartingDesktop] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmedRelease, setConfirmedRelease] = useState<UpdateRelease | null>(null);
  const [capabilities, setCapabilities] = useState<DesktopUpdateCapabilities | null>();
  const [openingStore, setOpeningStore] = useState(false);
  const [storeOpenError, setStoreOpenError] = useState("");
  const confirmedVersion = normalizeVersionTag(confirmedRelease?.version) ?? "";
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    const bridge = getDesktopUpdateBridge();
    if (!bridge?.updateCapabilities) setCapabilities(null);
    else void bridge.updateCapabilities().then(value => {
      if (current) setCapabilities(value);
    }).catch(() => {
      if (current) setError("privateUpdates.checkFailed");
    });
    return () => { current = false; };
  }, []);

  const load = useCallback(async () => {
    try {
      const next = await fetchAppUpdateStatus();
      setStatus(next);
      setLiveChecks({ enabled: next.check_enabled });
      setJob(next.job);
      if (next.desktop_update) {
        setDesktopUpdate(next.desktop_update);
      }
      setError(next.check_error || "");
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : (t("Unable to load version information.") as string),
      );
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load, draftRevision]);

  const activeJob = Boolean(job && updateJobIsActive(job.status));
  useEffect(() => {
    if (!activeJob) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const deadline = Date.now() + POLL_TIMEOUT_MS;

    const poll = async () => {
      try {
        const next = await fetchAppUpdateJob();
        if (cancelled) return;
        if (next) {
          setJob(next);
          if (!updateJobIsActive(next.status)) {
            if (next.status === "succeeded") await load();
            return;
          }
        }
      } catch {
        // The backend is expected to disappear while the launcher updates and
        // restarts it. Keep polling until it reconnects or the deadline passes.
      }
      if (cancelled) return;
      if (Date.now() >= deadline) {
        setError(t("Lucern did not reconnect before the update timeout."));
        return;
      }
      timer = setTimeout(poll, POLL_INTERVAL_MS);
    };

    void poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [activeJob, load, t]);

  const check = useCallback(async () => {
    setChecking(true);
    setError("");
    try {
      const next = await checkAppUpdate();
      setStatus(next);
      setError(next.check_error || "");
      setLiveChecks({ enabled: next.check_enabled });
      setJob(next.job);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : (t("Unable to check for updates.") as string),
      );
    } finally {
      setChecking(false);
    }
  }, [t]);

  const changeChecks = (enabled: boolean) => setChecks({ enabled });

  const update = useCallback(async () => {
    setRequesting(true);
    setError("");
    try {
      const next = await requestAppUpdate();
      setJob(next);
      setConfirmOpen(false);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : (t("Unable to start the update.") as string),
      );
    } finally {
      setRequesting(false);
    }
  }, [t]);

  useEffect(() => {
    return subscribeDesktopUpdateState((next) => {
      setDesktopUpdate(next);
    });
  }, []);

  const activeDesktopUpdate = Boolean(
    desktopUpdate && desktopUpdateIsActive(desktopUpdate.status),
  );
  useEffect(() => {
    if (!activeDesktopUpdate) return;
    let lastResponse = Date.now();
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const next = await fetchDesktopUpdateStatus();
        if (cancelled) return;
        lastResponse = Date.now();
        setDesktopUpdate(next);
        if (next.status === "staging" && next.strategy === "runtime" && next.manifest_path) {
          void ensureDesktopRuntimeStaged(next).catch(() => {});
        }
        if (!desktopUpdateIsActive(next.status)) return;
      } catch {
        if (!cancelled && Date.now() - lastResponse >= POLL_TIMEOUT_MS) {
          setError(t("Lucern did not reconnect before the update timeout."));
          setRestartingDesktop(false);
          timer = setTimeout(poll, 5000);
          return;
        }
      }
      if (!cancelled) timer = setTimeout(poll, 600);
    };
    timer = setTimeout(poll, 600);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [activeDesktopUpdate, t]);

  const startDesktopUpdate = useCallback(async () => {
    if (!confirmedRelease) return;
    setRequesting(true);
    setError("");
    try {
      const next = await applyDesktopUpdate(confirmedRelease);
      setDesktopUpdate(next);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : (t("Unable to start the update.") as string),
      );
    } finally {
      setConfirmedRelease(null);
      setRequesting(false);
    }
  }, [confirmedRelease, t]);

  const restartForDesktopUpdate = useCallback(async (discard = false) => {
    if (!desktopUpdate || desktopUpdate.status !== "ready_to_restart" || restartingDesktop) {
      return;
    }
    setRestartingDesktop(true);
    setError("");
    try {
      const next = discard
        ? await abandonDesktopUpdate(desktopUpdate)
        : await restartDesktopForUpdate(desktopUpdate);
      setDesktopUpdate(next);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : (t("Unable to start the update.") as string),
      );
    } finally {
      setRestartingDesktop(false);
    }
  }, [desktopUpdate, restartingDesktop, t]);

  const handleOpenStoreUpdates = useCallback(async () => {
    setOpeningStore(true);
    setStoreOpenError("");
    try {
      const opened = await openMicrosoftStoreUpdates();
      if (!opened) {
        setStoreOpenError("privateUpdates.storeOpenFailed");
      }
    } finally {
      setOpeningStore(false);
    }
  }, []);

  const currentVersion =
    normalizeVersionTag(status?.current_version) ??
    normalizeVersionTag(process.env.NEXT_PUBLIC_APP_VERSION) ??
    "—";
  const latestVersion = normalizeVersionTag(status?.release?.version);
  // The user agent only exists in the browser; start from the server's view.
  const [edition, setEdition] = useState<ClientEdition>(() =>
    clientEdition(""),
  );
  useEffect(() => setEdition(clientEdition()), []);
  const checkedAt = useMemo(() => {
    if (!status?.checked_at) return "";
    const parsed = new Date(status.checked_at);
    if (Number.isNaN(parsed.getTime())) return "";
    return formatDate(parsed, normalizeLanguage(i18n.language), {
      dateStyle: "medium",
      timeStyle: "short",
    });
  }, [i18n.language, status?.checked_at]);

  const installMode = status?.installation.mode ?? "unknown";
  const isStoreManaged = Boolean(capabilities?.storeManaged);
  const isDesktopUnknown = edition.short !== "Web" && installMode === "unknown";
  const installLabel = isStoreManaged
    ? "Microsoft Store"
    : isDesktopUnknown
      ? t("Desktop client")
      : t(INSTALLATION_LABELS[installMode]);
  const installDescription = isStoreManaged
    ? t("Managed automatically by Microsoft Store with private local storage.")
    : isDesktopUnknown
      ? t("Managed by the local Lucern desktop launcher with private local storage.")
      : t(status?.installation.reason || "How DeepTutor is installed here.");
  const canUpdate = Boolean(
    status?.is_admin &&
    status.check_enabled &&
    status.update_available &&
    capabilities === null &&
    status.installation.automatic_update &&
    status.launcher_managed &&
    !activeJob,
  );
  const desktopUpdateReadyToRestart = desktopUpdate?.status === "ready_to_restart";
  const releaseStatus = desktopReleaseStatus(status, capabilities);
  const outcome = capabilities?.lastUpdate;
  const canDesktopInstallUpdate = Boolean(
    status?.is_admin &&
    releaseStatus === "installable" &&
    !activeJob &&
    !activeDesktopUpdate &&
    !desktopUpdateReadyToRestart,
  );
  const indicator = appUpdateIndicator(status, error, { storeManaged: isStoreManaged });
  const upToDate = indicator.kind === "current";

  return (
    <div data-tour="tour-about" className="pb-8">
      <SettingsPageHeader
        title={t("About")}
        description={t(
          isStoreManaged ? "privateUpdates.storeDescription" : "privateUpdates.description",
        )}
      />

      <section className="relative mb-10 overflow-hidden border-y border-border/60 py-7">
        <div
          aria-hidden
          className="pointer-events-none absolute -right-12 -top-16 h-40 w-40 rounded-full border-[28px] border-foreground/[0.025]"
        />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <div className="mb-2 text-sm text-[var(--muted-foreground)]">
              {t("Running version")}
            </div>
            <div className="font-serif text-[38px] font-semibold leading-none tracking-[-0.035em] text-[var(--foreground)]">
              {brandVersionLabel(currentVersion)}
            </div>
            <div className="mt-2 text-[13px] text-[var(--muted-foreground)]">
              {edition.full} {currentVersion}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {status?.release?.url && (
              <a
                href={status.release.url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--accent)] hover:text-[var(--foreground)]"
              >
                {t("Release notes")}
                <ArrowUpRight className="h-3.5 w-3.5" />
              </a>
            )}
            {isStoreManaged ? (
              <Button
                type="button"
                size="sm"
                data-testid="about-store-updates-btn"
                loading={openingStore}
                icon={<ArrowUpRight className="h-3.5 w-3.5" />}
                onClick={() => void handleOpenStoreUpdates()}
              >
                {t("privateUpdates.storeCheckBtn")}
              </Button>
            ) : (
              <>
                {status?.is_admin && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    loading={checking}
                    disabled={activeJob}
                    icon={<RefreshCw className="h-3.5 w-3.5" />}
                    onClick={() => void check()}
                  >
                    {t("Check now")}
                  </Button>
                )}
                {desktopUpdateReadyToRestart && desktopUpdate && (
                  <Button
                    type="button"
                    size="sm"
                    data-testid="about-desktop-restart-update-btn"
                    loading={restartingDesktop}
                    icon={<RotateCw className="h-3.5 w-3.5" />}
                    onClick={() => void restartForDesktopUpdate()}
                  >
                    {t("privateUpdates.restartToApply", {
                      version: normalizeVersionTag(desktopUpdate.version) ?? desktopUpdate.version,
                      defaultValue: "Restart to apply {{version}}",
                    })}
                  </Button>
                )}
                {canDesktopInstallUpdate && (
                  <Button
                    type="button"
                    size="sm"
                    data-testid="about-desktop-install-update-btn"
                    icon={<Download className="h-3.5 w-3.5" />}
                    onClick={() => setConfirmedRelease(status?.release ?? null)}
                  >
                    {t("privateUpdates.downloadAndInstall", {
                      version: latestVersion ?? "",
                      defaultValue: "Download & install {{version}}",
                    })}
                  </Button>
                )}
                {canUpdate && !canDesktopInstallUpdate && (
                  <Button
                    type="button"
                    size="sm"
                    icon={<Download className="h-3.5 w-3.5" />}
                    onClick={() => setConfirmOpen(true)}
                  >
                    {t("Update to {{version}}", { version: latestVersion ?? "" })}
                  </Button>
                )}
              </>
            )}
          </div>
        </div>
      </section>

      {!isStoreManaged && error && (
        <div role="alert" className="mb-7 flex items-start gap-2 text-sm leading-relaxed text-[var(--destructive)]">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{t(error)}</span>
        </div>
      )}
      {isStoreManaged && storeOpenError && (
        <div role="alert" className="mb-7 flex items-start gap-2 text-sm leading-relaxed text-[var(--destructive)]">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{t(storeOpenError)}</span>
        </div>
      )}

      <SettingSection title={t("Software")}>
        <SettingRow
          title={t("Current version")}
          control={<CodeValue value={currentVersion} />}
        />
        <SettingRow
          title={t("Installation")}
          description={installDescription}
          control={
            <span className="text-[12.5px] text-[var(--foreground)]">
              {installLabel}
            </span>
          }
        />
        {!isStoreManaged && (
          <SettingRow
            title={t("privateUpdates.source")}
            description={t("privateUpdates.sourceHelp")}
            control={
              <span className="text-[12.5px] text-[var(--foreground)]">
                {t("settings.about.desktopMain")}
              </span>
            }
          />
        )}
      </SettingSection>

      {isStoreManaged ? (
        <SettingSection
          title={t("Updates")}
          description={t("privateUpdates.storeCheckHelp")}
        >
          <SettingRow
            title={t("privateUpdates.storeUpdatesRowTitle")}
            description={t("privateUpdates.storeUpdatesRowDesc")}
            control={
              <Button
                type="button"
                size="sm"
                variant="secondary"
                data-testid="about-store-updates-row-btn"
                loading={openingStore}
                icon={<ArrowUpRight className="h-3.5 w-3.5" />}
                onClick={() => void handleOpenStoreUpdates()}
              >
                {t("privateUpdates.storeCheckBtn")}
              </Button>
            }
          />
        </SettingSection>
      ) : (
        <SettingSection
          title={t("Updates")}
          description={t(
            "privateUpdates.checkHelp",
          )}
        >
        <SettingRow
          title={t("privateUpdates.autoCheck")}
          description={t(
            "Turn this off for offline or controlled deployments.",
          )}
          control={
            status?.is_admin ? (
              <Toggle
                checked={checks.enabled}
                disabled={loading || savingChecks || activeJob}
                onChange={(enabled) => void changeChecks(enabled)}
                aria-label={t("privateUpdates.autoCheck")}
              />
            ) : (
              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                {status?.check_enabled ? t("On") : t("Off")}
              </span>
            )
          }
        />
        <SettingRow
          title={t("privateUpdates.repositoryStatus")}
          description={status?.repository?.comparison === "modified" || status?.repository?.comparison === "diverged" || status?.repository?.comparison === "ahead"
            ? t("privateUpdates.localChanges") : t("privateUpdates.compareHelp")}
          control={<span className={`inline-flex items-center gap-2 text-sm ${upToDate ? "text-[var(--success)]" : indicator.kind === "update" ? "text-[var(--destructive)]" : "text-[var(--muted-foreground)]"}`}>
            <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${upToDate ? "bg-[var(--success-dot,var(--success))] ring-2 ring-[color-mix(in_srgb,var(--success-dot,var(--success))_20%,transparent)]" : "bg-current"}`} />
            {t(indicator.label)}
          </span>}
        />
        <SettingRow title={t("privateUpdates.currentBuild")} control={<CodeValue value={status?.repository?.current_revision.slice(0, 10) || t("privateUpdates.unknownBuild")} />} />
        <SettingRow title={t("privateUpdates.latestCommit")} control={<CodeValue value={status?.repository?.latest_revision.slice(0, 10) || "—"} />} />
        <SettingRow
          title={t("privateUpdates.publishedRelease")}
          description={
            checkedAt
              ? t("Last checked {{time}}", { time: checkedAt })
              : status?.check_enabled
                ? t("Not checked yet")
                : t("Version checks are disabled.")
          }
          control={
            <div className="flex items-center gap-2">
              {releaseStatus === "source" && <span>{t("privateUpdates.sourceOnly")}</span>}
              {releaseStatus === "preparing" && <span>{t("privateUpdates.preparingRelease")}</span>}
              {releaseStatus === "installable" && <span>{t("privateUpdates.installable")}</span>}
              <CodeValue value={latestVersion ?? "—"} />
            </div>
          }
        />

        {status?.release?.migration_warning && (
          <div className="flex items-start gap-2 border-t border-border/50 py-3.5 text-[12.5px] leading-relaxed text-warning-foreground">
            <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
            {t(
              "This release mentions migrations or breaking changes. Read the release notes before updating.",
            )}
          </div>
        )}

        {status?.release?.excerpt && (
          <div className="border-t border-border/50 py-4">
            <div className="mb-2 text-xs font-medium text-[var(--muted-foreground)]">
              {status.release.name || t("What changed")}
            </div>
            <p className="max-w-2xl whitespace-pre-line text-[12.5px] leading-6 text-[var(--muted-foreground)]">
              {status.release.excerpt}
            </p>
          </div>
        )}

        {status && !status.installation.automatic_update && !isDesktopUnknown && (
          <div className="border-t border-border/50 py-4">
            <div className="mb-2 flex items-center gap-2 text-[12.5px] font-medium text-[var(--foreground)]">
              <ShieldCheck className="h-4 w-4 text-[var(--muted-foreground)]" />
              {t("Managed by your installation")}
            </div>
            <p className="mb-3 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
              {t(status.installation.reason)}
            </p>
            {status.installation.command && <code className="block overflow-x-auto rounded-lg bg-accent/60 px-3 py-2 text-[11.5px] text-[var(--foreground)]">
              {status.installation.command}
            </code>}
          </div>
        )}

        {outcome?.fallbackReason && (
          <p role="status" className="py-3 text-sm text-[var(--muted-foreground)]">
            {t("privateUpdates.rolledBack", {
              expected: outcome.expectedRuntimeId,
              actual: outcome.actualRuntimeId,
            })}
          </p>
        )}
        {desktopUpdate && desktopUpdate.status !== "idle" && (
          <div
            data-testid="about-desktop-update-progress"
            className="border-t border-border/50 py-4"
            aria-live="polite"
          >
            <div className="flex items-center justify-between gap-2 text-[12.5px] font-medium">
              <span className="inline-flex items-center gap-2 text-[var(--foreground)]">
                {desktopUpdateIsActive(desktopUpdate.status) ? (
                  <RotateCw className="h-3.5 w-3.5 animate-spin text-[var(--primary)] motion-reduce:animate-none" />
                ) : desktopUpdate.status === "ready_to_restart" || desktopUpdate.status === "launched" ? (
                  <Check className="h-3.5 w-3.5 text-[var(--success)]" />
                ) : (
                  <CircleAlert className="h-3.5 w-3.5 text-[var(--destructive)]" />
                )}
                <span>
                  {t(`privateUpdates.desktopStatus.${desktopUpdate.status}`, {
                    version: desktopUpdate.version,
                    percent: desktopUpdate.percent,
                  })}
                </span>
              </span>
              {desktopUpdate.total_bytes > 0 && desktopUpdate.status === "downloading" && (
                <span className="tabular-nums text-xs text-[var(--muted-foreground)]">
                  {`${(desktopUpdate.downloaded_bytes / (1024 * 1024)).toFixed(1)} / ${(desktopUpdate.total_bytes / (1024 * 1024)).toFixed(1)} MB (${desktopUpdate.percent}%)`}
                </span>
              )}
              {desktopUpdate.status === "ready_to_restart" && desktopUpdate.operation_id && capabilities?.canDiscardUpdate && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={restartingDesktop}
                  onClick={() => void restartForDesktopUpdate(true)}
                >
                  {t("privateUpdates.discardUpdate")}
                </Button>
              )}
              {desktopUpdate.status === "ready_to_restart" && (
                <Button
                  type="button"
                  size="sm"
                  loading={restartingDesktop}
                  icon={<RotateCw className="h-3.5 w-3.5" />}
                  onClick={() => void restartForDesktopUpdate()}
                >
                  {t("privateUpdates.restartNow", { defaultValue: "Restart now" })}
                </Button>
              )}
            </div>
            {desktopUpdate.status === "ready_to_restart" && (
              <p className="mt-2 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
                {desktopUpdate.strategy === "runtime"
                  ? t("privateUpdates.strategyRuntimeHint", {
                      defaultValue:
                        "Installed in parallel inside Lucern. Restart takes a few seconds, or keep studying and it will activate on next launch.",
                    })
                  : t("privateUpdates.strategyInstallerHint", {
                      defaultValue:
                        "Verified installer is staged. Restarting will silently upgrade in the background with no setup wizard and reopen Lucern automatically.",
                    })}
              </p>
            )}
            {desktopUpdateIsActive(desktopUpdate.status) && (
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                <div
                  className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-300"
                  style={{ width: `${Math.max(4, Math.min(100, desktopUpdate.percent))}%` }}
                />
              </div>
            )}
            {desktopUpdate.status === "failed" && desktopUpdate.error && (
              <p className="mt-2 text-[12px] text-[var(--destructive)]">
                {t(desktopFailureMessage(desktopUpdate))}
              </p>
            )}
          </div>
        )}

        {job && (
          <div
            className="border-t border-border/50 py-4"
            aria-live="polite"
          >
            <div
              className={`flex items-center gap-2 text-[12.5px] font-medium ${jobTone(job.status)}`}
            >
              {updateJobIsActive(job.status) ? (
                <RotateCw className="h-3.5 w-3.5 animate-spin" />
              ) : job.status === "succeeded" ? (
                <Check className="h-3.5 w-3.5" />
              ) : (
                <CircleAlert className="h-3.5 w-3.5" />
              )}
              {t(`updateJob.${job.status}`)}
            </div>
            {job.error && (
              <p className="mt-2 text-[12px] text-destructive">
                {t(job.error)}
              </p>
            )}
          </div>
        )}
      </SettingSection>
      )}

      {status?.is_admin && <BetaHealthExportCard />}

      <SettingSection title={t("Project")}>
        <ResourceRow
          title={t("GitHub")}
          description={t("Source code, issues, and contributions")}
          href="https://github.com/ojos0885/Lucern"
          icon={<Github className="h-4 w-4" />}
        />
        <ResourceRow
          title={t("Documentation")}
          description={t("Installation, configuration, and guides")}
          href="https://github.com/ojos0885/Lucern#readme"
          icon={<ArrowUpRight className="h-4 w-4" />}
        />
        <ResourceRow
          title={t("about.upstreamCreditTitle")}
          description={t("about.upstreamCreditDescription")}
          href="https://github.com/HKUDS/DeepTutor"
          icon={<Github className="h-4 w-4" />}
        />
      </SettingSection>

      <ConfirmDialog
        open={confirmOpen}
        title={t("Update and restart Lucern?", { defaultValue: "Update and restart Lucern?" })}
        confirmLabel={t("Update and restart")}
        busy={requesting}
        busyLabel={t("Preparing update…")}
        onConfirm={() => void update()}
        onCancel={() => setConfirmOpen(false)}
      >
        {t(
          "Lucern will briefly stop, install {{version}}, and reopen with the same settings. Active conversations must finish first.",
          { version: latestVersion ?? "" },
        )}
      </ConfirmDialog>

      <ConfirmDialog
        open={Boolean(confirmedRelease)}
        title={t("privateUpdates.desktopConfirmTitle", {
          version: confirmedVersion,
          defaultValue: "Download & install Lucern {{version}}?",
        })}
        confirmLabel={t("privateUpdates.downloadAndInstallConfirm", {
          defaultValue: "Download & install",
        })}
        busy={requesting}
        busyLabel={t("Preparing update…")}
        onConfirm={() => void startDesktopUpdate()}
        onCancel={() => setConfirmedRelease(null)}
      >
        {t("privateUpdates.desktopConfirmBody", {
          version: confirmedVersion,
          defaultValue:
            "Lucern will download the official {{version}} installer from GitHub, verify its SHA-256 checksum, and launch the upgrade wizard. All your local textbooks, notes, and settings remain intact.",
        })}
      </ConfirmDialog>
    </div>
  );
}

function CodeValue({ value }: { value: string }) {
  return (
    <code className="rounded-md bg-accent/60 px-2 py-1 text-[11.5px] tabular-nums text-[var(--foreground)]">
      {value}
    </code>
  );
}

function ResourceRow({
  title,
  description,
  href,
  icon,
}: {
  title: string;
  description: string;
  href: string;
  icon: React.ReactNode;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="group flex items-center justify-between gap-5 border-t border-border/50 py-3.5 first:border-t-0"
    >
      <div>
        <div className="text-[13.5px] font-medium text-[var(--foreground)]">
          {title}
        </div>
        <p className="mt-1 text-[12px] text-[var(--muted-foreground)]">
          {description}
        </p>
      </div>
      <span className="text-[var(--muted-foreground)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-[var(--foreground)]">
        {icon}
      </span>
    </a>
  );
}
