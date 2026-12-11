import { apiFetch, apiUrl } from "@/shared/api/client";
import {
  notifyAuthPrincipalChanged,
  type FamilyProfileSummary,
} from "@/lib/auth";

export type FamilyProfileAction = "create" | "switch" | "update" | "delete";

export interface FamilyProfileActionPayload {
  action: FamilyProfileAction;
  profile_id?: string | null;
  name?: string | null;
  grade_band?: string | null;
  avatar_color?: string | null;
  guardian_pin?: string | null;
}

export interface ManageFamilyProfilesResponse {
  ok?: boolean;
  action?: FamilyProfileAction;
  active_profile_id?: string;
  profiles?: FamilyProfileSummary[];
  profile?: FamilyProfileSummary | null;
}

export class FamilyProfilesClientError extends Error {
  status: number;
  errorCode: string;
  retryAfterSeconds: number;
  messageZh: string;

  constructor(
    status: number,
    errorCode: string,
    retryAfterSeconds: number,
    messageZh: string,
    message?: string,
  ) {
    super(message || messageZh || errorCode || `Request failed (${status})`);
    this.name = "FamilyProfilesClientError";
    this.status = status;
    this.errorCode = errorCode;
    this.retryAfterSeconds = retryAfterSeconds;
    this.messageZh = messageZh;
  }
}

function parseFamilyProfilesError(
  status: number,
  body: unknown,
  fallback: string,
): FamilyProfilesClientError {
  if (!body || typeof body !== "object") {
    return new FamilyProfilesClientError(status, `HTTP_${status}`, 0, "", fallback);
  }
  const record = body as Record<string, unknown>;
  const detail = record.detail;
  if (typeof detail === "string" && detail.trim()) {
    return new FamilyProfilesClientError(
      status,
      `HTTP_${status}`,
      0,
      "",
      detail.trim(),
    );
  }
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const nested = detail as Record<string, unknown>;
    const errorCode =
      typeof nested.error_code === "string" && nested.error_code.trim()
        ? nested.error_code.trim()
        : `HTTP_${status}`;
    const retryAfterSeconds =
      typeof nested.retry_after_seconds === "number" &&
      Number.isFinite(nested.retry_after_seconds)
        ? nested.retry_after_seconds
        : 0;
    const messageZh =
      typeof nested.message_zh === "string" && nested.message_zh.trim()
        ? nested.message_zh.trim()
        : "";
    const message =
      (typeof nested.message === "string" && nested.message.trim()) ||
      (typeof nested.detail === "string" && nested.detail.trim()) ||
      messageZh ||
      errorCode;
    return new FamilyProfilesClientError(
      status,
      errorCode,
      retryAfterSeconds,
      messageZh,
      message,
    );
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (
      first &&
      typeof first === "object" &&
      "msg" in first &&
      typeof (first as { msg: unknown }).msg === "string"
    ) {
      return new FamilyProfilesClientError(
        status,
        `HTTP_${status}`,
        0,
        "",
        (first as { msg: string }).msg,
      );
    }
  }
  if (typeof record.message === "string" && record.message.trim()) {
    return new FamilyProfilesClientError(
      status,
      `HTTP_${status}`,
      0,
      "",
      record.message.trim(),
    );
  }
  return new FamilyProfilesClientError(status, `HTTP_${status}`, 0, "", fallback);
}

export async function manageFamilyProfiles(
  payload: FamilyProfileActionPayload,
): Promise<ManageFamilyProfilesResponse> {
  const response = await apiFetch(apiUrl("/api/auth/family-profiles"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    skipAuthRedirect: true,
  });

  const data = (await response.json().catch(() => null)) as unknown;
  if (!response.ok) {
    const fallback = `${response.status} ${response.statusText || "Request failed"}`.trim();
    throw parseFamilyProfilesError(response.status, data, fallback);
  }

  notifyAuthPrincipalChanged();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("lucern:webdav-sync-updated"));
  }
  return (data && typeof data === "object"
    ? data
    : { ok: true }) as ManageFamilyProfilesResponse;
}
