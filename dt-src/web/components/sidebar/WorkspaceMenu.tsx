'use client'

import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useId, useState, type ReactNode } from 'react'
import { Check, ChevronDown, Plus, Settings, Settings2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { TarnLogoMark } from '@/components/common/TarnLogoMark'
import { useMenuPopover } from '@/shared/ui/useMenuPopover'
import Tooltip from '@/shared/ui/Tooltip'
import { useWorkspaceChoices } from '@/components/workspaces/useWorkspaceChoices'
import { VersionBadge } from '@/components/sidebar/VersionBadge'
import { clientEditionLabel } from '@/lib/version'
import FeatureHelpLink from '@/components/help/FeatureHelpLink'

const WorkspaceMenuPaceStatus = dynamic(
  () =>
    import('@/features/pedagogy/components/WorkspaceMenuPaceStatus').then(
      m => m.WorkspaceMenuPaceStatus
    ),
  { ssr: false }
)

const GLYPH_TINTS = ['#e3655b', '#d9822b', '#c9a227', '#4f9d69', '#3d8fb8', '#6c6fd1', '#a35fc0', '#c25b8a']

/** A stable letter tile for a workspace; the general one wears the logo. */
export function WorkspaceGlyph({ name, general, size = 22 }: { name: string; general: boolean; size?: number }) {
  if (general)
    return (
      <span aria-hidden className="dt-workspace-glyph is-general" style={{ width: size, height: size }}>
        <TarnLogoMark size={size} />
      </span>
    )
  let hash = 0
  for (const char of name) hash = (hash * 31 + char.codePointAt(0)!) | 0
  return (
    <span
      aria-hidden
      className="dt-workspace-glyph"
      style={{ width: size, height: size, background: GLYPH_TINTS[Math.abs(hash) % GLYPH_TINTS.length], fontSize: size * 0.5 }}
    >
      {[...name.trim()][0]?.toUpperCase() ?? '·'}
    </span>
  )
}

/** The workspaces as menu items, the current one checked. */
export function WorkspaceChoiceList({ onChoose }: { onChoose?: () => void }) {
  const { t } = useTranslation()
  const { active, choices, choose } = useWorkspaceChoices()
  const isSingleWorkspace = choices.filter((c) => Boolean(c.workspace_id)).length === 0 && !active
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [createError, setCreateError] = useState('')

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = newName.trim()
    if (!trimmed || submitting) return
    setSubmitting(true)
    setCreateError('')
    try {
      const { saveWorkspace } = await import('@/lib/workspaces-api')
      const ws = await saveWorkspace({ name: trimmed })
      setNewName('')
      setCreating(false)
      onChoose?.()
      choose(ws.workspace_id)
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : t('Create failed'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <>
      {!isSingleWorkspace && (
        <>
          <div className="dt-menu-label flex items-center justify-between gap-2">
            <span>{t('Workspace')}</span>
            {choices.length > 5 && (
              <span className="text-[12px] font-normal tabular-nums opacity-70">{choices.length}</span>
            )}
          </div>
          <div
            data-workspace-choice-scroll="true"
            className="max-h-[min(340px,55vh)] overflow-y-auto overscroll-contain"
          >
            {choices.map(row => (
              <button
                key={row.workspace_id || 'general'}
                type="button"
                role="menuitem"
                aria-current={row.workspace_id === active ? 'page' : undefined}
                onClick={() => {
                  onChoose?.()
                  choose(row.workspace_id)
                }}
                className="dt-menu-item"
              >
                <WorkspaceGlyph name={row.display_name} general={!row.workspace_id} size={20} />
                <span className="min-w-0 flex-1 truncate">{row.display_name}</span>
                {row.workspace_id === active && <Check size={15} strokeWidth={2} className="shrink-0" />}
              </button>
            ))}
          </div>
          <div className="dt-menu-divider" />
        </>
      )}
      {creating ? (
        <form
          onSubmit={e => void handleQuickCreate(e)}
          className="space-y-1.5 px-2 py-1.5"
          onClick={e => e.stopPropagation()}
        >
          <input
            type="text"
            autoFocus
            maxLength={60}
            value={newName}
            onChange={e => setNewName(e.target.value)}
            placeholder={t('e.g. Linear Algebra or IELTS')}
            aria-label={t('New subject workspace')}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
          />
          {createError ? <p className="text-[12px] text-[var(--destructive)]">{createError}</p> : null}
          <div className="flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => {
                setCreating(false)
                setNewName('')
                setCreateError('')
              }}
              className="rounded-md px-2 py-1 text-[12px] text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
            >
              {t('Cancel')}
            </button>
            <button
              type="submit"
              disabled={!newName.trim() || submitting}
              className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary-foreground)] disabled:opacity-40"
            >
              {submitting ? t('Creating…') : t('Create')}
            </button>
          </div>
        </form>
      ) : (
        <button
          type="button"
          role="menuitem"
          data-testid="quick-create-workspace-btn"
          onClick={() => setCreating(true)}
          className={`dt-menu-item ${isSingleWorkspace ? 'is-quiet' : 'text-[var(--primary)]'}`}
        >
          <Plus size={16} strokeWidth={1.8} />
          <span>{isSingleWorkspace ? t('workspace.singleModeCreateHint', { defaultValue: 'New workspace' }) : t('New subject workspace')}</span>
        </button>
      )}
      <Link role="menuitem" href="/settings/workspace" prefetch={false} onClick={onChoose} className="dt-menu-item is-quiet">
        <Settings2 size={16} strokeWidth={1.6} />
        <span>{t('Manage workspaces')}</span>
      </Link>
    </>
  )
}

/**
 * The sidebar's header: which workspace this is, and the account-level
 * places (workspaces, settings, profile) that used to sit in the footer.
 */
export function WorkspaceMenu({
  accountSlot,
  onNavigate,
  compact = false,
}: {
  accountSlot?: ReactNode
  onNavigate?: () => void
  /** The collapsed rail's form: the workspace's mark alone, opening beside the rail. */
  compact?: boolean
}) {
  const { t } = useTranslation()
  const { active, currentName, choices } = useWorkspaceChoices()
  const isSingleWorkspace = choices.filter((c) => Boolean(c.workspace_id)).length === 0 && !active
  const [open, setOpen] = useState(false)
  const rootRef = useMenuPopover<HTMLDivElement>(open, setOpen)
  const menuId = useId()
  const close = () => {
    setOpen(false)
    onNavigate?.()
  }
  return (
    <div
      ref={rootRef}
      data-single-workspace={isSingleWorkspace ? 'true' : undefined}
      className={`dt-workspace-menu ${compact ? 'is-rail' : ''}`}
    >
      {compact ? (
        <Tooltip label={currentName} description={t('Manage workspaces')} side="right" suppressed={open}>
          <button
            type="button"
            aria-haspopup="menu"
            aria-expanded={open}
            aria-controls={menuId}
            aria-label={currentName}
            onClick={() => setOpen(value => !value)}
            className="dt-workspace-trigger"
          >
            <WorkspaceGlyph name={currentName} general={!active} />
          </button>
        </Tooltip>
      ) : (
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-controls={menuId}
          onClick={() => setOpen(value => !value)}
          className="dt-workspace-trigger"
        >
          <WorkspaceGlyph name={currentName} general={!active} />
          <span className="min-w-0 flex-1 truncate text-left">{currentName}</span>
          {!isSingleWorkspace && (
            <ChevronDown size={14} strokeWidth={1.8} className="shrink-0 opacity-60" />
          )}
        </button>
      )}
      {open && (
        <div id={menuId} role="menu" aria-label={t('Manage workspaces')} className="dt-popover dt-workspace-panel">
          <WorkspaceChoiceList onChoose={close} />
          <div className="dt-menu-divider" />
          <Link role="menuitem" href="/settings" prefetch={false} onClick={close} className="dt-menu-item">
            <Settings size={16} strokeWidth={1.6} />
            <span className="flex-1">{t('Settings')}</span>
          </Link>
          {accountSlot ? <div className="dt-menu-slot">{accountSlot}</div> : null}
          <FeatureHelpLink menu onNavigate={close} />
          <div className="dt-menu-divider" />
          <WorkspaceMenuPaceStatus active={active} onAdjust={close} />
          <div className="dt-menu-divider" />
          <div className="dt-menu-footer">
            <span
              className="min-w-0 truncate"
              title={clientEditionLabel(process.env.NEXT_PUBLIC_APP_VERSION)}
            >
              {clientEditionLabel(process.env.NEXT_PUBLIC_APP_VERSION, undefined, 'short')}
            </span>
            <VersionBadge onNavigate={close} />
          </div>
        </div>
      )}
    </div>
  )
}
