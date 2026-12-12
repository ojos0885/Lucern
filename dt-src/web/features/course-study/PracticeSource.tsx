'use client'

import { useEffect, useState } from 'react'
import Image from 'next/image'
import dynamic from 'next/dynamic'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, ZoomIn } from 'lucide-react'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Material, Scope, Schema, Selection } from './api'
import { original, type Paper } from './papers'
import { getArea, isIndependent, type Attempt } from './attempts'
import { studyError } from './core'
import StudyDialog from './StudyDialog'
import SourceReader from './SourceReader'
import PartSource from './PartSource'

const StaticGraph = dynamic(() => import('./MappingLab').then(m => m.StaticGraph), { ssr: false })

function Detail({ scope, id, area }: { scope: Scope; id: string; area: Schema['AttemptArea'] }) {
  const { t } = useTranslation()
  const [src, setSrc] = useState('')
  const [error, setError] = useState('')
  const [count, setCount] = useState(0)
  const [open, setOpen] = useState(false)
  const label = t(`study.area.${area.kind}`) + ' · ' + t('study.page', { n: area.page })
  useEffect(() => {
    const controller = new AbortController()
    void getArea(scope, id, area.area_id, controller.signal)
      .then(result => {
        if (!controller.signal.aborted) setSrc(`data:image/png;base64,${result.png}`)
      })
      .catch(reason => {
        if (!controller.signal.aborted) setError(studyError(reason, 'study.noFigure'))
      })
    return () => controller.abort()
  }, [scope, id, area.area_id, count])
  if (error)
    return (
      <div role="alert">
        {t(error)}
        <button
          className="study-action text-primary"
          type="button"
          onClick={() => {
            setCount(n => n + 1)
            setError('')
          }}
        >
          {t('Retry')}
        </button>
      </div>
    )
  if (!src)
    return (
      <p role="status" className="study-meta">
        {t('study.loadingFigure')}
      </p>
    )
  const image = (
    <Image className="h-auto w-full" src={src} alt={label} unoptimized width={930} height={485} />
  )
  return (
    <>
      <button
        aria-label={t('study.viewDetail', { label })}
        type="button"
        className="mt-4 block w-full min-w-0"
        onClick={() => setOpen(true)}
      >
        <span className="block overflow-hidden rounded-md border border-border">{image}</span>
        <span className="study-meta flex min-h-11 items-center gap-2">
          <ZoomIn size={15} aria-hidden />
          {label}
        </span>
      </button>
      {open && (
        <StudyDialog title={label} onClose={() => setOpen(false)}>
          {image}
        </StudyDialog>
      )}
    </>
  )
}

// Keep the reviewed transcript unchanged in storage. Only promote a short
// numbered line with a separate body. Formula-only and prose lines stay intact.
export function Transcript({ text }: { text: string }) {
  const heading = text.match(
    /^((?:[Ⅰ-Ⅻ]+|[0-9]{1,3}|[ivx]{1,5})[.．、][ \t]*[^$\n=。？！?!]{1,38})\n(?=\S)/i
  )
  const body = heading ? text.slice(heading[0].length) : text
  return (
    <div className="whitespace-pre-wrap">
      {heading && <h3 className="study-subhead mb-2">{heading[1]}</h3>}
      <InlineMathText text={body} />
    </div>
  )
}

function Prompt({ scope, attempt }: { scope: Scope; attempt: Attempt }) {
  const { t } = useTranslation()
  const q = attempt.question
  return (
    <article data-practice-prompt="" className="study-prose dt-learning-prose mx-auto px-6 py-5">
      {q.given.map((row, i) => (
        <div className="mb-5 border-b border-border pb-4" key={i}>
          <p className="study-meta mb-1">
            {row.use === 'shared'
              ? t('study.premise')
              : t(`study.given.${row.use}`, { n: row.number })}
          </p>
          <Transcript text={row.prompt} />
          {row.conditions && (
            <p>
              <InlineMathText text={row.conditions} />
            </p>
          )}
          {row.use === 'result' && (
            <p className="mt-3 text-primary">
              {row.carried ? (
                <>
                  {t('study.carried')} <InlineMathText text={row.carried} />
                </>
              ) : (
                t('study.recompute')
              )}
            </p>
          )}
        </div>
      ))}
      <Transcript text={q.prompt} />
      {q.conditions && (
        <p className="mt-3">
          <InlineMathText text={q.conditions} />
        </p>
      )}
      {q.vertices && <StaticGraph points={q.vertices} />}
      {q.areas.map(area => (
        <Detail key={area.area_id} scope={scope} id={attempt.attempt_id} area={area} />
      ))}
    </article>
  )
}

function OriginalPane({
  scope,
  attempt,
  file,
  onSelect,
}: {
  scope: Scope
  attempt: Attempt
  file: Material
  onSelect: (s: Selection) => void
}) {
  const { t } = useTranslation()
  const [paper, setPaper] = useState<Paper>()
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const { material_id: id, version, item_id } = attempt.source
  useEffect(() => {
    const controller = new AbortController()
    void original(scope, { id, version }, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setPaper(data)
      })
      .catch(reason => {
        if (!controller.signal.aborted) setError(studyError(reason))
      })
    return () => controller.abort()
  }, [id, scope, version, reload])
  const part = paper?.items.find(row => row.item_id === item_id)
  if (error || (paper && !part))
    return (
      <div className="p-4" role="alert">
        {t(error || 'study.changed')}
        <button
          type="button"
          className="study-action"
          onClick={() => {
            setError('')
            setReload(n => n + 1)
          }}
        >
          {t('Retry')}
        </button>
      </div>
    )
  return paper && part ? (
    <PartSource {...{ file, paper, part, onSelect }} workspaceId={scope.workspaceId} />
  ) : (
    <p className="study-meta p-5" role="status">
      {t('study.loadingPapers')}
    </p>
  )
}

function ReferencePane({
  scope,
  target,
  file,
  onSelect,
}: {
  scope: Scope
  target: Selection
  file: Material
  onSelect: (s: Selection) => void
}) {
  const [jump, setJump] = useState({ locator: target.locator ?? 1, nonce: 1 })
  const [zoom, setZoom] = useState(1)
  return (
    <div className="min-h-0 flex-1">
      <SourceReader
        file={file}
        titleBar={<h3 className="min-w-0 flex-1 truncate text-left font-medium">{file.title}</h3>}
        hideFullLink
        workspaceId={scope.workspaceId}
        jump={jump}
        zoom={zoom}
        onZoom={setZoom}
        onPage={() => {}}
        onNavigate={locator => setJump(old => ({ locator, nonce: old.nonce + 1 }))}
        onSelect={onSelect}
      />
    </div>
  )
}

type Props = {
  scope: Scope
  attempt: Attempt
  materials: readonly Material[]
  onSelect: (s: Selection) => void
  target: Selection | null
  onReturn: () => void
}

export default function PracticeSource({
  scope,
  attempt,
  materials,
  onSelect,
  target,
  onReturn,
}: Props) {
  const { t } = useTranslation()
  const [tab, setTab] = useState<'text' | 'paper'>('text')
  const [opened, setOpened] = useState(false)
  const file = materials.find(
    m =>
      m.material_id === attempt.source.material_id &&
      m.revision === attempt.source.revision &&
      m.status === 'ready'
  )
  const entry =
    target &&
    materials.find(
      m =>
        m.material_id === target.material_id &&
        m.revision === target.revision &&
        m.status === 'ready'
    )
  const reveal = !isIndependent(attempt)
  const fromSource = attempt.variant === 'original'
  return (
    <section
      className="practice-source flex min-h-0 min-w-0 flex-col bg-card"
      aria-label={t('study.stem')}
    >
      {target && reveal ? (
        <>
          <div className="border-b border-border px-2">
            <button className="study-action" type="button" onClick={onReturn}>
              <ArrowLeft size={16} aria-hidden />
              {t('study.backToQuestion')}
            </button>
          </div>
          {entry ? (
            <ReferencePane
              key={`${entry.material_id}:${target.locator}`}
              {...{ scope, target, file: entry, onSelect }}
            />
          ) : (
            <p role="alert" className="p-5">
              {t('study.changed')}
            </p>
          )}
        </>
      ) : null}
      <div className={target ? 'hidden' : 'flex min-h-0 flex-1 flex-col'}>
        <div className="flex min-h-12 flex-wrap items-center gap-x-4 border-b border-border px-5">
          {reveal && file ? (
            <>
              <button
                className="study-tab"
                type="button"
                aria-pressed={tab === 'text'}
                onClick={() => setTab('text')}
              >
                {t(fromSource ? 'study.stem' : 'study.generated')}
              </button>
              <button
                className="study-tab"
                type="button"
                aria-pressed={tab === 'paper'}
                onClick={() => {
                  setOpened(true)
                  setTab('paper')
                }}
              >
                {t(fromSource ? 'study.originalTab' : 'study.prototype')}
              </button>
            </>
          ) : (
            <h2 className="font-semibold">{t(fromSource ? 'study.stem' : 'study.generated')}</h2>
          )}
          {fromSource && (
            <span className="study-meta ml-auto">
              {t('study.page', { n: attempt.question.page })}
            </span>
          )}
        </div>
        <div className={tab === 'text' ? 'study-scroll flex-1' : 'hidden'}>
          <Prompt {...{ scope, attempt }} />
        </div>
        {reveal && file && opened && (
          <div className={tab === 'paper' ? 'flex min-h-0 flex-1 flex-col' : 'hidden'}>
            <OriginalPane {...{ scope, attempt, file, onSelect }} />
          </div>
        )}
      </div>
    </section>
  )
}
