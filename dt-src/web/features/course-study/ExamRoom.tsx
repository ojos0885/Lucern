'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import dynamic from 'next/dynamic'
import { ArrowLeft, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { Scope, StudyView } from './api'
import { studyError } from './core'
import { listPapers, original, previewPaper, type Count, type Index, type Paper } from './papers'
import PaperShelf, { type PickOrigin } from './PaperShelf'
import PartSource from './PartSource'
import type { Target } from './attempts'
import PracticeLauncher from './PracticeLauncher'
import ReviewStrip from './ReviewStrip'
import type { ProgressFeed } from './useProgress'

const PaperReview = dynamic(() => import('./PaperReview'), { ssr: false })

type OpenReview = { paper: Paper; target?: string }
type Props = {
  scope: Scope
  view: StudyView
  progress: ProgressFeed
  onManage: () => void
  onBusy: (value: boolean) => void
  onStart: (target: Target) => void
  onOpenPlaybook?: () => void
}

export default function ExamRoom({ scope, view, progress, onManage, onBusy, onStart, onOpenPlaybook }: Props) {
  const [part, setPart] = useState<PickOrigin>()
  const { t, i18n } = useTranslation()
  const [index, setIndex] = useState<Index>()
  const [reviews, setReviews] = useState<OpenReview[]>([])
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const action = useRef<AbortController | null>(null)
  const request = useCallback(async (key: string, run: (signal: AbortSignal) => Promise<() => void>) => {
    action.current?.abort()
    const next = new AbortController()
    action.current = next
    setError('')
    setBusy(key)
    try {
      const done = await run(next.signal)
      if (!next.signal.aborted) done()
    } catch (reason) {
      if (!next.signal.aborted) {
        setError(studyError(reason, 'study.papersFailed'))
        setReviews([])
        setIndex(undefined)
      }
    } finally {
      if (!next.signal.aborted) setBusy('')
    }
  }, [])

  const lang = i18n.language.startsWith('zh') ? 'zh' : 'en'
  const load = useCallback(
    () =>
      request('study.loadingPapers', async signal => {
        const data = await listPapers(scope, signal, lang)
        return () => setIndex(data)
      }),
    [scope, request, lang]
  )

  useEffect(() => {
    void load()
    return () => action.current?.abort()
  }, [load])

  function open(file: Count, target?: string) {
    setMessage('')
    void request(file.version ? 'study.loadingPapers' : 'study.extracting', async signal => {
      const paper = file.version
        ? await original(scope, { id: file.material_id }, signal)
        : await previewPaper(scope, file, i18n.language.startsWith('zh') ? 'zh' : 'en', signal)
      return () => setReviews([{ paper, target }])
    })
  }

  function compare(parts: PickOrigin[]) {
    setMessage('')
    void request('study.loadingPapers', async signal => {
      const next = await Promise.all(
        parts.map(async ({ origin }) => ({
          target: origin.item_id,
          paper: await original(scope, { id: origin.material_id, version: origin.version }, signal),
        }))
      )
      return () => setReviews(next)
    })
  }

  function back() {
    setReviews([])
    onBusy(false)
  }

  if (error)
    return (
      <div role="alert" className="p-6">
        {t(error)}
        <button className="study-action" type="button" onClick={() => void load()}>
          <RefreshCw size={16} aria-hidden />
          {t('Retry')}
        </button>
      </div>
    )
  if (busy || !index)
    return (
      <div role="status" className="study-meta flex items-center p-6">
        {t(busy || 'study.loadingPapers')}
        {index && (
          <button
            type="button"
            className="study-action"
            onClick={() => {
              action.current?.abort()
              setBusy('')
            }}
          >
            {t('Cancel')}
          </button>
        )}
      </div>
    )
  if (reviews.length > 1)
    return (
      <>
        <div className="flex items-center gap-x-2 border-b border-border bg-card px-3">
          <button type="button" className="study-action" onClick={back}>
            <ArrowLeft size={16} aria-hidden />
            {t('study.methods')}
          </button>
          <h2 className="font-semibold">{t('study.comparing')}</h2>
        </div>
        <div className="grid min-h-0 flex-1 grid-cols-2 divide-x divide-border" data-study-compare="">
          {reviews.map(({ paper, target }) => {
            const part = paper.items.find(row => row.item_id === target)
            const file = view.materials.find(
              m => m.material_id === paper.material_id && m.revision === paper.revision
            )
            return part && file ? (
              <PartSource
                key={`${paper.material_id}.${target}`}
                workspaceId={scope.workspaceId}
                {...{ file, paper, part }}
              />
            ) : (
              <p key={target} role="alert">
                {t('study.changed')}
              </p>
            )
          })}
        </div>
      </>
    )
  if (reviews.length)
    return (
      <PaperReview
        {...reviews[0]}
        {...{ view, scope, onBusy }}
        onBack={back}
        onSaved={paper => {
          back()
          progress.refresh()
          setMessage(t('study.reviewSaved', { title: paper.title, n: paper.ready_count, version: paper.version }))
          void load()
        }}
      />
    )
  return (
    <>
      {message && (
        <p role="status" className="study-margin border-b border-border bg-card px-6 py-2">
          {message}
        </p>
      )}
      <PaperShelf {...{ index, onManage, onOpenPlaybook }} onOpen={open} onCompare={compare} onPractice={setPart}
        review={<ReviewStrip {...{scope,index,progress,onStart}}/>} />
      {part && <PracticeLauncher part={part} scope={scope} progress={progress.data} onStart={onStart} onClose={() => setPart(undefined)} />}
    </>
  )
}
