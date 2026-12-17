import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { CommandPalette } from '@/components/sidebar/CommandPalette'
import {
  DesktopShortcutCard,
  keyboardEventToAccelerator,
  useDesktopOsPopoutAvailable,
} from '@/features/desktop-os'
import { initI18n } from '@/i18n/init'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/features/capabilities/useCapabilityCatalog', () => ({
  useCapabilityFilter: () => null,
}))
vi.mock('@/hooks/useLearningIndex', () => ({
  useLearningIndex: () => ({
    sources: { books: [], mastery: [], reading: [], watching: [], practice: [] },
  }),
}))

initI18n('en')
Element.prototype.scrollIntoView = vi.fn()

type HostWindow = Window & { lucernDesktop?: Record<string, unknown> }

afterEach(() => {
  delete (window as HostWindow).lucernDesktop
})

describe('desktop-os CommandPalette & shortcut bridge', () => {
  it('hides desktop pop-out commands completely in non-desktop web mode', () => {
    delete (window as HostWindow).lucernDesktop
    render(
      <CommandPalette
        open
        onClose={vi.fn()}
        categories={[]}
        allowedSurfaces={null}
        sessions={[]}
        onSelectSession={vi.fn()}
        onNewChat={vi.fn()}
      />,
    )

    expect(screen.queryByText('Desktop Windows')).toBeNull()
    expect(screen.queryByText('Open current study page in secondary pop-out window')).toBeNull()
    expect(screen.queryByText('Focus secondary pop-out window')).toBeNull()
    expect(screen.queryByText('Merge all pop-out windows')).toBeNull()
  })

  it('registers and executes the 3 desktop window commands when window.lucernDesktop is present', () => {
    const openPopout = vi.fn().mockResolvedValue({ ok: true })
    const focusPopout = vi.fn().mockResolvedValue({ ok: true, focused: true, count: 1 })
    const mergePopouts = vi.fn().mockResolvedValue({ ok: true, mergedCount: 1, lastPath: '/chat' })
    const onClose = vi.fn()

    ;(window as HostWindow).lucernDesktop = {
      platform: 'win32',
      openPopout,
      focusPopout,
      mergePopouts,
    }

    const { rerender } = render(
      <CommandPalette
        open
        onClose={onClose}
        categories={[]}
        allowedSurfaces={null}
        sessions={[]}
        onSelectSession={vi.fn()}
        onNewChat={vi.fn()}
      />,
    )

    expect(screen.getByText('Desktop Windows')).toBeTruthy()
    fireEvent.click(screen.getByText('Open current study page in secondary pop-out window'))
    expect(openPopout).toHaveBeenCalledTimes(1)
    expect(onClose).toHaveBeenCalledTimes(1)

    rerender(
      <CommandPalette
        open
        onClose={onClose}
        categories={[]}
        allowedSurfaces={null}
        sessions={[]}
        onSelectSession={vi.fn()}
        onNewChat={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByText('Focus secondary pop-out window'))
    expect(focusPopout).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByText('Merge all pop-out windows'))
    expect(mergePopouts).toHaveBeenCalledTimes(1)
  })

  it('uses SSR-safe useSyncExternalStore server snapshot (false) with zero shortcut IPC side effects in CommandPalette', () => {
    const getCaptureShortcut = vi.fn().mockResolvedValue({})
    const onShortcutConflict = vi.fn(() => () => {})

    ;(window as HostWindow).lucernDesktop = {
      platform: 'win32',
      openPopout: vi.fn().mockResolvedValue({ ok: true }),
      focusPopout: vi.fn().mockResolvedValue({ ok: true, focused: true, count: 1 }),
      mergePopouts: vi.fn().mockResolvedValue({ ok: true, mergedCount: 0, lastPath: null }),
      getCaptureShortcut,
      onShortcutConflict,
    }

    function Probe() {
      const available = useDesktopOsPopoutAvailable()
      return <span data-popout={String(available)}>{available ? 'yes' : 'no'}</span>
    }

    // Server render must use getServerSnapshot -> false (zero hydration mismatch with SSR HTML)
    expect(renderToStaticMarkup(<Probe />)).toContain('data-popout="false"')

    // Client render reads live window.lucernDesktop -> true
    const { unmount } = render(<Probe />)
    expect(screen.getByText('yes')).toBeTruthy()
    unmount()

    // Mounting CommandPalette must expose pop-out commands WITHOUT triggering shortcut IPC side effects
    render(
      <CommandPalette
        open
        onClose={vi.fn()}
        categories={[]}
        allowedSurfaces={null}
        sessions={[]}
        onSelectSession={vi.fn()}
        onNewChat={vi.fn()}
      />,
    )
    expect(screen.getByText('Desktop Windows')).toBeTruthy()
    expect(getCaptureShortcut).not.toHaveBeenCalled()
    expect(onShortcutConflict).not.toHaveBeenCalled()
  })

  it('converts keyboard events to accelerators and renders DesktopShortcutCard conflict banner', async () => {
    const evt = new KeyboardEvent('keydown', { key: 's', ctrlKey: true, altKey: true })
    expect(keyboardEventToAccelerator(evt)).toBe('CommandOrControl+Alt+S')
    // Shifted digit (key='!', code='Digit1') and Option+S (key='ß', code='KeyS') must still resolve cleanly
    const shiftDigit = new KeyboardEvent('keydown', { key: '!', code: 'Digit1', ctrlKey: true, shiftKey: true })
    expect(keyboardEventToAccelerator(shiftDigit)).toBe('CommandOrControl+Shift+1')
    const altMangled = new KeyboardEvent('keydown', { key: 'ß', code: 'KeyS', altKey: true, shiftKey: true })
    expect(keyboardEventToAccelerator(altMangled)).toBe('Alt+Shift+S')
    const bare = new KeyboardEvent('keydown', { key: 's' })
    expect(keyboardEventToAccelerator(bare)).toBeNull()

    const setCaptureShortcut = vi.fn().mockResolvedValue({
      ok: true,
      accelerator: 'CommandOrControl+Shift+S',
      displayLabel: 'Ctrl+Shift+S',
      enabled: true,
      registered: true,
      conflict: false,
      conflictDetail: null,
      suggestions: [],
    })
    ;(window as HostWindow).lucernDesktop = {
      platform: 'win32',
      getCaptureShortcut: vi.fn().mockResolvedValue({
        accelerator: 'CommandOrControl+Alt+S',
        displayLabel: 'Ctrl+Alt+S',
        enabled: true,
        registered: false,
        conflict: true,
        conflictDetail: {
          accelerator: 'CommandOrControl+Alt+S',
          displayLabel: 'Ctrl+Alt+S',
          reason: 'os_conflict',
          suggestions: [{ accelerator: 'CommandOrControl+Shift+S', label: 'Ctrl+Shift+S' }],
        },
        suggestions: [{ accelerator: 'CommandOrControl+Shift+S', label: 'Ctrl+Shift+S' }],
      }),
      setCaptureShortcut,
      triggerCapture: vi.fn().mockResolvedValue({ ok: true }),
      onShortcutConflict: () => () => {},
    }

    render(<DesktopShortcutCard />)
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeTruthy()
    })
    fireEvent.click(screen.getByText('Ctrl+Shift+S'))
    await waitFor(() => {
      expect(setCaptureShortcut).toHaveBeenCalledWith('CommandOrControl+Shift+S')
    })
  })
})
