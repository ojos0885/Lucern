import { buildIsolatedPythonEnv } from './python-env.mjs';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export const MAX_WIN32_BRAND_SPLASH_MS = 240;
export const DEFAULT_WIN32_BRAND_SPLASH_MS = 200;

// The signed core's GUI interpreter owns this transient window through the pipe.
// Disabled by default so Electron owns a single flicker-free splash window;
// set DEEPTUTOR_WIN32_BRAND_SPLASH=1 to opt into the transient Win32 GDI splash.
export function isWindowsBrandSplashEnabled(env = process.env) {
  return env?.DEEPTUTOR_WIN32_BRAND_SPLASH === '1';
}

export function resolveBrandSplashPolicy(env = process.env) {
  const enabled = isWindowsBrandSplashEnabled(env);
  const rawMax = Number(env?.DEEPTUTOR_WIN32_BRAND_SPLASH_MAX_MS);
  const maxDurationMs = Number.isFinite(rawMax) && rawMax > 0
    ? Math.min(Math.round(rawMax), MAX_WIN32_BRAND_SPLASH_MS)
    : DEFAULT_WIN32_BRAND_SPLASH_MS;
  return { enabled, maxDurationMs };
}

export function startWindowsBrandSplash(python, icon, onPaint, launch = spawn, options = {}) {
  let closed = false;
  let autoCloseTimer;
  const requestedMax = Number(options?.maxDurationMs);
  const maxDurationMs = Number.isFinite(requestedMax) && requestedMax > 0
    ? Math.min(Math.round(requestedMax), MAX_WIN32_BRAND_SPLASH_MS)
    : resolveBrandSplashPolicy().maxDurationMs;
  const helper = fileURLToPath(new URL('./win-brand-splash.py', import.meta.url));
  const child = launch(python, ['-I', '-S', '-B', helper, icon], {
    env: buildIsolatedPythonEnv(process.env), windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'],
  });
  const close = () => {
    if (closed) return;
    closed = true;
    if (autoCloseTimer) {
      clearTimeout(autoCloseTimer);
      autoCloseTimer = undefined;
    }
    child.stdin?.end?.();
  };
  if (maxDurationMs > 0) {
    autoCloseTimer = setTimeout(close, maxDurationMs);
    autoCloseTimer.unref?.();
  }
  child.on('error', close);
  child.on('close', close);
  child.stdin.on('error', () => {});
  let input = '';
  child.stdout.on('data', (chunk) => {
    if (closed) return;
    input += chunk.toString('ascii');
    if (/^painted\r?\n$/.test(input)) {
      child.stdout.removeAllListeners('data');
      onPaint();
    }
  });
  return close;
}
