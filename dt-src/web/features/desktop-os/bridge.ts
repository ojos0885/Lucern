'use client'

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'

export interface CaptureShortcutSuggestion {
  accelerator: string
  label: string
}

export interface ShortcutConflictDetail {
  accelerator: string
  displayLabel: string
  reason: string
  suggestions: CaptureShortcutSuggestion[]
}

export interface CaptureShortcutStatus {
  accelerator: string
  displayLabel: string
  enabled: boolean
  registered: boolean
  conflict: boolean
  conflictDetail: ShortcutConflictDetail | null
  suggestions: CaptureShortcutSuggestion[]
}

export interface CaptureShortcutSetResult extends CaptureShortcutStatus {
  ok: boolean
  error?: string
  conflictAccelerator?: string
  previousAccelerator?: string
}

export interface PopoutWindowInfo {
  id: string
  path: string
  title: string
  focused: boolean
}

export interface PopoutOpenResult {
  ok: boolean
  id?: string
  path?: string
  reused?: boolean
  openDurationMs?: number
  reason?: string
}

export interface PopoutFocusResult {
  ok: boolean
  focused: boolean
  id?: string | null
  count: number
}

export interface PopoutMergeResult {
  ok: boolean
  mergedCount: number
  lastPath: string | null
}

export interface CaptureHandoffPayload {
  latex: string
  coreLatex: string
  delimiterMode: string
  fallback: boolean
  savedPath: string
  imageDataUrl: string
  createdAt: number
}

export interface PdfHandoffPayload {
  filePath: string
  fileName: string
  sizeBytes: number
  imported: boolean
  materialId: string | null
  workspaceId?: string | null
  route: string
}

export interface TrayReviewState {
  online: boolean
  dueCount: number
  estimateMinutes: number
  updatedAt: number
}

export interface LucernDesktopBridge {
  platform?: string
  hasTitleBarOverlay?: boolean
  isPopout?: boolean
  openPopout?: (targetPath?: string) => Promise<PopoutOpenResult>
  focusPopout?: (id?: string) => Promise<PopoutFocusResult>
  mergePopouts?: () => Promise<PopoutMergeResult>
  listPopouts?: () => Promise<PopoutWindowInfo[]>
  triggerCapture?: () => Promise<{ ok: boolean; reason?: string }>
  getCaptureShortcut?: () => Promise<CaptureShortcutStatus>
  setCaptureShortcut?: (accelerator: string) => Promise<CaptureShortcutSetResult>
  onShortcutConflict?: (callback: (detail: ShortcutConflictDetail) => void) => () => void
  onCaptureHandoff?: (callback: (payload: CaptureHandoffPayload) => void) => () => void
  consumePendingCapture?: () => Promise<CaptureHandoffPayload | null>
  onPdfOpen?: (callback: (payload: PdfHandoffPayload) => void) => () => void
  consumePendingPdf?: () => Promise<PdfHandoffPayload | null>
  openWorkspacePath?: (targetPath: string) => Promise<{ ok: boolean; path?: string; reason?: string }>
  showItemInFolder?: (targetPath: string) => Promise<{ ok: boolean; path?: string; reason?: string }>
  getTrayReviewState?: () => Promise<TrayReviewState>
  onNavigateRoute?: (callback: (route: string) => void) => () => void
}

export function getLucernDesktopBridge(): LucernDesktopBridge | null {
  if (typeof window === 'undefined') return null
  const host = window as unknown as { lucernDesktop?: LucernDesktopBridge }
  return host.lucernDesktop ?? null
}

export function isDesktopOsPopoutAvailable(): boolean {
  const bridge = getLucernDesktopBridge()
  return Boolean(
    bridge &&
      typeof bridge.openPopout === 'function' &&
      typeof bridge.focusPopout === 'function' &&
      typeof bridge.mergePopouts === 'function',
  )
}

export function isDesktopOsCaptureAvailable(): boolean {
  const bridge = getLucernDesktopBridge()
  return Boolean(
    bridge &&
      typeof bridge.getCaptureShortcut === 'function' &&
      typeof bridge.setCaptureShortcut === 'function',
  )
}

/**
 * Convert a browser KeyboardEvent into an Electron accelerator string (e.g. `CommandOrControl+Alt+S`),
 * returning `null` if only modifier keys are pressed.
 */
export function keyboardEventToAccelerator(event: KeyboardEvent): string | null {
  const mods: string[] = []
  if (event.ctrlKey || event.metaKey) mods.push('CommandOrControl')
  if (event.altKey) mods.push('Alt')
  if (event.shiftKey) mods.push('Shift')
  if (mods.length === 0) return null

  const key = event.key
  if (['Control', 'Shift', 'Alt', 'Meta', 'OS', 'Dead', 'Process'].includes(key)) {
    return null
  }
  const code = typeof event.code === 'string' ? event.code : ''
  let normalized = ''
  if (/^Key([A-Z])$/.test(code)) {
    normalized = code.slice(3)
  } else if (/^Digit([0-9])$/.test(code)) {
    normalized = code.slice(5)
  } else if (/^F([1-9]|1[0-9]|2[0-4])$/.test(code)) {
    normalized = code
  } else if (code === 'Space') {
    normalized = 'Space'
  } else if (key.length === 1) {
    normalized = key.toUpperCase()
  } else if (key === ' ') {
    normalized = 'Space'
  } else if (/^F([1-9]|1[0-9]|2[0-4])$/i.test(key)) {
    normalized = key.toUpperCase()
  } else {
    normalized = key
  }

  if (!/^(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Space|Tab|Insert|Delete|Home|End|PageUp|PageDown|PrintScreen)$/.test(normalized)) {
    return null
  }
  return [...mods, normalized].join('+')
}

const subscribeNoop = () => () => {}
const getServerPopoutAvailable = () => false

/**
 * SSR-safe, zero-side-effect hook reporting whether desktop Pop-out window IPC
 * is exposed on `window.lucernDesktop`. Uses `useSyncExternalStore` so server
 * rendering and initial client hydration stay consistent without invoking IPC.
 */
export function useDesktopOsPopoutAvailable(): boolean {
  return useSyncExternalStore(
    subscribeNoop,
    isDesktopOsPopoutAvailable,
    getServerPopoutAvailable,
  )
}

export function useDesktopOsBridge() {
  const bridge = useSyncExternalStore(subscribeNoop, getLucernDesktopBridge, () => null)
  const [shortcutStatus, setShortcutStatus] = useState<CaptureShortcutStatus | null>(null)
  const [shortcutConflict, setShortcutConflict] = useState<ShortcutConflictDetail | null>(null)

  const refreshShortcut = useCallback(async () => {
    if (!bridge?.getCaptureShortcut) return null
    try {
      const next = await bridge.getCaptureShortcut()
      setShortcutStatus(next)
      setShortcutConflict(next.conflict ? next.conflictDetail : null)
      return next
    } catch {
      return null
    }
  }, [bridge])

  useEffect(() => {
    if (!bridge) return
    let active = true
    if (bridge.getCaptureShortcut) {
      void bridge
        .getCaptureShortcut()
        .then((next) => {
          if (!active) return
          setShortcutStatus(next)
          if (next.conflict && next.conflictDetail) {
            setShortcutConflict(next.conflictDetail)
          }
        })
        .catch(() => {})
    }
    const offConflict = bridge.onShortcutConflict?.((detail) => {
      if (active) setShortcutConflict(detail)
    })
    return () => {
      active = false
      offConflict?.()
    }
  }, [bridge])

  const updateCaptureShortcut = useCallback(
    async (accelerator: string): Promise<CaptureShortcutSetResult | null> => {
      if (!bridge?.setCaptureShortcut) return null
      const result = await bridge.setCaptureShortcut(accelerator)
      setShortcutStatus(result)
      setShortcutConflict(result.conflict ? result.conflictDetail : null)
      return result
    },
    [bridge],
  )

  const openPopout = useCallback(
    async (targetPath?: string) => {
      if (!bridge?.openPopout) return null
      return bridge.openPopout(targetPath)
    },
    [bridge],
  )

  const focusPopout = useCallback(
    async (id?: string) => {
      if (!bridge?.focusPopout) return null
      return bridge.focusPopout(id)
    },
    [bridge],
  )

  const mergePopouts = useCallback(async () => {
    if (!bridge?.mergePopouts) return null
    return bridge.mergePopouts()
  }, [bridge])

  const triggerCapture = useCallback(async () => {
    if (!bridge?.triggerCapture) return null
    return bridge.triggerCapture()
  }, [bridge])

  const clearConflict = useCallback(() => {
    setShortcutConflict(null)
  }, [])

  return {
    available: Boolean(bridge),
    popoutAvailable: Boolean(
      bridge &&
        typeof bridge.openPopout === 'function' &&
        typeof bridge.focusPopout === 'function' &&
        typeof bridge.mergePopouts === 'function',
    ),
    captureAvailable: Boolean(
      bridge &&
        typeof bridge.getCaptureShortcut === 'function' &&
        typeof bridge.setCaptureShortcut === 'function',
    ),
    isPopout: Boolean(bridge?.isPopout),
    shortcutStatus,
    shortcutConflict,
    refreshShortcut,
    updateCaptureShortcut,
    openPopout,
    focusPopout,
    mergePopouts,
    triggerCapture,
    clearConflict,
  }
}
