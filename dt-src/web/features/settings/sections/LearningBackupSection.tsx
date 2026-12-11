'use client'

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Archive, CheckCircle2, Download, Loader2, ShieldCheck } from 'lucide-react'
import { desktopBackup } from '@/lib/desktop-picker'
import { apiFetch, apiUrl } from '@/lib/api'

const endpoint = '/api/settings/backup'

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

type RestoreResult = VerifyResult & { restored_to: string | null; verification?: {
  verified_files: number; verified_databases: number; source_version?: string
} | null }

type Phase = 'idle' | 'exporting' | 'verifying' | 'restoring'

async function post<T>(path: string, body?: object): Promise<T> {
  const response = await apiFetch(apiUrl(`${endpoint}${path}`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
  })
  const value = await response.json()
  if (!response.ok) throw new Error(value.detail || `Request failed (${response.status})`)
  return value as T
}

function megabytes(bytes: number): string {
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export default function LearningBackupSection() {
  const { t, i18n } = useTranslation()
  const zh = i18n.language.startsWith('zh')
  const text = (en: string, cn: string) => (zh ? cn : en)
  const [phase, setPhase] = useState<Phase>('idle')
  const [backups, setBackups] = useState<BackupRow[]>([])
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
      .then(value => {
        if (alive) setBackups(value.backups ?? [])
      })
      .catch(() => {
        // The list is a convenience; export/verify still work without it.
      })
    return () => {
      alive = false
    }
  }, [])

  async function run(next: Exclude<Phase, 'idle'>, work: () => Promise<void>) {
    setPhase(next)
    setError('')
    try {
      await work()
      const response = await apiFetch(apiUrl(`${endpoint}/list`))
      if (response.ok) {
        const value = await response.json()
        setBackups(value.backups ?? [])
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setPhase('idle')
    }
  }

  const counts = exported?.learning_counts ?? {}
  // Same rule the server applies when no file is named: the newest archive it
  // can actually read. `state` is absent on builds without the probe, and an
  // absent state must keep the old "newest wins" reading rather than nothing.
  const stateOf = (row: BackupRow) => row.state ?? 'ready'
  const verifyTarget = backups.find(row => stateOf(row) === 'ready') ?? backups[0]
  const nothingReadable = backups.length > 0 && !backups.some(row => stateOf(row) === 'ready')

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

      <label className="grid gap-1 text-sm">
        {t('Backup contents')}
        <select value={profile} disabled={busy} onChange={event => setProfile(event.target.value as typeof profile)}>
          <option value="full">{t('Full learning archive')}</option>
          <option value="compact-learning">{t('Compact learning archive')}</option>
        </select>
      </label>
      {nativeBackup && (
        <button type="button" disabled={busy} onClick={() => void run('restoring', async () => {
          const { ticket } = await post<{ticket: string}>('/desktop-ticket', {action:'restore'})
          await nativeBackup('restore', ticket)
        })}>{t('Restore an archive on this desktop')}</button>
      )}
      <div className="flex flex-wrap items-center gap-2" aria-busy={busy || undefined}>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void run('exporting', async () => {
              if (nativeBackup) {
                const { ticket } = await post<{ticket: string}>('/desktop-ticket', {action:'export'})
                await nativeBackup('export', ticket, profile)
              } else {
                const value = await post<ExportSummary>('/export?profile=' + profile)
                setExported(value)
              }
              setVerified(null)
              setRestored(null)
            })
          }
          className="inline-flex min-h-11 items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--dt-color-primary)] px-3 text-[length:var(--dt-text-body-sm)] font-semibold text-[var(--dt-color-on-primary)] transition-colors duration-[var(--dt-duration-short)] hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:opacity-50"
        >
          {phase === 'exporting' ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : (
            <Download size={14} aria-hidden="true" />
          )}
          {text('Export learning record', '导出学习记录')}
        </button>
        <button
          type="button"
          disabled={busy || !backups.length}
          onClick={() =>
            void run('verifying', async () => {
              setVerified(await post<VerifyResult>('/verify', {}))
            })
          }
          className="inline-flex min-h-11 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] px-3 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:text-[var(--dt-color-ink-3)]"
        >
          {phase === 'verifying' ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : (
            <ShieldCheck size={14} aria-hidden="true" />
          )}
          {text('Verify the latest readable backup', '校验最近可读取的备份')}
        </button>
        <button
          type="button"
          disabled={busy || !backups.length}
          onClick={() =>
            void run('restoring', async () => {
              setRestored(await post<RestoreResult>('/restore', {}))
            })
          }
          className="inline-flex min-h-11 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--dt-color-line)] px-3 text-[length:var(--dt-text-body-sm)] font-medium text-[var(--dt-color-ink)] transition-colors duration-[var(--dt-duration-short)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)] disabled:text-[var(--dt-color-ink-3)]"
        >
          {phase === 'restoring' ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : (
            <Archive size={14} aria-hidden="true" />
          )}
          {text('Run a restore drill (no data changes)', '恢复演练（不改动现有数据）')}
        </button>
      </div>
      {/* The API refuses an in-place overwrite with 409 on purpose (a live DB
          copy is not safe), so the button must not look like "restore now".
          Saying it up front is cheaper than an error toast after the click. */}
      <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
        {text(
          'This page never overwrites live data: restore runs into an isolated folder. Replacing the real records needs the app closed and the CLI command below.',
          '本页不会覆盖现有数据：「恢复」只在隔离目录里演练。真正覆盖需要先关闭应用，再执行下方命令行。'
        )}
      </p>

      {backups.length ? (
        <div className="space-y-1">
          {/* A backup name exists while the archive is being packed, so the
              list marks each row's readability instead of trusting the newest
              name. The server picks the same row for verify/drill. */}
          <ul className="space-y-1 text-xs leading-relaxed" data-backup-list="true">
            {backups.slice(0, 3).map((row, index) => {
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
          {restored.verification && <p>{text('Verified restored files', '已核对恢复后的文件')} {restored.verification.verified_files}
            {' · '}{text('Verified databases', '已校验数据库')} {restored.verification.verified_databases}
            {' · '}{text('Backup version', '备份来源版本')} {restored.verification.source_version}</p>}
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
