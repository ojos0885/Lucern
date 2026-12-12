import { apiFetch, apiUrl } from "@/lib/api";

export type WebDavPreset = "jianguoyun" | "alist" | "nextcloud" | "custom";

export interface RollingBackupItem {
  filename: string;
  size_bytes: number;
  created_at: number;
}

export interface WebDavRound {
  generation?: string;
  round_id?: string;
}

export interface WebDavConfig {
  generation?: string;
  last_round_status?: string;
  scope?: { auth_mode: string; owner_id: string; workspace_id: string };
  enabled: boolean;
  preset: WebDavPreset;
  base_url: string;
  remote_folder: string;
  username: string;
  password: string;
  has_password: boolean;
  allow_lan_webdav?: boolean;
  schema_version?: string;
  last_sync_at?: number | null;
  last_push_at: number | null;
  last_pull_at: number | null;
  last_status: string;
  rolling_backups: RollingBackupItem[];
}

export interface WebDavConfigUpdatePayload {
  enabled: boolean;
  preset: WebDavPreset;
  base_url: string;
  remote_folder: string;
  username: string;
  password: string;
  allow_lan_webdav: boolean;
}

export interface WebDavTestPayload {
  base_url: string;
  remote_folder: string;
  username: string;
  password: string;
  allow_lan_webdav: boolean;
}

export interface WebDavTestResponse {
  ok: boolean;
  status?: string;
  detail?: string;
}

export interface WebDavPushResponse extends WebDavRound {
  ok: true;
  round_complete?: boolean;
  card_count?: number;
  event_count?: number;
  bytes_uploaded?: number;
  pushed_at?: number;
  detail?: string;
}

export interface WebDavPullResponse extends WebDavRound {
  ok: true;
  inserted_cards?: number;
  updated_states?: number;
  detail?: string;
}

export interface WebDavRollbackResponse {
  ok?: boolean;
  detail?: string;
}

export class WebDavSyncError extends Error {
  readonly status: number;

  constructor(message: string, status: number, readonly missing?: WebDavRound) {
    super(message);
    this.name = "WebDavSyncError";
    this.status = status;
  }
}

function toWebDavPreset(value: unknown): WebDavPreset {
  if (
    value === "jianguoyun" ||
    value === "alist" ||
    value === "nextcloud" ||
    value === "custom"
  ) {
    return value;
  }
  return "custom";
}

function normalizeWebDavConfig(raw: Record<string, unknown>): WebDavConfig {
  const scope = raw.scope;
  if (typeof raw.enabled !== "boolean" || ("ok" in raw && raw.ok !== true) ||
      (raw.generation !== undefined && typeof raw.generation !== "string") ||
      (raw.last_round_status !== undefined && typeof raw.last_round_status !== "string") ||
      (scope !== undefined && (!isRecord(scope) || typeof scope.owner_id !== "string" ||
        typeof scope.auth_mode !== "string" || typeof scope.workspace_id !== "string"))) {
    throw new WebDavSyncError("Invalid WebDAV configuration", 502);
  }
  const rawBackups = Array.isArray(raw.rolling_backups) ? raw.rolling_backups : [];
  const rolling_backups: RollingBackupItem[] = rawBackups
    .map((item) => {
      const rec =
        item && typeof item === "object" ? (item as Record<string, unknown>) : {};
      return {
        filename: typeof rec.filename === "string" ? rec.filename : "",
        size_bytes: Number(rec.size_bytes ?? 0),
        created_at: Number(rec.created_at ?? 0),
      };
    })
    .filter((bk) => bk.filename.length > 0);

  return {
    enabled: raw.enabled,
    scope: scope as WebDavConfig["scope"],
    generation: typeof raw.generation === "string" ? raw.generation : undefined,
    last_round_status: typeof raw.last_round_status === "string" ? raw.last_round_status : undefined,
    preset: toWebDavPreset(raw.preset),
    base_url: typeof raw.base_url === "string" ? raw.base_url : "",
    remote_folder:
      typeof raw.remote_folder === "string" ? raw.remote_folder : "Lucern",
    username: typeof raw.username === "string" ? raw.username : "",
    password: typeof raw.password === "string" ? raw.password : "",
    has_password: Boolean(raw.has_password),
    allow_lan_webdav: Boolean(raw.allow_lan_webdav),
    schema_version:
      typeof raw.schema_version === "string"
        ? raw.schema_version
        : "lucern.sync.v3",
    last_sync_at: typeof raw.last_sync_at === "number" ? raw.last_sync_at : null,
    last_push_at: typeof raw.last_push_at === "number" ? raw.last_push_at : null,
    last_pull_at: typeof raw.last_pull_at === "number" ? raw.last_pull_at : null,
    last_status: typeof raw.last_status === "string" ? raw.last_status : "",
    rolling_backups,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

async function readJsonPayload(res: Response): Promise<Record<string, unknown>> {
  const parsed: unknown = await res.json().catch(() => null);
  if (!isRecord(parsed)) throw new WebDavSyncError("Invalid WebDAV response", res.status);
  return parsed;
}

function throwIfNotOk(res: Response, data: Record<string, unknown>, action = false): void {
  if (res.ok && (!action || data.ok === true)) return;
  const detail = data.detail;
  if (res.status === 404 && isRecord(detail) && detail.code === "webdav_snapshot_missing" &&
      typeof detail.generation === "string" && detail.generation &&
      typeof detail.round_id === "string" && detail.round_id) {
    throw new WebDavSyncError("Snapshot missing", 404, {
      generation: detail.generation, round_id: detail.round_id,
    });
  }
  throw new WebDavSyncError(
    typeof detail === "string" && detail.trim() ? detail : `HTTP ${res.status}`, res.status,
  );
}

function requestOptions(round: WebDavRound, signal?: AbortSignal): RequestInit {
  const headers = new Headers();
  if (round.generation) headers.set("X-Lucern-WebDAV-Generation", round.generation);
  if (round.round_id) headers.set("X-Lucern-WebDAV-Round", round.round_id);
  return { method: "POST", headers, signal };
}

function checkResult(data: Record<string, unknown>, fields: string[]) {
  if (fields.some(key => typeof data[key] !== "number" || !Number.isFinite(data[key]) || data[key] < 0)) {
    throw new WebDavSyncError("Incomplete WebDAV response", 502);
  }
}

export async function getWebDavConfig(signal?: AbortSignal): Promise<WebDavConfig> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/config"),
    { cache: "no-store", signal },
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data);
  return normalizeWebDavConfig(data);
}

export async function saveWebDavConfig(
  payload: WebDavConfigUpdatePayload,
): Promise<WebDavConfig> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/config"),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data);
  return normalizeWebDavConfig(data);
}

export async function testWebDavConfig(
  payload: WebDavTestPayload,
): Promise<WebDavTestResponse> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/test"),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data, true);
  return {
    ok: true,
    status: typeof data.status === "string" ? data.status : undefined,
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}

export async function pushWebDavSync(
  round: WebDavRound = {}, signal?: AbortSignal,
): Promise<WebDavPushResponse> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/push"), requestOptions(round, signal),
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data, true);
  checkResult(data, ["card_count", "event_count", "bytes_uploaded", "pushed_at"]);
  if (round.round_id && (data.round_complete !== true || data.generation !== round.generation)) {
    throw new WebDavSyncError("WebDAV round not confirmed", 409);
  }
  return {
    ok: true, round_complete: data.round_complete === true,
    card_count: Number(data.card_count), event_count: Number(data.event_count),
    bytes_uploaded: Number(data.bytes_uploaded), pushed_at: Number(data.pushed_at),
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}

export async function pullWebDavSync(
  round: WebDavRound = {}, signal?: AbortSignal,
): Promise<WebDavPullResponse> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/pull"), requestOptions(round, signal),
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data, true);
  checkResult(data, ["inserted_cards", "updated_states", "pulled_at"]);
  if (round.generation && (data.generation !== round.generation ||
      typeof data.round_id !== "string" || !data.round_id)) {
    throw new WebDavSyncError("Missing WebDAV pull receipt", 409);
  }
  return {
    ok: true,
    generation: typeof data.generation === "string" ? data.generation : undefined,
    round_id: typeof data.round_id === "string" ? data.round_id : undefined,
    inserted_cards: Number(data.inserted_cards), updated_states: Number(data.updated_states),
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}

export async function rollbackWebDavSync(
  backupKey: string,
): Promise<WebDavRollbackResponse> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/rollback"),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: backupKey }),
    },
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data, true);
  return {
    ok: true,
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}
