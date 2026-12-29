import test from 'node:test';
import assert from 'node:assert/strict';
import { MESSAGES, resolveLanguage, translate } from '../src/i18n.mjs';

test('the shell supports strictly English and Simplified Chinese, falling back to English', () => {
  assert.deepEqual(Object.keys(MESSAGES).sort(), ['en', 'zh']);
  assert.equal(resolveLanguage(undefined), 'en');
  assert.equal(resolveLanguage('auto'), 'en');
  assert.equal(resolveLanguage('zh'), 'zh');
  assert.equal(resolveLanguage('zh-CN'), 'zh');
  assert.equal(resolveLanguage('fr'), 'en');
  assert.equal(resolveLanguage('pt-BR'), 'en');
  assert.equal(resolveLanguage('tr-TR'), 'en');
  assert.equal(translate('fr', 'retry'), 'Try Again');
  assert.equal(translate('zh', 'retry'), '重试');
});

test('every language translates every shell string with matching placeholders', () => {
  const keys = Object.keys(MESSAGES.en).sort();
  const placeholders = (text) => [...text.matchAll(/\{[^}]+\}/g)].map(([token]) => token).sort();
  for (const [language, messages] of Object.entries(MESSAGES)) {
    assert.deepEqual(Object.keys(messages).sort(), keys, language);
    for (const [key, value] of Object.entries(MESSAGES.en)) {
      assert.deepEqual(placeholders(messages[key]), placeholders(value), `${language}.${key}`);
    }
  }
});

test('placeholders are filled and unknown ones are left visible', () => {
  assert.match(translate('en', 'workerExited', { code: 3 }), /\(3\)/);
  assert.match(translate('zh', 'aboutDetail', { core: '1.7.0' }), /核心 1\.7\.0\n构建 \{runtime\}/);
});

test('database checks offer recovery in the interface language without raw subprocess details', async () => {
  const { startupProblem } = await import('../src/i18n.mjs');
  for (const language of ['zh-CN', 'en']) {
    const diagnostic = 'SQLite preflight failed (incomplete). Please retry startup.';
    const data = startupProblem(language, { step: 'dataCheckFailed', message: diagnostic });
    const zh = language === 'zh-CN';
    assert.match(data.title, zh ? /学习数据/ : /study data/);
    assert.match(data.message, zh ? /重试/ : /try again/i);
    assert.match(data.message, zh ? /日志/ : /logs/i);
    assert.equal(data.detail, '');
    assert.doesNotMatch(JSON.stringify(data), /SQLite|preflight|incomplete/);
    // Only a marked check failure gets specific recovery instructions.
    assert.deepEqual(startupProblem(language, { step: null, message: diagnostic }), {
      title: translate(language, 'errorTitle'), message: translate(language, 'errorBody'), detail: diagnostic,
    });
  }
});
