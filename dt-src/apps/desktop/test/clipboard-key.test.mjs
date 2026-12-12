import test from 'node:test';
import assert from 'node:assert/strict';
import { extractClipboardApiKeyCandidate, inspectClipboardKey, confirmClipboardKey } from '../src/clipboard-key.mjs';

test('extractClipboardApiKeyCandidate accepts known cloud API key formats', () => {
  const cases = [
    ['AIzaSyDummyKey1234567890abcdefghij', 'AIzaSyDummyKey1234567890abcdefghij'],
    ['  gsk_1234567890abcdefghijklmnop  ', 'gsk_1234567890abcdefghijklmnop'],
    ['ms-12345678-1234-1234-1234-1234567890ab', 'ms-12345678-1234-1234-1234-1234567890ab'],
    ['sk-ant-api03-1234567890abcdefghij', 'sk-ant-api03-1234567890abcdefghij'],
    ['sk-or-v1-1234567890abcdefghijklmnop', 'sk-or-v1-1234567890abcdefghijklmnop'],
    ['sk-proj-1234567890abcdefghijklmnop', 'sk-proj-1234567890abcdefghijklmnop'],
    ['sk-siliconflow1234567890abcdef', 'sk-siliconflow1234567890abcdef'],
    ['pk-' + 'g'.repeat(48), 'pk-' + 'g'.repeat(48)],
    ['"sk-siliconflow1234567890abcdef"', 'sk-siliconflow1234567890abcdef'],
    ['Bearer sk-siliconflow1234567890abcdef', 'sk-siliconflow1234567890abcdef'],
    ['"Bearer sk-siliconflow1234567890abcdef"', 'sk-siliconflow1234567890abcdef'],
    ['0123456789abcdef0123456789abcdef.AbCdEf_0123-456789', '0123456789abcdef0123456789abcdef.AbCdEf_0123-456789'],
    ['SILICONFLOW_API_KEY="sk-siliconflow1234567890abcdef"', 'sk-siliconflow1234567890abcdef'],
    ['MODELSCOPE_API_TOKEN=ms-12345678-1234-1234-1234-1234567890ab', 'ms-12345678-1234-1234-1234-1234567890ab'],
    ['export DEEPSEEK_API_KEY=sk-deepseek1234567890abcdef', 'sk-deepseek1234567890abcdef'],
    ['DASHSCOPE_API_KEY=sk-0123456789abcdef0123456789abcdef', 'sk-0123456789abcdef0123456789abcdef'],
    ['MOONSHOT_API_KEY=sk-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789', 'sk-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789'],
    ['ARK_API_KEY=12345678-1234-4234-9234-1234567890ab', '12345678-1234-4234-9234-1234567890ab'],
  ];
  for (const [input, expected] of cases) {
    assert.equal(extractClipboardApiKeyCandidate(input), expected);
  }
});

test('extractClipboardApiKeyCandidate rejects normal prose, URLs, short tokens, and oversized text', () => {
  const rejected = [
    '',
    'hello world',
    'https://api.siliconflow.cn/v1',
    'sk-short',
    'my-normal-password-123456789',
    'This is a paragraph mentioning sk-something inside a sentence.',
    'x'.repeat(2500),
  ];
  for (const input of rejected) {
    assert.equal(extractClipboardApiKeyCandidate(input), '');
  }
});

test('clipboard ignores bare UUIDs and returns one issuer-bound secret only after confirmation', () => {
  assert.equal(inspectClipboardKey('12345678-1234-4234-9234-1234567890ab'), null);
  const key = 'sk-test-only-123456789012';
  const text = `DB_PASSWORD=unrelated\nexport DEEPSEEK_API_KEY="${key}"\r\nOPENAI_API_KEY=sk-another-test-12345`;
  const hint = inspectClipboardKey(text);
  assert.equal(hint.providerHint, 'DEEPSEEK');
  assert.equal(hint.maskedPreview, 'sk-…9012');
  assert.doesNotMatch(JSON.stringify(hint), /test-only|unrelated|another-test/);
  assert.equal(confirmClipboardKey(text + '\n', hint.fingerprint), null);
  assert.deepEqual(confirmClipboardKey(text, hint.fingerprint), { key, issuer: 'DEEPSEEK' });
});

test('preload release consumes a trusted matching click exactly once', async () => {
  const { readFile } = await import('node:fs/promises');
  const { runInNewContext } = await import('node:vm');
  const source = await readFile(new URL('../src/learning-browser-preload.cjs', import.meta.url), 'utf8');
  let onClick, bridge;
  const calls = [];
  runInNewContext(source, {
    require: () => ({
      contextBridge: { exposeInMainWorld: (name, value) => { if (name === 'deeptutorDesktop') bridge = value; } },
      ipcRenderer: { on() {}, invoke: (...args) => calls.push(args) },
    }),
    process: { isMainFrame: true }, navigator: { userActivation: { isActive: true } },
    document: { addEventListener: (name, handler) => { if (name === 'click') onClick = handler; } },
    setTimeout,
  });
  const target = { closest: () => ({ dataset: { fingerprint: 'one' } }) };
  await bridge.confirmClipboardKey('one');
  onClick({ isTrusted: false, target });
  await bridge.confirmClipboardKey('one');
  onClick({ isTrusted: true, target });
  await bridge.confirmClipboardKey('two');
  onClick({ isTrusted: true, target });
  await bridge.confirmClipboardKey('one');
  await bridge.confirmClipboardKey('one');
  assert.deepEqual(calls, [['desktop:confirm-clipboard-key', 'one']]);
});
