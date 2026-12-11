'use client'

import Tooltip from "@/shared/ui/Tooltip";
import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import dynamic from 'next/dynamic'
import {
  Archive,
  ArchiveRestore,
  FileText,
  Folder,
  FolderInput,
  Globe2,
  Pencil,
  Plus,
  Search,
  Settings2,
  Trash2,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { SettingSection, SettingsPageHeader, inputClass, selectClass, selectOptionClass, subPanelClass } from '@/components/settings/shared'
import { useCognitiveProfile } from '@/features/pedagogy/store/cognitive-profile-store'
import type { CognitiveBand, CognitiveSubBand } from '@/features/pedagogy/model/types'
import { WorkspaceResourcePicker } from '@/components/workspaces/WorkspaceResourcePicker'
import { WorkspaceInstructionsField } from '@/components/workspaces/WorkspaceInstructionsField'
import { SystemWorkspaceSnapshot } from '@/components/workspaces/SystemWorkspaceSnapshot'
import {
  batchArchiveWorkspaces,
  batchDeleteWorkspaces,
  deleteWorkspace,
  getWorkspaceCatalog,
  inheritedWorkspaceResources,
  migrateWorkspace,
  saveWorkspace,
  workspaceChatHref,
  type ChatWorkspaceRegistration,
  type WorkspaceCatalog,
} from '@/lib/workspaces-api'

type RunAction = (
  action: () => Promise<unknown>,
  options?: { busyMessage?: string; successNotice?: string }
) => Promise<boolean>
type WorkspaceStatusFilter = 'all' | 'active' | 'archived'

const ServerFolderPicker = dynamic(() => import('@/components/workspaces/ServerFolderPicker').then(module => module.ServerFolderPicker), { ssr: false })
const actionClass = 'inline-flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-2 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50'
const dangerActionClass = 'inline-flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-2 text-xs text-destructive transition-colors hover:bg-destructive/10 disabled:opacity-50'
const dangerPrimaryClass = 'inline-flex items-center justify-center gap-1.5 rounded-lg bg-destructive px-3 py-2 text-sm text-destructive-foreground transition-opacity hover:opacity-90 disabled:opacity-50'
const primaryClass = 'inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--foreground)] px-3 py-2 text-sm text-[var(--background)] disabled:opacity-50'

type WorkspaceBandChoice =
  | ''
  | 'foundational:junior_high'
  | 'foundational:senior_high'
  | 'undergrad_exam'
  | 'research_pro'

function formatBandLabel(
  band: CognitiveBand,
  subBand: CognitiveSubBand,
  t: (key: string) => string,
): string {
  if (band === 'foundational') {
    if (subBand === 'junior_high') {
      return `${t('cognitive.band.foundational.title')} (${t('cognitive.band.foundationalJunior.label')})`
    }
    if (subBand === 'senior_high') {
      return `${t('cognitive.band.foundational.title')} (${t('cognitive.band.foundationalSenior.label')})`
    }
    return t('cognitive.band.foundational.title')
  }
  if (band === 'research_pro') return t('cognitive.band.researchPro.title')
  return t('cognitive.band.undergradExam.title')
}

function WorkspacePaceSelect({ workspaceId }: { workspaceId: string }) {
  const { t } = useTranslation()
  const { data, saving, updateWorkspace, clearWorkspaceOverride } = useCognitiveProfile(workspaceId)
  const accountBand: CognitiveBand = data?.account?.cognitive_band ?? 'undergrad_exam'
  const accountSubBand: CognitiveSubBand = data?.account?.sub_band ?? 'default'
  const accountLabel = formatBandLabel(accountBand, accountSubBand, t)

  const ovrBand = data?.workspace?.cognitive_band ?? null
  const ovrSubBand = data?.workspace?.sub_band ?? 'default'
  const value: WorkspaceBandChoice =
    ovrBand === null
      ? ''
      : ovrBand === 'foundational'
        ? ovrSubBand === 'senior_high'
          ? 'foundational:senior_high'
          : 'foundational:junior_high'
        : ovrBand

  return (
    <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
      <div className="min-w-0">
        <span className="block text-xs font-medium text-[var(--foreground)]">
          {t('cognitive.workspaceOverrideLabel')}
        </span>
        <span className="block text-xs text-[var(--muted-foreground)]">
          {t('cognitive.workspacePaceDesc')}
        </span>
      </div>
      <select
        aria-label={t('cognitive.workspaceOverrideLabel')}
        disabled={saving}
        value={value}
        onChange={event => {
          const next = event.currentTarget.value as WorkspaceBandChoice
          if (!next) {
            void clearWorkspaceOverride()
            return
          }
          if (next === 'foundational:junior_high') {
            void updateWorkspace({ cognitive_band: 'foundational', sub_band: 'junior_high' })
            return
          }
          if (next === 'foundational:senior_high') {
            void updateWorkspace({ cognitive_band: 'foundational', sub_band: 'senior_high' })
            return
          }
          void updateWorkspace({ cognitive_band: next, sub_band: 'default' })
        }}
        className={`${selectClass} w-auto min-w-[220px] py-1.5 text-xs`}
      >
        <option value="" className={selectOptionClass}>
          {t('cognitive.workspaceInheritOption', { band: accountLabel })}
        </option>
        <option value="foundational:junior_high" className={selectOptionClass}>
          {`${t('cognitive.band.foundational.title')} (${t('cognitive.band.foundationalJunior.label')})`}
        </option>
        <option value="foundational:senior_high" className={selectOptionClass}>
          {`${t('cognitive.band.foundational.title')} (${t('cognitive.band.foundationalSenior.label')})`}
        </option>
        <option value="undergrad_exam" className={selectOptionClass}>
          {t('cognitive.band.undergradExam.title')}
        </option>
        <option value="research_pro" className={selectOptionClass}>
          {t('cognitive.band.researchPro.title')}
        </option>
      </select>
    </div>
  )
}

function WorkspaceRow({
  row,
  run,
  busy,
  selected = false,
  onToggleSelect,
}: {
  row: ChatWorkspaceRegistration
  run: RunAction
  busy: boolean
  selected?: boolean
  onToggleSelect?: (workspaceId: string) => void
}) {
  const { t } = useTranslation()
  const [resourcesOpen, setResourcesOpen] = useState(false)
  const [instructionsOpen, setInstructionsOpen] = useState(false)
  const [instructions, setInstructions] = useState(row.instructions ?? '')
  const [resources, setResources] = useState(row.resources ?? inheritedWorkspaceResources())
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(row.display_name)
  const [moving, setMoving] = useState(false)
  const [destination, setDestination] = useState('')
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [deleteFiles, setDeleteFiles] = useState(false)
  const custom = row.kind === 'workspace'
  const Icon = row.kind === 'system' ? Settings2 : row.kind === 'general' ? Globe2 : Folder
  const label = row.kind === 'system' ? t('System workspace') : row.kind === 'general' ? t('Default workspace') : row.display_name
  return (
    <article aria-label={label} className="group min-w-0 border-b border-[var(--border)] py-4 last:border-b-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {custom && onToggleSelect && (
          <input
            type="checkbox"
            checked={selected}
            onChange={() => onToggleSelect(row.workspace_id)}
            aria-label={t('Select workspace {{name}}', { name: row.display_name })}
            className="h-4 w-4 shrink-0 cursor-pointer rounded border-border accent-[var(--primary)]"
          />
        )}
        <Icon size={18} strokeWidth={1.6} className="shrink-0 text-[var(--muted-foreground)]" />
        <h3 className="min-w-0 flex-1 break-words text-[14px] font-medium">{label}</h3>
        {row.archived && (
          <span className="rounded-md bg-muted/70 px-2 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)]">
            {t('Archived')}
          </span>
        )}
        <div className="flex max-w-full flex-wrap items-center gap-0.5 sm:opacity-80 sm:transition-opacity sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
          {row.kind !== 'system' && !row.archived && row.status === 'ready' && !busy && (
            <Link className={actionClass} href={row.kind === 'general' ? '/chat?dt_workspace=' : workspaceChatHref(row.workspace_id)}>
              <Plus size={14} />{t('New chat')}
            </Link>
          )}
          {row.kind !== 'system' && !row.archived && (
            <button
              type="button"
              className={actionClass}
              onClick={() => {
                setResources(row.resources ?? inheritedWorkspaceResources())
                setResourcesOpen(!resourcesOpen)
                setConfirmingDelete(false)
              }}
            >
              <Settings2 size={14} />{t('Assigned resources')}
            </button>
          )}
          {row.kind !== 'system' && !row.archived && (
            <button
              type="button"
              className={actionClass}
              aria-expanded={instructionsOpen}
              onClick={() => {
                setInstructions(row.instructions ?? '')
                setInstructionsOpen(!instructionsOpen)
                setConfirmingDelete(false)
              }}
            >
              <FileText size={14} />{t('Workspace instructions')}
            </button>
          )}
          {custom && (
            <Tooltip label={t('Rename workspace')} side="top">
              <button
                type="button"
                className={actionClass}
                aria-label={t('Rename workspace')}
                onClick={() => {
                  setName(row.display_name)
                  setEditing(!editing)
                  setMoving(false)
                  setConfirmingDelete(false)
                }}
              >
                <Pencil size={14} />
              </button>
            </Tooltip>
          )}
          <Tooltip label={t('Move folder')} side="top">
            <button
              type="button"
              className={actionClass}
              aria-label={t('Move folder')}
              onClick={() => {
                setMoving(!moving)
                setEditing(false)
                setConfirmingDelete(false)
                setDestination('')
              }}
            >
              <FolderInput size={14} />
            </button>
          </Tooltip>
          {custom && (
            <Tooltip label={row.archived ? t('Restore workspace') : t('Archive workspace')} side="top">
              <button
                type="button"
                className={actionClass}
                aria-label={row.archived ? t('Restore workspace') : t('Archive workspace')}
                onClick={() => void run(() => saveWorkspace({ archived: !row.archived }, row.workspace_id))}
              >
                {row.archived ? <ArchiveRestore size={14} /> : <Archive size={14} />}
              </button>
            </Tooltip>
          )}
          {custom && (
            <Tooltip label={t('Delete workspace')} side="top">
              <button
                type="button"
                className={dangerActionClass}
                aria-label={t('Delete workspace')}
                aria-expanded={confirmingDelete}
                onClick={() => {
                  setConfirmingDelete(value => !value)
                  setDeleteFiles(false)
                  setEditing(false)
                  setMoving(false)
                  setResourcesOpen(false)
                  setInstructionsOpen(false)
                }}
              >
                <Trash2 size={14} />
              </button>
            </Tooltip>
          )}
        </div>
      </div>
      <div className="mt-1.5 min-w-0 sm:pl-[30px]">
        {!custom && <p className="mb-2 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">{row.kind === 'system' ? t('Sanitized configuration snapshots, Skill files and MCP inventory. API keys and tokens remain in private configuration.') : t('Conversations without a selected workspace share files in this folder.')}</p>}
        <p className="select-all break-all font-mono text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">{row.path}</p>
        {row.archived && <p className="mt-1 text-xs text-[var(--muted-foreground)]">{t('Archived. Existing conversations and files are kept.')}</p>}
        {confirmingDelete && custom && (
          <div role="region" aria-label={t('Delete workspace')} className="mt-3 space-y-3 rounded-xl border border-destructive/40 bg-destructive/10 p-4">
            <div className="space-y-1">
              <p className="text-sm font-medium text-[var(--foreground)]">{t('Delete "{{name}}"?', { name: row.display_name })}</p>
              <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                {t('This removes the workspace registration from the workspace switcher and settings.')}
              </p>
            </div>
            {row.follows_root ? (
              <label className="flex cursor-pointer items-start gap-2 text-xs text-[var(--foreground)]">
                <input
                  type="checkbox"
                  checked={deleteFiles}
                  onChange={event => setDeleteFiles(event.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-border accent-[var(--destructive)]"
                />
                <span>
                  <span className="font-medium">{t('Also delete the managed workspace folder on disk')}</span>
                  <span className="mt-0.5 block text-[var(--muted-foreground)]">
                    {t('Warning: this permanently removes files inside the workspace folder.')}
                  </span>
                </span>
              </label>
            ) : (
              <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                {t('This workspace uses a custom folder outside the managed root. Its files on disk will not be deleted.')}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={dangerPrimaryClass}
                onClick={async () => {
                  const ok = await run(
                    () => deleteWorkspace(row.workspace_id, { deleteFiles }),
                    { successNotice: t('Workspace deleted.') }
                  )
                  if (ok) setConfirmingDelete(false)
                }}
              >
                <Trash2 size={14} />{t('Delete permanently')}
              </button>
              <button type="button" className={actionClass} onClick={() => setConfirmingDelete(false)}>
                {t('Cancel')}
              </button>
            </div>
          </div>
        )}
        {instructionsOpen && (
          <form className={`${subPanelClass} mt-3 space-y-3 p-4`} onSubmit={async event => { event.preventDefault(); if (await run(() => saveWorkspace({ instructions }, row.workspace_id))) setInstructionsOpen(false) }}>
            <WorkspaceInstructionsField value={instructions} onChange={setInstructions} />
            <div className="flex gap-2"><button type="submit" className={primaryClass}>{t('Save')}</button><button type="button" className={actionClass} onClick={() => setInstructionsOpen(false)}>{t('Cancel')}</button></div>
          </form>
        )}
        {resourcesOpen && (
          <form className={`${subPanelClass} mt-3 space-y-3 p-4`} onSubmit={async event => { event.preventDefault(); if (await run(() => saveWorkspace({ resources }, row.workspace_id))) setResourcesOpen(false) }}>
            <WorkspaceResourcePicker value={resources} onChange={setResources} workspaceId={row.workspace_id} />
            <p className="text-xs text-[var(--muted-foreground)]">{t('Changes apply to subsequent turns. Existing conversations and files are kept.')}</p>
            <div className="flex gap-2"><button type="submit" className={primaryClass}>{t('Save')}</button><button type="button" className={actionClass} onClick={() => setResourcesOpen(false)}>{t('Cancel')}</button></div>
          </form>
        )}
        {editing && (
          <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={async event => { event.preventDefault(); if (await run(() => saveWorkspace({ name: name.trim() }, row.workspace_id))) setEditing(false) }}>
            <label className="min-w-0 flex-1 text-xs">{t('Workspace name')}<input autoFocus className={`${inputClass} mt-1`} value={name} onChange={event => setName(event.target.value)} maxLength={100} required /></label>
            <button className={primaryClass} disabled={!name.trim()} type="submit">{t('Save')}</button>
            <button className={actionClass} type="button" onClick={() => setEditing(false)}>{t('Cancel')}</button>
          </form>
        )}
        {moving && (
          <form
            className={`${subPanelClass} mt-3 space-y-3 p-4`}
            onSubmit={async event => {
              event.preventDefault()
              if (
                await run(
                  () => migrateWorkspace(destination.trim(), row.workspace_id),
                  { busyMessage: t('Working. Migration copies and verifies your files; please wait…') }
                )
              ) {
                setMoving(false)
              }
            }}
          >
            <p className="text-xs text-[var(--muted-foreground)]">{row.follows_root ? t('Follows root') : t('Custom location')}</p>
            <label className="block text-xs">{t('New storage folder')}<input autoFocus className={`${inputClass} mt-1 font-mono`} value={destination} onChange={event => setDestination(event.target.value)} required placeholder={t('Enter a destination folder that does not exist yet')} /></label>
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">{t('Copy and verify before switching. The workspace ID and conversation bindings stay unchanged; the old folder is kept as a backup.')}</p>
            <div className="flex gap-2"><button type="submit" disabled={!destination.trim()} className={primaryClass}>{t('Start migration')}</button><button type="button" className={actionClass} onClick={() => setMoving(false)}>{t('Cancel')}</button></div>
          </form>
        )}
        {row.kind !== 'system' && !row.archived && (
          <WorkspacePaceSelect workspaceId={row.kind === 'general' ? '' : row.workspace_id} />
        )}
        {row.error && <p role="alert" className="mt-2 text-xs text-[var(--destructive)]">{row.error}</p>}
        {row.kind === 'system' && <SystemWorkspaceSnapshot />}
      </div>
    </article>
  )
}

export default function WorkspaceSettingsSection() {
  const { t } = useTranslation()
  const [catalog, setCatalog] = useState<WorkspaceCatalog | null>(null)
  const [root, setRoot] = useState('')
  const [busy, setBusy] = useState(false)
  const [busyMessage, setBusyMessage] = useState('')
  const [creating, setCreating] = useState(false)
  const [browsing, setBrowsing] = useState(false)
  const [resources, setResources] = useState(inheritedWorkspaceResources)
  const [instructions, setInstructions] = useState('')
  const [name, setName] = useState('')
  const [path, setPath] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<WorkspaceStatusFilter>('all')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [confirmingBatchDelete, setConfirmingBatchDelete] = useState(false)
  const [batchDeleteFiles, setBatchDeleteFiles] = useState(false)

  const refresh = useCallback(async () => {
    const next = await getWorkspaceCatalog()
    const validCustomIds = new Set(next.workspaces.filter(row => row.kind === 'workspace').map(row => row.workspace_id))
    setCatalog(next)
    setRoot(next.root)
    setSelectedIds(prev => prev.filter(id => validCustomIds.has(id)))
    setError('')
  }, [])

  useEffect(() => {
    void refresh().catch(err => setError(String(err.message)))
  }, [refresh])

  const run: RunAction = async (action, options) => {
    setBusy(true)
    setBusyMessage(options?.busyMessage || t('Working…'))
    setError('')
    setNotice('')
    try {
      await action()
      await refresh()
      setNotice(options?.successNotice || t('Workspace updated.'))
      return true
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      return false
    } finally {
      setBusy(false)
      setBusyMessage('')
    }
  }

  const customWorkspaces = useMemo(
    () => (catalog ? catalog.workspaces.filter(row => row.kind === 'workspace') : []),
    [catalog]
  )
  const activeCount = useMemo(() => customWorkspaces.filter(row => !row.archived).length, [customWorkspaces])
  const archivedCount = customWorkspaces.length - activeCount

  const filteredCustomWorkspaces = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return customWorkspaces.filter(row => {
      if (statusFilter === 'active' && row.archived) return false
      if (statusFilter === 'archived' && !row.archived) return false
      if (!query) return true
      return (
        row.display_name.toLowerCase().includes(query) ||
        row.workspace_id.toLowerCase().includes(query) ||
        row.path.toLowerCase().includes(query)
      )
    })
  }, [customWorkspaces, searchQuery, statusFilter])

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds])
  const selectedRows = useMemo(
    () => customWorkspaces.filter(row => selectedSet.has(row.workspace_id)),
    [customWorkspaces, selectedSet]
  )
  const allFilteredSelected =
    filteredCustomWorkspaces.length > 0 &&
    filteredCustomWorkspaces.every(row => selectedSet.has(row.workspace_id))
  const hasSelectedActive = selectedRows.some(row => !row.archived)
  const hasSelectedArchived = selectedRows.some(row => row.archived)
  const hasSelectedManaged = selectedRows.some(row => row.follows_root)

  const toggleSelectRow = useCallback((workspaceId: string) => {
    setConfirmingBatchDelete(false)
    setSelectedIds(prev => (prev.includes(workspaceId) ? prev.filter(id => id !== workspaceId) : [...prev, workspaceId]))
  }, [])

  const toggleSelectAllFiltered = useCallback(() => {
    setConfirmingBatchDelete(false)
    const filteredIds = filteredCustomWorkspaces.map(row => row.workspace_id)
    if (allFilteredSelected) {
      const filteredSet = new Set(filteredIds)
      setSelectedIds(prev => prev.filter(id => !filteredSet.has(id)))
    } else {
      setSelectedIds(prev => Array.from(new Set([...prev, ...filteredIds])))
    }
  }, [allFilteredSelected, filteredCustomWorkspaces])

  const runBatchArchive = async (archived: boolean) => {
    const targets = selectedRows.filter(row => row.archived !== archived).map(row => row.workspace_id)
    if (targets.length === 0) return
    setBusy(true)
    setBusyMessage(t('Working…'))
    setError('')
    setNotice('')
    try {
      const result = await batchArchiveWorkspaces(targets, archived)
      await refresh()
      if (result.failed.length > 0) {
        setError(
          t('{{failed}} of {{total}} workspaces failed: {{reason}}', {
            failed: result.failed.length,
            total: targets.length,
            reason: result.failed[0].error,
          })
        )
      }
      if (result.succeeded.length > 0) {
        const succeededSet = new Set(result.succeeded)
        setSelectedIds(prev => prev.filter(id => !succeededSet.has(id)))
        setNotice(
          archived
            ? t('Archived {{count}} workspaces.', { count: result.succeeded.length })
            : t('Restored {{count}} workspaces.', { count: result.succeeded.length })
        )
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
      setBusyMessage('')
    }
  }

  const runBatchDelete = async () => {
    const targets = selectedRows.map(row => row.workspace_id)
    if (targets.length === 0) return
    setBusy(true)
    setBusyMessage(t('Working…'))
    setError('')
    setNotice('')
    try {
      const result = await batchDeleteWorkspaces(targets, { deleteFiles: batchDeleteFiles })
      await refresh()
      setConfirmingBatchDelete(false)
      setBatchDeleteFiles(false)
      if (result.failed.length > 0) {
        setError(
          t('{{failed}} of {{total}} workspaces failed: {{reason}}', {
            failed: result.failed.length,
            total: targets.length,
            reason: result.failed[0].error,
          })
        )
      }
      if (result.succeeded.length > 0) {
        const succeededSet = new Set(result.succeeded)
        setSelectedIds(prev => prev.filter(id => !succeededSet.has(id)))
        setNotice(t('Deleted {{count}} workspaces.', { count: result.succeeded.length }))
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
      setBusyMessage('')
    }
  }

  return (
    <div>
      <SettingsPageHeader title={t('Workspaces')} description={t('Keep conversations, learning materials and progress together in one workspace.')} actions={
        <button type="button" disabled={busy || !catalog} onClick={() => setCreating(!creating)} className={primaryClass}><Plus size={15} />{t('New workspace')}</button>
      } />
      {error && <div role="alert" className="mb-4 rounded-lg border border-[var(--destructive)] p-3 text-sm text-[var(--destructive)]">{error}{!catalog && <button className="ml-3 underline" onClick={() => void refresh().catch(err => setError(String(err.message)))}>{t('Retry')}</button>}</div>}
      {(busy || notice) && <p role="status" className="mb-4 text-sm text-[var(--muted-foreground)]">{busy ? busyMessage || t('Working…') : notice}</p>}
      {!catalog ? (!error && <div aria-busy="true" className="h-44 animate-pulse rounded-xl bg-[var(--muted)]" />) : (
        <fieldset disabled={busy} className="min-w-0 disabled:opacity-70">
          <SettingSection title={t('Custom workspaces')} description={t('Books, Mastery Path, Reading, Watching and conversations are isolated by workspace.')}>
            {creating && (
              <form className={`${subPanelClass} my-4 space-y-3 p-4 sm:p-5`} onSubmit={async event => {
                event.preventDefault()
                if (await run(() => saveWorkspace({ name: name.trim(), resources, ...(instructions.trim() ? { instructions } : {}), ...(path.trim() ? { path: path.trim() } : {}) }))) { setName(''); setPath(''); setInstructions(''); setResources(inheritedWorkspaceResources()); setCreating(false) }
              }}>
                <label className="block text-sm">{t('Workspace name')}<input autoFocus className={`${inputClass} mt-1`} value={name} onChange={event => setName(event.target.value)} required maxLength={100} placeholder={t('e.g. Probability')} /></label>
                <WorkspaceInstructionsField value={instructions} onChange={setInstructions} />
                <WorkspaceResourcePicker value={resources} onChange={setResources} />
                <details className="rounded-lg border border-[var(--border)] bg-background/40 px-3 py-2">
                  <summary className="cursor-pointer select-none text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
                    {t('Advanced storage path (optional)')}
                  </summary>
                  <div className="mt-2.5 space-y-2">
                    <label className="block text-xs">{t('Existing folder path (optional)')}<input className={`${inputClass} mt-1 font-mono`} value={path} onChange={event => setPath(event.target.value)} placeholder={t('Leave empty to create under root')} /></label>
                    <button type="button" className={actionClass} onClick={() => setBrowsing(true)}><Folder size={15} />{t('Choose a server folder')}</button>
                    <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">{t('Place files in the folder for the agent to read. Generated files go into outputs/.')}</p>
                  </div>
                </details>
                <div className="flex gap-2"><button type="submit" disabled={!name.trim()} className={primaryClass}>{t('Create workspace')}</button><button type="button" className={actionClass} onClick={() => setCreating(false)}>{t('Cancel')}</button></div>
              </form>
            )}
            {customWorkspaces.length > 0 && (
              <div className="mt-3 space-y-2.5 border-b border-[var(--border)] pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative min-w-[200px] flex-1">
                    <Search
                      size={14}
                      aria-hidden="true"
                      className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
                    />
                    <input
                      type="search"
                      value={searchQuery}
                      onChange={event => setSearchQuery(event.target.value)}
                      placeholder={t('Search workspaces…')}
                      aria-label={t('Search workspaces…')}
                      className={`${inputClass} py-1.5 pl-8 pr-8 text-xs`}
                    />
                    {searchQuery && (
                      <button
                        type="button"
                        aria-label={t('Clear search')}
                        onClick={() => setSearchQuery('')}
                        className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      >
                        <X size={13} />
                      </button>
                    )}
                  </div>
                  <div className="flex items-center gap-1 rounded-lg bg-muted/60 p-0.5 text-xs">
                    {([
                      ['all', t('All'), customWorkspaces.length],
                      ['active', t('Active'), activeCount],
                      ['archived', t('Archived'), archivedCount],
                    ] as const).map(([key, labelText, count]) => (
                      <button
                        key={key}
                        type="button"
                        aria-pressed={statusFilter === key}
                        onClick={() => setStatusFilter(key)}
                        className={`rounded-md px-2.5 py-1 transition-colors ${
                          statusFilter === key
                            ? 'bg-[var(--background)] font-medium text-[var(--foreground)] shadow-sm'
                            : 'text-[var(--muted-foreground)] hover:text-[var(--foreground)]'
                        }`}
                      >
                        {labelText} <span className="tabular-nums opacity-70">{count}</span>
                      </button>
                    ))}
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    <label className="inline-flex cursor-pointer items-center gap-2 text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
                      <input
                        type="checkbox"
                        checked={allFilteredSelected}
                        disabled={filteredCustomWorkspaces.length === 0}
                        onChange={toggleSelectAllFiltered}
                        className="h-4 w-4 cursor-pointer rounded border-border accent-[var(--primary)] disabled:cursor-default"
                      />
                      <span>{t('Select all')}</span>
                    </label>
                    {selectedRows.length > 0 && (
                      <>
                        <span className="font-medium text-[var(--foreground)] tabular-nums">
                          {t('{{count}} selected', { count: selectedRows.length })}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedIds([])
                            setConfirmingBatchDelete(false)
                          }}
                          className="text-[var(--muted-foreground)] underline-offset-2 hover:text-[var(--foreground)] hover:underline"
                        >
                          {t('Clear selection')}
                        </button>
                      </>
                    )}
                  </div>
                  {selectedRows.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {hasSelectedActive && (
                        <button type="button" className={actionClass} onClick={() => void runBatchArchive(true)}>
                          <Archive size={14} />{t('Archive selected')}
                        </button>
                      )}
                      {hasSelectedArchived && (
                        <button type="button" className={actionClass} onClick={() => void runBatchArchive(false)}>
                          <ArchiveRestore size={14} />{t('Restore selected')}
                        </button>
                      )}
                      <button
                        type="button"
                        className={dangerActionClass}
                        aria-expanded={confirmingBatchDelete}
                        onClick={() => {
                          setConfirmingBatchDelete(value => !value)
                          setBatchDeleteFiles(false)
                        }}
                      >
                        <Trash2 size={14} />{t('Delete selected ({{count}})', { count: selectedRows.length })}
                      </button>
                    </div>
                  )}
                </div>
                {confirmingBatchDelete && selectedRows.length > 0 && (
                  <div role="region" aria-label={t('Delete selected ({{count}})', { count: selectedRows.length })} className="space-y-3 rounded-xl border border-destructive/40 bg-destructive/10 p-4">
                    <div className="space-y-1">
                      <p className="text-sm font-medium text-[var(--foreground)]">
                        {t('Delete {{count}} selected workspaces?', { count: selectedRows.length })}
                      </p>
                      <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
                        {selectedRows.slice(0, 4).map(item => item.display_name).join(' · ')}
                        {selectedRows.length > 4 ? ` … (+${selectedRows.length - 4})` : ''}
                      </p>
                    </div>
                    {hasSelectedManaged && (
                      <label className="flex cursor-pointer items-start gap-2 text-xs text-[var(--foreground)]">
                        <input
                          type="checkbox"
                          checked={batchDeleteFiles}
                          onChange={event => setBatchDeleteFiles(event.target.checked)}
                          className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-border accent-[var(--destructive)]"
                        />
                        <span>
                          <span className="font-medium">{t('Also delete managed workspace folders on disk')}</span>
                          <span className="mt-0.5 block text-[var(--muted-foreground)]">
                            {t('External custom folders outside the managed root are never deleted.')}
                          </span>
                        </span>
                      </label>
                    )}
                    <div className="flex flex-wrap gap-2">
                      <button type="button" className={dangerPrimaryClass} onClick={() => void runBatchDelete()}>
                        <Trash2 size={14} />{t('Delete {{count}} workspaces', { count: selectedRows.length })}
                      </button>
                      <button type="button" className={actionClass} onClick={() => setConfirmingBatchDelete(false)}>
                        {t('Cancel')}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
            {filteredCustomWorkspaces.map(row => (
              <WorkspaceRow
                key={row.workspace_id}
                row={row}
                run={run}
                busy={busy}
                selected={selectedSet.has(row.workspace_id)}
                onToggleSelect={toggleSelectRow}
              />
            ))}
            {customWorkspaces.length > 0 && filteredCustomWorkspaces.length === 0 && (
              <div className="flex flex-col items-center gap-2 py-8 text-center text-xs text-[var(--muted-foreground)]">
                <p>{t('No workspaces match your filter.')}</p>
                <button
                  type="button"
                  className={actionClass}
                  onClick={() => {
                    setSearchQuery('')
                    setStatusFilter('all')
                  }}
                >
                  {t('Reset filter')}
                </button>
              </div>
            )}
            {customWorkspaces.length === 0 && !creating && <div className="flex flex-col items-center gap-3 py-10 text-center text-[var(--muted-foreground)]"><Folder size={28} strokeWidth={1.2} /><p className="max-w-sm text-sm leading-relaxed">{t('Create a workspace for a topic or project so related conversations share its files.')}</p></div>}
          </SettingSection>
          <SettingSection title={t('Built-in workspaces')}>
            {catalog.workspaces
              .filter(row => row.kind !== 'workspace')
              .sort((a, b) => (a.kind === 'general' ? -1 : b.kind === 'general' ? 1 : 0))
              .map(row => <WorkspaceRow key={row.workspace_id} row={row} run={run} busy={busy} />)}
          </SettingSection>
          <details className="mt-6 rounded-xl border border-[var(--border)] bg-secondary/20 px-4 py-3">
            <summary className="cursor-pointer select-none text-sm font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
              {t('Advanced storage location & root migration')}
            </summary>
            <div className="mt-2">
              <SettingSection title={t('Storage location')} description={t('Workspaces default to root / workspace ID. Changing root migrates folders that follow it; custom locations stay in place. Remote deployments use server folders.')}>
                <form
                  className="space-y-3 py-4"
                  onSubmit={async event => {
                    event.preventDefault()
                    await run(
                      () => migrateWorkspace(root.trim()),
                      { busyMessage: t('Working. Migration copies and verifies your files; please wait…') }
                    )
                  }}
                >
                  <label className="block text-sm">{t('Workspace root folder')}<input className={`${inputClass} mt-2 font-mono`} value={root} onChange={event => setRoot(event.target.value)} required /></label>
                  {root.trim() !== catalog.root && <div className="flex flex-wrap items-center gap-3"><button type="submit" disabled={!root.trim()} className={primaryClass}>{t('Migrate to new root')}</button><p className="text-xs text-[var(--muted-foreground)]">{t('Old folders are kept as a backup. Finish running conversations before migrating.')}</p></div>}
                </form>
              </SettingSection>
            </div>
          </details>
        </fieldset>
      )}
      {browsing && <ServerFolderPicker onClose={() => setBrowsing(false)} onSelect={folder => {
        setPath(folder.path)
        if (!name.trim()) setName(folder.name.slice(0, 100))
      }} />}
    </div>
  )
}
