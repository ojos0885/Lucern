import {
  BookText,
  FileOutput,
  FlaskConical,
  LayoutGrid,
  Library,
  MessageCircle,
  PlaySquare,
  Plus,
  type LucideIcon,
} from 'lucide-react'
import {
  HomeShelfIcon,
  LearningShelfIcon,
  PersonalizationShelfIcon,
  ResourcesShelfIcon,
} from './ShelfIcons'
import {
  DASHBOARD_GROUPS,
  PERSONALIZATION_GROUPS,
  visibleGroups,
  type DashboardGroup,
} from '@/components/space/dashboard-meta'
import { LEARNING_SURFACES } from '@/components/learning/surfaces'
import { categoryForPath } from '@/lib/navigation'
import { navVisibleUnderPolicy } from './nav-entries'
import type { UiSurfacePreset } from '@/features/pedagogy/model/types'

export interface PageEntry {
  href: string
  label: string
  icon: LucideIcon
  /** Account-level: the same in every workspace, so no workspace is shown. */
  account?: boolean
}

export interface PageSection {
  id: 'home' | 'learning' | 'resources' | 'partners' | 'personalization'
  label: string
  icon: LucideIcon
  /** Everything in it travels with the account rather than the workspace. */
  account?: boolean
  pages: PageEntry[]
}

/**
 * The sidebar's shelves as one page tree — the same entries, policy and
 * capability gates the shelves apply — so the page bar and the sidebar can
 * never disagree about where a page lives or what sits beside it.
 *
 * The first three shelves hold the workspace's content; partners and
 * personalization are the account's and look the same in every workspace.
 */
export function pageSections({
  t,
  zh,
  allowedSurfaces,
  isAvailable,
  labsExtensions: rawLabsExtensions,
  studyStyle: _studyStyle = 'partner',
  hideGeekExtensions = false,
  uiSurfacePreset: _uiSurfacePreset,
  includeSurfaceFolded: _includeSurfaceFolded,
}: {
  t: (key: string) => string
  zh: boolean
  allowedSurfaces: readonly string[] | null
  isAvailable: ((name: string) => boolean) | null
  labsExtensions?: boolean
  studyStyle?: 'pure' | 'partner'
  hideGeekExtensions?: boolean
  uiSurfacePreset?: UiSurfacePreset | null
  includeSurfaceFolded?: boolean
}): PageSection[] {
  const labsExtensions = rawLabsExtensions ?? true
  const surfaceAllowed = (kind: string) =>
    !allowedSurfaces || allowedSurfaces.includes(kind === 'mastery' || kind === 'practice' ? 'chat' : kind)
  const shelf = (groups: DashboardGroup[]) =>
    visibleGroups(groups, isAvailable).flatMap(group =>
      group.items.map(item => ({ href: item.href, label: zh ? item.title.zh : t(item.title.en), icon: item.icon }))
    )
  const sections: PageSection[] = [
    {
      id: 'home',
      label: t('navigation.home'),
      icon: HomeShelfIcon,
      pages: [
        { href: '/chat', label: t('Chat'), icon: MessageCircle },
      ].filter(page => navVisibleUnderPolicy(page.href, allowedSurfaces)),
    },
    {
      id: 'learning',
      label: t('navigation.learning'),
      icon: LearningShelfIcon,
      pages: [
        ...(labsExtensions
          ? [
              { href: '/learning/new', label: t('navigation.createLearning'), icon: Plus },
              { href: '/learning', label: t('navigation.allLearning'), icon: LayoutGrid },
            ]
          : []),
        ...LEARNING_SURFACES.filter(surface => surfaceAllowed(surface.kind)).map(surface => ({
          href: surface.href,
          label: t(surface.title),
          icon: surface.icon,
        })),
        ...(surfaceAllowed('reading')
          ? [
              { href: '/learning/reading/materials', label: t('Materials'), icon: BookText },
              ...(labsExtensions
                ? [{ href: '/learning/reading/materials?view=video', label: t('Video learning'), icon: PlaySquare }]
                : []),
            ]
          : []),
        ...(surfaceAllowed('practice') && labsExtensions && (!isAvailable || isAvailable('/learning/lab'))
          ? [{ href: '/learning/lab', label: t('studio.learningLab'), icon: FlaskConical }]
          : []),
        ...(surfaceAllowed('practice') && labsExtensions
          ? [{ href: '/notebooks?tab=cheatsheets', label: t('outputs.title'), icon: FileOutput }]
          : []),
        ...(surfaceAllowed('mastery') && labsExtensions
          ? [{ href: '/learning/mastery?view=courses', label: t('Courses'), icon: Library }]
          : []),
      ],
    },
    {
      id: 'resources',
      label: t('navigation.resources'),
      icon: ResourcesShelfIcon,
      pages: [
        ...(!hideGeekExtensions && labsExtensions
          ? [{ href: '/space', label: t('navigation.allResources'), icon: ResourcesShelfIcon }]
          : []),
        { href: '/notebooks', label: t('Notebooks'), icon: BookText },
        ...(labsExtensions ? shelf(DASHBOARD_GROUPS) : shelf(DASHBOARD_GROUPS).filter(p => p.href.startsWith('/learning/reading/materials'))),
      ],
    },
    {
      id: 'personalization',
      label: t('navigation.personalization'),
      icon: PersonalizationShelfIcon,
      account: true,
      pages: [
        ...(labsExtensions
          ? [
              { href: '/personalization', label: t('navigation.allPersonalization'), icon: PersonalizationShelfIcon },
              ...shelf(PERSONALIZATION_GROUPS),
            ]
          : []),
      ],
    },
  ]
  return sections.map(section =>
    section.account ? { ...section, pages: section.pages.map(page => ({ ...page, account: true })) } : section
  )
}

/**
 * Views whose working toolbar carries the location itself — the reader's
 * bar sits over the document column only, the notebook's over the page —
 * so they draw the same crumbs there (see `useShelfFeature`) instead of
 * under a second bar.
 */
const OWN_HEADER = [
  /^\/learning\/reading\/(?!folders\/|materials$)[^/]+/,
  /^\/learning\/watching\//,
  /^\/learning\/video-browser(\/|$)/,
]

/**
 * The section and page a pathname belongs to: the feature page itself, or
 * the feature page a detail view (a conversation, a book, a path, a folder,
 * a partner) lives under.
 */
export function locatePage(pathname: string, sections: PageSection[]) {
  for (const section of sections) {
    const page = section.pages.find(entry => entry.href === pathname)
    if (page) return { section, page }
  }
  if (pathname === '/space/journal') {
    const resources = sections.find(section => section.id === 'resources')
    const page = resources?.pages.find(entry => entry.href === '/notebooks?tab=journal')
    if (resources && page) return { section: resources, page }
  }
  return OWN_HEADER.some(pattern => pattern.test(pathname)) ? null : ownerOf(pathname, sections)
}

/** The feature page a detail path lives under, by longest prefix. */
function ownerOf(pathname: string, sections: PageSection[], workspaceOnly = false) {
  let owner: { section: PageSection; page: PageEntry } | null = null
  for (const section of sections) {
    if (workspaceOnly && section.account) continue
    for (const page of section.pages) {
      if (pathname.startsWith(`${page.href}/`) && page.href.length > (owner?.page.href.length ?? 0))
        owner = { section, page }
    }
  }
  return owner
}

const EVERY_PAGE = pageSections({ t: key => key, zh: false, allowedSurfaces: null, isAvailable: () => true })

/**
 * Where a workspace switch lands: the same page, or the index page the
 * detail view lives under — the record itself belongs to the old workspace.
 */
export function switchDestination(pathname: string): string {
  // The account's own pages are the same on both sides of a switch.
  if (['partners', 'personalization'].includes(categoryForPath(pathname))) return pathname
  if (EVERY_PAGE.some(section => section.pages.some(page => page.href === pathname))) return pathname
  const owner = ownerOf(pathname, EVERY_PAGE, true)
  if (owner) return owner.page.href
  const section = pathname.split('/')[1]
  return section ? `/${section}` : '/chat'
}
