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
}

export type DesktopUpdateStatus =
  | "idle"
  | "downloading"
  | "verifying"
  | "launching"
  | "launched"
  | "failed";

export interface DesktopUpdateState {
  status: DesktopUpdateStatus;
  version: string;
  installer_name: string;
  downloaded_bytes: number;
  total_bytes: number;
  percent: number;
  installer_path: string;
  error: string;
  updated_at: string;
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
  return status === "downloading" || status === "verifying" || status === "launching";
}

export async function fetchDesktopUpdateStatus(
  signal?: AbortSignal,
): Promise<DesktopUpdateState> {
  const response = await apiFetch(apiUrl("/api/system/update/desktop"), {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw await responseError(response);
  return (await response.json()) as DesktopUpdateState;
}

export async function applyDesktopUpdate(): Promise<DesktopUpdateState> {
  const response = await apiFetch(apiUrl("/api/system/update/desktop/apply"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirmation: "update-and-restart" }),
  });
  if (!response.ok) throw await responseError(response);
  return (await response.json()) as DesktopUpdateState;
}
