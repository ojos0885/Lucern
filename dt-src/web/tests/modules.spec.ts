import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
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
    vi.unstubAllGlobals()
    vi.useRealTimers()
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

  it('recovers one temporary startup failure and shares it with every route guard', async () => {
    apiMocks.apiFetch.mockResolvedValueOnce({ ok: false, status: 503 })
    const gates = [renderHook(() => useModules()), renderHook(() => useModules())]
    for (const gate of gates) expect(gate.result.current.available('/learning/reading')).toBe(false)
    await waitFor(() => expect(gates[0].result.current.modules).toEqual([reading]))
    expect(gates[1].result.current.modules).toEqual([reading])
    expect(gates[1].result.current.available('/learning/reading')).toBe(false)
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(2)
    expect(apiMocks.apiFetch.mock.calls[0][0]).toBe('/api/modules?view=navigation')
  })

  it('keeps a shared startup request alive through a slow server and transient gateway errors', async () => {
    const a = renderHook(() => useModules())
    const b = renderHook(() => useModules())
    await waitFor(() => expect(a.result.current.modules).not.toBeNull())
    vi.useFakeTimers()
    apiMocks.apiFetch.mockClear()
      .mockRejectedValueOnce(new TypeError('connection refused'))
      .mockRejectedValueOnce(new DOMException('timed out', 'TimeoutError'))
    for (const status of [500, 502, 503, 504]) apiMocks.apiFetch.mockResolvedValueOnce({ ok: false, status })
    act(() => { a.result.current.reload(); b.result.current.reload() })
    await act(async () => { await vi.advanceTimersByTimeAsync(349) })
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(1)
    expect(apiMocks.apiFetch.mock.calls[0][1].timeoutMs).toBeGreaterThan(22_000)
    await act(async () => { await vi.advanceTimersByTimeAsync(700) })
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(2)
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000) })
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(7)
    expect(a.result.current.modules).toEqual([reading])
    expect(b.result.current.error).toBe(false)
  })

  it('survives desktop admission holding the navigation request for longer than a minute', async () => {
    const gate = renderHook(() => useModules())
    await waitFor(() => expect(gate.result.current.modules).not.toBeNull())
    vi.stubGlobal('deeptutorDesktop', { platform: 'win32' })
    vi.useFakeTimers()
    const timeout = (_url: string, { timeoutMs }: { timeoutMs: number }) => new Promise((_, reject) => {
      setTimeout(() => reject(new DOMException('timed out', 'TimeoutError')), timeoutMs)
    })
    apiMocks.apiFetch.mockClear().mockImplementationOnce(timeout).mockImplementationOnce(timeout)
    act(() => gate.result.current.reload())
    await act(async () => { await vi.advanceTimersByTimeAsync(65_000) })
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(3)
    expect(gate.result.current.modules).toEqual([reading])
    expect(gate.result.current.error).toBe(false)
  })

  it.each(['online', 'manual'])('bounds retries and recovers every mounted guard on %s', async recovery => {
    const a = renderHook(() => useModules())
    const b = renderHook(() => useModules())
    await waitFor(() => expect(a.result.current.modules).not.toBeNull())
    vi.useFakeTimers()
    apiMocks.apiFetch.mockClear().mockRejectedValue(new TypeError('offline'))
    act(() => { a.result.current.reload(); b.result.current.reload() })
    await act(async () => { await vi.advanceTimersByTimeAsync(22_000) })
    expect(a.result.current.error).toBe(false)
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000) })
    expect(a.result.current.error).toBe(true)
    expect(b.result.current.error).toBe(true)
    expect(b.result.current.modules).toBeNull()
    const attempts = apiMocks.apiFetch.mock.calls.length
    expect(attempts).toBeGreaterThan(2)
    expect(attempts).toBeLessThan(20)
    const fallback = renderHook(() => useModules())
    expect(fallback.result.current.error).toBe(true)
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(attempts)
    apiMocks.apiFetch.mockResolvedValue({ ok: true, json: async () => ({ modules: [reading] }) })
    await act(async () => {
      if (recovery === 'manual') b.result.current.reload()
      else window.dispatchEvent(new Event('online'))
    })
    expect(a.result.current.modules).toEqual([reading])
    expect(b.result.current.error).toBe(false)
    expect(fallback.result.current.error).toBe(false)
    window.dispatchEvent(new Event('online'))
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(attempts + 1)
  })

  it.each([401, 403, 429, 200])('blocks denial or malformed inventory without a retry for %i', async status => {
    const gate = renderHook(() => useModules())
    await waitFor(() => expect(gate.result.current.modules).not.toBeNull())
    apiMocks.apiFetch.mockClear()
    apiMocks.apiFetch.mockResolvedValueOnce({ ok: status === 200, status, json: async () => ({}) })
    act(() => gate.result.current.reload())
    await waitFor(() => expect(gate.result.current.error).toBe(true))
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(1)
    expect(gate.result.current.available('/chat')).toBe(false)
    gate.unmount()
    const next = renderHook(() => useModules())
    await waitFor(() => expect(next.result.current.modules).toEqual([reading]))
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(2)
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
