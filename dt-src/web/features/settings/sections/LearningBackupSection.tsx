'use client'

import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  ChevronDown,
  Clock,
  Download,
  History,
  Loader2,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react'
import { selectClass, selectOptionClass } from '@/components/settings/shared'
import { desktopBackup } from '@/lib/desktop-picker'
import { apiFetch, apiUrl } from '@/lib/api'
import { getLocale } from '@/lib/datetime'

const endpoint = '/api/settings/backup'
const MAX_TIME_MACHINE_SLOTS = 7

/**
 * `state` is the server's cheap readability probe, not a full verify:
 * - ready:      central directory + manifest.json -> verify / drill can read it
 * - incomplete: opens, but the manifest has not been written yet (still packing)
 * - unreadable: not a zip yet (caught mid-member) or damaged
 * A backup filename exists while the archive is still being written, so the
 * list has to say which rows are usable instead of only showing the newest.
 */
type BackupRow = {
  file: string
  size_bytes: number
  modified_at: number
  age_seconds?: number
  state?: 'ready' | 'incomplete' | 'unreadable'
  entries?: number
  readable?: boolean
  has_manifest?: boolean
  problem?: string | null
  record_counts?: Record<string, number>
  total_records?: number
}

export type TimeMachineSnapshot = {
  snapshot_id: string
  filename: string
  created_at: number
  created_at_iso?: string
  size_bytes: number
  total_records?: number
  record_counts?: Record<string, number>
  entries?: number
  trigger?: string
  state: 'ready' | 'incomplete' | 'unreadable'
  verified?: boolean
}

type TimeMachinePayload = {
  max_snapshots?: number
  last_protected_at?: number | null
  snapshots?: Array<{
    snapshot_id?: string
    filename?: string
    file?: string
    created_at?: number
    created_at_iso?: string
    size_bytes?: number
    total_records?: number
    record_counts?: Record<string, number>
    trigger?: string
    integrity_ok?: boolean
  }>
}

type BackupListResponse = {
  backups?: BackupRow[]
  time_machine?: TimeMachinePayload | null
}

type ExportSummary = {
  file: string
  size_bytes: number
  files: number
  total_bytes: number
  learning_counts: Record<string, number>
  no_secrets: boolean
  redacted: string[]
}

type VerifyResult = {
  ok: boolean
  file: string
  /** Newer archives the server skipped because they were still being written. */
  skipped?: string[]
  problems: string[]
  lines: string[]
  detail?: string
}

type RestoreResult = VerifyResult & {
  restored_to: string | null
  verification?: {
    verified_files: number
    verified_databases: number
    source_version?: string
  } | null
}

type Phase = 'idle' | 'exporting' | 'verifying' | 'restoring'

export type LearningBackupSectionProps = {
  /** Optional pre-seeded Time Machine snapshots (primarily for tests or desktop hydration). */
  initialSnapshots?: TimeMachineSnapshot[]
  /** Optional custom handler invoked when confirming a Time Machine snapshot restore. */
  onConfirmSnapshotRestore?: (snapshot: TimeMachineSnapshot) => Promise<RestoreResult | void>
}

async function post<T>(path: string, body?: object): Promise<T> {
  const response = await apiFetch(apiUrl(`${endpoint}${path}`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
  })
  let value: Record<string, unknown> | null = null
  try {
    value = (await response.json()) as Record<string, unknown>
  } catch {
    value = null
  }
  if (!response.ok) {
    const detail = typeof value?.detail === 'string' && value.detail ? value.detail : ''
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return (value ?? {}) as T
}

function megabytes(bytes: number): string {
  if (bytes < 1024 * 1024) {
    return `${Math.max(0.1, bytes / 1024).toFixed(0)} KB`
  }
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatSnapshotTime(epochSeconds: number, zh: boolean): string {
  if (!Number.isFinite(epochSeconds) || epochSeconds <= 0) return '--'
  const date = new Date(epochSeconds * 1000)
  try {
    return new Intl.DateTimeFormat(getLocale(zh ? 'zh' : 'en'), {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date)
  } catch {
    return date.toISOString().slice(0, 16).replace('T', ' ')
  }
}

function interpolateFallback(template: string, params?: Record<string, string | number>): string {
  if (!params) return template
  let out = template
  for (const [k, v] of Object.entries(params)) {
    out = out.replaceAll(`{{${k}}}`, String(v))
  }
  return out
}

function normalizeTimeMachineSnapshots(
  payload: TimeMachinePayload | null | undefined,
  backups: BackupRow[],
  maxSlots: number
): TimeMachineSnapshot[] {
  if (payload?.snapshots?.length) {
    return payload.snapshots.slice(0, maxSlots).map((item, idx) => {
      const filename = item.filename || item.file || `snapshot-${idx + 1}.sqlite3`
      return {
        snapshot_id: item.snapshot_id || filename,
        filename,
        created_at: Number(item.created_at ?? 0),
        created_at_iso: item.created_at_iso,
        size_bytes: Number(item.size_bytes ?? 0),
        total_records: item.total_records,
        record_counts: item.record_counts,
        trigger: item.trigger || 'auto',
        state: item.integrity_ok === false ? 'unreadable' : 'ready',
        verified: item.integrity_ok !== false,
      }
    })
  }
  return backups.slice(0, maxSlots).map(row => ({
    snapshot_id: row.file,
    filename: row.file,
    created_at: row.modified_at,
    size_bytes: row.size_bytes,
    total_records: row.total_records,
    record_counts: row.record_counts,
    entries: row.entries,
    trigger: 'auto',
    state: row.state ?? 'ready',
    verified: (row.state ?? 'ready') === 'ready',
  }))
}

export default function LearningBackupSection({
  initialSnapshots,
  onConfirmSnapshotRestore,
}: LearningBackupSectionProps = {}) {
  const { t, i18n } = useTranslation()
  const zh = i18n.language.startsWith('zh')
  const text = (en: string, cn: string) => (zh ? cn : en)
  const tr = (
    key: string,
    en: string,
    cn: string,
    params?: Record<string, string | number>
  ): string => {
    const fallback = interpolateFallback(zh ? cn : en, params)
    if (typeof i18n.exists === 'function' && i18n.exists(key)) {
      return t(key, { ...params, defaultValue: fallback })
    }
    return fallback
  }

  const [phase, setPhase] = useState<Phase>('idle')
  const [backups, setBackups] = useState<BackupRow[]>([])
  const [timeMachineMeta, setTimeMachineMeta] = useState<TimeMachinePayload | null>(null)
  const [pendingRestore, setPendingRestore] = useState<TimeMachineSnapshot | null>(null)
  const [exported, setExported] = useState<ExportSummary | null>(null)
  const [verified, setVerified] = useState<VerifyResult | null>(null)
  const [restored, setRestored] = useState<RestoreResult | null>(null)
  const [profile, setProfile] = useState<'full' | 'compact-learning'>('full')
  const [error, setError] = useState('')
  const busy = phase !== 'idle'
  const nativeBackup = desktopBackup()

  useEffect(() => {
    let alive = true
    void apiFetch(apiUrl(`${endpoint}/list`))
      .then(response => response.json())
      .then((value: BackupListResponse) => {
        if (!alive) return
        setBackups(value.backups ?? [])
        setTimeMachineMeta(value.time_machine ?? null)
      })
      .catch(() => {
        // The list is a convenience; export/verify still work without it.
      })
    return () => {
      alive = false
    }
  }, [])

  async function run(
    next: Exclude<Phase, 'idle'>,
    work: () => Promise<void>,
    options?: { keepConfirmOpen?: boolean }
  ) {
    if (!options?.keepConfirmOpen) {
      setPendingRestore(null)
    }
    setPhase(next)
    setError('')
    try {
      await work()
      const response = await apiFetch(apiUrl(`${endpoint}/list`))
      if (response.ok) {
        const value = (await response.json()) as BackupListResponse
        setBackups(value.backups ?? [])
        setTimeMachineMeta(value.time_machine ?? null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setPhase('idle')
    }
  }

  const maxSlots = Math.max(
    1,
    Number(timeMachineMeta?.max_snapshots ?? MAX_TIME_MACHINE_SLOTS) || MAX_TIME_MACHINE_SLOTS
  )
  const rollingSnapshots = useMemo(() => {
    if (timeMachineMeta?.snapshots?.length || backups.length) {
      return normalizeTimeMachineSnapshots(timeMachineMeta, backups, maxSlots)
    }
    return (initialSnapshots ?? []).slice(0, maxSlots)
  }, [backups, initialSnapshots, maxSlots, timeMachineMeta])

  const latestProtectedEpoch = useMemo(() => {
    if (timeMachineMeta?.last_protected_at) return timeMachineMeta.last_protected_at
    const readySnap = rollingSnapshots.find(item => item.state === 'ready')
    return readySnap?.created_at ?? null
  }, [rollingSnapshots, timeMachineMeta])

  const readySnapshotCount = useMemo(
    () => rollingSnapshots.filter(item => item.state === 'ready').length,
    [rollingSnapshots]
  )

  const readySnapshot = rollingSnapshots.find(item => item.state === 'ready')
  const latestSnapshotSummary = readySnapshot
    ? typeof readySnapshot.total_records === 'number'
      ? tr(
          'learningBackup.timeMachine.recordSummary',
          '{{count}} records protected',
          '已守护 {{count}} 条学习记录',
          { count: readySnapshot.total_records }
        )
      : typeof readySnapshot.entries === 'number' && readySnapshot.entries > 0
        ? tr(
            'learningBackup.timeMachine.entriesSummary',
            '{{count}} archive entries',
            '含 {{count}} 项归档条目',
            { count: readySnapshot.entries }
          )
        : null
    : null

  const counts = exported?.learning_counts ?? {}
  // Same rule the server applies when no file is named: the newest archive it
  // can actually read. `state` is absent on builds without the probe, and an
  // absent state must keep the old "newest wins" reading rather than nothing.
  const stateOf = (row: BackupRow) => row.state ?? 'ready'
  const verifyTarget = backups.find(row => stateOf(row) === 'ready') ?? backups[0]
  const nothingReadable = backups.length > 0 && !backups.some(row => stateOf(row) === 'ready')

  async function handleConfirmTimeMachineRestore() {
    if (!pendingRestore) return
    const target = pendingRestore
    await run(
      'restoring',
      async () => {
        if (onConfirmSnapshotRestore) {
          const result = await onConfirmSnapshotRestore(target)
          if (result) setRestored(result)
          setPendingRestore(null)
          return
        }
        const isTimeMachineSqlite = Boolean(
          target.snapshot_id && !target.filename.toLowerCase().endsWith('.zip')
        )
        const value = isTimeMachineSqlite
          ? await post<RestoreResult>('/time-machine/restore', { snapshot_id: target.snapshot_id })
          : await post<RestoreResult>('/restore', { file: target.filename })
        setRestored(value)
        setPendingRestore(null)
      },
      { keepConfirmOpen: true }
    )
  }

  return (
    <section className="space-y-4" data-learning-backup="true">
      <div className="flex items-center gap-2">
        <Archive size={17} className="shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
        <h3 className="text-base font-semibold">
          {text('Back up your learning record', '备份学习记录')}
        </h3>
      </div>
      <p className="text-sm leading-relaxed text-[var(--muted-foreground)]">
        {text(
          'One archive with conversations, practice and review state, notebooks, knowledge-base metadata, settings and your account. Models and API keys are not included; keys and password hashes are redacted.',
          '把对话、练习与复习状态、笔记本、知识库元数据、设置和账号打成一个包。不含模型与密钥；API 密钥和密码哈希会脱敏。'
        )}
      </p>

      {/* Local Rolling 7-Snapshot Time Machine Panel */}
      <div
        data-testid="time-machine-panel"
        className="space-y-3 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] bg-[var(--card)] p-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <History
                size={16}
                className="shrink-0 text-[var(--dt-color-primary)]"
                aria-hidden="true"
              />
              <h4 className="text-sm font-semibold text-[var(--dt-color-ink)]">
                {tr(
                  'learningBackup.timeMachine.title',
                  'Local Time Machine (auto-guards latest {{max}} snapshots)',
                  '本地时光机（自动守护最近 {{max}} 份快照）',
                  { max: maxSlots }
                )}
              </h4>
            </div>
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
              {tr(
                'learningBackup.timeMachine.subtitle',
                'Snapshots rotate automatically in the background without interrupting your study; every restore captures a safety backup first.',
                '系统会在后台自动滚动保留快照，不影响写作与刷题；每次恢复前都会先自动备份当前记录，避免丢失。'
              )}
            </p>
          </div>
          <span
            data-testid="time-machine-count"
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border border-[var(--dt-color-line)] px-2.5 py-1 text-xs font-medium ${
              readySnapshotCount > 0
                ? 'text-[color:var(--dt-color-success)]'
                : 'text-[color:var(--dt-color-warning)]'
            }`}
          >
            <ShieldCheck size={13} aria-hidden="true" />
            {tr(
              'learningBackup.timeMachine.slotCount',
              '{{count}} / {{max}} snapshots',
              '{{count}} / {{max}} 份快照',
              { count: rollingSnapshots.length, max: maxSlots }
            )}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[var(--muted-foreground)]">
          <span
            data-testid="time-machine-last-protected"
            className="inline-flex items-center gap-1.5"
          >
            <Clock size={13} aria-hidden="true" />
            {latestProtectedEpoch
              ? tr(
                  'learningBackup.timeMachine.lastProtected',
                  'Last auto-protected: {{time}}',
                  '上次自动保护：{{time}}',
                  { time: formatSnapshotTime(latestProtectedEpoch, zh) }
                )
              : tr(
                  'learningBackup.timeMachine.neverProtected',
                  'Last auto-protected: awaiting first snapshot',
                  '上次自动保护：等待生成首份快照'
                )}
          </span>
          {latestSnapshotSummary ? (
            <span
              data-testid="time-machine-summary"
              className="font-medium text-[var(--dt-color-ink-2)]"
            >
              {latestSnapshotSummary}
            </span>
          ) : null}
        </div>

        {rollingSnapshots.length > 0 ? (
          <ul
            data-testid="time-machine-snapshot-list"
            className="divide-y divide-[var(--dt-color-line)] rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] bg-[var(--background)]"
          >
            {rollingSnapshots.map((snap, index) => {
              const ready = snap.state === 'ready'
              const restoreLabel = tr(
                'learningBackup.timeMachine.restoreAction',
                'Restore',
                '一键恢复'
              )
              const recordSummary =
                typeof snap.total_records === 'number'
                  ? tr(
                      'learningBackup.timeMachine.rowRecords',
                      '{{count}} records',
                      '{{count}} 条记录',
                      { count: snap.total_records }
                    )
                  : typeof snap.entries === 'number' && snap.entries > 0
                    ? tr(
                        'learningBackup.timeMachine.rowEntries',
                        '{{count}} entries',
                        '{{count}} 项条目',
                        { count: snap.entries }
                      )
                    : null
              return (
                <li
                  key={snap.snapshot_id}
                  data-testid={`time-machine-row-${index}`}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <span
                        data-snapshot-state={snap.state}
                        className={`shrink-0 font-medium ${
                          ready
                            ? 'text-[color:var(--dt-color-success)]'
                            : 'text-[color:var(--dt-color-warning)]'
                        }`}
                      >
                        {ready
                          ? tr('learningBackup.timeMachine.badgeVerified', 'Verified', '已校验')
                          : snap.state === 'incomplete'
                            ? text('Packing', '写入中')
                            : text('Unreadable', '已损坏')}
                      </span>
                      <span className="truncate font-medium text-[var(--foreground)]">
                        {snap.filename}
                      </span>
                      {index === 0 ? (
                        <span className="text-[var(--muted-foreground)]">
                          · {text('latest', '最新')}
                        </span>
                      ) : null}
                    </div>
                    <div className="flex flex-wrap items-center gap-x-2 text-[var(--muted-foreground)]">
                      <span>{formatSnapshotTime(snap.created_at, zh)}</span>
                      <span>· {megabytes(snap.size_bytes)}</span>
                      {recordSummary ? <span>· {recordSummary}</span> : null}
                    </div>
                  </div>
                  <button
                    type="button"
                    data-testid={`time-machine-restore-btn-${index}`}
                    disabled={busy || !ready}
                    aria-label={`${restoreLabel} ${snap.filename}`}
                    onClick={() => setPendingRestore(snap)}
                    className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] px-2.5 text-xs font-medium text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-50"
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                    {restoreLabel}
                  </button>
                </li>
              )
            })}
          </ul>
        ) : (
          <p className="text-xs text-[var(--muted-foreground)]">
            {tr(
              'learningBackup.timeMachine.emptyHint',
              'No rolling snapshots captured yet. Export once or wait for the automatic protection schedule.',
              '尚未生成滚动快照。可先点击下方“导出学习记录”，或等待自动定时守护生成首份快照。'
            )}
          </p>
        )}

        {pendingRestore ? (
          <div
            role="group"
            aria-live="polite"
            data-testid="time-machine-restore-confirm"
            className="space-y-2.5 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-warning)] bg-[var(--background)] p-3.5 text-xs"
          >
            <div className="flex items-start gap-2">
              <AlertTriangle
                size={15}
                className="mt-0.5 shrink-0 text-[color:var(--dt-color-warning)]"
                aria-hidden="true"
              />
              <div className="space-y-1">
                <p className="font-semibold text-[var(--dt-color-ink)]">
                  {tr(
                    'learningBackup.timeMachine.confirmTitle',
                    'Confirm snapshot restore: {{name}}',
                    '确认恢复至快照：{{name}}',
                    { name: pendingRestore.filename }
                  )}
                </p>
                <p className="leading-relaxed text-[var(--muted-foreground)]">
                  {tr(
                    'learningBackup.timeMachine.confirmSafetyNote',
                    'Before restoring, Lucern automatically captures a pre-restore emergency snapshot of your current data so you can always undo without data loss.',
                    '恢复执行前将自动为当前数据库打一份 pre-restore 应急快照，支持随时撤销，绝不造成二次丢稿。'
                  )}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="time-machine-confirm-restore-btn"
                disabled={busy}
                onClick={() => void handleConfirmTimeMachineRestore()}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--dt-color-primary)] px-3 text-xs font-semibold text-[var(--dt-color-on-primary)] transition-colors duration-[var(--dt-duration-short)] hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-50"
              >
                {phase === 'restoring' ? (
                  <Loader2 size={13} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
                ) : (
                  <RotateCcw size={13} aria-hidden="true" />
                )}
                {tr('learningBackup.timeMachine.confirmProceed', 'Confirm & restore', '确认安全恢复')}
              </button>
              <button
                type="button"
                data-testid="time-machine-cancel-restore-btn"
                disabled={busy}
                onClick={() => setPendingRestore(null)}
                className="inline-flex min-h-9 items-center rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] px-3 text-xs font-medium text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
              >
                {tr('learningBackup.timeMachine.confirmCancel', 'Cancel', '取消')}
              </button>
            </div>
          </div>
        ) : null}
      </div>

      <label className="grid max-w-sm gap-1.5 text-sm font-medium text-[var(--foreground)]">
        <span>{t('Backup contents')}</span>
        <select
          data-testid="backup-profile-select"
          value={profile}
          disabled={busy}
          onChange={event => setProfile(event.target.value as typeof profile)}
          className={selectClass}
        >
          <option value="full" className={selectOptionClass}>{t('Full learning archive')}</option>
          <option value="compact-learning" className={selectOptionClass}>{t('Compact learning archive')}</option>
        </select>
      </label>
      <div className="flex flex-wrap items-center gap-2" aria-busy={busy || undefined}>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void run('exporting', async () => {
              if (nativeBackup) {
                const { ticket } = await post<{ ticket: string }>('/desktop-ticket', { action: 'export' })
                await nativeBackup('export', ticket, profile)
              } else {
                const value = await post<ExportSummary>('/export?profile=' + profile)
                setExported(value)
              }
              setVerified(null)
              setRestored(null)
            })
          }
          className="inline-flex min-h-10 items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--dt-color-primary)] px-3.5 text-[length:var(--dt-text-body-sm)] font-semibold text-[var(--dt-color-on-primary)] transition-[background-color,opacity,transform] duration-[var(--dt-duration-short)] hover:brightness-95 active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-50"
        >
          {phase === 'exporting' ? (
            <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
          ) : (
            <Download size={14} aria-hidden="true" />
          )}
          {text('Export learning record', '导出学习记录')}
        </button>
        {nativeBackup && (
          <button
            type="button"
            data-testid="desktop-restore-archive-btn"
            disabled={busy}
            onClick={() =>
              void run('restoring', async () => {
                const { ticket } = await post<{ ticket: string }>('/desktop-ticket', { action: 'restore' })
                await nativeBackup('restore', ticket)
              })
            }
            className="inline-flex min-h-10 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] bg-[var(--background)] px-3.5 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--dt-color-ink)] transition-[background-color,border-color,transform] duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-50"
          >
            <RotateCcw size={14} aria-hidden="true" />
            {t('Restore an archive on this desktop')}
          </button>
        )}
        <button
          type="button"
          disabled={busy || !backups.length}
          onClick={() =>
            void run('verifying', async () => {
              setVerified(await post<VerifyResult>('/verify', {}))
            })
          }
          className="inline-flex min-h-10 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] bg-[var(--background)] px-3.5 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--dt-color-ink)] transition-[background-color,border-color,transform] duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:text-[var(--dt-color-ink-3)]"
        >
          {phase === 'verifying' ? (
            <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
          ) : (
            <ShieldCheck size={14} aria-hidden="true" />
          )}
          {text('Verify the latest readable backup', '校验最近备份')}
        </button>
      </div>

      <details
        data-testid="backup-advanced-troubleshooting"
        className="dt-reveal-accordion group rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] bg-[var(--background)] px-3.5 py-2.5"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
          <span>
            {tr(
              'learningBackup.advancedTroubleshooting.summary',
              'Advanced troubleshooting & isolated restore drill',
              '高级故障排查与离线演练'
            )}
          </span>
          <ChevronDown
            size={14}
            aria-hidden="true"
            className="shrink-0 transition-transform duration-150 group-open:rotate-180"
          />
        </summary>
        <div className="mt-3 space-y-2.5 border-t border-[var(--dt-color-line)] pt-3">
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            {text(
              'Restore drills unpack the latest archive into an isolated folder without modifying live records. For full manual CLI replacement outside the desktop app, close Lucern first.',
              '隔离演练只会在临时目录校验备份文件，不改动现有数据；如需脱离客户端手动用命令行覆盖数据库，请先关闭 Lucern。'
            )}
          </p>
          <button
            type="button"
            disabled={busy || !backups.length}
            onClick={() =>
              void run('restoring', async () => {
                setRestored(await post<RestoreResult>('/restore', {}))
              })
            }
            className="inline-flex min-h-9 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] px-3 text-xs font-medium text-[var(--dt-color-ink)] transition-[background-color,border-color,transform] duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:text-[var(--dt-color-ink-3)]"
          >
            {phase === 'restoring' ? (
              <Loader2 size={13} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
            ) : (
              <Archive size={13} aria-hidden="true" />
            )}
            {text('Run isolated restore drill (no data changes)', '隔离目录恢复演练（不改动数据）')}
          </button>
        </div>
      </details>

      {backups.length ? (
        <div className="space-y-1">
          {/* A backup name exists while the archive is being packed, so the
              list marks each row's readability instead of trusting the newest
              name. The server picks the same row for verify/drill. */}
          <ul className="space-y-1 text-xs leading-relaxed" data-backup-list="true">
            {backups.slice(0, MAX_TIME_MACHINE_SLOTS).map((row, index) => {
              const state = stateOf(row)
              const ready = state === 'ready'
              return (
                <li key={row.file} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                  <span
                    data-backup-state={state}
                    className={`shrink-0 text-[length:var(--dt-text-micro)] font-medium ${
                      ready
                        ? 'text-[color:var(--dt-color-success)]'
                        : 'text-[color:var(--dt-color-warning)]'
                    }`}
                  >
                    {ready
                      ? text('Verifiable', '可校验')
                      : state === 'incomplete'
                        ? text('Packing', '写入中')
                        : text('Unreadable', '打不开')}
                  </span>
                  <span className="break-all font-medium text-[var(--foreground)]">{row.file}</span>
                  <span className="text-[var(--muted-foreground)]">{megabytes(row.size_bytes)}</span>
                  {index === 0 ? (
                    <span className="text-[var(--muted-foreground)]">· {text('latest', '最近')}</span>
                  ) : null}
                </li>
              )
            })}
          </ul>
          {nothingReadable ? (
            <p className="text-xs leading-relaxed text-[color:var(--dt-color-warning)]">
              {text(
                'No archive can be opened yet. Verify and the drill will fail and show the reason; wait for the running export to finish.',
                '目前没有能打开的备份。校验与演练会失败并给出原因；先等正在写入的那份打包完成。'
              )}
            </p>
          ) : verifyTarget && verifyTarget.file !== backups[0].file ? (
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
              {text(
                `The newest archive is still being written, so verify and the drill read ${verifyTarget.file}.`,
                `最近一份还在写入，校验与演练会读取上一份可读取的备份：${verifyTarget.file}。`
              )}
            </p>
          ) : null}
        </div>
      ) : (
        <p className="text-xs text-[var(--muted-foreground)]">
          {text('No backup yet.', '还没有备份。')}
        </p>
      )}

      {exported ? (
        <div className="space-y-1 rounded-xl border border-[var(--border)] p-4 text-sm">
          <p className="flex items-center gap-2 font-medium">
            <CheckCircle2 size={15} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
            {text('Backup created', '备份已完成')}: {exported.file}
          </p>
          <p className="text-[var(--muted-foreground)]">
            {exported.files} {text('files', '个文件')} · {megabytes(exported.total_bytes)}
            {exported.no_secrets ? ` · ${text('secrets redacted', '密钥已脱敏')} (${exported.redacted.length})` : ''}
          </p>
          {Object.keys(counts).length ? (
            <p className="text-xs text-[var(--muted-foreground)]">
              {text('Conversations', '对话')} {counts.sessions ?? 0} · {text('messages', '消息')}{' '}
              {counts.messages ?? 0} · {text('review items', '复习条目')} {counts.review_items ?? 0}
            </p>
          ) : null}
        </div>
      ) : null}

      {verified ? (
        <div
          role="status"
          className="space-y-1 rounded-xl border border-[var(--border)] p-4 text-sm"
        >
          <p className="font-medium">
            {verified.ok
              ? text(`Verified: ${verified.file}`, `校验通过：${verified.file}`)
              : text('This backup has problems', '这份备份有问题')}
          </p>
          {verified.skipped?.length ? (
            <p className="break-all text-xs text-[var(--muted-foreground)]">
              {text('Skipped unfinished archives', '已跳过未写完的备份')}: {verified.skipped.join(', ')}
            </p>
          ) : null}
          {verified.problems.map((problem, index) => (
            <p key={index} className="text-xs text-[var(--destructive)]">
              {problem}
            </p>
          ))}
          {!verified.ok && verified.detail ? (
            <p className="break-all text-xs text-[var(--destructive)]">{verified.detail}</p>
          ) : null}
        </div>
      ) : null}

      {restored ? (
        <div
          role="status"
          className="space-y-1 rounded-xl border border-[var(--border)] p-4 text-sm"
        >
          <p className="font-medium">
            {restored.ok
              ? text('Restore drill succeeded', '恢复演练通过')
              : text('Restore drill found problems', '恢复演练发现问题')}
          </p>
          {restored.verification && (
            <p>
              {text('Verified restored files', '已核对恢复后的文件')} {restored.verification.verified_files}
              {' · '}
              {text('Verified databases', '已校验数据库')} {restored.verification.verified_databases}
              {' · '}
              {text('Backup version', '备份来源版本')} {restored.verification.source_version}
            </p>
          )}
          {restored.restored_to ? (
            <p className="break-all text-xs text-[var(--muted-foreground)]">
              {text('Restored into', '已恢复到')}: {restored.restored_to}
            </p>
          ) : null}
          {restored.skipped?.length ? (
            <p className="break-all text-xs text-[var(--muted-foreground)]">
              {text('Skipped unfinished archives', '已跳过未写完的备份')}: {restored.skipped.join(', ')}
            </p>
          ) : null}
          {restored.problems.map((problem, index) => (
            <p key={index} className="text-xs text-[var(--destructive)]">
              {problem}
            </p>
          ))}
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            {text(
              'A restore drill uses an isolated folder. On desktop, choose Restore an archive to replace the active learning data.',
              '演练会恢复到隔离目录。如需替换现有学习数据，请在桌面版选择恢复备份。'
            )}
          </p>
        </div>
      ) : null}

      {busy ? (
        <p role="status" className="text-sm text-[var(--muted-foreground)]">
          {phase === 'exporting'
            ? text('Packing your learning record…', '正在打包学习记录…')
            : phase === 'verifying'
              ? text('Checking counts and hashes…', '正在核对数量与哈希…')
              : text('Restoring into an isolated folder…', '正在恢复到隔离目录…')}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-[var(--destructive)]">
          {error}
        </p>
      ) : null}
    </section>
  )
}
