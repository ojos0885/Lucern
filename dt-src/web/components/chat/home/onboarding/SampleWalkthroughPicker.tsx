'use client'

import dynamic from 'next/dynamic'
import { useEffect, useId, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, BookOpen, GraduationCap, Loader2, Sigma, SlidersHorizontal } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { recordBetaEvent } from '@/lib/beta-telemetry'
import { readingCollectionRoute } from '@/lib/learning-routes'
import { resolveIntuitionHookPreset } from '@/lib/p1-hook-presets'
import { installSamplePack } from '@/lib/practice-export-api'
import workbooks from '@/lib/sample-workbooks.json'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { Button } from '@/shared/ui/Button'
import { IntuitionHookMicroCard } from '@/components/learning/IntuitionHookMicroCard'
import type { CognitiveBand } from '@/features/pedagogy/model/types'

const CognitiveBandOnboardingStrip = dynamic(
  () =>
    import('@/features/pedagogy/components/CognitiveBandOnboardingStrip').then(
      (m) => m.CognitiveBandOnboardingStrip
    ),
  { ssr: false }
)

function SamplePackIcon({ packId }: { packId: WalkthroughPackId }) {
  const Icon =
    packId === 'stem_math'
      ? Sigma
      : packId === 'humanities_reading'
        ? BookOpen
        : GraduationCap
  return (
    <span
      aria-hidden="true"
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--secondary)] text-[var(--primary)]"
    >
      <Icon size={17} strokeWidth={1.75} />
    </span>
  )
}

type WalkthroughPackId = keyof typeof workbooks
const ids = Object.keys(workbooks) as WalkthroughPackId[]
const BAND_PACK_ORDER: Record<CognitiveBand, readonly WalkthroughPackId[]> = {
  foundational: ['stem_math', 'humanities_reading', 'exam_cert'],
  undergrad_exam: ['exam_cert', 'stem_math', 'humanities_reading'],
  research_pro: ['humanities_reading', 'stem_math', 'exam_cert'],
}

function orderSamplePacks(
  cognitiveBand?: CognitiveBand | null,
  samplePacksOrder?: readonly string[] | null
): WalkthroughPackId[] {
  const valid = new Set<WalkthroughPackId>(ids)
  if (samplePacksOrder && samplePacksOrder.length > 0) {
    const seen = new Set<WalkthroughPackId>()
    const ordered: WalkthroughPackId[] = []
    for (const raw of samplePacksOrder) {
      if (valid.has(raw as WalkthroughPackId) && !seen.has(raw as WalkthroughPackId)) {
        const packId = raw as WalkthroughPackId
        seen.add(packId)
        ordered.push(packId)
      }
    }
    for (const fallback of ids) {
      if (!seen.has(fallback)) ordered.push(fallback)
    }
    return ordered
  }
  if (cognitiveBand && BAND_PACK_ORDER[cognitiveBand]) {
    return [...BAND_PACK_ORDER[cognitiveBand]]
  }
  return [...BAND_PACK_ORDER.undergrad_exam]
}
const testIds: Record<WalkthroughPackId, string> = {
  stem_math: 'stem',
  humanities_reading: 'humanities',
  exam_cert: 'exam-cert',
}
const teaserKeys: Record<WalkthroughPackId, string> = {
  stem_math: 'onboarding.sampleTeaser.stemMath',
  humanities_reading: 'onboarding.sampleTeaser.humanities',
  exam_cert: 'onboarding.sampleTeaser.examCert',
}
type Locale = 'en' | 'zh'
type Selection = {
  id: WalkthroughPackId
  language: Locale
  workspace: string
  href?: string
  practiceHref?: string
  failed?: boolean
}

interface Props {
  language: string
  onOpen: (readHref: string) => void
  onPreviewChange?: (active: boolean) => void
  testIdPrefix?: 'wizard-sample' | 'sample-pack'
  cognitiveBand?: CognitiveBand | null
  samplePacksOrder?: readonly string[] | null
  layout?: 'grid' | 'stack'
  /** When true, clicking a sample pack installs and opens the reader directly in 1 click. */
  directLaunch?: boolean
}

export function SampleWalkthroughPicker({
  language,
  onOpen,
  onPreviewChange,
  testIdPrefix = 'wizard-sample',
  cognitiveBand,
  samplePacksOrder,
  layout = 'grid',
  directLaunch = false,
}: Props) {
  const orderedIds = orderSamplePacks(cognitiveBand, samplePacksOrder)
  const { t } = useTranslation()
  const lang: Locale = language.toLowerCase().startsWith('zh') ? 'zh' : 'en'
  const [selection, setSelection] = useState<Selection | null>(null)
  const [launchingPack, setLaunchingPack] = useState<WalkthroughPackId | null>(null)
  const [directLaunchError, setDirectLaunchError] = useState<WalkthroughPackId | null>(null)
  const [profilePromptOpen, setProfilePromptOpen] = useState(false)
  const [profilePromptDone, setProfilePromptDone] = useState(false)
  const pending = useRef<symbol | null>(null)
  const mountedRef = useRef(true)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      pending.current = null
    }
  }, [])
  const headingId = useId()
  const chosen =
    !directLaunch && selection?.language === lang && selection.workspace === activeWorkspaceId()
      ? selection
      : null
  const id = chosen?.id
  const page = id ? workbooks[id][lang] : undefined

  const isPreviewOpen = Boolean(chosen && page)
  useEffect(() => {
    onPreviewChange?.(isPreviewOpen)
  }, [isPreviewOpen, onPreviewChange])

  useEffect(() => {
    if (id) heading.current?.focus({ preventScroll: true })
  }, [id])

  function select(pack: WalkthroughPackId) {
    const workspace = activeWorkspaceId()
    const current: Selection = { id: pack, language: lang, workspace }
    const token = Symbol()
    pending.current = token
    if (directLaunch) {
      setLaunchingPack(pack)
      setDirectLaunchError(null)
    } else {
      setSelection(current)
      onPreviewChange?.(true)
    }
    if (testIdPrefix === 'wizard-sample') {
      void recordBetaEvent('onboarding_mode_selected', {
        statusCode: 'sample',
        meta: { mode: 'sample', pack_id: pack, ui_language: lang },
      })
    }
    void installSamplePack(pack, lang, workspace)
      .then(result => {
        if (!mountedRef.current || pending.current !== token || workspace !== activeWorkspaceId()) return
        let href = result.read_href
        if (!href && result.workspace_id && result.material_id) {
          const query = new URLSearchParams({ material: result.material_id, unit: '1' })
          href = readingCollectionRoute(result.workspace_id, '') + '?' + query
        }
        void recordBetaEvent('sample_pack_installed', {
          statusCode: 'sample',
          meta: { mode: 'sample', pack_id: pack, ui_language: lang },
        })
        if (directLaunch) {
          setLaunchingPack(null)
          const target = href || result.practice_href
          if (target) {
            onOpen(target)
          } else {
            setDirectLaunchError(pack)
          }
          return
        }
        setSelection({
          ...current,
          href,
          practiceHref: result.practice_href,
          failed: !href && !result.practice_href,
        })
      })
      .catch(() => {
        if (!mountedRef.current || pending.current !== token) return
        if (directLaunch) {
          setLaunchingPack(null)
          setDirectLaunchError(pack)
          return
        }
        setSelection({ ...current, failed: true })
      })
  }

  if (!chosen || !page) {
    return (
      <div className="space-y-2">
      <div
        data-testid={`${testIdPrefix}-panel`}
        className={layout === 'stack' ? 'grid gap-1.5' : 'grid gap-2.5 sm:grid-cols-3'}
      >
        {orderedIds.map(pack => {
          const isLaunching = directLaunch && launchingPack === pack
          return (
          <button
            key={pack}
            type="button"
            data-liquid-control="button"
            data-testid={`${testIdPrefix}-install-${testIds[pack]}`}
            disabled={directLaunch && launchingPack !== null}
            onClick={() => select(pack)}
            className={`group flex w-full min-w-0 items-center gap-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] text-left transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--secondary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-60 ${
              layout === 'stack' ? 'min-h-[48px] px-2.5 py-1.5' : 'min-h-[60px] p-2.5'
            }`}
          >
            <SamplePackIcon packId={pack} />
            <span className="min-w-0 flex-1 space-y-0.5">
              <span className="block text-[13px] font-semibold leading-4 text-[var(--foreground)]">
                {workbooks[pack][lang].title}
              </span>
              <span
                data-testid={`${testIdPrefix}-teaser-${testIds[pack]}`}
                className="block text-xs leading-4 text-[var(--muted-foreground)]"
              >
                {t(teaserKeys[pack])}
              </span>
            </span>
            {isLaunching ? (
              <Loader2
                size={14}
                aria-hidden="true"
                className="shrink-0 animate-spin text-[var(--primary)] motion-reduce:animate-none"
              />
            ) : (
              <ArrowRight
                size={14}
                aria-hidden="true"
                className="shrink-0 text-[var(--muted-foreground)] transition-transform duration-short ease-standard motion-reduce:transition-none group-hover:translate-x-0.5 group-hover:text-[var(--primary)]"
              />
            )}
          </button>
          )
        })}
      </div>
      {directLaunch && directLaunchError && (
        <div role="alert" className="flex items-center justify-end gap-2 text-xs text-[var(--muted-foreground)]">
          <span>{t('samplePreview.saveFailed')}</span>
          <Button type="button" size="sm" variant="ghost" onClick={() => select(directLaunchError)}>
            {t('samplePreview.retry')}
          </Button>
        </div>
      )}
      </div>
    )
  }
  const hookPreset = resolveIntuitionHookPreset({ samplePackId: chosen.id })
  return (
    <div className="space-y-3" data-testid="sample-workbook-preview">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => {
            pending.current = null
            setSelection(null)
          }}
        >
          <ArrowLeft size={15} aria-hidden="true" />
          {t('samplePreview.back')}
        </Button>
        <a
          href={`/sample-workbooks/${chosen.id}-${lang}.pdf`}
          download
          className="text-sm text-primary underline"
        >
          {t('samplePreview.download')}
        </a>
      </div>
      <article
        lang={lang}
        aria-labelledby={headingId}
        className="prose max-h-[52vh] max-w-none overflow-y-auto rounded-[12px] border border-border bg-card px-5 py-4 text-foreground sm:px-7 sm:py-5"
      >
        <p className="mb-2 text-xs text-muted-foreground">
          {page.title} · {t('samplePreview.firstPage')}
        </p>
        <h3
          ref={heading}
          id={headingId}
          tabIndex={-1}
          {...{ elementtiming: 'workbook-title' }}
          className="border-b border-border pb-3 text-xl font-semibold leading-tight"
        >
          {page.heading}
        </h3>
        {page.paragraphs.map((paragraph, i) => {
          const at = paragraph.indexOf(page.highlight)
          return (
            <p key={i} className="mt-3 text-sm leading-relaxed">
              {at < 0 ? (
                paragraph
              ) : (
                <>
                  {paragraph.slice(0, at)}
                  <mark {...{ elementtiming: 'workbook-highlight' }}>{page.highlight}</mark>
                  {paragraph.slice(at + page.highlight.length)}
                </>
              )}
            </p>
          )
        })}
        <p className="mt-4 border-l-2 border-primary pl-3 text-sm leading-relaxed">
          {page.reflection}
        </p>
      </article>
      <IntuitionHookMicroCard
        preset={hookPreset}
        compact
        enableHotkeys
        testId={`${testIdPrefix}-intuition-hook`}
      />
      {(chosen.href || chosen.practiceHref) && testIdPrefix === 'wizard-sample' && !profilePromptDone ? (
        <div
          data-testid="sample-progressive-profile-prompt"
          className="rounded-[12px] border border-[var(--border)] bg-[var(--secondary)]/60 px-3.5 py-2.5"
        >
          {profilePromptOpen ? (
            <CognitiveBandOnboardingStrip
              compact
              collapseOnComplete
              onComplete={() => {
                setProfilePromptDone(true)
                setProfilePromptOpen(false)
              }}
            />
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-[var(--muted-foreground)]">
                {t('onboarding.sampleProfilePrompt', {
                  defaultValue: '想让后续讲解更贴合你的基础？可按需调整学习深度与类比风格。',
                })}
              </span>
              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  data-testid="sample-progressive-profile-open"
                  icon={<SlidersHorizontal size={13} />}
                  onClick={() => setProfilePromptOpen(true)}
                >
                  {t('onboarding.sampleProfileTrigger', {
                    defaultValue: '定制学习偏好',
                  })}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setProfilePromptDone(true)}
                >
                  {t('Skip')}
                </Button>
              </div>
            </div>
          )}
        </div>
      ) : null}
      <div
        aria-live="polite"
        data-testid={chosen.href || chosen.practiceHref ? `${testIdPrefix}-ready-bar` : undefined}
        className="flex items-center justify-end gap-2"
      >
        {chosen.failed ? (
          <>
            <span className="text-sm text-muted-foreground">{t('samplePreview.saveFailed')}</span>
            <Button type="button" size="sm" variant="ghost" onClick={() => select(chosen.id)}>
              {t('samplePreview.retry')}
            </Button>
          </>
        ) : chosen.href || chosen.practiceHref ? (
          <>
            {chosen.practiceHref && (
              <a
                data-testid={`${testIdPrefix}-open-practice`}
                href={scopedUrl(chosen.practiceHref, chosen.workspace)}
                className="text-sm text-primary underline"
              >
                {t('sample_pack_open_drills')}
              </a>
            )}
            {chosen.href && (
              <a
                data-testid={`${testIdPrefix}-open-reader`}
                data-tactile="commit"
                href={scopedUrl(chosen.href, chosen.workspace)}
                onClick={event => {
                  if (
                    !event.metaKey &&
                    !event.ctrlKey &&
                    !event.shiftKey &&
                    !event.altKey &&
                    chosen.href
                  ) {
                    event.preventDefault()
                    onOpen(chosen.href)
                  }
                }}
                className="inline-flex items-center gap-2 rounded-lg bg-primary px-3.5 py-2 text-sm font-medium text-primary-foreground"
              >
                {t('samplePreview.continue')}
                <ArrowRight size={14} aria-hidden="true" />
              </a>
            )}
          </>
        ) : (
          <span className="text-sm text-muted-foreground">{t('samplePreview.saving')}</span>
        )}
      </div>
    </div>
  )
}
