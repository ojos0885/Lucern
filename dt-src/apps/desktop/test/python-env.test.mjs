import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildIsolatedPythonEnv, mergeLoopbackNoProxy } from '../src/python-env.mjs';

const srcDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src');

test('buildIsolatedPythonEnv enforces PYTHONNOUSERSITE, UTF-8, loopback NO_PROXY, and strips host Python/Conda/vault vars', () => {
  const dirty = {
    PATH: '/usr/bin',
    PYTHONHOME: '/opt/bad-python',
    pythonstartup: '/tmp/evil_startup.py',
    PYTHONWARNINGS: 'error',
    PYTHONUSERBASE: '/home/student/.local',
    PYTHONPATH: '/home/student/other_project',
    VIRTUAL_ENV: '/home/student/venv',
    CONDA_PREFIX: '/opt/conda/envs/ml',
    CONDA_DEFAULT_ENV: 'ml',
    CONDA_PYTHON_EXE: '/opt/conda/bin/python',
    PIP_REQUIRE_VIRTUALENV: '1',
    LUCERN_VAULT_KEY: 'secret-token',
    DEEPTUTOR_DESKTOP_INSTANCE: 'leak-me',
    NO_PROXY: 'internal.corp',
  };

  const env = buildIsolatedPythonEnv(dirty, {
    PYTHONPATH: '/bundled/app',
    DEEPTUTOR_HOME: '/user/home',
  });

  assert.equal(env.PYTHONNOUSERSITE, '1');
  assert.equal(env.PYTHONSAFEPATH, '1');
  assert.equal(env.PYTHONUTF8, '1');
  assert.equal(env.PYTHONIOENCODING, 'utf-8');
  assert.equal(env.PYTHONDONTWRITEBYTECODE, '1');
  assert.equal(env.PYTHONPATH, '/bundled/app');
  assert.equal(env.DEEPTUTOR_HOME, '/user/home');

  for (const forbidden of [
    'PYTHONHOME',
    'PYTHONSTARTUP',
    'pythonstartup',
    'PYTHONWARNINGS',
    'PYTHONUSERBASE',
    'VIRTUAL_ENV',
    'CONDA_PREFIX',
    'CONDA_DEFAULT_ENV',
    'CONDA_PYTHON_EXE',
    'PIP_REQUIRE_VIRTUALENV',
    'LUCERN_VAULT_KEY',
    'DEEPTUTOR_DESKTOP_INSTANCE',
  ]) {
    assert.equal(Object.hasOwn(env, forbidden), false, `expected ${forbidden} to be stripped`);
  }

  for (const host of ['internal.corp', '127.0.0.1', 'localhost', '::1']) {
    assert.ok(env.NO_PROXY.includes(host), `NO_PROXY missing ${host}`);
    assert.ok(env.no_proxy.includes(host), `no_proxy missing ${host}`);
  }
});

test('mergeLoopbackNoProxy deduplicates loopback hosts case-insensitively', () => {
  assert.equal(mergeLoopbackNoProxy('LOCALHOST, 127.0.0.1, corp.local'), 'LOCALHOST,127.0.0.1,corp.local,::1');
  assert.equal(mergeLoopbackNoProxy(''), '127.0.0.1,localhost,::1');
});

test('all desktop Python launch modules route through buildIsolatedPythonEnv', async () => {
  const modules = [
    'runtime.mjs',
    'main.mjs',
    'attached.mjs',
    'backup-maintenance.mjs',
    'vault-kek.mjs',
    'win-brand-splash.mjs',
  ];
  for (const file of modules) {
    const content = await readFile(path.join(srcDir, file), 'utf8');
    assert.match(
      content,
      /buildIsolatedPythonEnv\(/,
      `${file} must build Python child environments with buildIsolatedPythonEnv()`,
    );
  }
});
