import React from 'react'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { SourceNavigator } from '@/components/reading/workspace/SourceNavigator'
import type { OutlineRow, UnitReference } from '@/lib/reading-api'
import type { ReaderHeading } from '@/lib/reading-outline'
import type { ReadingLibraryMaterial, ReadingWorkspaceTab } from '@/lib/reading-workspace-api'

const smartTocMocks = vi.hoisted(() => ({
  extractBookSmartToc: vi.fn(),
  notify: vi.fn(),
}))

vi.mock('@/lib/reading-workspace-api', async () => ({
  ...(await vi.importActual('@/lib/reading-workspace-api')),
  extractBookSmartToc: (...args: unknown[]) => smartTocMocks.extractBookSmartToc(...args),
}))

vi.mock('@/lib/notifications', () => ({
  notify: (...args: unknown[]) => smartTocMocks.notify(...args),
}))

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (value: string, vars?: Record<string, string | number>) => {
      const template =
        typeof vars?.defaultValue === 'string' ? vars.defaultValue : value
      return vars
        ? template.replace(/\{\{(\w+)\}\}/g, (_, k) => String(vars[k] ?? ''))
        : template
    },
  }),
}))

const baseMaterial = {
  content_id: 'content',
  render_mode: 'text',
  source_kind: 'file',
  source_url: '',
  mime: 'text/plain',
  cover_url: '',
  duration_seconds: 0,
  status: 'ready',
  progress: 1,
  error_code: '',
  error_detail: '',
  created_at: 1,
  updated_at: 1,
  last_opened_at: 1,
} as const

function material(id: string, title: string): ReadingLibraryMaterial {
  return { ...baseMaterial, material_id: id, filename: `${id}.txt`, title }
}

function tab(id: string, title: string): ReadingWorkspaceTab {
  return {
    material: material(id, title),
    tab_order: id === 'material-1' ? 0 : 1,
    pinned: false,
    opened: true,
    added_at: 1,
  }
}

const materials = [tab('material-1', 'Current'), tab('material-2', 'Other')]
const outline: OutlineRow[] = [
  { locator: 1, title: 'Introduction', level: 1, synthesised: false },
  { locator: 2, title: 'Methods', level: 1, synthesised: false },
]
const refs: UnitReference[] = [
  { locator: 1, title: 'Introduction', source_href: '#one' },
  { locator: 2, title: 'Methods', source_href: '#two' },
]
const headings: ReaderHeading[] = [
  { id: 'heading-1', title: 'Local heading', level: 1, locator: 1 },
]

function renderNavigator({
  pdf = false,
  overlay = false,
  canRefreshTextToc = false,
  outlineRows = outline,
  pageHeadings = [],
  onNavigateHeading = vi.fn(),
}: {
  pdf?: boolean
  overlay?: boolean
  canRefreshTextToc?: boolean
  outlineRows?: OutlineRow[]
  pageHeadings?: ReaderHeading[]
  onNavigateHeading?: (heading: ReaderHeading) => void
} = {}) {
  const onSelectMaterial = vi.fn()
  const onRemoveMaterial = vi.fn()
  const onClose = vi.fn()
  const onNavigate = vi.fn()
  render(
    <SourceNavigator
      material={pdf ? { ...materials[0].material, render_mode: 'pdf' } : materials[0].material}
      onRefreshOutline={vi.fn()}
      canRefreshTextToc={canRefreshTextToc}
      materials={materials}
      activeMaterialId="material-1"
      onSelectMaterial={onSelectMaterial}
      onRemoveMaterial={onRemoveMaterial}
      outline={outlineRows}
      pageHeadings={pageHeadings}
      activeHeadingId={null}
      onNavigateHeading={onNavigateHeading}
      refs={refs}
      transcript={[]}
      transcriptUnavailable={false}
      chaptersOnly={false}
      search=""
      onSearch={vi.fn()}
      activeLocator={1}
      annotationCount={0}
      unitCount={2}
      open
      overlay={overlay}
      onClose={onClose}
      onNavigate={onNavigate}
      bookmarks={[]}
      onRemoveBookmark={vi.fn()}
    />
  )
  return { onSelectMaterial, onRemoveMaterial, onNavigateHeading, onNavigate, onClose }
}

describe('reading source navigator', () => {
  it.each([true, false])('uncovers the destination only when the outline overlaps the page (overlay=%s)', async overlay => {
    const user = userEvent.setup()
    const { onClose, onNavigate } = renderNavigator({ pdf: true, overlay })
    const target = screen.getByText('Methods').closest('button')!
    act(() => target.focus())
    await user.keyboard('{Enter}')
    expect(onNavigate).toHaveBeenCalledWith(2)
    expect(onClose).toHaveBeenCalledTimes(overlay ? 1 : 0)
  })

  it('uncovers the page after a local heading jump too', async () => {
    const user = userEvent.setup()
    const { onClose, onNavigateHeading } = renderNavigator({
      overlay: true, outlineRows: [], pageHeadings: headings,
    })
    await user.click(screen.getByRole('button', { name: 'Local heading' }))
    expect(onNavigateHeading).toHaveBeenCalledWith(headings[0])
    expect(onClose).toHaveBeenCalledOnce()
  })

  it('refreshes a generated text outline without invoking scanned-page recognition', async () => {
    const user = userEvent.setup()
    smartTocMocks.extractBookSmartToc.mockReset().mockResolvedValue({ ok: false })
    renderNavigator({ pdf: true, canRefreshTextToc: true })
    await user.click(screen.getByTestId('reader-refresh-text-toc-btn'))
    expect(smartTocMocks.extractBookSmartToc).toHaveBeenCalledWith({
      material_id: 'material-1', force: true, refresh_text_toc: true,
    })
    expect(screen.getByText('Introduction')).toBeVisible()
  })

  it('keeps publisher bookmarks separate from local outline repair', () => {
    renderNavigator({ pdf: true })
    expect(screen.queryByTestId('reader-refresh-text-toc-btn')).toBeNull()
    expect(screen.queryByTestId('reader-extract-smart-toc-btn')).toBeNull()
  })

  it('shows collection materials as top-level nodes and selects one', async () => {
    const user = userEvent.setup()
    const { onSelectMaterial } = renderNavigator()

    expect(screen.getByRole('button', { name: 'Current' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Other' })).toBeInTheDocument()
    expect(screen.getByText('Introduction')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Other' }))
    expect(onSelectMaterial).toHaveBeenCalledWith(materials[1].material)
  })

  it('removes a collection material', async () => {
    const user = userEvent.setup()
    const { onRemoveMaterial } = renderNavigator()

    await user.click(screen.getAllByRole('button', { name: 'Remove from collection' })[0])
    expect(onRemoveMaterial).toHaveBeenCalledWith(materials[0].material)
  })

  it('uses the server outline instead of repeating local page headings', () => {
    renderNavigator({ pageHeadings: headings })

    expect(screen.getByText('Introduction')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Local heading' })).not.toBeInTheDocument()
    expect(screen.queryByText('On this page')).not.toBeInTheDocument()
  })

  it('falls back to local page headings when no server outline exists', () => {
    renderNavigator({ outlineRows: [], pageHeadings: headings })

    expect(screen.getByRole('button', { name: 'Local heading' })).toBeInTheDocument()
  })

  it('navigates EPUB outline anchors through their publisher fragments', async () => {
    const user = userEvent.setup()
    const onNavigateHeading = vi.fn()
    renderNavigator({
      onNavigateHeading,
      outlineRows: [
        {
          locator: 1,
          title: 'Alpha heading',
          level: 2,
          synthesised: false,
          source_href: 'OEBPS/chapter.xhtml',
          source_anchor: 'alpha',
        },
        {
          locator: 1,
          title: 'Second heading',
          level: 2,
          synthesised: false,
          source_href: 'OEBPS/chapter.xhtml',
          source_anchor: 'second',
        },
      ],
    })

    await user.click(screen.getByRole('button', { name: /Alpha heading/ }))
    await user.click(screen.getByRole('button', { name: /Second heading/ }))

    expect(onNavigateHeading).toHaveBeenNthCalledWith(1, {
      id: 'alpha',
      title: 'Alpha heading',
      level: 2,
      locator: 1,
      sourceHref: 'OEBPS/chapter.xhtml',
    })
    expect(onNavigateHeading).toHaveBeenNthCalledWith(2, {
      id: 'second',
      title: 'Second heading',
      level: 2,
      locator: 1,
      sourceHref: 'OEBPS/chapter.xhtml',
    })
  })

  it('collapses and re-expands the active material', async () => {
    const user = userEvent.setup()
    renderNavigator()

    expect(screen.getByText('Introduction')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Collapse section' }))
    expect(screen.queryByText('Introduction')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Expand section' }))
    expect(screen.getByText('Introduction')).toBeInTheDocument()
  })

  it('tracks and summarizes read sections for local page headings', async () => {
    localStorage.clear()
    const user = userEvent.setup()
    renderNavigator({ outlineRows: [], pageHeadings: headings })

    expect(screen.getByText('0 / 1 sections read')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Mark as read' }))
    expect(screen.getByText('1 / 1 sections read')).toBeInTheDocument()
  })

  it('keeps the full local section read ratio intact while searching', async () => {
    localStorage.clear()
    const user = userEvent.setup()
    const twoHeadings: ReaderHeading[] = [
      { id: 'h-alpha', title: 'Alpha section', level: 1, locator: 1 },
      { id: 'h-beta', title: 'Beta section', level: 1, locator: 2 },
    ]
    const onSearch = vi.fn()
    const { rerender } = render(
      <SourceNavigator
        material={materials[0].material}
        materials={materials}
        activeMaterialId="material-1"
        onSelectMaterial={vi.fn()}
        onRemoveMaterial={vi.fn()}
        outline={[]}
        pageHeadings={twoHeadings}
        activeHeadingId={null}
        onNavigateHeading={vi.fn()}
        refs={refs}
        transcript={[]}
        transcriptUnavailable={false}
        chaptersOnly={false}
        search=""
        onSearch={onSearch}
        activeLocator={1}
        annotationCount={0}
        unitCount={2}
        open
        onClose={vi.fn()}
        onNavigate={vi.fn()}
        bookmarks={[]}
        onRemoveBookmark={vi.fn()}
      />
    )

    expect(screen.getByText('0 / 2 sections read')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: 'Mark as read' })[0])
    expect(screen.getByText('1 / 2 sections read')).toBeInTheDocument()

    rerender(
      <SourceNavigator
        material={materials[0].material}
        materials={materials}
        activeMaterialId="material-1"
        onSelectMaterial={vi.fn()}
        onRemoveMaterial={vi.fn()}
        outline={[]}
        pageHeadings={twoHeadings}
        activeHeadingId={null}
        onNavigateHeading={vi.fn()}
        refs={refs}
        transcript={[]}
        transcriptUnavailable={false}
        chaptersOnly={false}
        search="Beta"
        onSearch={onSearch}
        activeLocator={1}
        annotationCount={0}
        unitCount={2}
        open
        onClose={vi.fn()}
        onNavigate={vi.fn()}
        bookmarks={[]}
        onRemoveBookmark={vi.fn()}
      />
    )
    expect(screen.getByRole('button', { name: 'Beta section' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Alpha section' })).not.toBeInTheDocument()
    expect(screen.getByText('1 / 2 sections read')).toBeInTheDocument()
  })

  it('never clips multi-line outline items with fixed row height even on large outlines and strips PDF control characters', () => {
    const longOutline: OutlineRow[] = Array.from({ length: 320 }, (_, idx) => ({
      locator: idx + 1,
      title:
        idx === 0
          ? '考点二 \u0007投资性房地产的后续计量（★★★）'
          : `考点${idx + 1} 长期股权投资与合营安排核算方法的转换（★★★）`,
      level: idx % 10 === 0 ? 1 : 2,
      synthesised: false,
    }))
    renderNavigator({ outlineRows: longOutline })

    const list = document.querySelector('ul[data-document-outline]') as HTMLElement | null
    expect(list).not.toBeNull()
    const items = Array.from(list!.querySelectorAll('li'))
    // Virtualized for > 260 rows so DOM stays bounded, yet NO row imposes fixed height/overflow:hidden clipping.
    expect(items.length).toBeGreaterThan(0)
    expect(items.length).toBeLessThan(120)
    for (const item of items) {
      expect(item.style.height).toBe('')
      expect(item.style.overflow).toBe('')
    }
    // Control char \x07 (which renders as a tofu □ box in PDF bookmarks) is stripped cleanly.
    expect(screen.getByText('考点二 投资性房地产的后续计量（★★★）')).toBeInTheDocument()
    expect(list!.textContent).not.toContain('\u0007')
  })

  it('shows persistent Smart TOC calibration recovery banner and supports recalibration + manual body page 1', async () => {
    smartTocMocks.extractBookSmartToc.mockReset()
    smartTocMocks.notify.mockReset()
    const user = userEvent.setup()
    const onRefreshOutline = vi.fn().mockResolvedValue(undefined)
    const pdfMaterial: ReadingLibraryMaterial = {
      ...baseMaterial,
      material_id: 'scan-prob-1',
      filename: '概率论与数理统计(浙大四版).pdf',
      title: '概率论与数理统计(浙大四版)',
      render_mode: 'pdf',
      mime: 'application/pdf',
    }
    const pdfTab: ReadingWorkspaceTab = {
      material: pdfMaterial,
      tab_order: 0,
      pinned: false,
      opened: true,
      added_at: 1,
    }

    smartTocMocks.extractBookSmartToc
      .mockResolvedValueOnce({
        ok: false,
        doc_id: 'scan-prob-1',
        material_id: 'scan-prob-1',
        readiness_state: 'scan_unindexed',
        toc_source: 'vision_smart_toc',
        printed_page_offset: null,
        outline_count: 0,
        uncalibrated_count: 80,
        calibration_required: true,
        error_reason: 'offset_calibration_timeout',
        outline_preview: [],
        vision_required: false,
        message: '已识别 80 条目录，但正文页码偏移校准超时。',
      })
      .mockResolvedValueOnce({
        ok: true,
        doc_id: 'scan-prob-1',
        material_id: 'scan-prob-1',
        readiness_state: 'smart_toc_ready',
        toc_source: 'vision_smart_toc',
        printed_page_offset: 10,
        outline_count: 27,
        uncalibrated_count: 53,
        calibration_required: false,
        outline_preview: [],
        vision_required: false,
        message: '已校准 27 条章节目录。',
      })

    render(
      <SourceNavigator
        material={pdfMaterial}
        materials={[pdfTab]}
        activeMaterialId="scan-prob-1"
        onSelectMaterial={vi.fn()}
        onRemoveMaterial={vi.fn()}
        outline={[]}
        pageHeadings={[]}
        activeHeadingId={null}
        onNavigateHeading={vi.fn()}
        refs={[]}
        transcript={[]}
        transcriptUnavailable={false}
        chaptersOnly={false}
        search=""
        onSearch={vi.fn()}
        activeLocator={1}
        annotationCount={0}
        unitCount={424}
        open
        onClose={vi.fn()}
        onNavigate={vi.fn()}
        bookmarks={[]}
        onRemoveBookmark={vi.fn()}
        onRefreshOutline={onRefreshOutline}
      />,
    )

    // 1. Clicking "Extract Smart TOC" when calibration times out surfaces the persistent banner.
    await user.click(screen.getByTestId('reader-extract-smart-toc-btn'))
    const banner = await screen.findByTestId('reader-smart-toc-calibration-banner')
    expect(banner).toHaveTextContent('80')
    expect(screen.getByTestId('reader-smart-toc-recalibrate-btn')).toBeInTheDocument()
    expect(onRefreshOutline).not.toHaveBeenCalled()

    // 2. Expand manual body page 1 input, enter 11, and apply -> sends body_page_one_physical_page: 11.
    await user.click(screen.getByTestId('reader-smart-toc-manual-toggle-btn'))
    await user.type(screen.getByTestId('reader-smart-toc-manual-page-input'), '11')
    await user.click(screen.getByTestId('reader-smart-toc-manual-apply-btn'))

    expect(smartTocMocks.extractBookSmartToc).toHaveBeenNthCalledWith(2, {
      material_id: 'scan-prob-1',
      force: true,
      body_page_one_physical_page: 11,
    })
    expect(onRefreshOutline).toHaveBeenCalledTimes(1)
  })

  it('renders calibration banner immediately on load when uncalibratedTocCount > 0 and recalibrates cached hints', async () => {
    smartTocMocks.extractBookSmartToc.mockReset()
    const user = userEvent.setup()
    const onRefreshOutline = vi.fn().mockResolvedValue(undefined)
    const pdfMaterial: ReadingLibraryMaterial = {
      ...baseMaterial,
      material_id: 'scan-prob-cached',
      filename: '概率论与数理统计(浙大四版).pdf',
      title: '概率论与数理统计(浙大四版)',
      render_mode: 'pdf',
      mime: 'application/pdf',
    }
    const pdfTab: ReadingWorkspaceTab = {
      material: pdfMaterial,
      tab_order: 0,
      pinned: false,
      opened: true,
      added_at: 1,
    }

    smartTocMocks.extractBookSmartToc.mockResolvedValueOnce({
      ok: true,
      doc_id: 'scan-prob-cached',
      material_id: 'scan-prob-cached',
      readiness_state: 'smart_toc_ready',
      toc_source: 'vision_smart_toc',
      printed_page_offset: 10,
      outline_count: 27,
      uncalibrated_count: 53,
      calibration_required: false,
      outline_preview: [],
      vision_required: false,
      message: '已校准 27 条章节目录。',
    })

    render(
      <SourceNavigator
        material={pdfMaterial}
        materials={[pdfTab]}
        activeMaterialId="scan-prob-cached"
        onSelectMaterial={vi.fn()}
        onRemoveMaterial={vi.fn()}
        outline={[]}
        pageHeadings={[]}
        activeHeadingId={null}
        onNavigateHeading={vi.fn()}
        refs={[]}
        transcript={[]}
        transcriptUnavailable={false}
        chaptersOnly={false}
        search=""
        onSearch={vi.fn()}
        activeLocator={1}
        annotationCount={0}
        unitCount={424}
        open
        onClose={vi.fn()}
        onNavigate={vi.fn()}
        bookmarks={[]}
        onRemoveBookmark={vi.fn()}
        onRefreshOutline={onRefreshOutline}
        uncalibratedTocCount={80}
      />,
    )

    expect(screen.getByTestId('reader-smart-toc-calibration-banner')).toHaveTextContent('80')
    await user.click(screen.getByTestId('reader-smart-toc-recalibrate-btn'))
    expect(smartTocMocks.extractBookSmartToc).toHaveBeenCalledWith({
      material_id: 'scan-prob-cached',
      force: true,
    })
    expect(onRefreshOutline).toHaveBeenCalledTimes(1)
  })
})
