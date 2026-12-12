import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useEffect } from 'react'
import { initI18n } from '@/i18n/init'
import { updateRecoveryPrincipal } from '@/lib/recovery-principal'
import { SettingsProvider, useSettings } from '@/features/settings/store/SettingsStore'
import CapabilitiesSettingsPage from '@/features/settings/sections/CapabilitiesSettingsSection'
import NotebookPage from '@/app/(utility)/notebooks/NotebooksRoute'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AudioVoiceInterruptBar } from '@/features/audio-interrupt/components/AudioVoiceInterruptBar'
import { streamAudioInterruptQa } from '@/features/audio-interrupt/transport/interrupt-sse'

const { fetchStream, settingsApi, navigation } = vi.hoisted(() => ({
  fetchStream: vi.fn(),
  settingsApi: vi.fn(),
  navigation: { query: '', notebookId: '', router: { push: vi.fn(), replace: vi.fn() } },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => navigation.router,
  useParams: () => ({ notebookId: navigation.notebookId }),
  useSearchParams: () => new URLSearchParams(navigation.query),
  usePathname: () => '/notebooks',
}))
vi.mock('@/lib/api', async original => ({
  ...(await original<typeof import('@/lib/api')>()),
  apiUrl: (path: string) => path,
  apiFetch: settingsApi,
}))
vi.mock('@/context/AppShellContext', () => ({
  useAppShell: () => ({
    codeBlockTheme: 'github',
    codeBlockShowLineNumbers: false,
    codeBlockWrapLongLines: false,
  }),
}))
vi.mock('@/shared/api/client', async original => ({
  ...(await original<typeof import('@/shared/api/client')>()),
  apiFetch: fetchStream,
}))
const library = vi.hoisted(() => ({
  courses: vi.fn(),
  attach: vi.fn(),
  list: vi.fn(),
  detail: vi.fn(),
  create: vi.fn(),
}))
vi.mock('@/lib/courses-api', async load => ({
  ...(await load<typeof import('@/lib/courses-api')>()),
  listCourses: library.courses,
  attachCourseResource: library.attach,
}))
vi.mock('@/lib/notebook-api', async load => ({
  ...(await load<typeof import('@/lib/notebook-api')>()),
  listNotebooks: library.list,
  getNotebook: library.detail,
  createNotebook: library.create,
  readCachedNotebooks: () => undefined,
  readCachedNotebook: () => undefined,
}))
vi.mock('@/hooks/useVoiceRecorder', () => ({
  useVoiceRecorder: () => ({ state: 'idle', error: null, clearError: vi.fn() }),
}))

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((yes, no) => {
    resolve = yes
    reject = no
  })
  return { promise, resolve, reject }
}

const terminal =
  'event: done\r\ndata: {"citations":[],"voice_degraded":false,"tts_tier_used":"none","resume_hint_ms":7250}\r\n\r\n'
const delta = 'event: text_delta\r\ndata: {"delta":"分片"}\r\n\r\n'
const question = 'Why is this true?'

function byteResponse(text: string) {
  const bytes = new TextEncoder().encode(text)
  return new Response(
    new ReadableStream<Uint8Array>({
      start(controller) {
        // Split both multibyte characters and the CRLF frame boundary.
        for (const byte of bytes) controller.enqueue(Uint8Array.of(byte))
        controller.close()
      },
    })
  )
}

async function ask() {
  const resume = vi.fn()
  const pause = vi.fn()
  const view = render(
    <AudioVoiceInterruptBar
      episodeId="lesson"
      language="en"
      currentTimeSec={12}
      activeSegment={null}
      activeIndex={0}
      onPauseMainAudio={pause}
      onResumeMainAudio={resume}
    />
  )
  fireEvent.click(screen.getByTestId('audio-interrupt-text-btn'))
  fireEvent.change(screen.getByTestId('audio-interrupt-text-input'), {
    target: { value: question },
  })
  await act(async () => {
    fireEvent.click(screen.getByTestId('audio-interrupt-text-submit'))
  })
  expect(pause).toHaveBeenCalledTimes(1)
  return { ...view, resume }
}

async function finishResume() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1000)
  })
  expect(screen.getByTestId('audio-voice-interrupt-bar')).toHaveAttribute(
    'data-interrupt-state',
    'IDLE_OR_PLAYING'
  )
}

describe('Podcast interruption recovery', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    fetchStream.mockReset()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it.each([
    'partial',
    'no separator',
    'invalid JSON',
    'missing completion fields',
    'reader error',
    'upstream abort',
  ])('resumes once and offers an explicit retry after %s', async failure => {
    const body =
      failure === 'reader error' || failure === 'upstream abort'
        ? new Response(
            new ReadableStream<Uint8Array>({
              pull(controller) {
                controller.error(
                  failure === 'upstream abort'
                    ? new DOMException('reset', 'AbortError')
                    : new Error('reset')
                )
              },
            })
          )
        : byteResponse(
            delta +
              (failure === 'partial'
                ? terminal.slice(0, 26)
                : failure === 'no separator'
                  ? terminal.trimEnd()
                  : failure === 'missing completion fields'
                    ? 'event: done\ndata: {}\n\n'
                    : 'event: done\ndata: {oops}\n\n')
          )
    fetchStream.mockResolvedValueOnce(body)
    const { resume } = await ask()
    await finishResume()
    expect(resume).toHaveBeenCalledTimes(1)
    expect(resume).toHaveBeenCalledWith(10500)
    const error = screen.getByRole('alert')
    expect(error).toHaveTextContent(/interrupt/i)
    expect(fetchStream).toHaveBeenCalledTimes(1)
    fetchStream.mockResolvedValueOnce(byteResponse(terminal))
    await act(async () => {
      fireEvent.click(within(error).getByRole('button', { name: 'Retry' }))
    })
    expect(fetchStream).toHaveBeenCalledTimes(2)
    expect(JSON.parse(fetchStream.mock.calls[1][1].body).question).toBe(question)
    await finishResume()
    expect(resume).toHaveBeenCalledTimes(2)
    expect(resume).toHaveBeenLastCalledWith(7250)
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('decodes fragmented Unicode and finishes on the first complete done without audio', async () => {
    fetchStream.mockResolvedValueOnce(byteResponse(delta + terminal + terminal))
    const { resume } = await ask()
    expect(screen.getByTestId('audio-interrupt-answer-text')).toHaveTextContent('分片')
    await finishResume()
    expect(resume).toHaveBeenCalledTimes(1)
    expect(resume).toHaveBeenCalledWith(7250)
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('ignores a late done after Escape even if fetch disregards cancellation', async () => {
    const late = deferred<Response>()
    fetchStream.mockReturnValueOnce(late.promise)
    const { resume } = await ask()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(fetchStream.mock.calls[0][1].signal.aborted).toBe(true)
    await act(async () => {
      late.resolve(byteResponse(delta + terminal))
    })
    await finishResume()
    expect(resume).toHaveBeenCalledTimes(1)
    expect(resume).toHaveBeenCalledWith(10500)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByTestId('audio-interrupt-answer-text')).toBeNull()
  })

  it('stops reading at a complete done even if the server keeps the socket open', async () => {
    const cancel = vi.fn()
    fetchStream.mockResolvedValueOnce(
      new Response(
        new ReadableStream<Uint8Array>({
          start(controller) {
            controller.enqueue(new TextEncoder().encode(terminal + terminal))
          },
          cancel,
        })
      )
    )
    const { resume } = await ask()
    await finishResume()
    expect(cancel).toHaveBeenCalledTimes(1)
    expect(resume).toHaveBeenCalledTimes(1)
    expect(resume).toHaveBeenCalledWith(7250)
  })

  it('ignores an obsolete request failure while a newer question is streaming', async () => {
    const first = deferred<Response>()
    const second = deferred<Response>()
    fetchStream.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { resume } = await ask()
    fireEvent.click(screen.getByTestId('audio-interrupt-text-btn'))
    fireEvent.change(screen.getByTestId('audio-interrupt-text-input'), {
      target: { value: 'Next question' },
    })
    fireEvent.click(screen.getByTestId('audio-interrupt-text-submit'))
    expect(fetchStream.mock.calls[0][1].signal.aborted).toBe(true)
    expect(fetchStream.mock.calls[1][1].signal.aborted).toBe(false)
    await act(async () => {
      first.reject(new Error('stale response'))
      await vi.advanceTimersByTimeAsync(1000)
    })
    expect(resume).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).toBeNull()
    await act(async () => {
      second.resolve(byteResponse(terminal))
    })
    await finishResume()
    expect(resume).toHaveBeenCalledTimes(1)
    expect(resume).toHaveBeenCalledWith(7250)
  })

  it('discards a failed turn and its timed resume when the episode changes', async () => {
    fetchStream.mockResolvedValueOnce(byteResponse(delta))
    const { resume, rerender } = await ask()
    expect(screen.getByRole('alert')).toBeVisible()
    rerender(
      <AudioVoiceInterruptBar
        episodeId="different"
        language="en"
        currentTimeSec={0}
        activeSegment={null}
        activeIndex={0}
        onPauseMainAudio={vi.fn()}
        onResumeMainAudio={resume}
      />
    )
    await finishResume()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(resume).not.toHaveBeenCalled()
    expect(fetchStream).toHaveBeenCalledTimes(1)
  })

  it('allows Escape to leave the retry editor without replaying a question', async () => {
    fetchStream.mockResolvedValueOnce(byteResponse(delta))
    const { resume } = await ask()
    await finishResume()
    fireEvent.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Ask by text' }))
    expect(screen.getByTestId('audio-interrupt-text-input')).toHaveValue(question)
    fireEvent.keyDown(window, { key: 'Escape' })
    fireEvent.keyDown(window, { key: 'Escape' })
    await finishResume()
    expect(resume).toHaveBeenCalledTimes(2)
    expect(fetchStream).toHaveBeenCalledTimes(1)
  })

  it('rejects an unterminated event even on the buffered response path', async () => {
    fetchStream.mockResolvedValueOnce({
      ok: true,
      body: null,
      text: async () => terminal.trimEnd(),
    })
    const onDone = vi.fn()
    await expect(
      streamAudioInterruptQa(
        'lesson',
        {
          current_time_ms: 0,
          segment_index: 0,
          language: 'en',
          question,
        },
        { onDone }
      )
    ).rejects.toThrow(/done/i)
    expect(onDone).not.toHaveBeenCalled()
  })
})

function capabilities(rounds: number) {
  const block = { temperature: 0.3, max_tokens: 2048 }
  return {
    chat: {
      temperature: 0.6,
      max_rounds: rounds,
      stage_budgets: { exploring: 900, responding: 1200 },
    },
    solve: { ...block, max_rounds: 6, max_replans: 2 },
    research: {
      ...block,
      researching: {
        note_agent_mode: 'auto',
        tool_timeout: 30,
        tool_max_retries: 2,
        paper_search_years_limit: 5,
      },
    },
    question: {
      ...block,
      exploring: {
        max_iterations: 4,
        tool_summarizer: { enabled: true, max_tokens: 512 },
      },
    },
    co_writer: block,
    vision_solver: block,
    visualize: block,
  }
}

let settings: ReturnType<typeof useSettings>
function SettingsProbe() {
  const value = useSettings()
  useEffect(() => {
    settings = value
  }, [value])
  return <output data-testid="draft-state">{value.draftState}</output>
}

function SettingsPage({ visible = true }: { visible?: boolean }) {
  return (
    <SettingsProvider>
      <SettingsProbe />
      {visible && <CapabilitiesSettingsPage />}
    </SettingsProvider>
  )
}

const roundsInput = () => screen.getAllByRole('spinbutton')[1]
const editRounds = (n: number) => fireEvent.change(roundsInput(), { target: { value: String(n) } })

describe('Capability drafts', () => {
  let live: ReturnType<typeof capabilities>
  const writes: Array<ReturnType<typeof capabilities>> = []
  const reads: Array<RequestInit> = []
  const nextRead = vi.fn()
  const nextWrite = vi.fn()
  beforeEach(async () => {
    await initI18n().changeLanguage('en')
    live = capabilities(8)
    writes.length = reads.length = 0
    nextRead.mockReset()
    nextWrite.mockReset()
    settingsApi.mockImplementation(async (url: string, init: RequestInit = {}) => {
      if (url === '/api/settings') {
        return Response.json({
          pending: null,
          ui: { theme: 'light', language: 'en', response_language: 'en' },
        })
      }
      if (url !== '/api/capabilities/settings') return Response.json({})
      if (init.method === 'PUT') {
        const sent = JSON.parse(String(init.body))
        writes.push(sent)
        const reply = await nextWrite()
        live = sent
        return reply ?? Response.json(live)
      }
      reads.push(init)
      return nextRead() ?? Response.json(live)
    })
  })

  it.each([12, 8])(
    "keeps edit B (%i) through A's acknowledgement and a remount, then sends B",
    async b => {
      const ack = deferred<Response>()
      nextWrite.mockReturnValueOnce(ack.promise)
      const view = render(<SettingsPage />)
      await waitFor(() => expect(roundsInput()).toHaveValue(8))
      editRounds(10)
      let applying!: Promise<void>
      await act(async () => {
        applying = settings.applyCatalog()
      })
      expect(writes.map(w => w.chat.max_rounds)).toEqual([10])
      editRounds(b)
      expect(settings.draftState).toBe('unsaved')
      if (b === 8) view.rerender(<SettingsPage visible={false} />)
      await act(async () => {
        ack.resolve(Response.json(capabilities(10)))
        await applying
      })
      expect(settings.pendingExtensionPayload('capabilities')).toEqual(capabilities(b))
      expect(settings.draftState).toBe('unsaved')
      if (b !== 8) {
        expect(roundsInput()).toHaveValue(b)
        view.rerender(<SettingsPage visible={false} />)
      }
      view.rerender(<SettingsPage />)
      await waitFor(() => expect(roundsInput()).toHaveValue(b))
      await act(async () => {
        await settings.applyCatalog()
      })
      expect(writes.map(w => w.chat.max_rounds)).toEqual([10, b])
      expect(settings.draftState).toBe('clean')
    }
  )

  it('freezes the payload when Apply queues a save behind another extension', async () => {
    const earlier = deferred<void>()
    render(<SettingsPage />)
    await waitFor(() => expect(roundsInput()).toHaveValue(8))
    act(() =>
      settings.registerExtension('memory', {
        dirty: true,
        payload: {},
        save: () => earlier.promise,
      })
    )
    editRounds(10)
    let applying!: Promise<void>
    await act(async () => {
      applying = settings.applyCatalog()
    })
    editRounds(12)
    expect(writes).toHaveLength(0)
    await act(async () => {
      earlier.resolve()
      await applying
    })
    expect(writes.map(w => w.chat.max_rounds)).toEqual([10])
    expect(settings.pendingExtensionPayload('capabilities')).toEqual(capabilities(12))
    expect(roundsInput()).toHaveValue(12)
  })

  it('fences a language reload that was still parsing its JSON when the save completed', async () => {
    const ack = deferred<Response>()
    const responseBody = deferred<ReturnType<typeof capabilities>>()
    nextWrite.mockReturnValueOnce(ack.promise)
    render(<SettingsPage />)
    await waitFor(() => expect(roundsInput()).toHaveValue(8))
    editRounds(10)
    let applying!: Promise<void>
    await act(async () => {
      applying = settings.applyCatalog()
    })
    editRounds(12)
    const before = reads.length
    nextRead.mockResolvedValueOnce({ ok: true, json: () => responseBody.promise })
    await act(async () => {
      await initI18n().changeLanguage('zh')
    })
    await waitFor(() => expect(reads.length).toBeGreaterThan(before))
    await act(async () => {
      ack.resolve(Response.json(capabilities(10)))
      await applying
    })
    expect(reads[before].signal?.aborted).toBe(true)
    await act(async () => {
      responseBody.resolve(capabilities(12))
    })
    expect(roundsInput()).toHaveValue(12)
    expect(settings.draftState).toBe('unsaved')
    await act(async () => {
      await settings.applyCatalog()
    })
    expect(writes.map(w => w.chat.max_rounds)).toEqual([10, 12])
  })

  it("drops a previous principal's read on the same page", async () => {
    const old = deferred<Response>()
    nextRead.mockReturnValueOnce(old.promise)
    const view = render(<SettingsPage />)
    try {
      await waitFor(() => expect(reads).toHaveLength(1))
      await act(async () => {
        updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: 'another-user' })
      })
      await waitFor(() => expect(roundsInput()).toHaveValue(8))
      expect(reads[0].signal?.aborted).toBe(true)
      await act(async () => {
        old.resolve(Response.json(capabilities(20)))
      })
      expect(roundsInput()).toHaveValue(8)
      expect(settings.pendingExtensionPayload('capabilities')).toBeUndefined()
    } finally {
      view.unmount()
      updateRecoveryPrincipal(null)
    }
  })

  it.each(['old success', 'old error'])(
    'aborts language reads and ignores %s arriving late',
    async stale => {
      const old = deferred<Response>()
      nextRead.mockReturnValueOnce(old.promise)
      const view = render(<SettingsPage />)
      await waitFor(() => expect(reads).toHaveLength(1))
      await act(async () => {
        await initI18n().changeLanguage('zh')
      })
      await waitFor(() => expect(roundsInput()).toHaveValue(8))
      expect(reads[0].signal?.aborted).toBe(true)
      await act(async () => {
        if (stale === 'old error') old.reject(new Error('obsolete read'))
        else old.resolve(Response.json(capabilities(3)))
      })
      expect(roundsInput()).toHaveValue(8)
      expect(screen.queryByText('obsolete read')).toBeNull()
      const waiting = deferred<Response>()
      nextRead.mockReturnValueOnce(waiting.promise)
      const before = reads.length
      await act(async () => {
        await initI18n().changeLanguage('en')
      })
      await waitFor(() => expect(reads.length).toBeGreaterThan(before))
      view.unmount()
      expect(reads.at(-1)?.signal?.aborted).toBe(true)
      waiting.resolve(Response.json(capabilities(4)))
    }
  )
})

function course(id: string, ...notebooks: string[]) {
  return {
    id,
    name: 'Course ' + id,
    resources: notebooks.map(ref_id => ({ kind: 'notebook', ref_id })),
  }
}

function visit(query: string, notebookId = '') {
  navigation.query = query
  navigation.notebookId = notebookId
  window.history.replaceState(null, '', '/notebooks?' + query)
  return <NotebookPage />
}

const notebookList = () => within(screen.getByRole('navigation', { name: 'Favorites' }))

describe('Course notebooks', () => {
  beforeEach(async () => {
    await initI18n().changeLanguage('en')
    for (const fn of Object.values(library)) fn.mockReset()
    library.list.mockResolvedValue([
      { id: 'one', name: 'Proofs', record_count: 0 },
      { id: 'two', name: 'Experiments', record_count: 0 },
      { id: 'personal', name: 'Private journal', record_count: 0 },
    ])
    library.detail.mockImplementation(async (id: string) => ({
      id,
      name: 'Detail ' + id,
      records: [],
    }))
    library.create.mockResolvedValue({ id: 'new', name: 'Fresh notes' })
    library.attach.mockResolvedValue({ id: 'link' })
  })
  afterEach(() => {
    navigation.query = navigation.notebookId = ''
    window.history.replaceState(null, '', '/')
  })

  it('never shows the old course or full library during A → B, retries B and filters deep links', async () => {
    const a = deferred<ReturnType<typeof course>[]>()
    const b = deferred<ReturnType<typeof course>[]>()
    library.courses
      .mockReturnValueOnce(a.promise)
      .mockReturnValueOnce(b.promise)
      .mockResolvedValueOnce([course('B', 'two')])
    const view = render(visit('course=A', 'personal'))
    expect(library.list).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'New collection' })).toBeNull()
    await act(async () => {
      a.resolve([course('A', 'one')])
    })
    expect(await screen.findByText('Proofs')).toBeVisible()
    expect(screen.queryByText('Private journal')).toBeNull()
    expect(library.detail.mock.calls.map(([id]) => id)).not.toContain('personal')
    view.rerender(visit('course=B', 'one'))
    expect(screen.queryByText('Proofs')).toBeNull()
    expect(screen.queryByText('Detail one')).toBeNull()
    expect(screen.queryByRole('navigation', { name: 'Favorites' })).toBeNull()
    expect(screen.getByRole('status')).toBeVisible()
    await act(async () => {
      b.reject(new Error('offline'))
    })
    const error = await screen.findByRole('alert')
    expect(screen.queryByText('Private journal')).toBeNull()
    expect(screen.queryByRole('button', { name: 'New collection' })).toBeNull()
    fireEvent.click(within(error).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Experiments')).toBeVisible()
    expect(notebookList().queryByText('Proofs')).toBeNull()
    expect(screen.queryByText('Private journal')).toBeNull()
    expect(await screen.findByRole('heading', { name: 'Detail two' })).toBeVisible()
    expect(library.courses).toHaveBeenCalledTimes(3)
    view.rerender(visit('tab=notebooks'))
    expect(await screen.findByText('Private journal')).toBeVisible()
  })

  it('ignores an obsolete workspace response and treats an unknown course as an error', async () => {
    const old = deferred<ReturnType<typeof course>[]>()
    library.courses
      .mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([course('A', 'two')])
    const view = render(visit('dt_workspace=w1&course=A'))
    view.rerender(visit('dt_workspace=w2&course=A'))
    expect(await screen.findByRole('alert')).toBeVisible()
    await act(async () => {
      old.resolve([course('A', 'one')])
    })
    expect(library.list).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Experiments')).toBeVisible()
    expect(screen.queryByText('Proofs')).toBeNull()
  })

  it('keeps the created id and retries only the failed attachment', async () => {
    const attach = deferred<unknown>()
    library.courses.mockResolvedValueOnce([course('A')]).mockResolvedValue([course('A', 'new')])
    library.attach.mockReturnValueOnce(attach.promise)
    render(visit('course=A&create=1&dt_workspace=main'))
    const name = await screen.findByPlaceholderText('Collection name')
    fireEvent.change(name, { target: { value: 'Fresh notes' } })
    const create = screen.getByRole('button', { name: 'Create' })
    fireEvent.click(create)
    fireEvent.click(create)
    await waitFor(() => expect(library.attach).toHaveBeenCalledTimes(1))
    expect(library.create).toHaveBeenCalledTimes(1)
    expect(navigation.router.push).not.toHaveBeenCalled()
    expect(library.detail).not.toHaveBeenCalled()
    await act(async () => {
      attach.reject(new Error('timeout'))
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(/created/i)
    expect(name).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Retry linking' }))
    await waitFor(() => expect(navigation.router.push).toHaveBeenCalledTimes(1))
    expect(library.create).toHaveBeenCalledTimes(1)
    expect(library.attach).toHaveBeenCalledTimes(2)
    for (const call of library.attach.mock.calls) {
      expect(call).toEqual(['A', { kind: 'notebook', ref_id: 'new', label: 'Fresh notes' }])
    }
    expect(navigation.router.push.mock.calls[0][0]).toContain(
      '/notebooks/new?course=A&dt_workspace=main'
    )
  })

  it('does not replace the creation URL or open a new detail across repeated link failures', async () => {
    library.courses.mockResolvedValue([course('A', 'one')])
    library.attach.mockRejectedValue(new Error('unavailable'))
    render(visit('course=A&create=1'))
    const name = await screen.findByPlaceholderText('Collection name')
    await screen.findByRole('heading', { name: 'Detail one' })
    expect(navigation.router.replace).not.toHaveBeenCalled()
    fireEvent.change(name, { target: { value: 'Fresh notes' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Retry linking' }))
    await waitFor(() => expect(library.attach).toHaveBeenCalledTimes(2))
    expect(await screen.findByRole('alert')).toHaveTextContent(/created/i)
    expect(library.create).toHaveBeenCalledTimes(1)
    expect(library.detail.mock.calls.map(([id]) => id)).not.toContain('new')
    expect(navigation.router.replace).not.toHaveBeenCalled()
    expect(navigation.router.push).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Keep unlinked' }))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByPlaceholderText('Collection name')).toBeNull()
    expect(library.create).toHaveBeenCalledTimes(1)
  })

  it('does not navigate after a stale attachment succeeds in a different course', async () => {
    const link = deferred<unknown>()
    library.courses.mockResolvedValue([course('A'), course('B', 'two')])
    library.attach.mockReturnValueOnce(link.promise)
    const view = render(visit('course=A&create=1'))
    const name = await screen.findByPlaceholderText('Collection name')
    fireEvent.change(name, { target: { value: 'Fresh notes' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await waitFor(() => expect(library.attach).toHaveBeenCalledTimes(1))
    view.rerender(visit('course=B'))
    await screen.findByText('Experiments')
    await act(async () => {
      link.resolve({ id: 'done' })
    })
    expect(navigation.router.push).not.toHaveBeenCalled()
    expect(library.courses).toHaveBeenCalledTimes(2)
    expect(notebookList().getByText('Experiments')).toBeVisible()
  })

  it('never attaches a late create result into a different course or workspace', async () => {
    const late = deferred<{ id: string }>()
    library.create.mockReturnValueOnce(late.promise)
    library.courses.mockResolvedValue([course('A', 'one'), course('B', 'two')])
    const view = render(visit('course=A&create=1&dt_workspace=w1'))
    const name = await screen.findByPlaceholderText('Collection name')
    fireEvent.change(name, { target: { value: 'Fresh notes' } })
    fireEvent.keyDown(name, { key: 'Enter' })
    expect(library.create).toHaveBeenCalledTimes(1)
    view.rerender(visit('course=B&dt_workspace=w2'))
    expect(await screen.findByText('Experiments')).toBeVisible()
    await act(async () => {
      late.resolve({ id: 'new' })
    })
    expect(library.attach).not.toHaveBeenCalled()
    expect(navigation.router.push).not.toHaveBeenCalled()
    expect(screen.queryByText('Proofs')).toBeNull()
  })
})
