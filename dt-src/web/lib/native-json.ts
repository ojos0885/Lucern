import { apiFetch, apiUrl } from "@/lib/api";


export async function nativeJson<T>(
  path: string,
  init?: RequestInit & { timeoutMs?: number },
): Promise<T> {
  const res = await apiFetch(apiUrl(path), init);
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string; message?: string } | null;
    throw new Error(String(body?.detail || body?.message || `HTTP ${res.status}`));
  }
  return (await res.json()) as T;
}
