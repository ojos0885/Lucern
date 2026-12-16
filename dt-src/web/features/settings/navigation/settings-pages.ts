import { Activity, Archive, BarChart3, Cloud, FlaskConical, Route, Settings2, TrendingUp } from 'lucide-react'
import {
  SETTINGS_CATEGORIES,
  isSettingsCategoryVisible,
  isSettingsLeafVisible,
  resolveSettingsKey,
  type Lang,
  type SettingsLeaf,
} from './settings-nav'
import type { LucideIcon } from 'lucide-react'
import type { SettingsAccess } from './settings-access'

export const SETTINGS_PAGE_GROUPS: { label: Lang; keys: string[] }[] = [
  {
    label: { en: 'General & About', zh: '常规与关于' },
    keys: ['general', 'about'],
  },
  {
    label: { en: 'AI Models & Multimodal', zh: 'AI 模型与多模态' },
    keys: ['llm', 'voice'],
  },
  {
    label: { en: 'Learning & Workspaces', zh: '学习与工作区' },
    keys: ['starters', 'workspace'],
  },
  {
    label: { en: 'Network & Proxy', zh: '网络与代理' },
    keys: ['network'],
  },
  {
    label: { en: 'Privacy & Memory', zh: '隐私与记忆' },
    keys: ['data-migration'],
  },
  {
    label: { en: 'Geek & Advanced', zh: '极客与高级选项' },
    keys: ['knowledge', 'labs'],
  },
]

/**
 * Pages laid out as master–detail (a list rail beside an editor). They need the
 * width for both columns: at the shared 960px cap the editor column came out
 * around 590px, so its fields sat in one cramped stack with hundreds of unused
 * pixels beside them. Text-only preference pages stay narrow on purpose.
 */
const WIDE_SETTINGS_PAGES = new Set([
  'llm',
  'search',
  'voice',
  'multimodal',
])

export function isWideSettingsPage(key: string): boolean {
  return WIDE_SETTINGS_PAGES.has(resolveSettingsKey(key))
}

/** Related settings pages share a compact tab row under their core partition. */
export const SETTINGS_PAGE_FAMILIES: string[][] = [
  ['llm', 'routing', 'usage', 'search'],
  ['starters', 'progress', 'learner-profile', 'guardian'],
  ['workspace', 'sync'],
  ['voice', 'multimodal'],
  ['data-migration', 'memory', 'archive'],
  ['about', 'status'],
  ['labs', 'tools', 'capabilities', 'video-learning', 'attachments'],
]

export function settingsPageFamily(key: string): string[] {
  return SETTINGS_PAGE_FAMILIES.find(family => family.includes(key)) ?? [key]
}

const extraPages: SettingsLeaf[] = [
  {
    key: 'routing', href: '/settings/routing', icon: Route, tile: '',
    label: { en: 'Model routing', zh: '模型路由' }, blurb: { en: 'Choose how study tasks are routed across models', zh: '按学习场景选择模型分配策略' },
  },
  {
    key: 'sync',
    label: { en: 'Multi-Device Sync', zh: '多端同步' },
    blurb: {
      en: 'Sync your question bank and study progress across devices via WebDAV cloud storage.',
      zh: '通过 WebDAV 网盘（如坚果云、Alist、Nextcloud）在多设备间同步错题本与学习进度。',
    },
    icon: Cloud,
    href: '/settings/sync',
    tile: '',
  },
  {
    key: 'labs',
    label: { en: 'Labs & Diagnostics', zh: '实验功能与诊断' },
    blurb: {
      en: 'Experimental learning modules and runtime tool controls',
      zh: '实验性学习模块与高级工具开关',
    },
    icon: FlaskConical,
    href: '/settings/labs',
    tile: '',
  },
  {
    key: 'data-migration',
    label: { en: 'Privacy & Data Backup', zh: '隐私与数据备份' },
    blurb: { en: 'Backup, migrate, and export learning data', zh: '备份、迁移和导出全部学习数据' },
    icon: Archive,
    href: '/settings/data-migration',
    tile: '',
  },
  {
    key: 'usage',
    label: { en: 'Usage', zh: '用量统计' },
    blurb: { en: 'Model usage and conversation activity', zh: '模型用量与对话活跃情况' },
    icon: BarChart3,
    href: '/settings/usage',
    tile: '',
  },
  {
    key: 'archive',
    label: { en: 'Archived chats', zh: '已归档的聊天' },
    blurb: {
      en: 'Search, unarchive, or permanently delete archived conversations',
      zh: '搜索、取消归档或永久删除已归档的对话',
    },
    icon: Archive,
    href: '/settings/archive',
    tile: '',
  },
  {
    key: 'general',
    label: { en: 'General', zh: '常规' },
    blurb: {
      en: 'Interface language, startup page, response language, and sound cues',
      zh: '界面语言、启动默认页、回复语言与提示音',
    },
    icon: Settings2,
    href: '/settings/general',
    tile: '',
  },
  {
    key: 'progress',
    label: { en: 'Learning progress', zh: '学习进度' },
    blurb: {
      en: 'Study hours, mastery coverage, and review history across subjects',
      zh: '查看各学科的累计学习时长、知识点掌握度与近期复习轨迹',
    },
    icon: TrendingUp,
    href: '/settings/progress',
    tile: '',
  },
  {
    key: 'status',
    label: { en: 'Runtime status', zh: '运行状态' },
    blurb: {
      en: 'Service readiness, diagnostics, and memory usage',
      zh: '服务就绪情况、诊断与内存占用',
    },
    icon: Activity,
    href: '/settings/status',
    tile: '',
  },
]

export function visibleSettingsPages(access: SettingsAccess): SettingsLeaf[] {
  return [
    ...extraPages,
    ...SETTINGS_CATEGORIES.filter(category => isSettingsCategoryVisible(category, access))
      .flatMap(category => category.children ?? [{ ...category, tile: '' }])
      .filter(
        leaf => isSettingsLeafVisible(leaf, access) && resolveSettingsKey(leaf.key) === leaf.key
      ),
  ]
}

export function settingsPageLabel(key: string, fallback: Lang): Lang {
  if (key === 'general') return { en: 'General & Appearance', zh: '常规与外观' }
  if (key === 'llm') return { en: 'Models & Providers', zh: '模型与服务商' }
  if (key === 'starters') return { en: 'Learning Preferences', zh: '学习偏好' }
  if (key === 'workspace') return { en: 'Materials & Workspaces', zh: '资料与工作区' }
  if (key === 'network') return { en: 'Network & Proxy', zh: '网络与代理' }
  if (key === 'voice') return { en: 'Voice & Multimodal', zh: '语音与多模态' }
  if (key === 'data-migration') return { en: 'Privacy & Memory', zh: '隐私与记忆' }
  if (key === 'about') return { en: 'About & Updates', zh: '关于与更新' }
  if (key === 'knowledge') return { en: 'Document Parsing Engines', zh: '文档解析引擎' }
  if (key === 'sync') return { en: 'Multi-Device Sync', zh: '多端同步' }
  if (key === 'progress') return { en: 'Learning Progress', zh: '学习进度' }
  if (key === 'labs') return { en: 'Labs & Diagnostics', zh: '实验功能与诊断' }
  return fallback
}

export function settingsPageIcon(_key: string, fallback: LucideIcon): LucideIcon {
  return fallback
}

/** Old links sometimes placed ?profile after the fragment. Preserve it too. */
export function legacySettingsDestination(hash: string, search: string): string {
  const [rawKey, hashQuery = ''] = hash.replace(/^#/, '').split('?')
  let key = 'general'
  try {
    key = resolveSettingsKey(decodeURIComponent(rawKey || 'general'))
  } catch {
    /* malformed old URL */
  }
  const known = new Set([
    ...extraPages.map(page => page.key),
    ...SETTINGS_CATEGORIES.flatMap(
      category => category.children?.map(leaf => leaf.key) ?? [category.key]
    ),
  ])
  if (!known.has(key)) key = 'general'
  const query = new URLSearchParams(search)
  new URLSearchParams(hashQuery).forEach((value, name) => query.set(name, value))
  return `/settings/${key}${query.size ? `?${query}` : ''}`
}
