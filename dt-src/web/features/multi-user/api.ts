import { apiFetch, apiUrl } from "@/lib/api";
import type {
  GrantPayload,
  MultiUserResources,
} from "./types";

async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    return String(data?.detail || fallback);
  } catch {
    return fallback;
  }
}

export async function fetchAdminResources(signal?: AbortSignal): Promise<MultiUserResources> {
  const res = await apiFetch(apiUrl("/api/multi-user/admin/resources"), { signal });
  if (!res.ok)
    throw new Error(
      await readError(res, "Failed to load assignable resources"),
    );
  return (await res.json()) as MultiUserResources;
}

export type GrantSnapshot = { grant: GrantPayload; revision?: string };

export class GrantRevisionConflict extends Error {}

export async function fetchUserGrant(userId: string, signal?: AbortSignal): Promise<GrantSnapshot> {
  const res = await apiFetch(
    apiUrl(`/api/multi-user/users/${encodeURIComponent(userId)}/grants`),
    { signal },
  );
  if (!res.ok)
    throw new Error(await readError(res, "Failed to load user grant"));
  return (await res.json()) as GrantSnapshot;
}

export async function saveUserGrant(
  userId: string,
  grant: GrantPayload,
  expectedRevision?: string,
): Promise<GrantSnapshot> {
  const res = await apiFetch(
    apiUrl(`/api/multi-user/users/${encodeURIComponent(userId)}/grants`),
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ grant, expected_revision: expectedRevision }),
    },
  );
  if (res.status === 409) throw new GrantRevisionConflict();
  if (!res.ok)
    throw new Error(await readError(res, "Failed to save user grant"));
  return (await res.json()) as GrantSnapshot;
}
