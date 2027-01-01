'use client'

import { createPortal } from 'react-dom'
import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { useRouter } from 'next/navigation'
import {
  AppWindow,
  BookOpen,
  CircleHelp,
  ClipboardList,
  Contrast,
  CornerDownLeft,
  ExternalLink,
  FileScan,
  FlaskConical,
  FolderKanban,
  GraduationCap,
  ListChecks,
  Maximize2,
  MessageCircle,
  MessagesSquare,
  Minimize2,
  NotebookPen,
  Palette,
  PenLine,
  Play,
  Search,
  Settings,
  Sparkles,
  type LucideIcon,
} from 'lucide-react'
import { apiFetch, apiUrl } from '@/lib/api'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import { listWorkspaces, type ChatWorkspaceRegistration } from '@/lib/workspaces-api'
import { selectWorkspace } from '@/lib/workspace-scope'
import { buildStudioActions, type StudioActionKind } from '@/lib/studio-commands'
import {
  getPaletteContextActions,
  getServerPaletteContextActions,
  subscribePaletteContextActions,
} from '@/lib/studio-chrome'
import { useTranslation } from 'react-i18next'
import { DASHBOARD_GROUPS, PERSONALIZATION_GROUPS, visibleGroups } from '@/components/space/dashboard-meta'
import { useCapabilityFilter } from '@/features/capabilities/useCapabilityCatalog'
import { useLearningIndex } from '@/hooks/useLearningIndex'
import { allLearningActivity } from '@/lib/learning-dashboard'
import { navigateTask } from '@/lib/workspace-scope'
import { sessionWorkspaceId, type SessionSummary } from '@/lib/session-api'
import { isNoteSession } from '@/lib/mastery-session'
import { learningSurface } from '@/components/learning/surfaces'
import { visibleStudioDomains, type StudioDomainId } from '@/lib/studio-domains'
import { useLabsExtensionsEnabled, useStudyStyleMode } from '@/lib/study-style'
import { isDesktopSingleUserMode } from '@/lib/runtime-surface-policy'
import { useAuthStatus } from '@/hooks/useAuthStatus'
import { useModules } from '@/hooks/useModules'
import { isSurfaceVisible } from '@/features/pedagogy/model/surface-visibility'
import { useCognitiveProfile } from '@/features/pedagogy/store/cognitive-profile-store'
import { STEM_ATLAS_SUBJECTS, STEM_GRADE_BANDS } from '@/features/pedagogy/data/stem-atlas-catalog'
import { LEARNING_HUB, MASTERY_HOME } from '@/lib/learning-routes'
import { getLucernDesktopBridge, useDesktopOsPopoutAvailable } from '@/features/desktop-os/bridge'

const PRUNED_CHAT_CONTEXT_ACTION_IDS = new Set([
  'action-viewer',
  'action-customize',
  'action-markdown-note',
])

const DOMAIN_PALETTE_ICONS: Record<StudioDomainId, LucideIcon> = {
  reading: BookOpen,
  practice: ListChecks,
  mastery: Sparkles,
  knowledge: PenLine,
}

interface PaletteItem {
  id: string
  label: string
  detail?: string
  keywords?: string
  icon: ReactNode
  run: () => void
}
interface PaletteGroup {
  title: string
  items: PaletteItem[]
}

const ACTION_ICONS: Record<StudioActionKind, LucideIcon> = {
  theme: Palette,
  zen: Maximize2,
  pdfInk: Contrast,
  notebook: NotebookPen,
  lab: FlaskConical,
  mastery: GraduationCap,
  practice: ListChecks,
  parsing: FileScan,
  help: CircleHelp,
  appearance: Sparkles,
  resume: Play,
}

const glyph = (Icon: LucideIcon) => <Icon size={16} strokeWidth={1.6} />
const includes = (text: string, query: string) => text.toLocaleLowerCase().includes(query)

type PaletteQuickFilterId = 'all' | 'courses' | 'review' | 'materials' | 'wiki' | 'mistakes'

interface PaletteQuickFilterOption {
  id: PaletteQuickFilterId
  labelKey: string
  defaultLabel: string
  icon: LucideIcon
}

const PALETTE_QUICK_FILTERS: readonly PaletteQuickFilterOption[] = [
  { id: 'all', labelKey: 'navigation.paletteFilterAll', defaultLabel: 'All', icon: Sparkles },
  { id: 'courses', labelKey: 'navigation.paletteFilterCourses', defaultLabel: 'Courses', icon: GraduationCap },
  { id: 'review', labelKey: 'navigation.paletteFilterPractice', defaultLabel: 'Review', icon: ListChecks },
  { id: 'materials', labelKey: 'navigation.paletteFilterMaterials', defaultLabel: 'Materials', icon: BookOpen },
  { id: 'wiki', labelKey: 'navigation.paletteFilterKnowledge', defaultLabel: 'Wiki', icon: NotebookPen },
  { id: 'mistakes', labelKey: 'navigation.paletteFilterMistakes', defaultLabel: 'Mistakes', icon: ClipboardList },
]

/**
 * ⌘K: one field that finds anything the sidebar holds — places, conversations,
 * learning, partners — and opens it. It reads the same sources as the sidebar
 * shelves (all client-cached), so opening it costs no extra round trip.
 */
export function CommandPalette({
  open,
  initialQuery = '',
  onClose,
  allowedSurfaces,
  sessions,
  onSelectSession,
  onNewChat,
  onNavigate,
}: {
  open: boolean
  initialQuery?: string
  onClose: () => void
  categories?: readonly { id: string; label: string; icon: LucideIcon; href: string }[]
  allowedSurfaces: string[] | null
  sessions: SessionSummary[]
  onSelectSession?: (sessionId: string, row?: SessionSummary) => void | Promise<void>
  onNewChat: () => void
  onNavigate?: (proceed: () => void) => void
}) {
  const { t, i18n } = useTranslation()
  const router = useRouter()
  const zh = i18n.language.startsWith('zh')
  const available = useCapabilityFilter()
  const { enabled: authEnabled } = useAuthStatus()
  const modules = useModules()
  const labsExtensions = useLabsExtensionsEnabled()
  const studyStyle = useStudyStyleMode()
  const hideGeekExtensions = isDesktopSingleUserMode(authEnabled)
  const { effectiveUiPreset } = useCognitiveProfile()
  const { sources } = useLearningIndex(open)
  const contextActions = useSyncExternalStore(
    subscribePaletteContextActions,
    getPaletteContextActions,
    getServerPaletteContextActions,
  )
  const desktopPopoutAvailable = useDesktopOsPopoutAvailable()
  const [query, setQuery] = useState(initialQuery)
  const [quickFilter, setQuickFilter] = useState<PaletteQuickFilterId>('all')
  const [filterStop, setFilterStop] = useState<PaletteQuickFilterId>('all')
  const [activeIndex, setActiveIndex] = useState(0)
  const [workspaces, setWorkspaces] = useState<ChatWorkspaceRegistration[]>([])
  const [deepHits, setDeepHits] = useState<{
    sessions: Array<{ session_id: string; title: string; snippet?: string }>
    reading: Array<{ material_id: string; title: string; section_title?: string; snippet: string; page?: number | null; href: string }>
    questions: Array<{ id: number; question: string; material_title?: string }>
  }>({ sessions: [], reading: [], questions: [] })
  const inputRef = useRef<HTMLInputElement>(null)
  const closeButtonRef = useRef<HTMLButtonElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const restoreFocus = useRef<HTMLElement | null>(null)

  // Load workspaces gently on palette open (cached, fails silently).
  useEffect(() => {
    if (!open) return
    let alive = true
    void Promise.resolve(listWorkspaces?.())
      .then((ws) => {
        if (alive && Array.isArray(ws)) {
          setWorkspaces(ws.filter((item) => !item.archived && item.status === 'ready'))
        }
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [open])

  // R73 P3-1: 200ms debounced full-content search across chats, PDF/video reading chunks & practice stems.
  useEffect(() => {
    if (!open) return
    const q = query.trim()
    if (q.length < 2) {
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      const safeJson = async <T,>(url: string, fallback: T): Promise<T> => {
        try {
          const res = await apiFetch(apiUrl(url), { signal: controller.signal })
          if (!res || !res.ok) return fallback
          return (await res.json()) as T
        } catch {
          return fallback
        }
      }
      const enc = encodeURIComponent(q)
      void Promise.all([
        safeJson<{ sessions?: Array<{ id?: string; session_id?: string; title?: string; snippet?: string }> }>(
          `/api/sessions/search?q=${enc}&limit=5`,
          {},
        ),
        safeJson<{ hits?: Array<{ material_id: string; title: string; section_title?: string; snippet: string; page?: number | null; href: string }> }>(
          `/api/reading/search?q=${enc}&limit=5`,
          {},
        ),
        safeJson<{ items?: Array<{ id: number; question?: string; material_title?: string }> }>(
          `/api/question-notebook/entries?search=${enc}&limit=5`,
          {},
        ),
      ]).then(([sessRes, readRes, qRes]) => {
        if (controller.signal.aborted) return
        setDeepHits({
          sessions: (sessRes.sessions ?? [])
            .map((s) => ({
              session_id: String(s.session_id || s.id || ''),
              title: String(s.title || ''),
              snippet: typeof s.snippet === 'string' ? s.snippet : undefined,
            }))
            .filter((s) => Boolean(s.session_id)),
          reading: readRes.hits ?? [],
          questions: (qRes.items ?? [])
            .filter((item) => Boolean(item.question))
            .map((item) => ({
              id: item.id,
              question: String(item.question || ''),
              material_title: item.material_title,
            })),
        })
      })
    }, 200)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [open, query])

  // The shell mounts the palette per opening, so query and selection start fresh.
  useEffect(() => {
    if (!open) return
    const previous =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    restoreFocus.current = previous
    requestAnimationFrame(() => inputRef.current?.focus())
    return () => {
      if (
        previous?.isConnected &&
        (document.activeElement === document.body ||
          document.activeElement === null ||
          Boolean(document.activeElement.closest('.dt-palette')))
      ) {
        previous.focus?.()
      }
    }
  }, [open])

  // Global Escape dismissal while open so Escape works reliably even inside
  // Settings or when focus moves outside the palette dialog.
  useEffect(() => {
    if (!open) return
    const onGlobalKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.keyCode === 229) return
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onGlobalKeyDown, true)
    return () => {
      window.removeEventListener('keydown', onGlobalKeyDown, true)
    }
  }, [open, onClose])

  const groups = useMemo<PaletteGroup[]>(() => {
    const runNav = (action: () => void) => (onNavigate ? onNavigate(action) : action())
    const go = (href: string) => () => runNav(() => navigateTask(href, router.push))
    const q = query.trim().toLocaleLowerCase()
    const visibleDomains = visibleStudioDomains({
      allowedSurfaces,
      isModuleAvailable: (route) => modules.available(route),
      studyStyle,
      labsExtensions,
      hideGeekExtensions,
      uiSurfacePreset: effectiveUiPreset,
      includeSurfaceFolded: true,
    })
    const seenPlaceHrefs = new Set<string>()
    const domainPlaces: PaletteItem[] = visibleDomains.flatMap((domain) =>
      domain.visibleEntries
        .filter((entry) => {
          if (seenPlaceHrefs.has(entry.href)) return false
          seenPlaceHrefs.add(entry.href)
          return true
        })
        .map((entry) => {
          const surfaceId = entry.href === '/learning/lab' ? 'math_lab' : null
          const isFoldedPro =
            surfaceId !== null &&
            isSurfaceVisible(surfaceId, {
              uiSurfacePreset: effectiveUiPreset,
            }) === 'folded'
          const baseDetail =
            entry.href === '/chat'
              ? t('navigation.paletteDetailHome', { defaultValue: 'Home' })
              : entry.href === '/learning/reading/materials'
                ? t('navigation.paletteDetailLibrary', { defaultValue: 'Library' })
                : entry.href === '/learning/mastery'
                  ? t('navigation.paletteDetailCourses', { defaultValue: 'Courses' })
                  : entry.href === '/learning/practice'
                    ? t('navigation.paletteDetailReview', { defaultValue: 'Review' })
                    : entry.href === '/learning/lab'
                      ? t('navigation.paletteDetailLab', { defaultValue: 'Lab' })
                      : entry.href === '/notebooks'
                        ? t('navigation.paletteDetailNotes', { defaultValue: 'Notes' })
                        : t(domain.labelKey)
          const label =
            entry.href === '/chat'
              ? t('b2b.nav.home', { defaultValue: 'Home' })
              : t(entry.labelKey)
          const aliasKeywords =
            entry.href === '/learning/lab'
              ? 'formula lab math visualization plot function derivative integral slider sympy pyodide stem 公式实验室 公式 可视化 互动实验室 函数 图像 滑块 导数 积分'
              : entry.href === '/chat'
                ? 'home chat 首页 聊天 对话 问答'
                : entry.href === '/learning/mastery'
                  ? 'courses mastery path 课程 精通之路 学习路径 知识图谱'
                  : entry.href === '/learning/practice'
                    ? 'review practice fsrs 复习 练习 刷题 错题'
                    : entry.href === '/learning/reading/materials'
                      ? 'library materials immersive reading pdf 资料库 资料 教材 沉浸式阅读 阅读'
                      : entry.href === '/notebooks'
                        ? 'notes notebooks wiki 笔记 笔记本 知识维基 收藏夹'
                        : undefined
          return {
            id: `domain:${entry.href}`,
            label,
            detail: isFoldedPro
              ? `${baseDetail} · ${t('cognitive.paletteProSuffix')}`
              : baseDetail,
            keywords: aliasKeywords,
            icon: glyph(entry.href === '/learning/lab' ? FlaskConical : DOMAIN_PALETTE_ICONS[domain.id]),
            run: go(entry.href),
          }
        }),
    )
    const resourcePlaces: PaletteItem[] = [
      { groups: DASHBOARD_GROUPS, detail: t('navigation.resources') },
      { groups: PERSONALIZATION_GROUPS, detail: t('navigation.personalization') },
    ].flatMap(({ groups: grpList, detail }) =>
      visibleGroups(grpList, available).flatMap((group) =>
        group.items
          .filter((row) => {
            if (seenPlaceHrefs.has(row.href)) return false
            // Keep Knowledge Bases, Personalization, and Memory searchable in ⌘K; gate extra spaces behind Labs when idle.
            if (!labsExtensions && !['/learning/reading/materials?view=packs', '/knowledge-bases', '/personalization', '/memory'].includes(row.href)) {
              return false
            }
            seenPlaceHrefs.add(row.href)
            return true
          })
          .map((row) => ({
            id: `resource:${row.key}`,
            label: zh ? row.title.zh : t(row.title.en),
            detail,
            icon: glyph(row.icon),
            run: go(row.href),
          })),
      ),
    )
    const canChat = allowedSurfaces === null || allowedSurfaces.includes('chat')
    const stemPlaces: PaletteItem[] =
      canChat && modules.available(MASTERY_HOME) && !seenPlaceHrefs.has(MASTERY_HOME)
        ? [
            {
              id: 'place:mastery-path',
              label: t('Mastery Path'),
              detail: t('navigation.paletteDetailCourses', { defaultValue: 'Courses' }),
              keywords: 'courses mastery path 课程 精通之路 学习路径 知识图谱',
              icon: glyph(GraduationCap),
              run: go(MASTERY_HOME),
            },
          ]
        : []
    const retiredPlaces: PaletteItem[] = [
      {
        href: '/notebooks?tab=cheatsheets',
        id: 'retired:outcomes',
        label: t('outputs.title'),
        detail: t('navigation.paletteDetailNotes', { defaultValue: 'Notes' }),
        keywords: 'outcomes 学习成果 导出',
        icon: glyph(ClipboardList),
      },
      {
        href: '/space',
        id: 'retired:space',
        label: t('studio.extensionsSpace'),
        detail: t('navigation.resources'),
        keywords: 'space 空间 扩展',
        icon: glyph(FolderKanban),
      },
    ]
      .filter((item) => !seenPlaceHrefs.has(item.href))
      .map((item) => {
        seenPlaceHrefs.add(item.href)
        return {
          id: item.id,
          label: item.label,
          detail: item.detail,
          keywords: item.keywords,
          icon: item.icon,
          run: go(item.href),
        }
      })
    const places: PaletteItem[] = [
      { id: 'new-chat', label: t('navigation.newChat'), icon: glyph(PenLine), run: onNewChat },
      ...domainPlaces,
      ...stemPlaces,
      ...resourcePlaces,
      ...retiredPlaces,
      { id: 'settings', label: t('Settings'), keywords: '设置 配置 模型 主题 网络', icon: glyph(Settings), run: go('/settings') },
      { id: 'help', label: t('How to use'), keywords: '帮助 使用指南 新手引导 说明 教程 help guide', icon: glyph(CircleHelp), run: go('/help') },
    ]
    const stemSubjectItems: PaletteItem[] =
      canChat && modules.available(MASTERY_HOME)
        ? STEM_ATLAS_SUBJECTS.map((subject) => {
            const band = STEM_GRADE_BANDS.find((b) => b.id === subject.gradeBand)
            const bandLabel = band
              ? t(band.labelKey, {
                  defaultValue: zh ? band.defaultLabelZh : band.defaultLabelEn,
                })
              : ''
            return {
              id: `stem-subject:${subject.subjectId}`,
              label: zh ? subject.nameZh : subject.nameEn,
              detail: bandLabel,
              keywords: `stem ${subject.nameZh} ${subject.nameEn} ${subject.previewZh} ${subject.previewEn} 十科 强化学习 精通`,
              icon: glyph(GraduationCap),
              run: go(`${LEARNING_HUB}/new?stemSubject=${encodeURIComponent(subject.subjectId)}#stem-atlas`),
            }
          })
        : []
    const scopedKey = (row: SessionSummary, id = row.session_id) =>
      JSON.stringify([sessionWorkspaceId(row), id])
    const conversations: PaletteItem[] = sessions
      .filter(
        session =>
          !session.preferences?.archived &&
          !session.preferences?.parent_session_id &&
          !isNoteSession(session)
      )
      .map(session => ({
        id: `session:${scopedKey(session)}`,
        label: session.title || t('New conversation'),
        icon: glyph(MessageCircle),
        run: () => void (onSelectSession ? onSelectSession(session.session_id, session) : go(`/chat/${session.session_id}`)()),
      }))
    // Little Tutor threads live under their parent conversation in the
    // sidebar, so without this group they are only discoverable from inside
    // that conversation. The palette is the one cross-conversation index.
    const parentsById = new Map(sessions.map(session => [scopedKey(session), session]))
    const sideChats: PaletteItem[] = sessions
      .filter(
        session =>
          !session.preferences?.archived &&
          Boolean(session.preferences?.parent_session_id) &&
          !isNoteSession(session)
      )
      .map(session => {
        const parent = parentsById.get(scopedKey(session, session.preferences?.parent_session_id ?? ''))
        return {
          id: `side-chat:${scopedKey(session)}`,
          label: session.title || t('Little Tutor'),
          detail: parent?.title || t('Little Tutor'),
          icon: glyph(MessagesSquare),
          run: () =>
            void (onSelectSession
              ? onSelectSession(session.session_id, session)
              : go(`/chat/${session.session_id}`)()),
        }
      })
    const normalizedSources = {
      books: Array.isArray(sources?.books) ? sources.books : [],
      mastery: Array.isArray(sources?.mastery) ? sources.mastery : [],
      reading: Array.isArray(sources?.reading) ? sources.reading : [],
      watching: Array.isArray(sources?.watching) ? sources.watching : [],
      practice: Array.isArray(sources?.practice) ? sources.practice : [],
    }
    const learning: PaletteItem[] = allLearningActivity(normalizedSources).map(item => {
      const surface = learningSurface(item.kind)
      return {
        id: `learning:${item.key}`,
        label: item.title,
        detail: t(surface.title),
        icon: glyph(surface.icon),
        run: go(item.href),
      }
    })
    const actions: PaletteItem[] = [
      ...contextActions
        .filter((action) => !PRUNED_CHAT_CONTEXT_ACTION_IDS.has(action.id))
        .map((action) => ({
          id: action.id,
          label: action.label,
          detail: action.detail,
          keywords: action.keywords,
          icon: glyph(Sparkles),
          run: action.run,
        })),
      ...buildStudioActions({
        t,
        navigate: (href) => runNav(() => navigateTask(href, router.push)),
        allowedSurfaces,
        labsExtensions,
        studyStyle,
      }).map((action) => ({
        id: action.id,
        label: action.label,
        detail: action.detail,
        keywords: action.keywords,
        icon: glyph(ACTION_ICONS[action.kind]),
        run: action.run,
      })),
    ]
    const workspaceItems: PaletteItem[] = workspaces.map((ws) => ({
      id: `workspace:${ws.workspace_id}`,
      label: ws.display_name,
      detail: t('Switch workspace'),
      keywords: 'workspace 空间 切换 学科',
      icon: glyph(FolderKanban),
      run: () => runNav(() => void selectWorkspace(ws.workspace_id, '/chat')),
    }))
    const desktopWindowItems: PaletteItem[] = desktopPopoutAvailable
      ? [
          {
            id: 'desktop-os:popout-open-current',
            label: t('desktopOs.popoutOpenCurrent'),
            keywords: 'popout window secondary screen split open 副屏 窗口 弹出 分屏 当前学习页',
            icon: glyph(ExternalLink),
            run: () => {
              const currentPath =
                typeof window !== 'undefined'
                  ? `${window.location.pathname}${window.location.search}${window.location.hash}`
                  : '/chat'
              void getLucernDesktopBridge()?.openPopout?.(currentPath)
            },
          },
          {
            id: 'desktop-os:popout-focus',
            label: t('desktopOs.popoutFocus'),
            keywords: 'focus popout window secondary screen 聚焦 副屏 窗口 切换',
            icon: glyph(AppWindow),
            run: () => {
              void getLucernDesktopBridge()?.focusPopout?.()
            },
          },
          {
            id: 'desktop-os:popout-merge-all',
            label: t('desktopOs.popoutMergeAll'),
            keywords: 'merge combine close popout windows 合并 所有 副屏 窗口 归并',
            icon: glyph(Minimize2),
            run: () => {
              void getLucernDesktopBridge()?.mergePopouts?.()
            },
          },
        ]
      : []
    const deepContentItems: PaletteItem[] = q.length >= 2
      ? [
          ...deepHits.reading.map((hit) => ({
            id: `deep-reading:${hit.material_id}:${hit.page ?? 0}`,
            label: hit.title,
            detail: hit.page ? `p.${hit.page} · ${hit.snippet}` : hit.snippet,
            icon: glyph(BookOpen),
            run: go(hit.href),
          })),
          ...deepHits.questions.map((item) => ({
            id: `deep-question:${item.id}`,
            label: item.question,
            detail: item.material_title || t('Practice'),
            icon: glyph(ClipboardList),
            run: go(`/learning/practice?search=${encodeURIComponent(q)}`),
          })),
          ...deepHits.sessions
            .filter((hit) => !conversations.some((c) => c.id === `session:${hit.session_id}` && includes(c.label, q)))
            .map((hit) => ({
              id: `deep-session:${hit.session_id}`,
              label: hit.title || t('New conversation'),
              detail: hit.snippet || t('Chat content match'),
              icon: glyph(MessageCircle),
              run: () =>
                void (onSelectSession
                  ? onSelectSession(hit.session_id)
                  : go(`/chat/${hit.session_id}`)()),
            })),
        ]
      : []
    const quickFilterMatch = (item: PaletteItem, filter: PaletteQuickFilterId): boolean => {
      if (filter === 'all') return true
      const id = item.id
      const text = `${item.id} ${item.label} ${item.detail ?? ''} ${item.keywords ?? ''}`.toLocaleLowerCase()
      if (filter === 'courses') {
        return (
          id.startsWith('stem-subject:') ||
          id === 'place:mastery-path' ||
          id === 'place:stem-atlas' ||
          id === `domain:${MASTERY_HOME}` ||
          id === 'studio-open-stem-atlas' ||
          id.startsWith('learning:topic:')
        )
      }
      if (filter === 'review') {
        return (
          id === 'domain:/learning/practice' ||
          id === 'studio-open-practice' ||
          id.startsWith('learning:practice:') ||
          id.startsWith('deep-question:') ||
          text.includes('practice') ||
          text.includes('review') ||
          text.includes('复习') ||
          text.includes('练习')
        )
      }
      if (filter === 'materials') {
        return (
          id === 'domain:/learning/reading/materials' ||
          id === 'resource:/knowledge-bases' ||
          id.startsWith('learning:book:') ||
          id.startsWith('learning:reading:') ||
          id.startsWith('deep-reading:') ||
          text.includes('material') ||
          text.includes('reading') ||
          text.includes('教材') ||
          text.includes('资料') ||
          text.includes('阅读')
        )
      }
      if (filter === 'wiki') {
        return (
          id === 'domain:/notebooks' ||
          id === 'studio-new-notebook' ||
          id === 'retired:co-writer' ||
          text.includes('wiki') ||
          text.includes('notebook') ||
          text.includes('维基') ||
          text.includes('笔记')
        )
      }
      if (filter === 'mistakes') {
        return (
          id === 'studio-open-practice' ||
          id === 'domain:/learning/practice' ||
          id.startsWith('deep-question:') ||
          text.includes('mistake') ||
          text.includes('错题')
        )
      }
      return true
    }

    const pick = (items: PaletteItem[], idle: number) => {
      const scoped = quickFilter === 'all' ? items : items.filter((item) => quickFilterMatch(item, quickFilter))
      if (q) {
        return scoped
          .filter((item) =>
            includes(`${item.label} ${item.detail ?? ''} ${item.keywords ?? ''}`, q),
          )
          .slice(0, 6)
      }
      return quickFilter === 'all' ? scoped.slice(0, idle) : scoped.slice(0, Math.max(idle, 8))
    }

    const quickFilterJumpGroups: PaletteGroup[] = []
    if (quickFilter === 'wiki') {
      quickFilterJumpGroups.push({
        title: t('navigation.paletteFilterKnowledge', { defaultValue: 'Wiki' }),
        items: [
          {
            id: 'quick-filter:wiki',
            label: t('navigation.paletteJumpWiki', { defaultValue: 'Open Knowledge Wiki' }),
            detail: t('navigation.paletteDetailNotes', { defaultValue: 'Notes' }),
            icon: glyph(NotebookPen),
            run: go('/notebooks?tab=wiki'),
          },
        ],
      })
    } else if (quickFilter === 'mistakes') {
      quickFilterJumpGroups.push({
        title: t('navigation.paletteFilterMistakes', { defaultValue: 'Mistakes' }),
        items: [
          {
            id: 'quick-filter:mistakes',
            label: t('navigation.paletteJumpMistakes', { defaultValue: 'Open Mistake Notebook' }),
            detail: t('navigation.paletteDetailReview', { defaultValue: 'Review' }),
            icon: glyph(ClipboardList),
            run: go('/learning/practice?tab=mistakes'),
          },
        ],
      })
    }

    const baseGroups: PaletteGroup[] = [
      ...quickFilterJumpGroups,
      { title: t('Content matches'), items: deepContentItems.slice(0, 8) },
      { title: t('desktopOs.windowGroupTitle'), items: pick(desktopWindowItems, 3) },
      { title: t('Actions'), items: pick(actions, q ? 8 : 5) },
      { title: t('navigation.jumpTo'), items: pick(places, 1 + domainPlaces.length + stemPlaces.length + 1) },
      {
        title: t('pedagogy.stem.catalogTitle', {
          defaultValue: '10-Subject STEM Mastery',
        }),
        items: pick(stemSubjectItems, q || quickFilter === 'courses' ? 10 : 0),
      },
      { title: t('Workspaces'), items: pick(workspaceItems, q ? 4 : 0) },
      { title: t('Conversations'), items: pick(conversations, quickFilter === 'all' ? 5 : 0) },
      { title: t('Little Tutor'), items: pick(sideChats, quickFilter === 'all' ? (q ? 6 : 3) : 0) },
      { title: t('navigation.learning'), items: pick(learning, q || quickFilter !== 'all' ? 6 : 0) },
    ]
    return baseGroups.filter(group => group.items.length > 0)
  }, [query, quickFilter, allowedSurfaces, available, effectiveUiPreset, hideGeekExtensions, labsExtensions, modules, studyStyle, zh, sessions, sources, workspaces, deepHits, contextActions, desktopPopoutAvailable, onNavigate, onSelectSession, onNewChat, router.push, t])

  const flat = groups.flatMap(group => group.items)
  const current = Math.min(activeIndex, Math.max(0, flat.length - 1))

  useEffect(() => {
    const el = listRef.current?.querySelector(`[data-index="${current}"]`) as
      | (Element & { scrollIntoView?: (arg?: ScrollIntoViewOptions) => void })
      | null
    el?.scrollIntoView?.({ block: 'nearest' })
  }, [current])

  const [prevPaletteOpen, setPrevPaletteOpen] = useState(open)
  const [paletteExiting, setPaletteExiting] = useState(false)

  if (open !== prevPaletteOpen) {
    setPrevPaletteOpen(open)
    if (open) {
      setPaletteExiting(false)
      setQuery(initialQuery)
      setQuickFilter('all')
      setFilterStop('all')
      setActiveIndex(0)
      setDeepHits({ sessions: [], reading: [], questions: [] })
    } else {
      const reduced =
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches
      if (!reduced) {
        setPaletteExiting(true)
      }
    }
  }

  useEffect(() => {
    if (!paletteExiting) return
    const timer = window.setTimeout(() => setPaletteExiting(false), 100)
    return () => window.clearTimeout(timer)
  }, [paletteExiting])

  const paletteClosing = !open && paletteExiting

  if ((!open && !paletteExiting) || typeof document === 'undefined') return null

  const run = (item: PaletteItem | undefined) => {
    if (!item) return
    onClose()
    item.run()
  }
  let index = -1
  const showQuickFilters = !query.trim() || !flat.length

  const renderQuickFilterPills = () => (
    <div
      data-testid="palette-quick-filters"
      role="toolbar"
      onKeyDown={event => {
        if (event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey) return
        const buttons = Array.from(event.currentTarget.querySelectorAll('button'))
        const index = buttons.findIndex(button => button === event.target)
        if (index < 0) return
        let next: number
        switch (event.key) {
          case 'ArrowRight': next = (index + 1) % buttons.length; break
          case 'ArrowLeft': next = (index + buttons.length - 1) % buttons.length; break
          case 'Home': next = 0; break
          case 'End': next = buttons.length - 1; break
          default: return
        }
        event.preventDefault()
        event.stopPropagation()
        buttons[next]?.focus()
      }}
      aria-label={t('navigation.learningFilter', { defaultValue: 'Quick filters' })}
      className="flex flex-wrap items-center gap-1.5 border-b border-[var(--border)] bg-[var(--background)] px-2.5 py-2"
    >
      {PALETTE_QUICK_FILTERS.map((pill) => {
        const Icon = pill.icon
        const active = quickFilter === pill.id
        return (
          <button
            key={pill.id}
            type="button"
            data-testid={`palette-filter-${pill.id}`}
            aria-pressed={active}
            tabIndex={filterStop === pill.id ? 0 : -1}
            onFocus={() => setFilterStop(pill.id)}
            onClick={() => {
              const next = active && !query.trim() ? 'all' : pill.id
              setQuery('')
              setQuickFilter(next)
              setFilterStop(next)
              setActiveIndex(0)
              inputRef.current?.focus()
            }}
            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12.5px] font-medium transition-colors ${
              active
                ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]'
                : 'border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]'
            }`}
          >
            <Icon size={14} strokeWidth={1.7} className="shrink-0" aria-hidden="true" />
            <span>{t(pill.labelKey, { defaultValue: pill.defaultLabel })}</span>
          </button>
        )
      })}
    </div>
  )

  return createPortal(
    <div
      className="dt-palette-backdrop"
      data-state={paletteClosing ? 'closing' : 'open'}
      aria-hidden={paletteClosing || undefined}
      onPointerDown={paletteClosing ? undefined : event => event.target === event.currentTarget && onClose()}
    >
      <div
        role={paletteClosing ? undefined : 'dialog'}
        aria-modal={paletteClosing ? undefined : 'true'}
        aria-label={paletteClosing ? undefined : t('navigation.searchEverything')}
        data-state={paletteClosing ? 'closing' : 'open'}
        className="dt-palette"
        onKeyDown={event => {
          if (event.nativeEvent.isComposing || event.keyCode === 229) return
          if (event.key === 'Tab') {
            if (event.shiftKey && event.target === inputRef.current) {
              event.preventDefault()
              closeButtonRef.current?.focus()
            } else if (!event.shiftKey && event.target === closeButtonRef.current) {
              event.preventDefault()
              inputRef.current?.focus()
            }
          }
          if (event.key === 'Escape') {
            event.preventDefault()
            event.stopPropagation()
            onClose()
          }
        }}
      >
        <div className="dt-palette-field">
          <Search size={17} strokeWidth={1.7} className="shrink-0 opacity-50" />
          <input
            aria-label={t('navigation.searchEverything')}
            ref={inputRef}
            value={query}
            role="combobox"
            aria-expanded
            aria-controls="dt-palette-results"
            aria-activedescendant={flat[current] ? `dt-palette-${current}` : undefined}
            placeholder={t('navigation.searchEverything')}
            onChange={event => {
              setQuery(event.target.value)
              setActiveIndex(0)
            }}
            onKeyDown={event => {
              if (event.nativeEvent.isComposing || event.keyCode === 229) return
              if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault()
                const step = event.key === 'ArrowDown' ? 1 : -1
                setActiveIndex((current + step + flat.length) % Math.max(1, flat.length))
              } else if (event.key === 'Enter') {
                event.preventDefault()
                run(flat[current])
              } else if (event.key === 'Escape') {
                event.preventDefault()
                event.stopPropagation()
                onClose()
              }
            }}
          />
        </div>
        {showQuickFilters && renderQuickFilterPills()}
        {/* The combobox owns result navigation via aria-activedescendant. */}
        <div ref={listRef} id="dt-palette-results" role="listbox" tabIndex={-1} className="dt-palette-results">
          {groups.map(group => (
            <div key={group.title} role="group" aria-label={group.title}>
              <div className="dt-palette-group">{group.title}</div>
              {group.items.map(item => {
                index += 1
                const position = index
                return (
                  <div
                    key={item.id}
                    id={`dt-palette-${position}`}
                    data-index={position}
                    role="option"
                    aria-selected={position === current}
                    onPointerMove={() => position !== current && setActiveIndex(position)}
                    onClick={() => run(item)}
                    className="dt-palette-item"
                  >
                    <span className="dt-palette-icon">{item.icon}</span>
                    <span className="min-w-0 flex-1 truncate">
                      <InlineMathText text={item.label} inlineDisplayMath />
                    </span>
                    {item.detail && (
                      <span className="dt-palette-detail">
                        <InlineMathText text={item.detail} inlineDisplayMath />
                      </span>
                    )}
                    {position === current && <CornerDownLeft size={14} strokeWidth={1.8} className="shrink-0 opacity-50" />}
                  </div>
                )
              })}
            </div>
          ))}
          {!flat.length && <p className="dt-palette-empty">{t('navigation.noResults')}</p>}
        </div>
        <div className="dt-palette-hints">
          <span aria-hidden><kbd>↑</kbd><kbd>↓</kbd> {t('navigation.paletteSelect')}</span>
          <span aria-hidden><kbd>↵</kbd> {t('navigation.paletteOpen')}</span>
          <button ref={closeButtonRef} type="button" onClick={onClose}>
            <kbd aria-hidden>{t('esc')}</kbd> {t('navigation.paletteClose')}
          </button>
        </div>
      </div>
    </div>,
    document.body
  )
}
