'use client'

import { useState } from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { ChevronDown, Search, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { preloadSettingsSection } from './SettingsPageContent'
import { useSettingsAccess } from '@/features/settings/navigation/SettingsAccessProvider'
import { resolveSettingsKey, settingsAnchorHref, type Lang } from '@/features/settings/navigation/settings-nav'
import {
  SETTINGS_PAGE_GROUPS,
  settingsPageFamily,
  settingsPageIcon,
  settingsPageLabel,
  visibleSettingsPages,
} from '@/features/settings/navigation/settings-pages'

const ESSENTIAL_SETTINGS_ORDER = [
  'general',
  'llm',
  'voice',
  'starters',
  'workspace',
  'network',
  'data-migration',
  'about',
] as const
const ESSENTIAL_SETTINGS_KEYS = new Set<string>(ESSENTIAL_SETTINGS_ORDER)

export default function SettingsNav({ onNavigate }: { onNavigate?: () => void }) {
  const { t, i18n } = useTranslation()
  const zh = i18n.language?.toLowerCase().startsWith('zh')
  const tr = (label: Lang) => (zh ? label.zh : t(label.en))
  const pathname = usePathname()
  const access = useSettingsAccess()
  const pages = visibleSettingsPages(access)
  const [query, setQuery] = useState('')
  const needle = query.trim().toLocaleLowerCase()
  const currentKey = resolveSettingsKey(pathname.split('/')[2] || 'general')
  const currentFamily = settingsPageFamily(currentKey)
  const activeInAdvanced = !currentFamily.some(k => ESSENTIAL_SETTINGS_KEYS.has(k))
  const [advancedOpenOverride, setAdvancedOpenOverride] = useState<{
    key: string
    open: boolean
  } | null>(null)
  const isAdvancedOpen =
    advancedOpenOverride?.key === currentKey ? advancedOpenOverride.open : activeInAdvanced
  const matches = pages.filter(page =>
    [
      page.label.en,
      page.label.zh,
      page.blurb.en,
      page.blurb.zh,
      tr(page.label),
      tr(page.blurb),
      tr(settingsPageLabel(page.key, page.label)),
      page.key,
      page.key === 'llm' ? 'ollama lmstudio local api key model provider embedding routing usage search 模型 服务商 密钥 本地算力 推理 嵌入 路由 用量 搜索' : '',
      page.key === 'starters'
        ? 'learning preferences starters progress learner guardian 学习偏好 起始建议 进度 档案 监护'
        : '',
      page.key === 'progress'
        ? 'progress report mastery streak study hours 学习进度 掌握度 时长 复习统计'
        : '',
      page.key === 'workspace'
        ? 'workspace folder storage root materials sync 工作区 资料 根目录 存储 迁移'
        : '',
      page.key === 'network'
        ? 'network proxy gateway subscription node 网络 代理 节点 订阅 网关'
        : '',
      page.key === 'voice'
        ? 'voice tts stt audio speech multimodal image video kokoro cosyvoice qwen3 siliconflow dashscope 语音 朗读 语音朗读 真人 音色 真人音色 配音 合成 语音合成 播报 发音 声音 离线语音 多模态 图片 视频'
        : '',
      page.key === 'sync'
        ? 'sync webdav 同步 网盘 坚果云 alist nextcloud 离线'
        : '',
      page.key === 'knowledge'
        ? 'knowledge pdf ocr mineru docling pymupdf parsing engine 文档解析 知识库 解析引擎 极客'
        : '',
      page.key === 'labs'
        ? 'labs developer experimental tools capabilities video attachments 实验室 开发者 扩展 调试 工具 能力 视频 附件'
        : '',
      page.key === 'data-migration'
        ? 'privacy backup export migrate obsidian archive memory 隐私 备份 迁移 导出 归档 记忆'
        : '',
      page.key === 'general'
        ? '启动页 默认首页 语言 教材 外观 深色 浅色 暖纸 澄灯 琥珀 主题 字体 字号 行距 代码块 学习节奏 档位 认知 精简 折叠 防剧透 费曼 一口吃 提示音 音量 startup home default page language textbook appearance theme dark light paper lucern amber font code block pace band density sound volume'
        : '',
      page.key === 'about'
        ? 'about version update health status diagnostic 关于 版本 更新 健康 状态 诊断'
        : '',
      ...Object.values(settingsPageLabel(page.key, page.label)),
    ]
      .join(' ')
      .toLocaleLowerCase()
      .includes(needle)
  )
  const groups = needle
    ? [{ label: { en: 'Search results', zh: '搜索结果' }, pages: matches }]
    : (() => {
        const seen = new Set<string>()
        return SETTINGS_PAGE_GROUPS.map(group => ({
          ...group,
          pages: group.keys.flatMap(key => {
            // If the family representative is restricted, use its first visible member.
            const page = settingsPageFamily(key)
              .map(member => pages.find(item => item.key === member))
              .find(Boolean)
            if (!page || seen.has(page.key)) return []
            seen.add(page.key)
            return [page]
          }),
        }))
      })()

  return (
    <nav aria-label={t('Settings sections')} className="flex min-h-0 flex-1 flex-col">
      <div className="relative mx-2.5 mb-2">
        <Search
          size={14}
          strokeWidth={1.8}
          className="pointer-events-none absolute left-2.5 top-3 text-[var(--muted-foreground)]"
        />
        <input
          data-liquid-control="field"
          aria-label={t('Search settings')}
          placeholder={t('Search settings')}
          value={query}
          onChange={event => setQuery(event.target.value)}
          className="w-full rounded-full bg-[var(--muted)] py-2.5 pl-8 pr-7 text-[13px] ring-1 ring-inset ring-transparent outline-none focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] placeholder:text-muted-foreground/70 focus:ring-[color-mix(in_srgb,var(--foreground)_22%,var(--border))]"
        />
        {query && (
          <button
            type="button"
            data-liquid-control="icon"
            aria-label={t('Clear')}
            onClick={() => setQuery('')}
            className="absolute right-1.5 top-2.5 rounded p-0.5 text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
          >
            <X size={14} />
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2.5 pb-6">
        {needle ? (
          groups
            .filter(group => group.pages.length)
            .map(group => (
              <div key={group.label.en} className="mb-0.5">
                <p className="px-2.5 pb-1.5 pt-5 text-[12px] font-medium text-muted-foreground">
                  {tr(group.label)}
                </p>
                <div className="space-y-0.5">
                  {group.pages.map(page => {
                    const Icon = page.icon
                    const active = page.key === currentKey
                    return (
                      <Link
                        key={page.key}
                        data-liquid-control="nav"
                        href={settingsAnchorHref(page.key)}
                        scroll={false}
                        onClick={onNavigate}
                        onMouseEnter={() => preloadSettingsSection(page.key)}
                        onFocus={() => preloadSettingsSection(page.key)}
                        aria-current={active ? 'page' : undefined}
                        data-tour={`tour-nav-${page.key}`}
                        className={`flex min-h-9 items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[var(--ring)] ${active ? 'bg-[var(--accent)] font-medium text-[var(--foreground)]' : 'text-[var(--foreground)] hover:bg-accent/60'}`}
                      >
                        <Icon size={15} strokeWidth={1.8} className="shrink-0" />
                        <span>{tr(settingsPageLabel(page.key, page.label))}</span>
                      </Link>
                    )
                  })}
                </div>
              </div>
            ))
        ) : (
          (() => {
            const allGroupPages = groups.flatMap(g => g.pages)
            const essentialPages = ESSENTIAL_SETTINGS_ORDER.flatMap(key => {
              const hit = allGroupPages.find(p => p.key === key)
              return hit ? [hit] : []
            })
            const advancedGroups = groups
              .map(g => ({
                ...g,
                pages: g.pages.filter(p => !ESSENTIAL_SETTINGS_KEYS.has(p.key)),
              }))
              .filter(g => g.pages.length > 0)
            const advancedCount = advancedGroups.reduce((acc, g) => acc + g.pages.length, 0)
            const renderPageLink = (page: (typeof pages)[number]) => {
              const Icon = settingsPageIcon(page.key, page.icon)
              const active = currentFamily.includes(page.key)
              return (
                <Link
                  key={page.key}
                  data-liquid-control="nav"
                  href={settingsAnchorHref(page.key)}
                  scroll={false}
                  onClick={onNavigate}
                  onMouseEnter={() => preloadSettingsSection(page.key)}
                  onFocus={() => preloadSettingsSection(page.key)}
                  aria-current={active ? 'page' : undefined}
                  data-tour={`tour-nav-${page.key}`}
                  className={`flex min-h-9 items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[var(--ring)] ${active ? 'bg-[var(--accent)] font-medium text-[var(--foreground)]' : 'text-[var(--foreground)] hover:bg-accent/60'}`}
                >
                  <Icon size={15} strokeWidth={1.8} className="shrink-0" />
                  <span>{tr(settingsPageLabel(page.key, page.label))}</span>
                </Link>
              )
            }
            return (
              <>
                <div className="mb-1">
                  <p className="px-2.5 pb-1.5 pt-3 text-[12px] font-medium text-muted-foreground">
                    {t('r80.settingsCoreGroup')}
                  </p>
                  <div data-testid="settings-core-nav" className="space-y-0.5">{essentialPages.map(renderPageLink)}</div>
                </div>
                {advancedCount > 0 && (
                  <details
                    data-testid="settings-advanced-drawer"
                    open={isAdvancedOpen}
                    onToggle={event => {
                      setAdvancedOpenOverride({
                        key: currentKey,
                        open: event.currentTarget.open,
                      })
                    }}
                    className="group mt-3 border-t border-border/60 pt-2"
                  >
                    <summary className="flex cursor-pointer list-none items-center justify-between rounded-lg px-2.5 py-2 text-[12px] font-medium text-muted-foreground transition-colors hover:bg-accent/50 hover:text-[var(--foreground)]">
                      <span>{t('r80.settingsAdvancedGroup', { count: advancedCount })}</span>
                      <ChevronDown
                        size={14}
                        aria-hidden="true"
                        className="shrink-0 transition-transform group-open:rotate-180"
                      />
                    </summary>
                    <div className="mt-1 space-y-1">
                      {advancedGroups.map(group => (
                        <div key={group.label.en} className="mb-0.5">
                          <p className="px-2.5 pb-1 pt-3 text-xs font-medium text-muted-foreground/85">
                            {tr(group.label)}
                          </p>
                          <div className="space-y-0.5">{group.pages.map(renderPageLink)}</div>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </>
            )
          })()
        )}
        {needle && !matches.length && (
          <p className="px-2.5 py-5 text-[13px] text-[var(--muted-foreground)]">
            {t('No settings match “{{query}}”.', { query: query.trim() })}
          </p>
        )}
      </div>
    </nav>
  )
}
