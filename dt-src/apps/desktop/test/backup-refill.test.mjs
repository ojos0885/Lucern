import assert from 'node:assert/strict';
import test from 'node:test';

import { credentialRefillLabels, privateImpactLabels } from '../src/backup-host.mjs';

test('refill notices show localized modules once without exposing archive pointers', () => {
  const fields = [
    'users/alice/user/settings/model_catalog.json#models/0/api_key',
    'users/alice/user/settings/model_catalog.json#models/1/api_key',
    'user/settings/document_parsing.json#engines/mineru/api_token/0',
    'knowledge_bases/kb_config.json#user-defined-kb/provider_binding/api_key',
    'system/auth/auth_secret',
    'user/settings/unrecognized.json#private account label',
  ];
  assert.deepEqual(credentialRefillLabels(fields, 'en'), [
    'Model API keys and provider credentials', 'Document parser tokens', 'External knowledge service API keys',
    'Sign-in credentials and signing keys', 'Other saved credentials',
  ]);
  assert.deepEqual(credentialRefillLabels(fields, 'zh-CN'), [
    '模型 API 密钥与服务商凭据', '文档解析令牌', '外部知识库 API 密钥', '登录凭据与签名密钥', '其他已保存的凭据',
  ]);
  assert.deepEqual(credentialRefillLabels([], 'en'), []);
});

test('pre-confirmation groups redacted, bound and excluded stores even without refill fields', () => {
  const detail = privateImpactLabels({ refill_fields: [], private_impact: {
    redacted: ['users/alice/user/settings/model_catalog.json#key'],
    machine_bound: ['system/auth/auth_secret'], local_stores: ['user-mcp'],
  } }, 'zh').join('\n');
  assert.match(detail, /已脱敏.*模型/);
  assert.match(detail, /机器绑定.*登录/);
  assert.match(detail, /未纳入.*MCP/);
  assert.match(detail, /隔离/);
  assert.doesNotMatch(detail, /alice|auth_secret|#key/);
});
