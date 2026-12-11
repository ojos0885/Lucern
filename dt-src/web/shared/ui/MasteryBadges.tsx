'use client'

import { useTranslation } from 'react-i18next'
import { StatusChip } from './StatusChip'

interface Props {
  acquisition?: number | null
  retention?: number | null
}

export function MasteryBadges({ acquisition, retention }: Props) {
  const { t } = useTranslation()
  if (typeof acquisition !== 'number' || !Number.isFinite(acquisition) || acquisition < 0 || acquisition > 1 ||
      typeof retention !== 'number' || !Number.isFinite(retention) || retention < 0 || retention > 1) return null
  return (
    <span className="inline-flex flex-wrap items-center gap-1 tabular-nums">
      <StatusChip>{t('Acquisition')} {Math.round(acquisition * 100)}%</StatusChip>
      <StatusChip>{t('Retention')} {Math.round(retention * 100)}%</StatusChip>
    </span>
  )
}
