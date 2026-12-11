import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, renderHook, waitFor } from '@testing-library/react'
import { resetFocusRevalidateForTest } from '@/lib/focus-revalidate'

const apiMocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}))

vi.mock('@/lib/api', () => ({
  apiFetch: (...args: unknown[]) => apiMocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}))

import { moduleRouteAvailable, useModules, type ModuleStatus } from '@/hooks/useModules'

const reading: ModuleStatus = {
  id: 'reading', installed: false, enabled: false, ready: false,
  navigation: ['/learning/reading', '/learning/watching'], issues: [],
}

describe('module navigation ownership', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    resetFocusRevalidateForTest()
    apiMocks.apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({ modules: [reading] }),
    })
  })

  afterEach(() => {
    cleanup()
  })

  it('blocks absent module pages including nested direct URLs', () => {
    expect(moduleRouteAvailable('/learning/reading/materials/item', [reading])).toBe(false)
    expect(moduleRouteAvailable('/learning/watching', [reading])).toBe(false)
    expect(moduleRouteAvailable('/chat', [reading])).toBe(true)
    expect(moduleRouteAvailable('/learning/reading-list', [reading])).toBe(true)
  })

  it('distinguishes enabled modules from execution readiness', () => {
    expect(moduleRouteAvailable('/learning/reading', [{ ...reading, installed: true, enabled: true }])).toBe(true)
    expect(moduleRouteAvailable('/learning/reading', [{ ...reading, installed: true }])).toBe(false)
  })

  it('debounces window focus reloads behind a 60s cooldown', async () => {
    const { result } = renderHook(() => useModules())
    await waitFor(() => expect(result.current.modules).not.toBeNull())
    const initialCalls = apiMocks.apiFetch.mock.calls.length

    window.dispatchEvent(new Event('focus'))
    window.dispatchEvent(new Event('focus'))
    await new Promise(resolve => setTimeout(resolve, 350))

    expect(apiMocks.apiFetch.mock.calls.length).toBe(initialCalls)
  })
})
