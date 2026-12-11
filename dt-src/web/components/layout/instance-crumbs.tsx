'use client'

import { useCallback, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { InstanceCrumb, type CrumbItem } from '@/components/layout/LocationCrumbs'
import { PageBarSlot, usePageBarOffers } from '@/components/layout/PageChrome'
import { learningLibrary } from '@/lib/learning-library'
import { fetchMasteryTopicIndex } from '@/lib/learning-api'
import { fetchReadingCollectionIndex } from '@/lib/reading-workspace-api'
import { listKnowledgeBases } from '@/features/knowledge/api/catalog'
import { knowledgeBaseRoute } from '@/lib/resource-routes'
import {
  MASTERY_HOME,
  READING_HOME,
  masteryTopicRoute,
  readingFolderRoute,
} from '@/lib/learning-routes'
import { scopedUrl } from '@/lib/workspace-scope'

/**
 * The instance crumb of each kind of record, handed up into the page bar:
 * 「feature / this one」, opening onto the others of its kind. Each lists
 * what the feature's own page lists, so the two never disagree.
 */

type CrumbProps = {
  id: string
  label: ReactNode
  onRename?: () => void
  /** Render the crumb itself, for a page composing a longer path in its slot. */
  bare?: boolean
}

function BarCrumb({ bare, children }: { bare: boolean | undefined; children: ReactNode }) {
  const barOffersInstance = usePageBarOffers('instance')
  if (bare) return <>{children}</>
  if (!barOffersInstance) return null
  return <PageBarSlot name="instance">{children}</PageBarSlot>
}

function inBar(bare: boolean | undefined, crumb: ReactNode) {
  return <BarCrumb bare={bare}>{crumb}</BarCrumb>
}

export function ReadingFolderCrumb({ id, label, onRename, bare }: CrumbProps) {
  const { t } = useTranslation()
  const load = useCallback(
    async (): Promise<CrumbItem[]> =>
      (await fetchReadingCollectionIndex()).map(collection => ({
        id: collection.workspace_id,
        label: collection.title || t('Untitled collection'),
        href: readingFolderRoute(collection.workspace_id),
      })),
    [t]
  )
  return inBar(
    bare,
    <InstanceCrumb
      label={label}
      menuLabel={t('Collections')}
      currentId={id}
      load={load}
      onRename={onRename}
      all={{ label: t('All collections'), href: READING_HOME }}
    />
  )
}

export function MasteryPathCrumb({ id, label, onRename, bare }: CrumbProps) {
  const { t } = useTranslation()
  const load = useCallback(
    async (): Promise<CrumbItem[]> =>
      (await fetchMasteryTopicIndex()).map(topic => ({
        id: topic.path_id,
        label: `${topic.emoji ? `${topic.emoji} ` : ''}${topic.name || topic.path_id}`,
        href:
          topic.content_workspace_id !== undefined
            ? scopedUrl(masteryTopicRoute(topic.path_id, ''), topic.content_workspace_id)
            : masteryTopicRoute(topic.path_id),
      })),
    []
  )
  return inBar(
    bare,
    <InstanceCrumb
      label={label}
      menuLabel={t('Mastery Path')}
      currentId={id}
      load={load}
      onRename={onRename}
      all={{ label: t('All paths'), href: MASTERY_HOME }}
    />
  )
}

export function KnowledgeBaseCrumb({ id, label, bare }: CrumbProps) {
  const { t } = useTranslation()
  const load = useCallback(
    async (): Promise<CrumbItem[]> =>
      (await listKnowledgeBases())
        .filter(kb => kb.metadata?.type !== 'subagent')
        .map(kb => ({ id: kb.name, label: kb.name, href: knowledgeBaseRoute(kb.name) })),
    []
  )
  return inBar(
    bare,
    <InstanceCrumb
      label={label}
      menuLabel={t('materialsLibrary.title')}
      currentId={id}
      load={load}
      all={{ label: t('materialsLibrary.title'), href: knowledgeBaseRoute() }}
    />
  )
}
