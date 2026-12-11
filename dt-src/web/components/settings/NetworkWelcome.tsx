'use client';

import { useEffect, useState, useSyncExternalStore } from 'react';
import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { apiFetch, apiUrl } from '@/lib/api';
import { internationalNetworkFailed, subscribeToNetworkFailure } from '@/lib/network-reachability';
import { useGatewayCopy } from './network-gateway-copy';

export default function NetworkWelcome({ fallback }: { fallback: string }) {
  const copy = useGatewayCopy();
  const failed = useSyncExternalStore(subscribeToNetworkFailure, internationalNetworkFailed, () => false);
  const [setup, setSetup] = useState<{ needs_setup: boolean; revision: string; mode: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!failed) return;
    const request = new AbortController();
    void apiFetch(apiUrl('/api/settings/network/gateway'), { signal: request.signal })
      .then(async response => { if (response.ok) { const state = await response.json(); if (!request.signal.aborted) setSetup(state); } })
      .catch(() => { if (!request.signal.aborted) setSetup(null); });
    return () => request.abort();
  }, [failed]);
  if (!failed || !setup?.needs_setup) return <p className="text-sm leading-6 text-[var(--muted-foreground)]">{fallback}</p>;
  async function skip() {
    if (!setup || saving) return;
    setSaving(true); setError(false);
    try {
      const response = await apiFetch(apiUrl('/api/settings/network/gateway'), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ revision: setup.revision, mode: setup.mode, onboarding: 'skipped' }) });
      if (!response.ok) throw new Error();
      setSetup(null);
    } catch { setError(true); }
    finally { setSaving(false); }
  }
  return <div data-network-welcome className="space-y-2">
    <h2 className="text-base font-semibold">{copy('Network introduction')}</h2>
    <div className="flex flex-wrap items-center gap-x-5">
      <Link href="/settings#network" prefetch={false} className="inline-flex min-h-11 items-center gap-2 rounded text-sm font-medium text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">{copy('Set up connection')}<ArrowRight size={16} aria-hidden="true" /></Link>
      <button type="button" disabled={saving} onClick={() => void skip()} className="min-h-11 rounded text-sm text-[var(--muted-foreground)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">{copy('Skip for now')}</button>
    </div>
    {error && <p role="alert" className="text-sm text-[var(--destructive)]">{copy('Setup request failed')}</p>}
  </div>;
}
