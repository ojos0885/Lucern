import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import {
  createSetupHandoffBridge,
  extractLucernSetupUri,
  registerLucernProtocolClient,
} from '../src/deep-link-handoff.mjs';
import { clearLogSecrets, redactText, registerLogSecret } from '../src/log-redactor.mjs';

test('log-redactor masks ms- keys, lucern://setup URIs, and LUCERN-SETUP-1 shortcodes', () => {
  clearLogSecrets();
  const msKey = 'ms-syntheticTokenValue0123456789abcd';
  const setupUri = 'lucern://setup?v=1&d=AQABBBBBBBBBBBBBBBBBBBBBBBBBBBBB';
  const shortcode = 'LUCERN-SETUP-1:AQABBBBBBBBBBBBBBBBBBBBBBBBBBBBB';

  const redacted = redactText(`key=${msKey} uri=${setupUri} code=${shortcode} safe-tail`);
  assert.ok(!redacted.includes(msKey));
  assert.ok(!redacted.includes(setupUri));
  assert.ok(!redacted.includes(shortcode));
  assert.ok(redacted.includes('safe-tail'));
  assert.equal(redactText(redacted), redacted);

  registerLogSecret(setupUri);
  try {
    const encodedSafe = redactText(`encoded=${encodeURIComponent(setupUri)}`);
    assert.ok(!encodedSafe.includes('AQABBBBB'));
    assert.ok(encodedSafe.includes('[REDACTED]'));
  } finally {
    clearLogSecrets();
  }
});

test('extractLucernSetupUri validates scheme, host, and base64url data parameter', () => {
  const valid = 'lucern://setup?v=1&d=AQABBBBB_123-xyz';
  assert.equal(extractLucernSetupUri(valid), valid);
  assert.equal(
    extractLucernSetupUri(['Lucern.exe', '--flag', valid]),
    valid,
  );

  for (const invalid of [
    '',
    null,
    undefined,
    'https://example.com/setup?v=1&d=abc',
    'lucern://other?v=1&d=abc',
    'lucern://setup?v=1',
    'lucern://setup?v=1&d=bad!value',
    'lucern://setup?v=1&d=abc\ninjected',
    ['--quit-if-running'],
  ]) {
    assert.equal(extractLucernSetupUri(invalid), null);
  }
});

test('createSetupHandoffBridge buffers in memory, registers secrets, flushes on did-finish-load, and consumes atomically', () => {
  const registeredSecrets = [];
  const sentMessages = [];
  let focusCalls = 0;
  let loadHandler = null;
  let isLoading = true;

  const mockContents = {
    isDestroyed: () => false,
    isLoading: () => isLoading,
    on(event, fn) {
      if (event === 'did-finish-load') loadHandler = fn;
    },
    send(channel, payload) {
      sentMessages.push({ channel, payload });
    },
  };

  const bridge = createSetupHandoffBridge({
    registerSecret: value => registeredSecrets.push(value),
    getTargetWebContents: () => mockContents,
    focusWindow: () => { focusCalls += 1; },
  });

  bridge.attachWebContents(mockContents);
  const coldUri = 'lucern://setup?v=1&d=ColdStartPayload_12345';
  assert.equal(bridge.captureUri(['Lucern.exe', coldUri]), coldUri);
  assert.equal(focusCalls, 1);
  assert.ok(registeredSecrets.includes(coldUri));
  assert.equal(sentMessages.length, 0); // Still loading; buffered only in memory

  // Flush when webContents finishes loading
  isLoading = false;
  assert.ok(typeof loadHandler === 'function');
  loadHandler();
  assert.deepEqual(sentMessages, [{ channel: 'desktop:setup-handoff', payload: coldUri }]);

  // Consume atomically clears pending URI
  assert.equal(bridge.consumePendingUri(), coldUri);
  assert.equal(bridge.consumePendingUri(), null);

  // Warm second-instance / open-url dispatches immediately when already loaded
  const warmUri = 'lucern://setup?v=1&d=WarmHandoffPayload_67890';
  assert.equal(bridge.captureUri(warmUri), warmUri);
  assert.equal(sentMessages.length, 2);
  assert.deepEqual(sentMessages[1], { channel: 'desktop:setup-handoff', payload: warmUri });
  assert.equal(bridge.consumePendingUri(), warmUri);
});

test('registerLucernProtocolClient handles missing or throwing electron APIs gracefully', () => {
  assert.equal(registerLucernProtocolClient(null), false);
  assert.equal(
    registerLucernProtocolClient({
      setAsDefaultProtocolClient: () => { throw new Error('denied'); },
    }),
    false,
  );
  const calls = [];
  assert.equal(
    registerLucernProtocolClient(
      {
        setAsDefaultProtocolClient: (...args) => { calls.push(args); return true; },
      },
      { defaultApp: false, argv: [] },
    ),
    true,
  );
  assert.deepEqual(calls, [['lucern']]);
});

test('preload, main.mjs, and attached.mjs expose trusted setup handoff IPC without URL query leakage', async () => {
  const preloadSrc = await readFile(new URL('../src/learning-browser-preload.cjs', import.meta.url), 'utf8');
  assert.ok(preloadSrc.includes('onSetupHandoff'));
  assert.ok(preloadSrc.includes('consumePendingSetupLink'));
  assert.ok(preloadSrc.includes('desktop:setup-handoff'));
  assert.ok(preloadSrc.includes('desktop:consume-setup-handoff'));

  for (const entry of ['../src/main.mjs', '../src/attached.mjs']) {
    const src = await readFile(new URL(entry, import.meta.url), 'utf8');
    assert.ok(src.includes('createSetupHandoffBridge'), entry);
    assert.ok(src.includes("app.on('open-url'"), entry);
    assert.ok(src.includes("app.on('second-instance'"), entry);
    assert.ok(src.includes("ipcMain.handle('desktop:consume-setup-handoff'"), entry);
    assert.ok(src.includes('assertTrustedContent(event)'), entry);
  }

  // Regression: main.mjs top-level createContent() calls setupHandoff.attachWebContents(),
  // so setupHandoff must be declared at module scope rather than block-scoped inside else {}.
  const mainSrc = await readFile(new URL('../src/main.mjs', import.meta.url), 'utf8');
  assert.match(mainSrc, /^let setupHandoff;/m);
  assert.doesNotMatch(mainSrc, /\bconst setupHandoff\s*=\s*createSetupHandoffBridge\(/);
});
