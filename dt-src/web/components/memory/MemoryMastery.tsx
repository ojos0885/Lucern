'use client'

import { useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { controlName } from '@/shared/ui/control-name'
import { Button } from '@/shared/ui/Button'
import { MasteryBadges } from '@/shared/ui/MasteryBadges'
import { useMemoryHubData } from './useMemoryHubData'

type MasteryEntity = { id: string; label: string; metadata: { verified_attempts?: number; acquisition_score?: number; live_mastery?: number } }

function MasteryList({ epoch }: { epoch: number }) {
  const { t } = useTranslation()
  const [limit, setLimit] = useState(5)
  const { data, loading, error } = useMemoryHubData<{ entities: MasteryEntity[] }>('snapshot/mastery', epoch)
  if (loading) return <p role="status">{t('Loading…')}</p>
  if (error) return <p role="alert" className="text-destructive">{error}</p>
  const rows = (data?.entities ?? []).filter(row => (row.metadata.verified_attempts ?? 0) > 0)
  if (!rows.length) return <p className="text-muted-foreground">{t('No verified practice evidence yet.')}</p>
  return (
    <>
      <ul className="divide-y divide-border">
        {rows.slice(0, limit).map(row => (
          <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span>{row.label}</span>
            <MasteryBadges acquisition={row.metadata.acquisition_score} retention={row.metadata.live_mastery} />
          </li>
        ))}
      </ul>
      {rows.length > limit && <Button variant="secondary" size="sm" onClick={() => setLimit(limit + 5)}>{t('Show more')}</Button>}
    </>
  )
}

export function MemoryMastery({ epoch }: { epoch: number }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const action = open ? t('Collapse') : t('Expand')
  return (
    <section
      data-testid="memory-mastery-card"
      className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 space-y-0.5">
          <h2 className="text-[14px] font-semibold text-[var(--foreground)]">
            {t('Concept mastery')}
          </h2>
          <p className="text-[13px] text-[var(--muted-foreground)]">
            {t('memory.mastery.subtitle', {
              defaultValue: 'View acquisition and memory retention across verified concepts.',
            })}
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          aria-expanded={open}
          aria-label={controlName(action, t('Concept mastery'))}
          onClick={() => setOpen(!open)}
          className="inline-flex shrink-0 items-center gap-1.5"
        >
          {open ? (
            <ChevronDown size={14} className="motion-reduce:transition-none" aria-hidden="true" />
          ) : (
            <ChevronRight size={14} className="motion-reduce:transition-none" aria-hidden="true" />
          )}
          <span>{action}</span>
        </Button>
      </div>
      {open && (
        <div className="mt-3 border-t border-[var(--border)] pt-3">
          <MasteryList epoch={epoch} />
        </div>
      )}
    </section>
  )
}
