import { readAnswerDraft, saveAnswerDraft, type AnswerDraft, type DraftScope } from './answer-drafts'
import { browserStorage } from '@/shared/storage'
import { recoveryPrincipalVersion } from './recovery-principal'
import { randomUuid } from './random-uuid'

type Payload = Record<string, unknown>
type Pending = { payload: Payload; status: string }
type LocalDraft = Pending & { version: 1; base: number | null; sent?: Pending; token: string }
export type DraftPhase = 'loading' | 'idle' | 'saving' | 'saved' | 'error' | 'conflict'
export type DraftSnapshot = {
  phase: DraftPhase; payload: Payload | null; restored: boolean; savedAt: number; localSaved: boolean
}
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
const content = (p: Pending) => p.status !== 'submitted' && Object.values(p.payload).some(v => v !== '' && v !== null)

/** One queue per mounted answer. Revisions also protect against late HTTP writes
 * and other tabs. Local recovery is scoped to the authenticated learner and task. */
export class AnswerDraftController {
  private snapshot: DraftSnapshot = { phase: 'loading', payload: null, restored: false, savedAt: 0, localSaved: false }
  private listeners = new Set<() => void>()
  private base: number | null = null
  private pending: Pending | null = null
  private sent?: Pending
  private remote: AnswerDraft | null = null
  private timer?: ReturnType<typeof setTimeout>
  private running: Promise<void> | null = null
  private reading: Promise<void> | null = null
  private initialized = false
  private generation = 0
  private localKey: string | null
  private token = randomUuid()
  private readonly ownerVersion = recoveryPrincipalVersion()
  private ownsRequest = () => this.localKey !== null && this.ownerVersion === recoveryPrincipalVersion() && this.isCurrent()

  constructor(readonly scope: DraftScope, readonly key: string, readonly workspaceId: string, owner: string | null,
    private isCurrent: () => boolean = () => true) {
    this.localKey = owner === null ? null : 'deeptutor.answerDraft.v1.' +
      [owner, workspaceId, scope, key].map(encodeURIComponent).join(':')
  }
  getSnapshot = () => this.snapshot
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  private publish(patch: Partial<DraftSnapshot>) {
    if (!this.ownsRequest()) return
    this.snapshot = { ...this.snapshot, ...patch }
    this.listeners.forEach(fn => fn())
  }
  private persist(force = false): boolean {
    if (!this.ownsRequest() || !this.localKey || !this.pending) return false
    const prior = browserStorage.readRaw('local', this.localKey)
    if (!force && prior) {
      try { if ((JSON.parse(prior) as LocalDraft).token !== this.token) return false } catch { return false }
    }
    return browserStorage.writeRaw('local', this.localKey, JSON.stringify({
      version: 1, ...this.pending, base: this.base, sent: this.sent, token: this.token,
    } satisfies LocalDraft))
  }
  private clearLocal() {
    if (!this.ownsRequest() || !this.localKey) return
    try {
      const raw = browserStorage.readRaw('local', this.localKey)
      if (raw && (JSON.parse(raw) as LocalDraft).token === this.token) browserStorage.removeRaw('local', this.localKey)
    } catch { /* Never delete another mount's newer draft. */ }
  }

  start = async () => {
    if (!this.ownsRequest()) return
    if (!this.initialized) {
      this.initialized = true
      try {
        const raw = this.localKey && browserStorage.readRaw('local', this.localKey)
        const local = raw ? JSON.parse(raw) as LocalDraft : null
        if (local?.version === 1 && local.payload && typeof local.payload === 'object' &&
            typeof local.status === 'string' && (local.base === null || Number.isFinite(local.base))) {
          this.pending = { payload: local.payload, status: local.status }
          this.base = local.base
          this.sent = local.sent
          this.token = local.token
          this.publish({ payload: content(local) ? local.payload : null, restored: content(local), localSaved: true })
        }
      } catch { /* Keep unreadable local data intact; the server may still recover it. */ }
    }
    await this.reconcile()
  }

  private reconcile(): Promise<void> {
    if (this.reading) return this.reading
    if (!this.ownsRequest()) return Promise.resolve()
    this.reading = (async () => {
      try {
        const saved = await readAnswerDraft(this.scope, this.key, undefined, this.workspaceId)
        if (!this.ownsRequest()) return
        this.remote = saved
        const revision = saved?.updated_at ?? 0
        const remote = { payload: saved?.payload ?? {}, status: saved?.status ?? '' }
        if (this.pending) {
          if (same(remote, this.pending)) {
            this.base = revision; this.pending = null; this.sent = undefined; this.clearLocal()
            this.publish({ phase: 'saved', savedAt: revision, localSaved: false })
            return
          }
          // A lost response may have committed the previous queued snapshot.
          if (this.sent && same(remote, this.sent)) this.base = revision
          if ((this.base === null && content(remote)) || (this.base !== null && this.base !== revision)) {
            this.publish({ phase: 'conflict' }); return
          }
          this.base = revision
          this.publish({ localSaved: this.persist() })
          await this.flush()
        } else {
          this.base = revision
          this.publish({ phase: saved ? 'saved' : 'idle', savedAt: revision,
            payload: content(remote) ? remote.payload : null, restored: content(remote) })
        }
      } catch { this.publish({ phase: 'error' }) }
    })().finally(() => { this.reading = null })
    return this.reading
  }

  update = (payload: Payload, status = '') => {
    if (!this.ownsRequest()) {
      if (!this.localKey) this.snapshot = { ...this.snapshot, phase: 'error' }
      return
    }
    this.generation += 1
    this.token = randomUuid()
    this.pending = { payload, status }
    this.publish({ payload, restored: false, localSaved: this.persist(true),
      phase: this.snapshot.phase === 'conflict' ? 'conflict' : this.base === null && !this.reading ? 'error' : 'saving', savedAt: 0 })
    clearTimeout(this.timer)
    this.timer = setTimeout(() => { void this.flush() }, 700)
  }

  flush = (): Promise<void> => {
    clearTimeout(this.timer)
    if (this.running) return this.running
    if (!this.ownsRequest() || !this.pending || this.base === null || this.snapshot.phase === 'conflict') return Promise.resolve()
    this.running = (async () => {
      while (this.pending && this.base !== null) {
        if (!this.ownsRequest()) break
        const item = this.pending, generation = this.generation
        this.sent = item
        this.publish({ phase: 'saving', localSaved: this.persist() })
        try {
          const saved = await saveAnswerDraft(this.scope, this.key, item.payload, item.status, this.workspaceId, this.base)
          if (!this.ownsRequest()) break
          if (!same(saved.payload, item.payload) || saved.status !== item.status) throw new Error('Mismatched draft receipt')
          this.remote = saved; this.base = saved.updated_at; this.sent = undefined
          if (generation === this.generation) {
            this.pending = null; this.clearLocal()
            this.publish({ phase: 'saved', savedAt: saved.updated_at, localSaved: false })
          } else this.publish({ localSaved: this.persist() })
        } catch {
          // Reconcile before any retry: a timeout is not evidence of rejection.
          this.publish({ phase: 'error' }); break
        }
      }
    })().finally(() => { this.running = null })
    return this.running
  }
  retry = async () => { await this.running; await this.reconcile() }
  keepLocal = async () => {
    if (!this.ownsRequest()) return
    this.base = this.remote?.updated_at ?? 0
    this.publish({ phase: 'saving', localSaved: this.persist() })
    await this.flush()
  }
  restoreServer = () => {
    if (!this.ownsRequest()) return
    this.pending = null; this.sent = undefined; this.base = this.remote?.updated_at ?? 0; this.clearLocal()
    this.publish({ phase: this.remote ? 'saved' : 'idle', payload: this.remote?.payload ?? {},
      restored: true, localSaved: false, savedAt: this.base })
  }
  /** Only called after the answer endpoint acknowledges its durable write.
   * Retain an empty revision marker so an older PUT cannot resurrect the draft. */
  complete = () => { this.update({}, 'submitted'); void this.flush() }
  stop = () => { clearTimeout(this.timer); void this.flush() }
}
