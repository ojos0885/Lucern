import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { clearLogSecrets, createRedactingWriter, redactText, registerLogSecret } from '../src/log-redactor.mjs';

const fixtures = JSON.parse(await readFile(new URL('../../../tests/fixtures/redaction_golden_vectors.json', import.meta.url)));
for (const { id, text, forbidden, preserve } of fixtures.vectors) {
  test(id + ' in complete records and at every byte boundary', () => {
    function verify(safe) {
      for (const value of forbidden) assert.ok(!safe.includes(value), id);
      for (const value of preserve) assert.ok(safe.includes(value), id);
      if (forbidden.length) assert.ok(safe.includes(fixtures.marker));
      assert.equal(redactText(safe), safe);
    }
    verify(redactText(text));
    const bytes = Buffer.from('说明 ' + text);
    for (let split = 0; split <= bytes.length; split++) {
      let output = '';
      const writer = createRedactingWriter(chunk => { output += chunk; }, { flushMs: 0 });
      writer.write(bytes.subarray(0, split));
      writer.write(bytes.subarray(split));
      writer.flush();
      verify(output);
      assert.ok(output.startsWith('说明 '));
    }
  });
}

test('local live values and URL-encoded variants remain private across pipe chunks', () => {
  clearLogSecrets();
  const phrase = 'custom test/value! &';
  registerLogSecret(phrase);
  try {
    const message = ['prefix', phrase, encodeURIComponent(phrase), 'end'].join(' ');
    let output = '';
    const writer = createRedactingWriter(chunk => { output += chunk; });
    for (const byte of Buffer.from(message)) writer.write(Buffer.from([byte]));
    writer.flush();
    assert.equal(output, 'prefix [REDACTED] [REDACTED] end');
  } finally { clearLogSecrets(); }
  assert.equal(redactText(phrase), phrase);
});

test('a slow or oversized unfinished line cannot split and publish part of a credential', async () => {
  let output = '';
  const writer = createRedactingWriter(chunk => { output += chunk; }, { flushMs: 10, maxLineBytes: 28 });
  writer.write('Authorization: Bearer first');
  await delay(25);
  writer.write('secondpart\npublic\n');
  writer.write('x'.repeat(100) + ' -----BEGIN PRIVATE');
  writer.write(' KEY-----\nSYNTHETIC-PRIVATE-BODY\n-----END PRIVATE KEY-----\nsafe\n');
  writer.flush();
  for (const secret of ['first', 'secondpart','SYNTHETIC-PRIVATE-BODY','x'.repeat(20)]) assert.ok(!output.includes(secret));
  assert.ok(output.includes('[REDACTED]'));
  assert.ok(output.includes('public\n'));
  assert.ok(output.endsWith('safe\n'));
});
