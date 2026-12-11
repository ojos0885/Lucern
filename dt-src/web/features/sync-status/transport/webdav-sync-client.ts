import { apiFetch, apiUrl } from "@/lib/api";

export type WebDavPreset = "jianguoyun" | "alist" | "nextcloud" | "custom";

export interface RollingBackupItem {
  filename: string;
  size_bytes: number;
  created_at: number;
}

export interface WebDavConfig {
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

export interface WebDavPushResponse {
  ok?: boolean;
  card_count?: number;
  event_count?: number;
  bytes_uploaded?: number;
  pushed_at?: number;
  detail?: string;
}

export interface WebDavPullResponse {
  ok?: boolean;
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

  constructor(message: string, status: number) {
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
    enabled: Boolean(raw.enabled),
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

async function readJsonPayload(res: Response): Promise<Record<string, unknown>> {
  const parsed: unknown = await res.json().catch(() => ({}));
  if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
    return parsed as Record<string, unknown>;
  }
  return {};
}

function throwIfNotOk(res: Response, data: Record<string, unknown>): void {
  if (res.ok) return;
  const detail =
    typeof data.detail === "string" && data.detail.trim()
      ? data.detail
      : `HTTP ${res.status}`;
  throw new WebDavSyncError(detail, res.status);
}

export async function getWebDavConfig(): Promise<WebDavConfig> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/config"),
    { cache: "no-store" },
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
  throwIfNotOk(res, data);
  return {
    ok: Boolean(data.ok),
    status: typeof data.status === "string" ? data.status : undefined,
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}

export async function pushWebDavSync(): Promise<WebDavPushResponse> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/push"),
    { method: "POST" },
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data);
  return {
    ok: typeof data.ok === "boolean" ? data.ok : undefined,
    card_count: typeof data.card_count === "number" ? data.card_count : undefined,
    event_count:
      typeof data.event_count === "number" ? data.event_count : undefined,
    bytes_uploaded:
      typeof data.bytes_uploaded === "number" ? data.bytes_uploaded : undefined,
    pushed_at: typeof data.pushed_at === "number" ? data.pushed_at : undefined,
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}

export async function pullWebDavSync(): Promise<WebDavPullResponse> {
  const res = await apiFetch(
    apiUrl("/api/question-notebook/practice/sync/webdav/pull"),
    { method: "POST" },
  );
  const data = await readJsonPayload(res);
  throwIfNotOk(res, data);
  return {
    ok: typeof data.ok === "boolean" ? data.ok : undefined,
    inserted_cards:
      typeof data.inserted_cards === "number" ? data.inserted_cards : undefined,
    updated_states:
      typeof data.updated_states === "number" ? data.updated_states : undefined,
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
  throwIfNotOk(res, data);
  return {
    ok: typeof data.ok === "boolean" ? data.ok : undefined,
    detail: typeof data.detail === "string" ? data.detail : undefined,
  };
}
