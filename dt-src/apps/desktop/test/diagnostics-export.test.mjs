import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import http from 'node:http';
import { mkdtemp, readdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { promisify } from 'node:util';
import {
  attachedDiagnosticsOrigin,
  desktopLogTail,
  exportDesktopDiagnostics,
} from '../src/diagnostics-export.mjs';
import { createPathPickerHandlers } from '../src/path-picker.mjs';

const execute = promisify(execFile);
const VALID_ZIP = Buffer.from([
  0x50, 0x4b, 0x03, 0x04, 0x0a, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x21, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
]);

async function startDiagnosticsServer(handler) {
  const server = http.createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const bodyText = Buffer.concat(chunks).toString('utf8');
    await handler(req, res, bodyText);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  return {
    port,
    origin: `http://127.0.0.1:${port}`,
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

function loopbackSession(cookie = 'dt_session=admin-local-cookie') {
  return {
    fetch(url, init = {}) {
      const headers = new Headers(init.headers ?? {});
      if (cookie) headers.set('cookie', cookie);
      return fetch(url, { ...init, headers });
    },
  };
}

async function assertPrivateOutputPermissions(filePath) {
  if (process.platform === 'win32') {
    const sys32 = path.join(process.env.SystemRoot, 'System32');
    const opts = { windowsHide: true, env: { SystemRoot: process.env.SystemRoot } };
    const { stdout: whoamiOut } = await execute(path.join(sys32, 'whoami.exe'), ['/user', '/fo', 'csv', '/nh'], opts);
    const sid = whoamiOut.match(/\bS-1-(?:\d+-)*\d+\b/)?.[0];
    assert.ok(sid, 'expected current Windows SID');
    const { stdout: aclOut } = await execute(path.join(sys32, 'icacls.exe'), [filePath], opts);
    const grantLines = aclOut
      .split(/\r?\n/)
      .map(line => line.trim())
      .filter(line => line && !/^Successfully processed/i.test(line));
    assert.equal(grantLines.length, 1, `expected single ACE on ${filePath}, got:\n${aclOut}`);
    assert.match(grantLines[0], /\(F\)/);
  } else {
    const info = await stat(filePath);
    assert.equal(info.mode & 0o777, 0o600);
  }
}

test('desktopLogTail caps output at 500 lines / 256 KB and scrubs PEM & keys across truncation boundaries', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-diag-tail-'));
  try {
    const logFile = path.join(dir, 'runtime.log');
    const pemLead = [
      '-----BEGIN RSA PRIVATE KEY-----',
      'MIIEowIBAAKCAQEA0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKL',
      'MIIEowIBAAKCAQEA999999999999999999999999999999999999999999999999',
      '-----END RSA PRIVATE KEY-----',
    ].join('\n');
    const filler = Array.from({ length: 1200 }, (_, idx) =>
      `2026-11-27T00:00:00Z INFO line-${idx} ${'x'.repeat(280)}`
    );
    filler[900] = '2026-11-27T00:00:01Z ERROR leak sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456';
    filler[905] = pemLead;
    await writeFile(logFile, pemLead + '\n' + filler.join('\n') + '\n', 'utf8');

    const tail = await desktopLogTail(logFile);
    assert.ok(typeof tail === 'string' && tail.length > 0);
    assert.ok(Buffer.byteLength(tail, 'utf8') <= 256 * 1024);
    const lines = tail.split('\n');
    assert.ok(lines.length <= 500, `expected <=500 lines, got ${lines.length}`);
    assert.ok(!tail.includes('sk-proj-AbCdEfGhIjKlMnOpQrStUvWxYz123456'));
    assert.ok(!tail.includes('MIIEowIBAAKCAQEA'));
    assert.ok(tail.includes('[REDACTED]'));
    assert.ok(tail.includes('line-1199'));
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('Core menu white-screen export and attached.mjs export write real private ZIP with loopback auth', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-diag-export-'));
  const seenRequests = [];
  const server = await startDiagnosticsServer((req, res, bodyText) => {
    seenRequests.push({ method: req.method, url: req.url, cookie: req.headers.cookie, bodyText });
    if (req.headers.cookie !== 'dt_session=admin-local-cookie') {
      res.writeHead(403, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ detail: 'admin required' }));
      return;
    }
    if (req.url.startsWith('/api/settings/diagnostics/bundle/preview')) {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({
        filename: 'lucern-diagnostics-20261127.zip',
        redaction_gate: { passed: true, pass1_scrubs: 1, pass2_findings: 0, zero_leak_verified: true },
        members: [],
        environment: { os: process.platform },
      }));
      return;
    }
    if (req.url === '/api/settings/diagnostics/bundle/export' && req.method === 'POST') {
      res.writeHead(200, {
        'content-type': 'application/zip',
        'content-disposition': 'attachment; filename="lucern-diagnostics-20261127.zip"',
      });
      res.end(VALID_ZIP);
      return;
    }
    res.writeHead(404);
    res.end();
  });

  try {
    const logPath = path.join(dir, 'runtime.log');
    await writeFile(logPath, 'INFO boot\nERROR token sk-proj-SecretValue1234567890abcdef\n', 'utf8');
    const outZip = path.join(dir, 'exported.zip');

    // 1. Core menu export while renderer view is destroyed (white screen): no view check, only loopback worker + session
    const coreResult = await exportDesktopDiagnostics({
      origin: server.origin,
      session: loopbackSession(),
      logPath,
      assertTrusted: () => {},
      chooseFile: async name => {
        assert.equal(name, 'lucern-diagnostics-20261127.zip');
        return { canceled: false, filePath: outZip };
      },
    });
    assert.deepEqual(coreResult, { canceled: false });
    const written = await readFile(outZip);
    assert.deepEqual(written, VALID_ZIP);
    await assertPrivateOutputPermissions(outZip);
    assert.equal((await readdir(dir)).filter(name => name.endsWith('.tmp')).length, 0);

    const exportReq = seenRequests.find(item => item.url === '/api/settings/diagnostics/bundle/export');
    assert.ok(exportReq);
    const payload = JSON.parse(exportReq.bodyText);
    assert.equal(payload.include_logs, true);
    assert.equal(payload.include_beta_telemetry, true);
    assert.ok(!payload.desktop_log_tail.includes('sk-proj-SecretValue1234567890abcdef'));
    assert.ok(payload.desktop_log_tail.includes('[REDACTED]'));

    // 2. attached.mjs origin resolver accepts backend port independent of frontend allowedOrigins & rejects invalid ports
    const attachedOrigin = attachedDiagnosticsOrigin({ backend: server.port, frontend: server.port + 1 });
    assert.equal(attachedOrigin, server.origin);
    assert.throws(() => attachedDiagnosticsOrigin({ backend: 0 }), /unavailable/i);
    assert.throws(() => attachedDiagnosticsOrigin(null), /unavailable/i);

    // 3. Trusted IPC gate rejects untrusted callers and allows exact frontend mainFrame origin
    const fakeMainFrame = { url: 'http://127.0.0.1:18802/settings' };
    const fakeContent = { mainFrame: fakeMainFrame };
    const picker = createPathPickerHandlers({
      getWindow: () => null,
      getContent: () => fakeContent,
      getContentOrigin: () => 'http://127.0.0.1:18802',
      showOpenDialog: async () => ({ canceled: true }),
    });
    const outIpcZip = path.join(dir, 'ipc-exported.zip');
    await assert.rejects(
      exportDesktopDiagnostics({
        origin: attachedOrigin,
        session: loopbackSession(),
        logPath,
        assertTrusted: () => picker.assertTrustedContent({ sender: {}, senderFrame: fakeMainFrame }),
        chooseFile: async () => ({ canceled: false, filePath: outIpcZip }),
      }),
      /Untrusted/,
    );
    const ipcResult = await exportDesktopDiagnostics({
      origin: attachedOrigin,
      session: loopbackSession(),
      logPath,
      assertTrusted: () => picker.assertTrustedContent({ sender: fakeContent, senderFrame: fakeMainFrame }),
      chooseFile: async () => ({ canceled: false, filePath: outIpcZip }),
    }, { include_logs: false, include_beta_telemetry: true });
    assert.deepEqual(ipcResult, { canceled: false });
    assert.deepEqual(await readFile(outIpcZip), VALID_ZIP);

    // 4. Missing admin loopback session cookie is rejected before prompting user
    let prompted = false;
    await assert.rejects(
      exportDesktopDiagnostics({
        origin: server.origin,
        session: loopbackSession(''),
        logPath,
        chooseFile: async () => { prompted = true; return { canceled: false, filePath: path.join(dir, 'nope.zip') }; },
      }),
      /administrator/i,
    );
    assert.equal(prompted, false);
  } finally {
    await server.close();
    await rm(dir, { recursive: true, force: true });
  }
});

test('exportDesktopDiagnostics leaves existing files untouched on cancel or redaction gate failure', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-diag-fail-'));
  let failMode = 'none';
  const server = await startDiagnosticsServer((req, res) => {
    if (req.url.startsWith('/api/settings/diagnostics/bundle/preview')) {
      res.writeHead(200, { 'content-type': 'application/json' });
      const passed = failMode !== 'preview-gate';
      res.end(JSON.stringify({
        filename: 'lucern-diagnostics-20261127.zip',
        redaction_gate: { passed, pass1_scrubs: 0, pass2_findings: passed ? 0 : 1, zero_leak_verified: passed },
      }));
      return;
    }
    if (req.url === '/api/settings/diagnostics/bundle/export') {
      if (failMode === 'export-500') {
        res.writeHead(500, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ code: 'diagnostics_redaction_gate_blocked' }));
        return;
      }
      res.writeHead(200, {
        'content-type': 'application/zip',
        'content-disposition': 'attachment; filename="lucern-diagnostics-20261127.zip"',
      });
      res.end(VALID_ZIP);
      return;
    }
    res.writeHead(404);
    res.end();
  });

  try {
    const existing = path.join(dir, 'existing.zip');
    await writeFile(existing, 'KEEP-EXISTING-FILE', 'utf8');

    // Cancel must not touch existing file or leave temp files
    const cancelRes = await exportDesktopDiagnostics({
      origin: server.origin,
      session: loopbackSession(),
      chooseFile: async () => ({ canceled: true, filePath: existing }),
    });
    assert.deepEqual(cancelRes, { canceled: true });
    assert.equal(await readFile(existing, 'utf8'), 'KEEP-EXISTING-FILE');

    // Preview redaction gate failure blocks before save dialog
    failMode = 'preview-gate';
    let saveCalled = false;
    await assert.rejects(
      exportDesktopDiagnostics({
        origin: server.origin,
        session: loopbackSession(),
        chooseFile: async () => { saveCalled = true; return { canceled: false, filePath: existing }; },
      }),
      /privacy checks failed/i,
    );
    assert.equal(saveCalled, false);
    assert.equal(await readFile(existing, 'utf8'), 'KEEP-EXISTING-FILE');

    // Export 500 redaction gate failure leaves existing file untouched and leaves zero temp artifacts
    failMode = 'export-500';
    await assert.rejects(
      exportDesktopDiagnostics({
        origin: server.origin,
        session: loopbackSession(),
        chooseFile: async () => ({ canceled: false, filePath: existing }),
      }),
      /privacy checks failed/i,
    );
    assert.equal(await readFile(existing, 'utf8'), 'KEEP-EXISTING-FILE');
    assert.deepEqual(await readdir(dir), ['existing.zip']);
  } finally {
    await server.close();
    await rm(dir, { recursive: true, force: true });
  }
});
