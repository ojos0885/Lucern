import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { AppShellProvider, useAppShell } from '@/context/AppShellContext'
import { LANGUAGE_STORAGE_KEY, RESPONSE_LANGUAGE_STORAGE_KEY } from '@/context/app-shell-storage'
import { apiFetch } from '@/lib/api'
import { setTheme, THEME_STORAGE_KEY } from '@/lib/theme'

// This fixture exercises language adoption, independently of auth bootstrap.
vi.mock('@/lib/auth', () => ({ fetchAuthStatus: vi.fn(async () => null) }))
vi.mock('@/lib/api', () => ({
  apiFetch: vi.fn(),
  apiUrl: (path: string) => path,
}))

function LanguageProbe() {
  const { language, languageReady } = useAppShell()
  return (
    <output data-testid="language" data-ready={languageReady}>
      {language}
    </output>
  )
}

beforeEach(() => {
  localStorage.clear()
  vi.mocked(apiFetch).mockReset()
  vi.mocked(apiFetch).mockResolvedValue({
    ok: true,
    json: async () => ({ language: 'zh', response_language: 'en' }),
  } as Response)
})

afterEach(() => cleanup())

it('adopts the saved theme even when both language choices already exist', async () => {
  localStorage.setItem(LANGUAGE_STORAGE_KEY, 'zh')
  localStorage.setItem(RESPONSE_LANGUAGE_STORAGE_KEY, 'zh')
  vi.mocked(apiFetch).mockResolvedValue({ ok: true, json: async () => ({ language: 'zh', theme: 'glacier' }) } as Response)
  render(<AppShellProvider><LanguageProbe /></AppShellProvider>)
  await waitFor(() => expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light'))
  expect(document.documentElement).toHaveClass('theme-light')
})

it('does not let a late server preference overwrite a local system choice', async () => {
  let resolve!: (value: Response) => void
  vi.mocked(apiFetch).mockReturnValue(new Promise(value => { resolve = value }))
  render(<AppShellProvider><LanguageProbe /></AppShellProvider>)
  setTheme('system')
  resolve({ ok: true, json: async () => ({ language: 'en', theme: 'dark' }) } as Response)
  await waitFor(() => expect(screen.getByTestId('language')).toHaveAttribute('data-ready', 'true'))
  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system')
  expect(document.documentElement).not.toHaveClass('dark')
})

it('adopts Chinese UI and English output preferences from the server on a new browser', async () => {
  render(
    <AppShellProvider>
      <LanguageProbe />
    </AppShellProvider>
  )

  await waitFor(() => {
    expect(screen.getByTestId('language')).toHaveTextContent('zh')
    expect(screen.getByTestId('language')).toHaveAttribute('data-ready', 'true')
  })
  expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('zh')
  expect(localStorage.getItem(RESPONSE_LANGUAGE_STORAGE_KEY)).toBe('en')
})

it("keeps a browser's English UI choice while adopting its missing Chinese output preference", async () => {
  localStorage.setItem(LANGUAGE_STORAGE_KEY, 'en')
  vi.mocked(apiFetch).mockResolvedValue({
    ok: true,
    json: async () => ({ language: 'zh', response_language: 'zh' }),
  } as Response)
  render(
    <AppShellProvider>
      <LanguageProbe />
    </AppShellProvider>
  )

  await waitFor(() => {
    expect(screen.getByTestId('language')).toHaveTextContent('en')
    expect(screen.getByTestId('language')).toHaveAttribute('data-ready', 'true')
  })
  expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('en')
  expect(localStorage.getItem(RESPONSE_LANGUAGE_STORAGE_KEY)).toBe('zh')
})

it('does not abort /api/settings/ui after 300ms so slow cold starts still adopt Chinese output language', async () => {
  vi.useFakeTimers()
  try {
    let resolveFetch!: (value: Response) => void
    let capturedSignal: AbortSignal | undefined
    vi.mocked(apiFetch).mockImplementationOnce((_url, init) => {
      capturedSignal = init?.signal as AbortSignal | undefined
      return new Promise((resolve) => {
        resolveFetch = resolve
      })
    })

    render(
      <AppShellProvider>
        <LanguageProbe />
      </AppShellProvider>
    )

    // Advance past the 300ms first-paint release timer; request must NOT be aborted.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(screen.getByTestId('language')).toHaveAttribute('data-ready', 'true')
    expect(capturedSignal?.aborted).toBe(false)

    await act(async () => {
      resolveFetch({
        ok: true,
        json: async () => ({ language: 'zh', theme: 'light' }),
      } as Response)
      await vi.runAllTicks()
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('zh')
    expect(localStorage.getItem(RESPONSE_LANGUAGE_STORAGE_KEY)).toBe('zh')
    expect(screen.getByTestId('language')).toHaveTextContent('zh')
  } finally {
    vi.useRealTimers()
  }
})
