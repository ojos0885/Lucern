'use client';
import { useEffect, useId, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowUpRight, Cable, Check, Search } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { apiFetch, apiUrl } from '@/lib/api';
import type { ModelNetwork } from '@/lib/model-catalog-types';
import QuietLoading from '@/components/common/QuietLoading';
import { inputClass } from './shared';
import { registryButton } from './RegistryControls';
import zh from '@/locales/zh/model-network.json';
import en from '@/locales/en/model-network.json';

function useNetworkCopy() {
  const { t, i18n } = useTranslation();
  const copy: Record<string, string> = (i18n?.resolvedLanguage ?? i18n?.language)?.startsWith('zh') ? zh : en;
  return { t, copy: (key: string) => copy[key] ?? key };
}

type Detection = { status: 'checked' | 'partial'; candidates: { proxy_url: string; application: string; verified?: boolean }[]; checked_at: string };
export function ModelNetworkEditor({ value, onChange }: { value?: ModelNetwork; onChange: (value: ModelNetwork) => void }) {
  const { t, copy } = useNetworkCopy();
  const id = useId();
  const mode = value?.mode ?? 'inherit';
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<Detection | null>(null);
  const [failed, setFailed] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => { controller.current?.abort(); controller.current = null; }, []);
  const cancel = () => { controller.current?.abort(); controller.current = null; setRunning(false); };
  const detect = async () => {
    const request = new AbortController(); controller.current?.abort(); controller.current = request;
    setRunning(true); setResult(null); setFailed(false);
    const timeout = setTimeout(() => request.abort(), 10000);
    try {
      const response = await apiFetch(apiUrl('/api/settings/network/local-proxies'), { method: 'POST', signal: request.signal });
      if (!response.ok) throw new Error('detection failed');
      const data = await response.json() as Detection;
      if (controller.current === request && !request.signal.aborted) setResult(data);
    } catch {
      if (controller.current === request) setFailed(true);
    } finally {
      clearTimeout(timeout);
      if (controller.current === request) { controller.current = null; setRunning(false); }
    }
  };
  const invalid = mode === 'proxy' && !/^http:\/\/(?:localhost|127(?:\.\d{1,3}){3}|\[::1\]):\d{1,5}\/?$/i.test(value?.proxy_url?.trim() ?? '');
  return <fieldset data-model-network className="min-w-0 space-y-3 border-y border-[var(--border)] py-5">
    <legend className="px-1 text-sm font-semibold">{copy('Model connection')}</legend>
    <div className="flex flex-wrap gap-1" role="radiogroup" aria-label={copy('Model connection')}>
      {(['inherit', 'direct', 'proxy'] as const).map((item, index) => <label key={item} className="relative cursor-pointer">
        <input type="radio" name={id} value={item} checked={mode === item} onChange={() => { cancel(); onChange({ mode: item, ...(item === 'proxy' ? { proxy_url: value?.proxy_url ?? '' } : {}) }); }} className="peer sr-only" />
        <span className="inline-flex min-h-11 items-center gap-2 rounded-lg px-3 text-sm text-[var(--muted-foreground)] hover:bg-[var(--muted)] peer-checked:bg-[var(--accent)] peer-checked:text-[var(--accent-foreground)] peer-focus-visible:outline-2 peer-focus-visible:outline-[var(--ring)]">
          {mode === item && <Check size={14} aria-hidden="true" />}{copy(['Use existing settings', 'Direct connection', 'Local proxy'][index])}
        </span>
      </label>)}
    </div>
    <p className="max-w-prose text-sm leading-6 text-[var(--muted-foreground)]">{copy('This applies to this provider’s chat and task models. Local models always connect directly.')}</p>
    {mode === 'proxy' && <div className="space-y-3">
      <label htmlFor={`${id}-address`} className="block text-sm">{copy('Local HTTP / mixed proxy address')}</label>
      <input id={`${id}-address`} type="url" inputMode="url" autoComplete="off" spellCheck={false} value={value?.proxy_url ?? ''} placeholder={t('settings.example.proxyUrl')} onChange={event => onChange({ mode: 'proxy', proxy_url: event.target.value })} className={`${inputClass} w-full`} aria-describedby={`${id}-hint`} aria-invalid={invalid || undefined} />
      <p id={`${id}-hint`} className="text-sm leading-6 text-[var(--muted-foreground)]">{copy(invalid ? 'Enter a local HTTP address and port, such as http://127.0.0.1:7897.' : 'Detection stays on this device and does not call a model.')}</p>
      <button type="button" className={registryButton} onClick={running ? cancel : () => void detect()}><Search size={15} aria-hidden="true" />{copy(running ? 'Cancel detection' : 'Detect local proxy')}</button>
      {running && <QuietLoading />}
      {failed && <p role="alert" className="text-sm leading-6 text-[var(--destructive)]">{copy('Detection failed. Try again or enter the address manually.')}</p>}
      {result && <div role="status" className="space-y-2 text-sm leading-6">
        <p>{copy(result.candidates.length ? (result.candidates.every(candidate => candidate.verified) ? 'Local forwarding verified; model access still needs a connection test.' : 'Found local connection candidates. Choose one, then use Provider connection to verify model access.') : 'No working local HTTP proxy was found. Start your proxy app, or enter its HTTP / mixed port manually.')}</p>
        {result.candidates.map(candidate => <div key={candidate.proxy_url} className="flex flex-wrap items-center justify-between gap-2 py-1">
          <span className="break-all">{candidate.proxy_url}</span><button type="button" className={registryButton} onClick={() => onChange({ mode: 'proxy', proxy_url: candidate.proxy_url })}>{copy('Use this address')}</button>
        </div>)}
        {result.status === 'partial' && <p>{copy('Detection was incomplete. You can enter the address manually.')}</p>}
        <p className="text-xs text-[var(--muted-foreground)]">{copy('Checked at')}: <time dateTime={result.checked_at}>{new Date(result.checked_at).toLocaleTimeString()}</time></p>
      </div>}
      <details className="text-sm leading-6">
        <summary className="w-fit cursor-pointer rounded-md py-2 font-medium focus-visible:outline-2 focus-visible:outline-[var(--ring)]">{copy('How to connect')}</summary>
        <ol className="max-w-prose list-decimal space-y-2 pl-5">
          <li>{copy('First, start your local HTTP proxy service and enable its local HTTP or mixed port.')}</li>
          <li>{copy('Choose a detected address or paste that local address here. Subscription links do not belong in this field.')}</li>
          <li>{copy('Use Provider connection below to check access, then apply the change. This check lists models and does not generate an answer.')}</li>
        </ol>
        <p className="mt-3 max-w-prose text-[var(--muted-foreground)]">{copy('Website access and other apps keep their current connection. API accounts, keys and provider availability are still required.')}</p>
      </details>
    </div>}
    <p className="text-xs leading-5 text-[var(--muted-foreground)]">{copy('Save with Apply changes when the current answer has finished.')}</p>
  </fieldset>;
}

export function ModelNetworkOverview() {
  const { copy } = useNetworkCopy();
  return <section data-model-network-overview className="mb-7 border-b border-[var(--border)] pb-5">
    <h2 className="flex items-center gap-2 text-base font-semibold"><Cable size={18} aria-hidden="true" />{copy('Set connection per provider')}</h2>
    <p className="mt-2 max-w-prose text-sm leading-6 text-[var(--muted-foreground)]">{copy('Choose a provider to use a direct connection or an existing local proxy. No extra proxy app is bundled.')}</p>
    <Link href="/settings/llm" prefetch={false} className="mt-2 inline-flex min-h-11 items-center gap-1 rounded-md text-sm font-medium text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">{copy('Open provider settings')}<ArrowUpRight size={14} aria-hidden="true" /></Link>
  </section>;
}
