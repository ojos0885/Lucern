/**
 * Three-Tier Deterministic Sync Client + Safari ITP 7-Day Storage Durability Guard (R88 · M5).
 *
 * - Evaluates `window.isSecureContext`, A2HS `display-mode: standalone`, Safari/WebKit
 *   ITP 7-day script-writable storage eviction risk, and `navigator.storage.persist()`.
 * - Provides SHA-256 content-addressed blob uploads (with HEAD deduplication check),
 *   Pocket Photo-Inbox & Web-Clipper capture CRUD, offline outbox queue, and unified
 *   three-tier Lamport delta sync (`/api/sync/delta`).
 */

import { apiRequest } from "@/shared/api/typed-client";
import { apiFetch, apiUrl } from "@/shared/api/client";
import { readPrincipalLocal, writePrincipalLocal } from "@/lib/principal-storage";

export type StorageDurabilityState =
  | "durable"
  | "at_risk_itp_7day"
  | "non_secure_lan"
  | "best_effort";

export interface StorageDurabilityReport {
  status: StorageDurabilityState;
  isSecureContext: boolean;
  isStandalonePwa: boolean;
  isSafariWebKit: boolean;
  persisted: boolean;
  opfsAvailable: boolean;
}

export type CaptureKind = "photo" | "web_clip" | "quick_note";

export interface PocketCaptureItem {
  id: string;
  kind: CaptureKind;
  title: string;
  content: string;
  source_url: string;
  blob_sha256: string;
  blob_mime: string;
  material_id: string;
  locator: number;
  tags: string[];
  device_id: string;
  created_at: number;
  updated_at: number;
  lamport_ts: number;
  deleted?: boolean;
}

export interface BlobUploadResponse {
  sha256: string;
  mime: string;
  size_bytes: number;
  deduplicated: boolean;
}

export interface UnifiedDeltaResponse {
  schema: "lucern.sync.v2";
  cognition: { schema_version: number; kcs: unknown[]; events: unknown[]; next_seq: number; has_more: boolean };
  deleted_sync_keys: { sync_key: string; material_id: string; deleted_at: number; sync_seq: number }[];
  tombstone_hwm: number;
  tombstones_has_more: boolean;
  captures: {
    applied: number;
    acked_ids?: string[];
    lamport_hwm: number;
    deltas: PocketCaptureItem[];
  };
  fsrs_and_meta?: {
    revlog_applied: number;
    revlog_acked_ids: string[];
    revlog_hwm: number;
    revlog_deltas: unknown[];
    paper_meta_applied: number;
    paper_meta_hwm: number;
    paper_meta_deltas: unknown[];
  };
  blobs: { blob_count: number; total_bytes: number };
}

const OUTBOX_KEY = "dt.sync.pocketOutbox.v1";
const CURSOR_KEY = "dt.sync.captureCursor.v1";

export function detectSafariWebKit(ua?: string): boolean {
  const agent =
    ua ?? (typeof navigator !== "undefined" ? navigator.userAgent : "");
  if (!agent) return false;
  // Every browser on iOS/iPadOS (including CriOS, FxiOS, EdgiOS) runs Apple WebKit
  // and is subject to 7-day ITP script-writable storage eviction.
  if (/\b(?:iPhone|iPad|iPod)\b/i.test(agent)) {
    return true;
  }
  const isWebKit = /AppleWebKit/i.test(agent);
  const isNonSafari = /Chrome|Chromium|CriOS|Edg|OPR|Firefox|FxiOS/i.test(agent);
  return isWebKit && !isNonSafari;
}

export function isStandaloneDisplayMode(): boolean {
  if (typeof window === "undefined") return false;
  const navStandalone = Boolean(
    (window.navigator as Navigator & { standalone?: boolean }).standalone,
  );
  const mediaStandalone =
    typeof window.matchMedia === "function" &&
    window.matchMedia("(display-mode: standalone)").matches;
  return navStandalone || mediaStandalone;
}

export async function inspectStorageDurability(
  requestPersist = false,
): Promise<StorageDurabilityReport> {
  if (typeof window === "undefined") {
    return {
      status: "best_effort",
      isSecureContext: true,
      isStandalonePwa: false,
      isSafariWebKit: false,
      persisted: false,
      opfsAvailable: false,
    };
  }
  const secure = Boolean(window.isSecureContext);
  const standalone = isStandaloneDisplayMode();
  const safari = detectSafariWebKit();
  const storage = typeof navigator !== "undefined" ? navigator.storage : undefined;
  const opfsAvailable = Boolean(
    secure && storage && typeof storage.getDirectory === "function",
  );

  let persisted = false;
  if (secure && storage) {
    try {
      if (typeof storage.persisted === "function") {
        persisted = await storage.persisted();
      }
      if (!persisted && requestPersist && typeof storage.persist === "function") {
        persisted = await storage.persist();
      }
    } catch {
      persisted = false;
    }
  }

  let status: StorageDurabilityState;
  if (!secure) {
    status = "non_secure_lan";
  } else if (persisted) {
    status = "durable";
  } else if (safari && !standalone) {
    status = "at_risk_itp_7day";
  } else {
    status = "best_effort";
  }

  return {
    status,
    isSecureContext: secure,
    isStandalonePwa: standalone,
    isSafariWebKit: safari,
    persisted,
    opfsAvailable,
  };
}

export async function computeSha256Hex(buffer: ArrayBuffer): Promise<string | null> {
  if (
    typeof crypto === "undefined" ||
    !crypto.subtle ||
    typeof crypto.subtle.digest !== "function"
  ) {
    return null;
  }
  try {
    const hashBuf = await crypto.subtle.digest("SHA-256", buffer);
    const bytes = new Uint8Array(hashBuf);
    return Array.from(bytes)
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  } catch {
    return null;
  }
}

export function syncBlobUrl(sha256: string): string {
  return apiUrl(`/api/sync/blobs/${encodeURIComponent(sha256)}`);
}

async function parseErr(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: string };
    if (body?.detail) return body.detail;
  } catch {
    // ignore
  }
  return `HTTP ${res.status}`;
}

export async function uploadSyncBlob(file: Blob, filename = "capture.png"): Promise<BlobUploadResponse> {
  // Fast HEAD deduplication when WebCrypto SHA-256 is available in Secure Context.
  try {
    const arr = await file.arrayBuffer();
    const sha = await computeSha256Hex(arr);
    if (sha) {
      const headRes = await apiFetch(syncBlobUrl(sha), {
        method: "HEAD",
        skipAuthRedirect: true,
      });
      if (headRes.ok) {
        return {
          sha256: sha,
          mime: headRes.headers.get("content-type") || file.type || "image/png",
          size_bytes: Number(headRes.headers.get("content-length") || file.size),
          deduplicated: true,
        };
      }
    }
  } catch {
    // fall through to normal upload
  }

  const form = new FormData();
  form.append("file", file, filename);
  const res = await apiFetch(apiUrl("/api/sync/blobs"), {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error(await parseErr(res));
  return (await res.json()) as BlobUploadResponse;
}

export async function listPocketCaptures(params?: {
  sinceLamport?: number;
  limit?: number;
}): Promise<{
  captures: PocketCaptureItem[];
  lamport_hwm: number;
  blobs: { blob_count: number; total_bytes: number };
}> {
  return apiRequest("get", "/api/sync/captures", {
    query: { since_lamport: params?.sinceLamport, limit: params?.limit },
    skipAuthRedirect: true,
  });
}

export async function createPocketCapture(payload: {
  id?: string;
  kind: CaptureKind;
  title: string;
  content: string;
  source_url?: string;
  blob_sha256?: string;
  blob_mime?: string;
  tags?: string[];
  device_id?: string;
}): Promise<{ capture: PocketCaptureItem | null; applied: number; lamport_hwm: number }> {
  const res = await apiFetch(apiUrl("/api/sync/captures"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseErr(res));
  return (await res.json()) as {
    capture: PocketCaptureItem | null;
    applied: number;
    lamport_hwm: number;
  };
}

export async function deletePocketCapture(captureId: string): Promise<{ deleted: boolean; lamport_hwm: number }> {
  const res = await apiFetch(
    apiUrl(`/api/sync/captures/${encodeURIComponent(captureId)}`),
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(await parseErr(res));
  return (await res.json()) as { deleted: boolean; lamport_hwm: number };
}

export async function runUnifiedDeltaSync(payload: {
  deviceId?: string;
  captureCursor?: number;
  captures?: Partial<PocketCaptureItem>[];
}): Promise<UnifiedDeltaResponse> {
  const res = await apiFetch(apiUrl("/api/sync/delta"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      device_id: payload.deviceId ?? "",
      capture_cursor: payload.captureCursor ?? 0,
      captures: payload.captures ?? [],
    }),
  });
  if (!res.ok) throw new Error(await parseErr(res));
  return (await res.json()) as UnifiedDeltaResponse;
}

export function readPocketOutbox(): Partial<PocketCaptureItem>[] {
  try {
    const raw = readPrincipalLocal(OUTBOX_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as Partial<PocketCaptureItem>[]) : [];
  } catch {
    return [];
  }
}

export const MAX_POCKET_OUTBOX_ITEMS = 1000;

export function writePocketOutbox(items: Partial<PocketCaptureItem>[]): void {
  const safe = items.length > MAX_POCKET_OUTBOX_ITEMS ? items.slice(-MAX_POCKET_OUTBOX_ITEMS) : items;
  writePrincipalLocal(OUTBOX_KEY, JSON.stringify(safe));
}

export function readCaptureCursor(): number {
  const raw = readPrincipalLocal(CURSOR_KEY);
  const num = Number(raw || "0");
  return Number.isFinite(num) && num >= 0 ? Math.floor(num) : 0;
}

export function writeCaptureCursor(cursor: number): void {
  writePrincipalLocal(CURSOR_KEY, String(Math.max(0, Math.floor(cursor))));
}
