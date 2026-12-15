const STRIPPED_PYTHON_ENV_KEYS = new Set([
  'PYTHONHOME',
  'PYTHONSTARTUP',
  'PYTHONWARNINGS',
  'PYTHONUSERBASE',
  'PYTHONPATH',
  'VIRTUAL_ENV',
  'CONDA_PREFIX',
  'CONDA_DEFAULT_ENV',
  'CONDA_PYTHON_EXE',
  'PIP_REQUIRE_VIRTUALENV',
]);

const VAULT_ENV_RE =
  /^(?:(?:LUCERN|DEEPTUTOR)_VAULT(?:_|$)|LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT$|DEEPTUTOR_DESKTOP_INSTANCE$)/i;

export function withoutVaultEnv(base) {
  return Object.fromEntries(
    Object.entries(base || {}).filter(([key]) => !VAULT_ENV_RE.test(key)),
  );
}

export function mergeLoopbackNoProxy(existing) {
  const entries = String(existing || '')
    .split(',')
    .map(item => item.trim())
    .filter(Boolean);
  for (const host of ['127.0.0.1', 'localhost', '::1']) {
    if (!entries.some(item => item.toLowerCase() === host)) entries.push(host);
  }
  return entries.join(',');
}

/**
 * Build an isolated environment for every bundled Python subprocess so host
 * Python 3.12 / Conda user-site packages, startup hooks, and system HTTP
 * proxies cannot pollute or break the self-contained runtime.
 */
export function buildIsolatedPythonEnv(baseEnv = process.env, overrides = {}) {
  const cleaned = {};
  let existingNoProxy = '';
  for (const [key, value] of Object.entries(withoutVaultEnv(baseEnv))) {
    const upper = key.toUpperCase();
    if (STRIPPED_PYTHON_ENV_KEYS.has(upper)) continue;
    if (upper === 'NO_PROXY') {
      if (!existingNoProxy && value) existingNoProxy = String(value);
      continue;
    }
    cleaned[key] = value;
  }
  const noProxy = mergeLoopbackNoProxy(existingNoProxy);
  const result = {
    ...cleaned,
    NO_PROXY: noProxy,
    no_proxy: noProxy,
    PYTHONNOUSERSITE: '1',
    PYTHONSAFEPATH: '1',
    PYTHONUTF8: '1',
    PYTHONIOENCODING: 'utf-8',
    PYTHONDONTWRITEBYTECODE: '1',
    ...overrides,
  };
  for (const [key, value] of Object.entries(result)) {
    if (value === undefined) delete result[key];
  }
  return result;
}
