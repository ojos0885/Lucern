'use client'

import { useCallback, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { JumpRequest } from '@/components/reading/PdfDocumentView'
import type { Material, Selection } from './api'
import type { Paper, Part, Region } from './papers'
import { RegionOverlay } from './PaperRegionTool'
import SourceReader from './SourceReader'

function ignore() {}

export default function PartSource({
  file,
  paper,
  part,
  workspaceId,
  onSelect,
}: {
  file: Material
  paper: Paper
  part: Part
  workspaceId: string
  onSelect?: (source: Selection) => void
}) {
  const { t } = useTranslation()
  const [zoom, setZoom] = useState(1)
  const [jump, setJump] = useState<JumpRequest>(() => areaTarget(part.regions[0], 1))
  const [active, setActive] = useState<Region | undefined>(part.regions[0])
  const parent = paper.items.find(row => row.item_id === part.parent_id)
  const regions = useMemo(() => [...(parent?.regions ?? []), ...part.regions], [parent, part])
  const overlay = useCallback(
    (p: number) => <RegionOverlay page={p} active={active} onDraw={ignore} />,
    [active]
  )
  return (
    <section className="flex min-h-0 min-w-0 flex-col" aria-label={file.title}>
      <header className="border-b border-border bg-card px-4 pt-3">
        <h3 className="truncate font-semibold" title={file.title}>
          {file.title}
        </h3>
        <div className="flex max-h-32 flex-wrap items-center gap-x-2 overflow-y-auto">
          <span className="study-meta">
            {parent
              ? t('study.childNo', { main: parent.number, sub: part.number })
              : t('study.itemLabel', { n: part.number })}
          </span>
          {regions.map((area, i) => (
            <button
              type="button"
              key={i}
              className="study-tab"
              aria-pressed={area === active}
              onClick={() => {
                setActive(area)
                setJump(prev => areaTarget(area, prev.nonce + 1))
              }}
            >
              {parent?.regions.includes(area)
                ? t('study.premise')
                : t(`study.area.${area.kind ?? 'question'}`)}
              {' · '}
              {t('study.page', { n: area.page })}
            </button>
          ))}
        </div>
      </header>
      <div className="min-h-0 flex-1">
        <SourceReader
          {...{ file, jump, zoom, workspaceId, onSelect }}
          pageOverlay={overlay}
          onZoom={setZoom}
          onPage={ignore}
          onNavigate={locator => {
            setActive(undefined)
            setJump(prev => ({ locator, nonce: prev.nonce + 1 }))
          }}
        />
      </div>
    </section>
  )
}

export function areaTarget(area: Region, nonce: number): JumpRequest {
  return {
    locator: area.page,
    bbox: [...area.box],
    bboxSpace: 'normalised',
    positionOnly: true,
    nonce,
  }
}
