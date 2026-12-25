import { apiFetch, apiUrl } from "@/lib/api";

export type InstallMode = "pypi" | "source" | "docker" | "unknown";
export type UpdateJobStatus =
  | "pending"
  | "handoff"
  | "running"
  | "restarting"
  | "succeeded"
  | "failed";

export interface UpdateRelease {
  version: string;
  name: string;
  published_at: string;
  url: string;
  excerpt: string;
  migration_warning: boolean;
  candidate_key?: string;
  installer_url?: string;
  installer_name?: string;
  installer_size?: number;
  checksums_url?: string;
  runtime_manifest_url?: string;
  runtime_manifest_name?: string;
  runtime_archive_url?: string;
  runtime_archive_name?: string;
  runtime_archive_size?: number;
}

export type DesktopUpdateStatus =
  | "idle"
  | "downloading"
  | "verifying"
  | "staging"
  | "ready_to_restart"
  | "restarting"
  | "launching"
  | "launched"
  | "failed";

export type DesktopUpdateStrategy = "" | "runtime" | "installer";

export interface DesktopUpdateState {
  status: DesktopUpdateStatus;
  strategy?: DesktopUpdateStrategy;
  version: string;
  installer_name: string;
  downloaded_bytes: number;
  total_bytes: number;
  percent: number;
  installer_path: string;
  manifest_path?: string;
  delta_manifest_path?: string;
  delta_base_path?: string;
  archive_sha256?: string;
  manifest_sha256?: string;
  installer_sha256?: string;
  operation_id?: string;
  runtime_id?: string;
  failure_cause?: string;
  residual_files?: string[];
  error: string;
  updated_at: string;
}

export interface DesktopUpdateCapabilities {
  mode: "bundled" | "attached";
  platform: string;
  arch: string;
  shellVersion: string;
  coreVersion: string;
  runtimeHotSwitch: boolean;
  silentInstaller: boolean;
  canDiscardUpdate?: boolean;
  storeManaged?: boolean;
  storeUpdatesUri?: string | null;
  lastUpdate?: {
    expectedRuntimeId: string;
    actualRuntimeId: string;
    fallbackReason: string;
  } | null;
}

interface CandidateIdentity {
  operationId?: string;
  version?: string;
  runtimeId?: string;
  manifestSha256?: string;
  installerSha256?: string;
}

interface DesktopUpdatePreloadBridge {
  updateCapabilities?: () => Promise<DesktopUpdateCapabilities>;
  openStoreUpdates?: () => Promise<{ ok: boolean; uri?: string; code?: string }>;
  stageDeltaUpdate?: (input: {
    operationId?: string;
    deltaManifestPath: string;
    baseArchivePath: string;
    targetFileName: string;
    expectedSha256: string;
    localPatch: true;
  }) => Promise<{ ok: boolean; targetSha256?: string }>;
  stageRuntimeUpdate?: (input: CandidateIdentity & {
    manifestPath: string;
  }) => Promise<{ ok: boolean; runtimeId?: string; coreVersion?: string; code?: string }>;
  restartForUpdate?: (input: CandidateIdentity & {
    abandon?: boolean;
    mode: "runtime" | "installer";
    installerPath?: string;
  }) => Promise<{ ok: boolean; mode?: "runtime" | "installer"; runtimeId?: string; abandoned?: boolean }>;
}

export interface UpdateJob {
  id: string;
  status: UpdateJobStatus;
  current_version: string;
  target_version: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  restart_count: number;
}

export interface AppUpdateStatus {
  current_version: string;
  check_enabled: boolean;
  checked_at: string;
  cached: boolean;
  check_error: string;
  update_available: boolean;
  release: UpdateRelease | null;
  repository?: {
    repository: string;
    url: string;
    branch: string;
    current_revision: string;
    latest_revision: string;
    comparison: "identical" | "behind" | "ahead" | "diverged" | "modified" | "unknown";
    dirty: boolean;
    compare_url: string;
    checked: boolean;
  };
  installation: {
    mode: InstallMode;
    automatic_update: boolean;
    command: string;
    reason: string;
  };
  launcher_managed: boolean;
  is_admin: boolean;
  job: UpdateJob | null;
  desktop_update?: DesktopUpdateState | null;
  desktop_release_status?: "unverified" | "current" | "source" | "preparing" | "installable";
  desktop_installer_supported?: boolean;
  desktop_runtime_supported?: boolean;
}

function desktopVersion(value: string) {
  const match = /^v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(?:\.(0|[1-9][0-9]{0,8}))?$/.exec(value?.trim());
  return match ? match.slice(1).map(part => Number(part ?? 0)) : null;
}

function newerThan(target: string, current: string) {
  const next = desktopVersion(target);
  const running = desktopVersion(current);
  if (!next || !running) return false;
  const index = next.findIndex((part, i) => running[i] !== part);
  return index >= 0 && next[index] > running[index];
}

/** Keep the repository indicator independent of the installable package. */
export function desktopReleaseStatus(
  status: AppUpdateStatus | null,
  caps: DesktopUpdateCapabilities | null | undefined,
): NonNullable<AppUpdateStatus["desktop_release_status"]> {
  if (!status || status.check_error || caps === undefined || status.desktop_release_status === "unverified") {
    return "unverified";
  }
  if (caps?.storeManaged) {
    return "current";
  }
  const { release, repository } = status;
  if (repository && (repository.dirty || !["behind", "identical"].includes(repository.comparison))) {
    return "unverified";
  }
  const versions = [status.current_version, ...(caps ? [caps.coreVersion, caps.shellVersion] : [])];
  if (!release || !versions.every(current => newerThan(release.version, current))) {
    return status.update_available ? "source" : "current";
  }
  if (status.desktop_release_status && status.desktop_release_status !== "installable") {
    return status.desktop_release_status;
  }
  const runtime = status.desktop_runtime_supported && caps?.runtimeHotSwitch &&
    release.runtime_manifest_url && release.runtime_archive_url;
  const installer = status.desktop_installer_supported && (caps?.silentInstaller ?? true) && release.installer_url;
  return release.checksums_url && (runtime || installer) ? "installable" : "preparing";
}

/** A release tag alone cannot identify a locally adapted private build. */
export function appUpdateIndicator(
  status: AppUpdateStatus | null,
  error = "",
  options?: { storeManaged?: boolean },
) {
  if (options?.storeManaged) {
    return { kind: "current", label: "privateUpdates.storeManagedStatus" } as const;
  }
  if (error || status?.check_error) return { kind: "error", label: "Status check failed" } as const;
  const source = status?.repository;
  if (source?.checked) {
    if (source.comparison === "identical" && !source.dirty) return { kind: "current", label: "Up to date" } as const;
    if (source.comparison === "behind" && !source.dirty) return { kind: "update", label: "Update available" } as const;
    return { kind: "unknown", label: "privateUpdates.unverified" } as const;
  }
  if (status && !status.check_enabled) return { kind: "disabled", label: "Version checks are disabled." } as const;
  return { kind: "unknown", label: status ? "Not checked yet" : "Checking..." } as const;
}

export interface AppUpdateStatusSignal {
  status?: AppUpdateStatus;
  error: string;
}

type AppUpdateStatusListener = (signal: AppUpdateStatusSignal) => void;

const appUpdateStatusListeners = new Set<AppUpdateStatusListener>();

function publishAppUpdateStatus(signal: AppUpdateStatusSignal): void {
  for (const listener of appUpdateStatusListeners) listener(signal);
}

/** Keep compact version surfaces in sync with checks performed on the About page. */
export function subscribeAppUpdateStatus(
  listener: AppUpdateStatusListener,
): () => void {
  appUpdateStatusListeners.add(listener);
  return () => appUpdateStatusListeners.delete(listener);
}

async function responseError(response: Response): Promise<Error> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === "string") return new Error(payload.detail);
  } catch {
    // Fall through to the status-only message for non-JSON responses.
  }
  return new Error(`Update request failed (HTTP ${response.status})`);
}

async function readStatus(response: Response): Promise<AppUpdateStatus> {
  if (!response.ok) {
    const error = await responseError(response);
    publishAppUpdateStatus({ error: error.message });
    throw error;
  }
  try {
    const status = (await response.json()) as AppUpdateStatus;
    publishAppUpdateStatus({ status, error: status.check_error });
    return status;
  } catch (cause) {
    const error =
      cause instanceof Error
        ? cause
        : new Error("Unable to read update status");
    publishAppUpdateStatus({ error: error.message });
    throw error;
  }
}

export async function fetchAppUpdateStatus(
  signal?: AbortSignal,
): Promise<AppUpdateStatus> {
  return readStatus(
    await apiFetch(apiUrl("/api/system/update"), {
      cache: "no-store",
      signal,
    }),
  );
}

export async function checkAppUpdate(): Promise<AppUpdateStatus> {
  return readStatus(
    await apiFetch(apiUrl("/api/system/update/check"), {
      method: "POST",
    }),
  );
}

export async function setAppUpdateChecks(
  enabled: boolean,
): Promise<AppUpdateStatus> {
  return readStatus(
    await apiFetch(apiUrl("/api/system/update/settings"), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    }),
  );
}

export async function requestAppUpdate(): Promise<UpdateJob> {
  const response = await apiFetch(apiUrl("/api/system/update"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirmation: "update-and-restart" }),
  });
  if (!response.ok) throw await responseError(response);
  return (await response.json()) as UpdateJob;
}

export async function fetchAppUpdateJob(
  signal?: AbortSignal,
): Promise<UpdateJob | null> {
  const response = await apiFetch(apiUrl("/api/system/update/job"), {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw await responseError(response);
  return (await response.json()) as UpdateJob | null;
}

export function updateJobIsActive(status: UpdateJobStatus): boolean {
  return ["pending", "handoff", "running", "restarting"].includes(status);
}

export function desktopUpdateIsActive(
  status?: DesktopUpdateStatus | null,
): boolean {
  return (
    status === "downloading" ||
    status === "verifying" ||
    status === "staging" ||
    status === "launching" ||
    status === "restarting"
  );
}

export function getDesktopUpdateBridge(): DesktopUpdatePreloadBridge | null {
  if (typeof window === "undefined") return null;
  const candidate = (
    window as unknown as { deeptutorDesktop?: DesktopUpdatePreloadBridge }
  ).deeptutorDesktop;
  return candidate && typeof candidate === "object" ? candidate : null;
}

export async function openMicrosoftStoreUpdates(): Promise<boolean> {
  const bridge = getDesktopUpdateBridge();
  if (!bridge?.openStoreUpdates) return false;
  try {
    const result = await bridge.openStoreUpdates();
    return Boolean(result?.ok);
  } catch {
    return false;
  }
}

type DesktopUpdateStateListener = (state: DesktopUpdateState) => void;
const desktopUpdateStateListeners = new Set<DesktopUpdateStateListener>();
const stagingInFlight = new Map<string, Promise<DesktopUpdateState>>();

export function publishDesktopUpdateState(state: DesktopUpdateState): void {
  for (const listener of desktopUpdateStateListeners) listener(state);
}

export function subscribeDesktopUpdateState(
  listener: DesktopUpdateStateListener,
): () => void {
  desktopUpdateStateListeners.add(listener);
  return () => desktopUpdateStateListeners.delete(listener);
}

export async function fetchDesktopUpdateStatus(
  signal?: AbortSignal,
): Promise<DesktopUpdateState> {
  const response = await apiFetch(apiUrl("/api/system/update/desktop"), {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw await responseError(response);
  const state = (await response.json()) as DesktopUpdateState;
  publishDesktopUpdateState(state);
  return state;
}

export async function applyDesktopUpdate(confirmed?: UpdateRelease): Promise<DesktopUpdateState> {
  const bridge = getDesktopUpdateBridge();
  let preferRuntime = false;
  let shellVersion = "";
  let coreVersion = "";
  if (bridge?.updateCapabilities) {
    try {
      const caps = await bridge.updateCapabilities();
      preferRuntime = Boolean(caps?.runtimeHotSwitch);
      shellVersion = caps?.shellVersion || "";
      coreVersion = caps?.coreVersion || "";
    } catch {
      throw new Error("report_failed");
    }
  }
  if (confirmed && bridge?.updateCapabilities &&
      ![coreVersion, shellVersion].every(version => newerThan(confirmed.version, version))) {
    throw new Error("privateUpdates.alreadyUpToDate");
  }
  const response = await apiFetch(apiUrl("/api/system/update/desktop/apply"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...(confirmed && {
        target_version: confirmed.version,
        release_key: confirmed.candidate_key,
        core_version: coreVersion,
      }),
      confirmation: "update-and-restart",
      prefer_runtime: preferRuntime,
      shell_version: shellVersion,
    }),
  });
  if (!response.ok) throw await responseError(response);
  const state = (await response.json()) as DesktopUpdateState;
  publishDesktopUpdateState(state);
  return state;
}

export async function completeDesktopRuntimeStaging(payload: {
  ok: boolean;
  runtime_id?: string;
  error?: string;
  manifest_sha256?: string;
  fallback_to_installer?: boolean;
  operation_id?: string;
}): Promise<DesktopUpdateState> {
  const response = await apiFetch(
    apiUrl("/api/system/update/desktop/stage-complete"),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) throw await responseError(response);
  const state = (await response.json()) as DesktopUpdateState;
  publishDesktopUpdateState(state);
  return state;
}

function candidateIdentity(state: DesktopUpdateState): CandidateIdentity {
  if (!state.operation_id) return {};
  const operationId = state.operation_id;
  return state.strategy === "runtime"
    ? { operationId, version: state.version.replace(/^v/, ""), runtimeId: state.runtime_id, manifestSha256: state.manifest_sha256 }
    : { operationId, version: state.version, installerSha256: state.installer_sha256 };
}

function stagingKey(state: DesktopUpdateState) {
  return JSON.stringify([state.operation_id, state.manifest_sha256 || state.manifest_path, state.delta_manifest_path]);
}

async function materializeRuntime(
  bridge: DesktopUpdatePreloadBridge,
  state: DesktopUpdateState,
): Promise<boolean> {
  if (!state.delta_manifest_path) return true;
  if (!bridge.stageDeltaUpdate || !state.delta_base_path || !state.archive_sha256) return false;
  try {
    const result = await bridge.stageDeltaUpdate({
      operationId: state.operation_id,
      deltaManifestPath: state.delta_manifest_path,
      baseArchivePath: state.delta_base_path,
      targetFileName: state.installer_name,
      expectedSha256: state.archive_sha256,
      localPatch: true,
    });
    return result?.ok && result.targetSha256 === state.archive_sha256;
  } catch {
    return false;
  }
}

/** Single-flight bridge from verified downloaded manifest -> Electron parallel runtime staging. */
export function ensureDesktopRuntimeStaged(
  state: DesktopUpdateState,
): Promise<DesktopUpdateState> {
  if (
    state.status !== "staging" ||
    state.strategy !== "runtime" ||
    !state.manifest_path
  ) {
    return Promise.resolve(state);
  }
  const key = stagingKey(state);
  const existing = stagingInFlight.get(key);
  if (existing) return existing;

  const task = (async () => {
    const bridge = getDesktopUpdateBridge();
    let report: Parameters<typeof completeDesktopRuntimeStaging>[0];
    if (!bridge?.stageRuntimeUpdate) {
      report = { ok: false, error: "staging_unsupported", fallback_to_installer: !state.operation_id };
    } else if (!(await materializeRuntime(bridge, state))) {
      report = { ok: false, error: "delta_unavailable", fallback_to_installer: false };
    } else {
      try {
        const result = await bridge.stageRuntimeUpdate({
          manifestPath: state.manifest_path!, manifestSha256: state.manifest_sha256,
          ...candidateIdentity(state),
        });
        const code = result?.code || "integrity_failed";
        const matches = !state.operation_id || (result.runtimeId === state.runtime_id &&
          result.coreVersion === state.version.replace(/^v/, ""));
        report = result?.ok && result.runtimeId && matches
          ? { ok: true, runtime_id: result.runtimeId }
          : { ok: false, error: code, fallback_to_installer: code === "shell_incompatible" || (!state.operation_id && code === "staging_unsupported") };
      } catch {
        report = { ok: false, error: "report_failed", fallback_to_installer: false };
      }
    }
    report.manifest_sha256 = state.manifest_sha256;
    report.operation_id = state.operation_id;
    // A lost acknowledgement must never be reinterpreted as a failed installation.
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        return await completeDesktopRuntimeStaging(report);
      } catch {
        const observed = await fetchDesktopUpdateStatus().catch(() => null);
        if (observed && observed.status !== "staging") return observed;
        if (observed && stagingKey(observed) !== key) break;
      }
    }
    throw new Error("report_failed");
  })().finally(() => {
    stagingInFlight.delete(key);
  });

  stagingInFlight.set(key, task);
  return task;
}

function handoffInput(state: DesktopUpdateState) {
  return state.strategy === "runtime"
    ? { mode: "runtime" as const, ...candidateIdentity(state) }
    : { mode: "installer" as const, installerPath: state.installer_path, ...candidateIdentity(state) };
}

async function reportHandoff(
  state: DesktopUpdateState, handled: boolean, action?: "abandon" | "failed",
): Promise<DesktopUpdateState> {
  const response = await apiFetch(apiUrl("/api/system/update/desktop/restart"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      handled_by_shell: handled,
      ...(state.operation_id && {
        operation_id: state.operation_id,
        target_version: state.version,
        sha256: state.strategy === "runtime" ? state.manifest_sha256 : state.installer_sha256,
        runtime_id: state.strategy === "runtime" ? state.runtime_id : undefined,
        action,
      }),
    }),
  });
  if (!response.ok) throw await responseError(response);
  const next = (await response.json()) as DesktopUpdateState;
  if (!handled || action) publishDesktopUpdateState(next);
  return next;
}

export async function abandonDesktopUpdate(state: DesktopUpdateState) {
  const bridge = getDesktopUpdateBridge();
  // An older shell would interpret an unknown flag as a restart.
  if (!state.operation_id || state.status !== "ready_to_restart" || !bridge?.restartForUpdate ||
      !(await bridge.updateCapabilities?.())?.canDiscardUpdate) {
    throw new Error("privateUpdates.notReadyToRestart");
  }
  const result = await bridge.restartForUpdate({ ...handoffInput(state), abandon: true });
  if (!result?.ok || !result.abandoned) throw new Error("privateUpdates.notReadyToRestart");
  return reportHandoff(state, true, "abandon");
}

const restarts = new Map<string, Promise<DesktopUpdateState>>();

// About and the ready notification can submit the same restart concurrently.
// A duplicate must never report a busy shell as a failed installer launch.
export function restartDesktopForUpdate(state: DesktopUpdateState): Promise<DesktopUpdateState> {
  const key = JSON.stringify(handoffInput(state));
  const pending = restarts.get(key);
  if (pending) return pending;
  const task = restartCandidate(state).finally(() => restarts.delete(key));
  restarts.set(key, task);
  return task;
}

async function restartCandidate(state: DesktopUpdateState): Promise<DesktopUpdateState> {
  if (state.status !== "ready_to_restart") throw new Error("privateUpdates.notReadyToRestart");
  const bridge = getDesktopUpdateBridge();
  if (!bridge?.restartForUpdate) return reportHandoff(state, false);

  const input = handoffInput(state);
  try {
    const accepted = await bridge.restartForUpdate(input);
    if (!accepted?.ok || accepted.mode !== input.mode ||
        (state.operation_id && input.mode === "runtime" && accepted.runtimeId !== state.runtime_id)) {
      throw new Error("privateUpdates.notReadyToRestart");
    }
  } catch {
    if (input.mode === "installer" && state.operation_id) {
      // The shell is still alive. Release only this failed attempt for retry.
      return reportHandoff(state, true, "failed");
    }
    throw new Error("privateUpdates.notReadyToRestart");
  }
  const restarting: DesktopUpdateState = { ...state, status: "restarting", error: "" };
  publishDesktopUpdateState(restarting);
  void reportHandoff(state, true).catch(() => {});
  return restarting;
}
