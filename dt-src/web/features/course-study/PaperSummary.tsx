'use client'

import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { randomUuid } from '@/lib/random-uuid'
import type { Scope } from './api'
import { studyError } from './core'
import { publishPaper, type Paper, type Part } from './papers'
import { changedItems, issuesFor, partLabel } from './partRules'
import StudyDialog from './StudyDialog'

export default function PaperSummary({
  paper,
  rows,
  scope,
  onSaved,
  onClose,
  onEdit,
}: {
  paper: Paper
  rows: readonly Part[]
  scope: Scope
  onSaved: (next: Paper) => void
  onClose: () => void
  onEdit: (row: Part) => void
}) {
  const { t } = useTranslation()
  const { issues, blockers, groups, ready, leaves } = issuesFor(rows)
  const revised = changedItems(paper.items, rows)
  const used = new Set(rows.flatMap(p => p.regions.map(r => r.page)))
  const unassigned = Array.from({ length: paper.pages }, (_, i) => i + 1).filter(page => !used.has(page))
  const [change, setChange] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const token = useRef<{ change: string; id: string } | undefined>(undefined)
  const explicit = rows.filter(r => !groups.has(r.item_id) && r.checked && r.marks).length
  const held = rows.filter(item => issues.get(item.item_id)?.length)
  const canSave = !!rows.length && !blockers.length && revised.length > 0

  async function save() {
    if (busy || !canSave) return
    setError('')
    setBusy(true)
    if (token.current?.change !== change) token.current = { change, id: randomUuid() }
    try {
      onSaved(
        await publishPaper(scope, paper.material_id, {
          base_version: paper.version,
          revision: paper.revision,
          fingerprint: paper.fingerprint,
          change,
          items: rows,
          request_id: token.current.id,
        })
      )
    } catch (e) {
      setError(studyError(e))
      setBusy(false)
    }
  }

  return (
    <StudyDialog
      title={t('study.savePreview')}
      onClose={onClose}
      busy={busy}
      footer={
        <>
          {error && (
            <p role="alert" className="text-destructive">
              {t(error)}
            </p>
          )}
          <button className="study-action" type="button" onClick={onClose} disabled={busy}>
            {t('study.keepReviewing')}
          </button>
          <button className="study-primary" type="button" disabled={!canSave || busy} onClick={() => void save()}>
            {t(busy ? 'study.saving' : 'study.confirmReview')}
          </button>
        </>
      }
    >
      <p className="study-meta">
        {paper.title} · {t('study.edition', { n: paper.version + 1 })}
      </p>
      <h3 className="study-subhead mt-2">{t('study.reviewStats', { ready, leaves, explicit })}</h3>
      <p className="study-meta mt-2">{t('study.savePolicy')}</p>
      {!!unassigned.length && (
        <p className="study-meta mt-1">
          {t('study.unattached', {
            pages: unassigned.slice(0, 16).join(', ') + (unassigned.length > 16 ? '…' : ''),
          })}
        </p>
      )}
      {blockers.length > 0 && (
        <p role="alert" className="mt-2 text-destructive">
          {t('study.saveBlocked', { n: blockers.length })}
        </p>
      )}
      {held.length > 0 && (
        <details open={!!blockers.length} className="my-2 border-t border-border">
          <summary className="min-h-11 cursor-pointer py-3">{t('study.pendingParts', { n: held.length })}</summary>
          {held.map(row => (
            <button
              key={row.item_id}
              type="button"
              disabled={busy}
              className="study-action w-full justify-start text-left"
              onClick={() => onEdit(row)}
            >
              <span className="font-medium">{partLabel(row, rows) || '—'}</span>
              <span className="study-meta">
                {issues
                  .get(row.item_id)
                  ?.map(c => t(`study.issue.${c}`))
                  .join(' · ')}
              </span>
            </button>
          ))}
        </details>
      )}
      <details className="mt-2 border-t border-border" open={paper.version > 0 && revised.length <= 8}>
        <summary className="min-h-11 cursor-pointer py-3">{t('study.differences', { n: revised.length })}</summary>
        {revised.map(({ prior, item }) => (
          <div className="study-list-row" key={prior?.item_id ?? item?.item_id}>
            <div className="grid grid-cols-[1fr_auto_1fr] gap-2">
              <span className="study-meta">
                {prior ? partLabel(prior, paper.items) : '—'} · {prior?.method || '—'}
              </span>
              <span aria-hidden>→</span>
              <span>
                {item ? partLabel(item, rows) : '—'} · {item?.method || '—'}
              </span>
            </div>
            <p className="study-meta">
              {(
                [
                  'prompt',
                  'regions',
                  'marks',
                  'checked',
                  'dependencies',
                  'solution',
                  'rubric',
                  'conditions',
                  'level',
                  'level_reason',
                  'concepts',
                ] as const
              )
                .filter(k => JSON.stringify(prior?.[k]) !== JSON.stringify(item?.[k]))
                .map(k => t(`study.diff.${k}`))
                .join(' · ')}
            </p>
          </div>
        ))}
      </details>
      <label className="mt-3 flex flex-col gap-1">
        {t('study.changeNote')}
        <input
          className="study-field"
          type="text"
          maxLength={400}
          value={change}
          disabled={busy}
          placeholder={t('study.changeHint')}
          onChange={e => setChange(e.target.value)}
        />
      </label>
      {paper.change && <p className="study-meta mt-2">{t('study.previousChange', { text: paper.change })}</p>}
    </StudyDialog>
  )
}
