'use client'

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { browserStorage } from '@/shared/storage'

const NAVIGATOR_MIN = 184
const NAVIGATOR_MAX = 400
const COMPANION_MIN = 300
const READER_MIN = 360
const HANDLE = 5
export const COMPANION_DOCK_QUERY = '(min-width: 1200px)'
export function canDockCompanion(wide: boolean, frame: number, navigator: boolean) {
  const minimum = COMPANION_MIN + READER_MIN + HANDLE + (navigator ? NAVIGATOR_MIN + HANDLE : 0)
  return wide && (!frame || frame >= minimum)
}
export const READING_SIDEBAR_AUTOCOLLAPSE_MIN_WIDTH = 768
export const READING_TWO_COLUMN_MAX_WIDTH = 1440
export type ReadingLayoutPreset = 'reading' | 'discussion' | 'focus'

export function shouldAutoCollapseSidebarForReading(viewportWidth: number): boolean {
  return viewportWidth >= READING_SIDEBAR_AUTOCOLLAPSE_MIN_WIDTH
}

export function shouldEnforceTwoColumnReading(viewportWidth: number): boolean {
  return viewportWidth <= READING_TWO_COLUMN_MAX_WIDTH
}

export function readingLayoutPanels(preset: ReadingLayoutPreset, desktop: boolean) {
  return {
    navigatorOpen: preset === 'reading' && desktop,
    companionOpen: preset === 'discussion' || (preset === 'reading' && desktop),
  }
}
const clamp = (value: number, min: number, max: number) =>
  Math.round(Math.min(max, Math.max(min, value)))

/** Reserve the reader first; shrink side-panel floors only if the frame cannot fit them. */
export function readingPanelBounds(
  frame: number,
  navigatorOpen: boolean,
  companionOpen: boolean,
  preferredNavigator: number,
  preferredCompanion: number
) {
  const handles = (Number(navigatorOpen) + Number(companionOpen)) * HANDLE
  const minReader =
    navigatorOpen && companionOpen && frame >= 1220
      ? Math.max(READER_MIN, Math.ceil(frame * 0.52))
      : Math.min(READER_MIN, frame / 2)
  const available = Math.max(0, Math.floor(frame - handles - minReader))
  const floors = (navigatorOpen ? NAVIGATOR_MIN : 0) + (companionOpen ? COMPANION_MIN : 0)
  const scale = floors ? Math.min(1, available / floors) : 1
  const navigatorMin = navigatorOpen ? Math.floor(NAVIGATOR_MIN * scale) : 0
  const companionMin = companionOpen ? Math.floor(COMPANION_MIN * scale) : 0
  const navigatorMax = navigatorOpen ? Math.min(NAVIGATOR_MAX, available - companionMin) : 0
  const navigatorWidth = navigatorOpen ? clamp(preferredNavigator, navigatorMin, navigatorMax) : 0
  const companionMax = companionOpen ? available - navigatorWidth : 0
  const companionWidth = companionOpen ? clamp(preferredCompanion, companionMin, companionMax) : 0
  return {
    navigatorWidth,
    companionWidth,
    navigatorMin,
    // A drag may consume free reader space, but never displaces the other panel.
    navigatorMax: navigatorOpen ? Math.min(NAVIGATOR_MAX, available - companionWidth) : 0,
    companionMin,
    companionMax,
  }
}

function readWidth(key: string, fallback: number, min: number, max: number) {
  if (typeof window === 'undefined') return fallback
  const value = Number(browserStorage.readRaw('local', key))
  return Number.isFinite(value) && value >= min && value <= max ? value : fallback
}

export function useReadingPanelLayout({
  enabled,
  navigatorOpen: preferredNavigatorOpen,
  companionOpen,
  companionDocked: wide = true,
}: {
  enabled: boolean
  navigatorOpen: boolean
  companionOpen: boolean
  companionDocked?: boolean
}) {
  const [element, gridRef] = useState<HTMLDivElement | null>(null)
  const [frame, setFrame] = useState(0)
  const [navigatorWidth, setNavigatorWidth] = useState(() =>
    readWidth('dt.reader.navigatorWidth', 210, NAVIGATOR_MIN, NAVIGATOR_MAX)
  )
  const [companionWidth, setCompanionWidth] = useState(() =>
    readWidth('dt.reader.companionWidth', 380, COMPANION_MIN, 2400)
  )
  const [focus, setFocus] = useState<{ width?: number } | null>(null)
  const [twoColumnViewport, setTwoColumnViewport] = useState(false)
  useLayoutEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return
    const mq = window.matchMedia(`(max-width: ${READING_TWO_COLUMN_MAX_WIDTH}px)`)
    const update = () => setTwoColumnViewport(mq.matches)
    update()
    mq.addEventListener?.('change', update)
    return () => mq.removeEventListener?.('change', update)
  }, [])
  const rawNavigatorOpen = focus !== null && enabled && companionOpen ? false : preferredNavigatorOpen
  const navigatorOverlay = enabled && rawNavigatorOpen && companionOpen && twoColumnViewport
  const dockedNavigatorOpen = enabled && rawNavigatorOpen && !navigatorOverlay
  const companionDocked = canDockCompanion(wide, frame, dockedNavigatorOpen)
  const dockedCompanionOpen = companionDocked && companionOpen
  const companionFocus = focus !== null && enabled && dockedCompanionOpen
  const navigatorOpen = companionFocus ? false : preferredNavigatorOpen

  // A callback ref also observes a grid that appears after the loading screen.
  // Measure before paint to eliminate the 420px -> 380px initial column jump (CLS).
  useLayoutEffect(() => {
    if (!element) return
    const measure = () => setFrame(element.clientWidth)
    measure()
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure)
    observer?.observe(element)
    if (!observer) window.addEventListener("resize", measure)
    return () => {
      observer?.disconnect()
      if (!observer) window.removeEventListener("resize", measure)
    }
  }, [element])

  const bounds = readingPanelBounds(
    frame,
    dockedNavigatorOpen,
    dockedCompanionOpen,
    navigatorWidth,
    companionFocus ? (focus.width ?? frame / 2) : companionWidth
  )
  const exitFocus = useCallback(() => setFocus(null), [])
  const toggleFocus = useCallback(() => setFocus(current => (current ? null : {})), [])
  const applyPreset = useCallback((preset: ReadingLayoutPreset) => {
    setFocus(preset === 'discussion' && companionDocked ? {} : null)
    const next = readingLayoutPanels(preset, enabled)
    if (preset === 'reading' && !canDockCompanion(wide, frame, next.navigatorOpen)) next.companionOpen = false
    return next
  }, [enabled, companionDocked, wide, frame])
  const resizeNavigator = (width: number, commit = true) => {
    setNavigatorWidth(width)
    if (commit) browserStorage.writeRaw('local', 'dt.reader.navigatorWidth', String(width))
  }
  const resizeCompanion = (width: number, commit = true) => {
    if (companionFocus) {
      setFocus({ width })
    } else {
      setCompanionWidth(width)
      if (commit) browserStorage.writeRaw('local', 'dt.reader.companionWidth', String(width))
    }
  }
  const measured = enabled && frame > 0
  const gridTemplateColumns = measured
    ? [
        ...(dockedNavigatorOpen ? [`${bounds.navigatorWidth}px`, `${HANDLE}px`] : []),
        'minmax(0,1fr)',
        ...(dockedCompanionOpen ? [`${HANDLE}px`, `${bounds.companionWidth}px`] : []),
      ].join(' ')
    : undefined

  const [restorePreset, setRestorePreset] = useState<'reading' | 'discussion'>('reading')
  const toggleFocusShortcut = useCallback(
    (activePreset: ReadingLayoutPreset, onApply: (preset: ReadingLayoutPreset) => void) => {
      if (activePreset === 'focus') {
        onApply(restorePreset)
      } else {
        setRestorePreset(activePreset)
        onApply('focus')
      }
    },
    [restorePreset]
  )

  return {
    ...bounds,
    gridRef,
    companionDocked,
    gridStyle: gridTemplateColumns ? { gridTemplateColumns } : undefined,
    navigatorOpen,
    navigatorOverlay,
    showNavigatorHandle: dockedNavigatorOpen,
    showCompanionHandle: dockedCompanionOpen,
    companionFocus,
    toggleFocus,
    exitFocus,
    applyPreset,
    toggleFocusShortcut,
    restorePreset,
    setRestorePreset,
    resizeNavigator,
    resizeCompanion,
  }
}

export function useReadingFocusKey(
  enabled: boolean,
  activePreset: ReadingLayoutPreset,
  onToggle: () => void,
) {
  useEffect(() => {
    if (!enabled) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.repeat || event.isComposing || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || !event.shiftKey) return
      if (event.key.toLowerCase() !== 'f') return
      const target = event.target
      if (target instanceof Element && target.closest("input, textarea, select, [contenteditable='true']")) return
      event.preventDefault()
      onToggle()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [enabled, activePreset, onToggle])
}

export type ExclusiveReaderPanel = 'mindmap' | 'scratchpad'

/**
 * RL-4 viewport protection & right-rail coordinator:
 * - Auto-collapses the global left sidebar to a 62px rail once per workspace entry
 *   on desktop viewports >= 768px so the PDF view keeps full width.
 * - Coordinates exclusive reader panels ('mindmap' / 'scratchpad') with the
 *   navigator and companion rails so right-side drawers never stack side-by-side.
 * - Keeps <= 1440px viewports in a 2-column reading budget (document + at most one rail).
 */
export function useReadingViewportCoordinator({
  workspaceId,
  collapseSidebar,
  exitFocus,
  setNavigatorOpen,
  setCompanionOpen,
  preserveCompanionWithOverlayNav = false,
}: {
  workspaceId: string
  collapseSidebar?: () => void
  exitFocus: () => void
  setNavigatorOpen: (open: boolean) => void
  setCompanionOpen: (open: boolean) => void
  navigatorOpen?: boolean
  companionOpen?: boolean
  /** When true, opening the navigator at <=1440px floats it as a left overlay drawer instead of closing the docked companion. */
  preserveCompanionWithOverlayNav?: boolean
}) {
  const [closeExclusivePanelsNonce, setCloseExclusivePanelsNonce] = useState(0)
  const [exclusivePanelActive, setExclusivePanelActive] =
    useState<ExclusiveReaderPanel | null>(null)
  const autoCollapsedWorkspaceRef = useRef<string | null>(null)

  useEffect(() => {
    if (!collapseSidebar || autoCollapsedWorkspaceRef.current === workspaceId) return
    autoCollapsedWorkspaceRef.current = workspaceId
    if (
      typeof window !== 'undefined' &&
      window.matchMedia(`(min-width: ${READING_SIDEBAR_AUTOCOLLAPSE_MIN_WIDTH}px)`).matches
    ) {
      collapseSidebar()
    }
  }, [workspaceId, collapseSidebar])

  const closeReaderExclusivePanels = useCallback(() => {
    setExclusivePanelActive(null)
    setCloseExclusivePanelsNonce(n => n + 1)
  }, [])

  const toggleNavigator = useCallback(
    (open: boolean) => {
      exitFocus()
      if (open) {
        closeReaderExclusivePanels()
        if (
          !preserveCompanionWithOverlayNav &&
          typeof window !== 'undefined' &&
          window.matchMedia(`(max-width: ${READING_TWO_COLUMN_MAX_WIDTH}px)`).matches
        ) {
          setCompanionOpen(false)
        }
      }
      setNavigatorOpen(open)
    },
    [closeReaderExclusivePanels, exitFocus, preserveCompanionWithOverlayNav, setCompanionOpen, setNavigatorOpen]
  )

  const toggleCompanion = useCallback(
    (open: boolean) => {
      if (open) {
        closeReaderExclusivePanels()
        if (
          typeof window !== 'undefined' &&
          window.matchMedia(`(max-width: ${READING_TWO_COLUMN_MAX_WIDTH}px)`).matches
        ) {
          setNavigatorOpen(false)
        }
      }
      setCompanionOpen(open)
    },
    [closeReaderExclusivePanels, setCompanionOpen, setNavigatorOpen]
  )

  const handleExclusiveReaderPanelOpen = useCallback(
    (panel: ExclusiveReaderPanel) => {
      setExclusivePanelActive(panel)
      setNavigatorOpen(false)
      setCompanionOpen(false)
      if (
        typeof window !== 'undefined' &&
        window.matchMedia(`(min-width: ${READING_SIDEBAR_AUTOCOLLAPSE_MIN_WIDTH}px)`).matches
      ) {
        collapseSidebar?.()
      }
    },
    [collapseSidebar, setCompanionOpen, setNavigatorOpen]
  )

  const handleExclusiveReaderPanelClose = useCallback(
    (panel: ExclusiveReaderPanel) => {
      setExclusivePanelActive(current => (current === panel ? null : current))
    },
    []
  )

  return {
    closeExclusivePanelsNonce,
    exclusivePanelActive,
    closeReaderExclusivePanels,
    toggleNavigator,
    toggleCompanion,
    handleExclusiveReaderPanelOpen,
    handleExclusiveReaderPanelClose,
  }
}

/**
 * Closed-loop Growth XP for Immersive Reading:
 * 25s dwell -> reading_section, new annotation -> reading_note.
 */
export function useReadingClosedLoopXp(
  workspaceId: string,
  material: { material_id?: string; title?: string } | null | undefined,
  annotations: ReadonlyArray<{ annotation_id?: string; note?: string; quote?: string }>,
) {
  const prevAnnotationIdsRef = useRef<Set<string> | null>(null)
  const trackedMaterialIdRef = useRef<string>('')
  const materialId = material?.material_id || ''
  const materialTitle = material?.title || ''

  useEffect(() => {
    if (!materialId) return
    const now = new Date()
    const localDate = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
    const timer = window.setTimeout(() => {
      import('@/lib/study-style')
        .then(({ getStudyStyleMode }) => {
          if (getStudyStyleMode() === 'pure') return
          return import('@/lib/practice-api').then((mod) =>
            mod.recordLearningXpEvent?.({
              request_id: `reading-sec:${workspaceId}:${materialId}:${localDate}`,
              kind: 'reading_section',
              domain: 'reading',
              label: (materialTitle || 'Reading section').slice(0, 80),
            }),
          )
        })
        .catch(() => {})
    }, 25000)
    return () => window.clearTimeout(timer)
  }, [materialId, materialTitle, workspaceId])

  useEffect(() => {
    if (!materialId) {
      prevAnnotationIdsRef.current = null
      trackedMaterialIdRef.current = ''
      return
    }
    if (trackedMaterialIdRef.current !== materialId) {
      trackedMaterialIdRef.current = materialId
      prevAnnotationIdsRef.current = new Set(
        annotations.map((a) => a.annotation_id).filter((id): id is string => Boolean(id)),
      )
      return
    }
    const prevSet = prevAnnotationIdsRef.current ?? new Set<string>()
    for (const ann of annotations) {
      if (
        ann.annotation_id &&
        !ann.annotation_id.startsWith('pending') &&
        !prevSet.has(ann.annotation_id)
      ) {
        prevSet.add(ann.annotation_id)
        const text = (ann.note || ann.quote || '').trim()
        if (text.length >= 4) {
          import('@/lib/study-style')
            .then(({ getStudyStyleMode }) => {
              if (getStudyStyleMode() === 'pure') return
              return import('@/lib/practice-api').then((mod) =>
                mod.recordLearningXpEvent?.({
                  request_id: `reading-note:${ann.annotation_id}`,
                  kind: 'reading_note',
                  domain: 'reading',
                  label: text.slice(0, 80),
                }),
              )
            })
            .catch(() => {})
        }
      }
    }
    prevAnnotationIdsRef.current = prevSet
  }, [annotations, materialId])
}
