import { LEARNING_HUB, MASTERY_HOME, PRACTICE_HOME, READING_MATERIALS } from '@/lib/learning-routes'
import {
  BookOpen,
  FlaskConical,
  GraduationCap,
  House,
  NotebookPen,
  RotateCcw,
  Settings,
  CircleHelp,
  type LucideIcon,
} from 'lucide-react'

import type { Capability } from '@/lib/capability-routes'
import type { StudioDomainId } from '@/lib/studio-domains'

export interface NavEntry {
  href: string
  label: string
  fullLabel?: string
  labelKey: string
  ariaLabelKey?: string
  icon: LucideIcon
  domain?: StudioDomainId
  testId?: string
  dueBadgeAnchor?: boolean
  tooltipKey?: string
  defaultCollapsed?: boolean
  /** Model capability this feature needs; locked when the user lacks it. */
  requires?: Capability
  /**
   * Learning-account surfaces that may see this entry. Absent means the
   * entry is hidden whenever a learning policy is in effect (#1222).
   */
  surfaces?: readonly string[]
}

/**
 * Single source of truth for the 6 primary workspace navigation entries:
 *   1. Home (/chat)
 *   2. Courses (/learning/mastery)
 *   3. Review (/learning/practice)
 *   4. Library (/learning/reading/materials)
 *   5. Lab (/learning/lab)
 *   6. Notes (/notebooks)
 */
export const PRIMARY_NAV: NavEntry[] = [
  {
    href: '/chat',
    label: 'Home',
    fullLabel: 'Home',
    labelKey: 'b2b.nav.home',
    ariaLabelKey: 'Home',
    icon: House,
    domain: 'reading',
    tooltipKey: 'Home tooltip',
    requires: 'llm',
    surfaces: ['chat'],
  },
  {
    href: MASTERY_HOME,
    label: 'Courses',
    fullLabel: 'My Courses',
    labelKey: 'b2b.nav.courses',
    ariaLabelKey: 'Mastery Path',
    icon: GraduationCap,
    domain: 'practice',
    testId: 'sidebar-rail-mastery-link',
    tooltipKey: 'One tutor, your own way to learn.',
    surfaces: ['reading', 'chat', 'books'],
  },
  {
    href: PRACTICE_HOME,
    label: 'Review',
    fullLabel: "Today's Review",
    labelKey: 'b2b.nav.review',
    ariaLabelKey: 'Practice',
    icon: RotateCcw,
    domain: 'practice',
    dueBadgeAnchor: true,
    surfaces: ['chat'],
  },
  {
    href: READING_MATERIALS,
    label: 'Library',
    fullLabel: 'Library',
    labelKey: 'b2b.nav.library',
    ariaLabelKey: 'Immersive Reading',
    icon: BookOpen,
    domain: 'reading',
    surfaces: ['reading'],
  },
  {
    href: `${LEARNING_HUB}/lab`,
    label: 'Lab',
    fullLabel: 'Interactive Lab',
    labelKey: 'b2b.nav.lab',
    ariaLabelKey: 'studio.learningLab',
    icon: FlaskConical,
    domain: 'practice',
    surfaces: ['chat'],
  },
  {
    href: '/notebooks',
    label: 'Notes',
    fullLabel: 'Notebooks & Cheatsheets',
    labelKey: 'b2b.nav.notebooks',
    ariaLabelKey: 'Notebooks',
    icon: NotebookPen,
    domain: 'knowledge',
    surfaces: ['reading', 'chat'],
  },
]

export const SECONDARY_NAV: NavEntry[] = [
  { href: '/settings', label: 'Settings', labelKey: 'b2b.nav.settings', icon: Settings },
  { href: '/help', label: 'How to use', labelKey: 'b2b.nav.help', icon: CircleHelp },
]

export const DEFAULT_COLLAPSED_NAV = PRIMARY_NAV.filter(entry => entry.defaultCollapsed).map(
  entry => entry.href
)

export const PRIMARY_NAV_HREFS = PRIMARY_NAV.map(entry => entry.href)

export const NAV_BY_HREF = new Map(
  [...PRIMARY_NAV, ...SECONDARY_NAV].map(entry => [entry.href, entry])
)

export function isNavActive(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(`${href}/`)
}

/**
 * A learning policy hides every feature the account cannot call. Settings
 * stays, because the redacted page (theme, language) is still theirs.
 * ``allowedSurfaces === null`` means no policy: the full sidebar.
 */
export function navVisibleUnderPolicy(
  href: string,
  allowedSurfaces: readonly string[] | null,
): boolean {
  if (allowedSurfaces === null) return true
  if (href === '/settings' || href === '/help') return true
  const surfaces = NAV_BY_HREF.get(href)?.surfaces
  if (!surfaces?.length) return false
  return surfaces.some(surface => allowedSurfaces.includes(surface))
}
