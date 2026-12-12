'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { ExternalLink } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  examPaperPageCount,
  hasExamPage,
  openExamEvidenceInReader,
  type ExamEvidencePdfAnchor,
  type ExamUserEvidenceItem,
} from '@/features/exam-heatmap/transport/exam-heatmap-api'

type Evidence = Pick<ExamUserEvidenceItem, 'pdf_anchor' | 'source_doc_id' | 'page_1based'>

function validSource(item: Evidence) {
  return (
    hasExamPage(item.pdf_anchor) &&
    item.source_doc_id === item.pdf_anchor.material_id &&
    item.page_1based === item.pdf_anchor.page_1based
  )
}

function paperKey(anchor: ExamEvidencePdfAnchor) {
  return JSON.stringify([anchor.content_workspace_id, anchor.material_id])
}

// Resolve each document once per open view, before enabling either reader entry point.
export function useExamPages(items: Evidence[] | undefined) {
  const [result, setResult] = useState<{
    items: Evidence[]
    pages: Map<string, number>
  } | null>(null)

  useEffect(() => {
    if (!items?.length) return
    const controller = new AbortController()
    const papers = new Map<string, ExamEvidencePdfAnchor>()
    for (const item of items) {
      if (validSource(item)) papers.set(paperKey(item.pdf_anchor), item.pdf_anchor)
    }
    for (const [key, anchor] of papers) {
      void examPaperPageCount(anchor, controller.signal)
        .catch(() => 0)
        .then(count => {
          if (controller.signal.aborted) return
          setResult(old => ({
            items,
            pages: new Map(old?.items === items ? old.pages : []).set(key, count),
          }))
        })
    }
    return () => controller.abort()
  }, [items])

  return result && result.items === items ? result.pages : null
}

export function ExamPageLink({
  item,
  pages,
  onJump,
  testId,
}: {
  item: Evidence
  pages: Map<string, number> | null
  onJump?: (anchor: ExamEvidencePdfAnchor) => void
  testId: string
}) {
  const { t } = useTranslation()
  const router = useRouter()
  const anchor = item.pdf_anchor
  const count = validSource(item) ? pages?.get(paperKey(anchor)) : 0
  if (count === undefined) return <span>{t('examHeatmap.evidence.checking')}</span>
  if (!count || item.page_1based > count) {
    return <span role="status">{t('examHeatmap.evidence.unavailable')}</span>
  }
  return (
    <button
      type="button"
      data-testid={testId}
      onClick={() => {
        if (onJump) onJump(anchor)
        else openExamEvidenceInReader(anchor, href => router.push(href))
      }}
      className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
    >
      <ExternalLink size={12} aria-hidden="true" />
      <span>{t('examHeatmap.evidence.open', { page: item.page_1based })}</span>
    </button>
  )
}
