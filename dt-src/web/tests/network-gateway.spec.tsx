import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import NetworkGatewaySettings from '@/components/settings/NetworkGatewaySettings';
import NetworkWelcome from '@/components/settings/NetworkWelcome';

import { reportInternationalNetworkFailure } from '@/lib/network-reachability';
import { updateRecoveryPrincipal } from '@/lib/recovery-principal';

const { request, language } = vi.hoisted(() => ({ request: vi.fn(), language: { current: 'en' } }));
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (value: string) => value, i18n: { language: language.current } }) }));
const fresh = { mode: 'inherit', revision: '0', running: false, onboarding: 'pending', needs_setup: true };
const response = (data: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(data), { status }));

beforeEach(() => { vi.stubGlobal("fetch", request); updateRecoveryPrincipal({ enabled: false, authenticated: true }); language.current = 'en'; request.mockImplementation(() => response(fresh)); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); updateRecoveryPrincipal(null); vi.clearAllMocks(); });

describe('integrated network onboarding', () => {
  it('offers setup after an international request fails and persists skipping without invoking a model', async () => {
    render(<NetworkWelcome fallback="Saved lesson entry" />);
    expect(screen.getByText('Saved lesson entry')).toBeVisible();
    expect(request).not.toHaveBeenCalled();
    act(() => reportInternationalNetworkFailure());
    expect(await screen.findByRole('link', { name: 'Set up connection' })).toHaveAttribute('href', '/settings#network');
    fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }));
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Set up connection' })).toBeNull());
    const options = request.mock.calls[1][1];
    expect(JSON.parse(options.body)).toEqual({ revision: '0', mode: 'inherit', onboarding: 'skipped' });
    expect(request.mock.calls.every(([url]) => !String(url).includes('/component'))).toBe(true);
  });

  it('keeps the learning entry available for an existing setup', async () => {
    reportInternationalNetworkFailure();
    request.mockImplementation(() => response({ ...fresh, needs_setup: false }));
    render(<NetworkWelcome fallback="Saved lesson entry" />);
    await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
    expect(screen.getByText('Saved lesson entry')).toBeVisible();
    expect(screen.queryByRole('link', { name: 'Set up connection' })).toBeNull();
  });


  it('keeps a pending selection on a stale revision and reloads the current connection', async () => {
    request.mockImplementationOnce(() => response(fresh));
    request.mockImplementationOnce(() => response({ detail: 'settings_changed' }, 409));
    request.mockImplementationOnce(() => response({ ...fresh, mode: 'direct', revision: '1', needs_setup: false }));
    render(<NetworkGatewaySettings />);
    fireEvent.click(await screen.findByRole('radio', { name: 'Direct connection' }));
    fireEvent.click(screen.getByRole('button', { name: 'Use selected connection' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Settings changed elsewhere');
    expect(screen.getByRole('radio', { name: 'Direct connection' })).toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'Reload settings' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Use selected connection' })).toBeNull());
    expect(screen.getByRole('radio', { name: 'Direct connection' })).toBeChecked();
    expect(request).toHaveBeenCalledTimes(3);
  });

  it('can explicitly confirm an unchanged connection during first-time setup', async () => {
    request.mockImplementation((_url: string, options?: RequestInit) =>
      response({ ...fresh, needs_setup: options?.method !== 'PUT' }),
    );
    render(<NetworkGatewaySettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm current connection' }));
    expect(await screen.findByText('Change saved')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Confirm current connection' })).toBeNull();
    expect(request).toHaveBeenCalledTimes(2);
    expect(JSON.parse(request.mock.calls[1][1].body)).toMatchObject({ mode: 'inherit', onboarding: 'done' });
  });

  it('saves the local proxy with its current settings revision', async () => {
    request.mockImplementation((_url: string, options?: RequestInit) => {
      const change = options?.method === 'PUT' ? JSON.parse(String(options.body)) : {};
      return response({ ...fresh, ...change, needs_setup: false });
    });
    render(<NetworkGatewaySettings />);
    const proxy = await screen.findByRole('radio', { name: 'Existing local proxy' });
    const apply = () => screen.queryByRole('button', { name: 'Use selected connection' });
    expect(apply()).toBeNull();
    expect(screen.queryAllByText(/recommended/i)).toHaveLength(0);
    fireEvent.click(proxy);
    expect(apply()).toBeDisabled();
    fireEvent.click(screen.getByRole('radio', { name: 'Keep existing connection' }));
    expect(apply()).toBeNull();
    fireEvent.click(proxy);
    fireEvent.change(screen.getByRole('textbox', { name: 'Local HTTP / mixed proxy address' }), { target: { value: 'http://127.0.0.1:7897' } });
    fireEvent.click(screen.getByRole('button', { name: 'Use selected connection' }));
    expect(await screen.findByText('Change saved')).toBeVisible();
    expect(apply()).toBeNull();
    const address = screen.getByRole('textbox', { name: 'Local HTTP / mixed proxy address' });
    fireEvent.change(address, { target: { value: 'http://127.0.0.1:7898' } });
    expect(screen.queryByText('Change saved')).toBeNull();
    expect(apply()).toBeEnabled();
    fireEvent.change(address, { target: { value: ' http://127.0.0.1:7897 ' } });
    expect(apply()).toBeNull();
    expect(request).toHaveBeenCalledTimes(2);
    expect(JSON.parse(request.mock.calls.at(-1)![1].body)).toMatchObject({
      mode: 'local_proxy', revision: '0', local_proxy_url: 'http://127.0.0.1:7897',
    });
  });
});
