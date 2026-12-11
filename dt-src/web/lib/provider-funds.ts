import { apiFetch } from '@/shared/api/client';
import type { SchemaFreeDailyRequestObservation } from '@/contracts/generated/api';
import type { ProviderRef } from '@/lib/model-catalog-types';

export type FundsRecord = { amount: string; currency: string; observed_at: number; expires_at: number; saved_at?: number; source: string; stale?: boolean };
export type FundsSnapshot = {
  schema_version: 1; provider_id: string; connection_revision: string; version: number; observed_at: number;
  configuration_changed: boolean;
  support: { provider: string; balance_support: string; query_supported: boolean; query_reason?: string; console_url: string | null; documentation_url: string | null };
  attempt: { status: string; connection: string; authentication: string; checked_at: number; completed_at?: number } | null;
  official: { observed_at: number; expires_at: number; stale: boolean; source: string; provider_available: boolean | null; amounts: { kind: string; currency: string; amount: string; granted?: string; topped_up?: string }[]; free_model_daily_requests?: SchemaFreeDailyRequestObservation | null } | null;
  snapshot: FundsRecord | null; budget: FundsRecord | null; retry_at: number | null;
  recent_call: { state: string; days: number; row_limit: number; truncated: boolean; credential_identity_recorded: false; record: { observed_at: number; status: string; model: string } | null };
};

export class FundsError extends Error {
  constructor(public status: number) { super('Provider funds request failed.'); }
}

const ROOT = '/api/settings/provider-funds';
async function request(path: string, init: RequestInit): Promise<FundsSnapshot> {
  const response = await apiFetch(ROOT + path, { ...init, skipAuthRedirect: true });
  if (!response.ok) throw new FundsError(response.status);
  const value = await response.json();
  if (value?.schema_version !== 1 || !value.connection_revision || !value.support || !Number.isSafeInteger(value.version)) throw new FundsError(502);
  return value as FundsSnapshot;
}
export function getProviderFunds(ref: ProviderRef, signal?: AbortSignal) {
  const params = new URLSearchParams(Object.entries(ref).filter(([,v])=>typeof v === 'string') as [string,string][]);
  return request('?' + params.toString(), { signal });
}
export function refreshProviderFunds(ref: ProviderRef, state: FundsSnapshot, signal?: AbortSignal) {
  return request('/refresh', { method: 'POST', headers: {'Content-Type':'application/json'}, signal,
    body: JSON.stringify({ref, connection_revision: state.connection_revision}) });
}
export function saveProviderFunds(ref: ProviderRef, state: FundsSnapshot, kind: 'snapshot' | 'budget', record: Omit<FundsRecord,'source'> | null, requestId: string, signal?: AbortSignal) {
  return request('/manual', {method:'PUT', headers:{'Content-Type':'application/json'}, signal,
    body:JSON.stringify({ref, connection_revision:state.connection_revision, expected_version:state.version, kind, record, request_id:requestId})});
}
