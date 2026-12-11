import test from 'node:test';
import assert from 'node:assert/strict';
import { extractClipboardApiKeyCandidate } from '../src/clipboard-key.mjs';

test('extractClipboardApiKeyCandidate accepts known cloud API key formats', () => {
  const cases = [
    ['AIzaSyDummyKey1234567890abcdefghij', 'AIzaSyDummyKey1234567890abcdefghij'],
    ['  gsk_1234567890abcdefghijklmnop  ', 'gsk_1234567890abcdefghijklmnop'],
    ['ms-12345678-1234-1234-1234-1234567890ab', 'ms-12345678-1234-1234-1234-1234567890ab'],
    ['sk-ant-api03-1234567890abcdefghij', 'sk-ant-api03-1234567890abcdefghij'],
    ['sk-or-v1-1234567890abcdefghijklmnop', 'sk-or-v1-1234567890abcdefghijklmnop'],
    ['sk-proj-1234567890abcdefghijklmnop', 'sk-proj-1234567890abcdefghijklmnop'],
    ['sk-siliconflow1234567890abcdef', 'sk-siliconflow1234567890abcdef'],
    ['0123456789abcdef0123456789abcdef.AbCdEf0123456789', '0123456789abcdef0123456789abcdef.AbCdEf0123456789'],
    ['12345678-1234-4234-9234-1234567890ab', '12345678-1234-4234-9234-1234567890ab'],
    ['SILICONFLOW_API_KEY="sk-siliconflow1234567890abcdef"', 'SILICONFLOW_API_KEY="sk-siliconflow1234567890abcdef"'],
    ['export DEEPSEEK_API_KEY=sk-deepseek1234567890abcdef', 'export DEEPSEEK_API_KEY=sk-deepseek1234567890abcdef'],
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
