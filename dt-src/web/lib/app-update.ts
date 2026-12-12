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
  manifest_sha256?: string;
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
}

interface DesktopUpdatePreloadBridge {
  updateCapabilities?: () => Promise<DesktopUpdateCapabilities>;
  stageRuntimeUpdate?: (input: {
    manifestPath: string;
    manifestSha256?: string;
  }) => Promise<{ ok: boolean; runtimeId?: string; coreVersion?: string; code?: string }>;
  restartForUpdate?: (input: {
    mode: "runtime" | "installer";
    installerPath?: string;
  }) => Promise<{ ok: boolean; mode: "runtime" | "installer"; runtimeId?: string }>;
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
  desktop_installer_supported?: boolean;
  desktop_runtime_supported?: boolean;
}

/** A release tag alone cannot identify a locally adapted private build. */
export function appUpdateIndicator(status: AppUpdateStatus | null, error = "") {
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

export async function applyDesktopUpdate(): Promise<DesktopUpdateState> {
  const bridge = getDesktopUpdateBridge();
  let preferRuntime = false;
  let shellVersion = "";
  if (bridge?.updateCapabilities) {
    try {
      const caps = await bridge.updateCapabilities();
      preferRuntime = Boolean(caps?.runtimeHotSwitch);
      shellVersion = caps?.shellVersion || "";
    } catch {
      throw new Error("report_failed");
    }
  }
  const response = await apiFetch(apiUrl("/api/system/update/desktop/apply"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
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
  const key = state.manifest_sha256 || state.manifest_path;
  const existing = stagingInFlight.get(key);
  if (existing) return existing;

  const task = (async () => {
    const bridge = getDesktopUpdateBridge();
    let report: Parameters<typeof completeDesktopRuntimeStaging>[0];
    if (!bridge?.stageRuntimeUpdate) {
      report = { ok: false, error: "staging_unsupported", fallback_to_installer: true };
    } else {
      try {
        const result = await bridge.stageRuntimeUpdate({
          manifestPath: state.manifest_path!, manifestSha256: state.manifest_sha256,
        });
        const code = result?.code || "integrity_failed";
        report = result?.ok && result.runtimeId
          ? { ok: true, runtime_id: result.runtimeId }
          : { ok: false, error: code, fallback_to_installer: ["shell_incompatible", "staging_unsupported"].includes(code) };
      } catch {
        report = { ok: false, error: "report_failed", fallback_to_installer: false };
      }
    }
    report.manifest_sha256 = state.manifest_sha256;
    // A lost acknowledgement must never be reinterpreted as a failed installation.
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        return await completeDesktopRuntimeStaging(report);
      } catch {
        const observed = await fetchDesktopUpdateStatus().catch(() => null);
        if (observed && observed.status !== "staging") return observed;
        if (observed && (observed.manifest_sha256 || observed.manifest_path) !== key) break;
      }
    }
    throw new Error("report_failed");
  })().finally(() => {
    stagingInFlight.delete(key);
  });

  stagingInFlight.set(key, task);
  return task;
}

export async function restartDesktopForUpdate(
  state: DesktopUpdateState,
): Promise<DesktopUpdateState> {
  const bridge = getDesktopUpdateBridge();
  const mode: "runtime" | "installer" =
    state.strategy === "runtime" ? "runtime" : "installer";

  if (bridge?.restartForUpdate) {
    await bridge.restartForUpdate(
      mode === "runtime"
        ? { mode: "runtime" }
        : { mode: "installer", installerPath: state.installer_path },
    );
    const restarting: DesktopUpdateState = {
      ...state,
      status: "restarting",
      error: "",
    };
    publishDesktopUpdateState(restarting);
    void apiFetch(apiUrl("/api/system/update/desktop/restart"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ handled_by_shell: true }),
    }).catch(() => {});
    return restarting;
  }

  const response = await apiFetch(apiUrl("/api/system/update/desktop/restart"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handled_by_shell: false }),
  });
  if (!response.ok) throw await responseError(response);
  const next = (await response.json()) as DesktopUpdateState;
  publishDesktopUpdateState(next);
  return next;
}
