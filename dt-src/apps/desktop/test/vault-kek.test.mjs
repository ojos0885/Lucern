import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { isDeepStrictEqual, promisify } from 'node:util';

import { DesktopVault, vaultIpcGate, vaultKeyId, withoutVaultEnv } from '../src/vault-kek.mjs';
import { privateDirectory, privateFile } from '../src/private-paths.mjs';
import { SourceRuntime } from '../src/runtime.mjs';
import { ProcessGroup } from '../src/processes.mjs';

function fixture(platform = 'darwin', backend = 'gnome_libsecret') {
  let stored = null;
  const storage = {
    isEncryptionAvailable: () => true,
    getSelectedStorageBackend: () => backend,
    encryptString: text => Buffer.from('unit-test-wrapper/' + text),
    decryptString: bytes => bytes.toString().slice('unit-test-wrapper/'.length),
  };
  const helper = async (command, body) => {
    if (command === 'read-envelope') return { ok: true, envelope: structuredClone(stored) };
    if (command !== 'write-envelope') throw new Error('Unexpected command');
    if (!isDeepStrictEqual(body.expected, stored)) return { ok: false, reason: 'conflict' };
    stored = structuredClone(body.envelope);
    return { ok: true };
  };
  const controller = (overrides = {}) => new DesktopVault({ file: 'unused', platform, safeStorage: storage, helper,
    harden: false, ...overrides });
  return { controller, stored: () => structuredClone(stored), helper, storage };
}

test('a keychain key survives restart and adding or changing a passphrase does not rotate it', async () => {
  const f = fixture();
  const vault = f.controller();
  assert.equal((await vault.resolveDesktopVault()).status, 'unlocked');
  const frame = vault.bootstrap();
  assert.equal(frame.kid, vaultKeyId(Buffer.from(frame.kek_b64, 'base64')));
  assert.equal(frame.source, 'electron_safestorage');
  assert.ok(!JSON.stringify(vault.status()).includes(frame.kek_b64));
  const second = f.controller();
  assert.equal((await second.resolveDesktopVault()).kid, frame.kid);
  await vault.addPassphraseSlot('synthetic phrase');
  assert.deepEqual(vault.status().slots, ['electron_safestorage', 'passphrase']);
  const denied = f.controller({ safeStorage: { isEncryptionAvailable: () => false } });
  assert.equal((await denied.resolveDesktopVault()).status, 'locked');
  assert.equal(denied.bootstrap().kek_b64, undefined);
  await assert.rejects(denied.unlockWithPassphrase('invalid phrase'), /could not unlock/);
  assert.equal((await denied.unlockWithPassphrase('synthetic phrase')).kid, frame.kid);
  await denied.addPassphraseSlot('updated phrase');
  assert.equal(denied.bootstrap().kek_b64, frame.kek_b64);
  await assert.rejects(denied.unlockWithPassphrase('synthetic phrase'), /could not unlock/);
  vault.dispose();
  second.dispose();
  denied.dispose();
});

test('an untrusted or unknown Linux keychain stays unconfigured until a passphrase is supplied', async () => {
  for (const backend of ['basic_text', 'unknown', 'future_backend']) {
    const f = fixture('linux', backend);
    f.storage.encryptString = () => assert.fail('weak storage was consulted');
    const vault = f.controller();
    assert.equal((await vault.resolveDesktopVault()).status, 'unconfigured');
    assert.equal(f.stored(), null);
    await assert.rejects(vault.addPassphraseSlot('short'), /8 to 4096/);
    await vault.addPassphraseSlot('a valid phrase');
    const original = f.stored();
    await assert.rejects(vault.resetVault({ confirmed: false, expected_kid: original.kid }), /Confirm/);
    await assert.rejects(vault.resetVault({ confirmed: true, expected_kid: '00000000' }), /Confirm/);
    assert.deepEqual(f.stored(), original);
    await vault.resetVault({ confirmed: true, expected_kid: original.kid, passphrase: 'replacement phrase' });
    assert.notEqual(vault.status().kid, original.kid);
    const restarted = f.controller();
    assert.equal((await restarted.resolveDesktopVault()).status, 'locked');
    assert.equal((await restarted.unlockWithPassphrase('replacement phrase')).kid, vault.status().kid);
    restarted.dispose();
    vault.dispose();
  }
});

test('first-run CAS conflict adopts the key actually published by the winning writer', async () => {
  const f = fixture();
  const winner = f.controller();
  const loser = f.controller({ helper: async (cmd, body) => {
    if (cmd === 'write-envelope') await winner.resolveDesktopVault();
    return f.helper(cmd, body);
  } });
  assert.equal((await loser.resolveDesktopVault()).status, 'unlocked');
  assert.deepEqual(loser.bootstrap(), winner.bootstrap());
  winner.dispose();
  loser.dispose();
});

test('a pre-existing Windows DPAPI slot is consumed through the private Python helper', async () => {
  const key = Buffer.alloc(32, 53);
  const kid = vaultKeyId(key);
  const envelope = { schema: 1, kid, primary_slot: 'windows_dpapi', slots: { windows_dpapi: { wrapped_kek_b64: 'YQ==' } } };
  const f = fixture('win32');
  const calls = [];
  const vault = f.controller({ helper: async cmd => {
    calls.push(cmd);
    return cmd === 'read-envelope' ? { ok: true, envelope } : { ok: true, kid, kek_b64: key.toString('base64') };
  } });
  assert.equal((await vault.resolveDesktopVault()).kid, kid);
  assert.deepEqual(calls, ['read-envelope', 'unwrap-windows']);
  assert.equal(vault.bootstrap().source, 'windows_dpapi');
  vault.dispose();
  key.fill(0);
});

test('owned child receives exactly one private line and its parent buffer is erased', async () => {
  const frame = Buffer.from('{"status":"unconfigured"}\n');
  const hash = createHash('sha256').update(frame).digest('hex');
  const output = [];
  const group = new ProcessGroup(chunk => output.push(chunk));
  const script = "let bytes='';process.stdin.setEncoding('utf8');process.stdin.on('data',c=>bytes+=c);" +
    "process.stdin.on('end',()=>console.log(require('node:crypto').createHash('sha256').update(bytes).digest('hex')))";
  const child = group.spawn(process.execPath, ['-e', script], { stdinFrame: frame });
  assert.equal((await child.done).code, 0);
  assert.equal(Buffer.concat(output).toString().trim(), hash);
  assert.ok(frame.every(b => b === 0));
  const ordinary = group.spawn(process.execPath, ['-e', 'process.exit(0)']);
  assert.equal(ordinary.stdin, null);
  await ordinary.done;
  assert.deepEqual(withoutVaultEnv({
    LANG: 'en', lucern_Vault_path: 'fixture', DEEPTUTOR_VAULT_STDIN: '1',
    DEEPTUTOR_DESKTOP_INSTANCE: 'fixture', LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT: '1',
  }), { LANG: 'en' });
});

test('desktop private log directory and file can be created and hardened before append', async t => {
  const parent = process.env.DEEPTUTOR_DATA_DIR ?? path.join(os.tmpdir(), 'lucern_codex_test');
  await mkdir(parent, { recursive: true });
  const root = await mkdtemp(path.join(parent, 'desktop-vault-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const dir = path.join(root, 'logs');
  const file = path.join(dir, 'runtime.log');
  await privateDirectory(dir);
  await privateFile(file, { create: true });
  assert.equal(await readFile(file, 'utf8'), '');
  if (process.platform !== 'win32') {
    assert.equal((await stat(dir)).mode & 0o777, 0o700);
    assert.equal((await stat(file)).mode & 0o777, 0o600);
  } else {
    const execute = promisify(execFile);
    const system = path.join(process.env.SystemRoot, 'System32');
    for (const entry of [dir, file]) {
      await execute(path.join(system, 'icacls.exe'), [entry, '/grant:r', '*S-1-5-32-545:(R)'], { windowsHide: true });
    }
    await privateDirectory(dir);
    await privateFile(file);
    const check = [
      "$ErrorActionPreference='Stop'",
      // Windows PowerShell inherits PSModulePath from the parent shell. Use
      // .NET Framework's ACL reader directly even when the parent runs PS 7.
      "$target=$env:LUCERN_ACL_TEST",
      "$acl=if([IO.Directory]::Exists($target)){[IO.Directory]::GetAccessControl($target)}else{[IO.File]::GetAccessControl($target)}",
      "$rules=@($acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]))",
      "if(!$acl.AreAccessRulesProtected -or $rules.Count -ne 1 -or $rules[0].IdentityReference -ne [System.Security.Principal.WindowsIdentity]::GetCurrent().User -or $rules[0].FileSystemRights -ne 'FullControl' -or [int]$rules[0].InheritanceFlags -ne [int]$env:LUCERN_ACL_FLAGS){exit 1}",
    ].join(';');
    for (const [entry, flags] of [[dir,'3'],[file,'0']]) {
      await execute(path.join(system, 'WindowsPowerShell/v1.0/powershell.exe'), ['-NoProfile','-NonInteractive','-InputFormat','None','-Command',check], {
        windowsHide: true, env: { ...process.env, LUCERN_ACL_TEST: entry, LUCERN_ACL_FLAGS: flags },
      });
    }
  }
});

test('native vault actions require a current administrator cookie on the trusted main frame', async () => {
  const origin = 'http://127.0.0.1:24001';
  const endpoint = origin + '/api/settings/vault/status';
  const admin = { status: 'locked', kid: 'abcdef12', slots: ['passphrase'], reason: 'vault_locked', issues: [] };
  let code = 403, responseURL = endpoint, payload = admin, trusted = true, calls = 0, time = 10;
  const event = { sender: { session: { fetch: async (url, options) => {
    assert.equal(url, endpoint);
    assert.equal(options.credentials, 'include');
    assert.equal(options.redirect, 'error');
    return { status: code, url: responseURL, headers: new Headers({ 'Content-Type': 'application/json' }), json: async () => payload };
  } } } };
  const gate = vaultIpcGate({ getOrigin: () => origin, assertTrustedContent: () => {
    if (!trusted) throw new Error('Untrusted frame');
  }, now: () => time });
  for (const action of ['vault-status', 'vault-unlock','vault-setup-passphrase','vault-reset']) {
    await assert.rejects(gate(event, action, () => ++calls), /administrator/);
  }
  code = 200;
  trusted = false;
  await assert.rejects(gate(event, 'vault-unlock', () => ++calls), /Untrusted frame/);
  trusted = true;
  responseURL = origin + '/login';
  await assert.rejects(gate(event, 'vault-unlock', () => ++calls), /administrator/);
  responseURL = endpoint;
  payload = { message: 'Not a vault response' };
  await assert.rejects(gate(event, 'vault-unlock', () => ++calls), /Invalid vault/);
  assert.equal(calls, 0);
  payload = admin;
  assert.deepEqual(await gate(event, 'vault-status', () => ++calls), admin);
  assert.equal(calls, 0);
  for (let i = 0; i < 8; i++) await gate(event, 'vault-unlock', () => ++calls);
  await assert.rejects(gate(event, 'vault-reset', () => ++calls), /Too many/);
  time += 60000;
  assert.equal(await gate(event, 'vault-reset', () => ++calls), 9);
});

test('SourceRuntime passes managed stdin only to the backend, including first-launch initialization', async t => {
  const parent = process.env.DEEPTUTOR_DATA_DIR ?? path.join(os.tmpdir(), 'lucern_codex_test');
  await mkdir(parent, { recursive: true });
  const root = await mkdtemp(path.join(parent, 'desktop-runtime-vault-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const sourcePath = path.join(root, 'source'), webPath = path.join(root, 'web');
  for (const name of ['deeptutor_cli/main.py','deeptutor/api/desktop_server.py']) {
    const file = path.join(sourcePath, name);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, '');
  }
  await mkdir(webPath);
  await writeFile(path.join(webPath,'server.js'), '');
  await writeFile(path.join(webPath,'.desktop-relative-api'), '1');
  const runtime = new SourceRuntime();
  const calls = [];
  runtime.group = {
    run: async (_command, args, options) => calls.push({args, options}),
    spawn: (_command, args, options) => {
      calls.push({args, options});
      if (calls.length === 3) throw new Error('End of launch capture');
      return {};
    }, stop: async () => {},
  };
  const prior = {};
  for (const [key, value] of Object.entries({
    OPEN_DEEPTUTOR_ISOLATED: '1', OPEN_DEEPTUTOR_TEST_HOME: root,
    LUCERN_VAULT_PATH: 'synthetic-parent', LUCERN_VAULT_KEY: 'synthetic-parent',
    DEEPTUTOR_VAULT_STDIN: '1', DEEPTUTOR_DESKTOP_INSTANCE: 'synthetic-parent',
  })) {
    prior[key] = process.env[key];
    process.env[key] = value;
  }
  t.after(() => {
    for (const [key, value] of Object.entries(prior)) {
      if (value === undefined) delete process.env[key]; else process.env[key] = value;
    }
  });
  const file = path.join(root, 'vault/kek.json');
  const frame = { status: 'unlocked', kid: 'abcdef12', source: 'passphrase', kek_b64: Buffer.alloc(32,27).toString('base64') };
  await runtime.start({ schemaVersion: 1, mode: 'bundled', pythonPath: process.execPath, nodePath: process.execPath,
    sourcePath, webPath, runtimeHome: path.join(root,'home'), runtimeId: 'fixture' }, path.join(root,'cache'),
  { file, frame: { ...frame } });
  assert.equal(calls.length, 3);
  assert.ok(calls[0].args.includes('--initialize'));
  for (const call of [calls[0],calls[2]]) {
    assert.equal(call.options.stdinFrame, undefined);
    for (const key of ['DEEPTUTOR_VAULT_STDIN','LUCERN_VAULT_PATH','LUCERN_VAULT_KEY','DEEPTUTOR_DESKTOP_INSTANCE']) {
      assert.equal(call.options.env[key], undefined);
    }
  }
  assert.equal(calls[1].options.env.DEEPTUTOR_VAULT_STDIN, '1');
  assert.equal(calls[1].options.env.LUCERN_VAULT_PATH, file);
  assert.equal(calls[1].options.env.LUCERN_VAULT_KEY, undefined);
  assert.deepEqual(JSON.parse(calls[1].options.stdinFrame.toString()), frame);
  assert.ok(!JSON.stringify(runtime.state).includes(frame.kek_b64));
  calls[1].options.stdinFrame.fill(0);
});
