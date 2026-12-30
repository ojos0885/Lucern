import { expect, it } from 'vitest'
import { ensureLanguage, initI18n } from '@/i18n/init'
import common from '@/locales/zh/common.json'

it.each(['en', 'zh'] as const)('preserves units, shortcuts and executable parser commands in %s', async language => {
  const i18n = initI18n()
  await ensureLanguage(language)
  const t = i18n.getFixedT(language, 'app')
  const constants = {
    'settings.example.proxyUrl': 'http://127.0.0.1:7897',
    'settings.example.voiceResource': 'volc.bigasr.auc_turbo',
    'settings.example.rerankUrl': 'https://api.siliconflow.cn/v1/rerank',
    'settings.about.desktopMain': 'Lucern Desktop · main',
    Redis: 'Redis',
    tokens: 'tokens',
    esc: 'esc',
  }
  for (const [key, expected] of Object.entries(constants)) {
    expect(t(key)).toBe(expected)
  }
  expect(t('units.secondsShort', { value: 0 })).toBe('0s')
  expect(t('units.megabytes', { value: '1.0' })).toBe('1.0 MB')
  expect(t('units.kilobytes', { value: 17 })).toBe('17 KB')
  expect(t('shortcuts.undo')).toBe('Ctrl+Z')
  expect(t('shortcuts.studySidecar')).toBe('Alt+P / Alt+S')
  const engine = { engineId: 'markitdown' }
  expect(t('parse-{{engineId}}', engine)).toBe('parse-markitdown')
  expect(t('python scripts/install_extras.py parse-{{engineId}}', engine)).toBe('python scripts/install_extras.py parse-markitdown')
  expect(t('lucern module install parser-{{engineId}}', engine)).toBe('lucern module install parser-markitdown')
})

it('loads all workspace resource translations in the runtime namespace', async () => {
  const i18n = initI18n()
  await ensureLanguage('zh')
  const t = i18n.getFixedT('zh', 'app')
  for (const key of Object.keys(common).filter(key => !key.startsWith('language.') && !key.startsWith('common.'))) {
    expect(i18n.exists(key, { lng: 'zh', ns: 'app' }), key).toBe(true)
  }
  expect(t('Assigned resources')).toBe('分配资源')
  expect(t('MCP services')).toBe('MCP 服务')
  expect(t('Workspace instructions')).toBe('工作区提示词')
  expect(t('Clear instructions')).toBe('清空提示词')
  expect(t('contextBudget.segment.workspace_instructions')).toBe('工作区提示词')
  expect(t('{{count}} resources selected', { count: 2 })).toBe('已选择 2 项资源')
})
