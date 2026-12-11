import { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ModelNetworkEditor } from '@/components/settings/ModelNetworkEditor';
import type { ModelNetwork } from '@/lib/model-catalog-types';
import { providerProbeInput } from '@/lib/provider-registry';
const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock('@/lib/api', () => ({ apiUrl: (url: string) => url, apiFetch: (...args: unknown[]) => api.fetch(...args) }));
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (s: string) => s, i18n: { language: 'zh' } }) }));
beforeEach(() => { api.fetch.mockReset(); });
function Harness() {
  const [value, setValue] = useState<ModelNetwork>({ mode: 'inherit' });
  return <><ModelNetworkEditor value={value} onChange={setValue} /><output data-testid="draft">{JSON.stringify(value)}</output></>;
}
it('detects only on demand and choosing an address edits the draft, without saving', async () => {
  api.fetch.mockResolvedValue(new Response(JSON.stringify({ status: 'checked', candidates: [{ proxy_url: 'http://127.0.0.1:7897', application: 'fixture' }], checked_at: '2026-11-13T10:00:00Z' }), { status: 200 }));
  render(<Harness />);
  expect(api.fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('radio', { name: '本机代理' }));
  expect(api.fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '检测本机代理' }));
  fireEvent.click(await screen.findByRole('button', { name: '使用此地址' }));
  expect(screen.getByRole('textbox')).toHaveValue('http://127.0.0.1:7897');
  expect(api.fetch).toHaveBeenCalledTimes(1);
  expect(api.fetch.mock.calls[0][0]).toBe('/api/settings/network/local-proxies');
  expect(screen.getByTestId('draft')).toHaveTextContent('"mode":"proxy"');
  fireEvent.click(screen.getByRole('radio', { name: '直接连接' }));
  expect(screen.getByTestId('draft')).toHaveTextContent('{"mode":"direct"}');
});
it('cancels pending detection without reporting an empty or failed result', async () => {
  api.fetch.mockImplementation((_url, options) => new Promise((_, reject) => options.signal.addEventListener('abort', () => reject(new Error('aborted')))));
  render(<Harness />);
  fireEvent.click(screen.getByRole('radio', { name: '本机代理' }));
  fireEvent.click(screen.getByRole('button', { name: '检测本机代理' }));
  fireEvent.click(screen.getByRole('button', { name: '取消检测' }));
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  expect(api.fetch.mock.calls[0][1].signal.aborted).toBe(true);
  expect(screen.getByRole('button', { name: '检测本机代理' })).toBeEnabled();
});
it('includes the route in the provider probe, including explicit inheritance', () => {
  const source = { id: 'connection:c', name: 'Fixture', provider: 'custom', ref: { connection_id: 'c' }, source: { id: 'c', name: 'Fixture', provider: 'custom', api_key: '', base_url: '', api_version: '', llm_network: { mode: 'direct' as const } } };
  expect(providerProbeInput(source).llm_network).toEqual({ mode: 'direct' });
});
