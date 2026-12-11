'use client'

import dynamic from 'next/dynamic'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Cpu, ShieldCheck, Sparkles } from 'lucide-react'
import { useModelSetupAccess } from '@/hooks/useModelSetupAccess'
import { isImeComposing } from '@/lib/ime'
import { invalidateLLMOptionsCache } from '@/lib/llm-options'
import {
  onDesktopWindowFocus,
  readClipboardApiKeyCandidate,
} from '@/lib/desktop-bridge'
import { Button } from '@/shared/ui/Button'
import { Field } from '@/shared/ui/Field'
import { InlineAlert } from '@/shared/ui/InlineAlert'
import { WarmSelect } from '@/shared/ui/WarmSelect'
import { inputClass } from '@/components/settings/shared'
import {
  activateLocalDiscoveryRuntime,
  completeOpenRouterOAuth,
  fetchSilentLocalDiscovery,
  getOpenRouterOAuthStatus,
  startOpenRouterOAuth,
  type SilentLocalDiscoveryResponse,
} from '@/features/free-tier-hub/transport/free-tier-client'
import { CloudProviderOptions } from './CloudProviderOptions'
import { useCloudSelection } from './useCloudSelection'
import { useCloudApplication } from './useCloudApplication'
import type { ProviderQuickPreset } from './provider-presets'

const ParentSetupModal = dynamic(
  () =>
    import('@/features/free-tier-hub/components/ParentSetupModal').then((m) => ({
      default: m.ParentSetupModal,
    })),
  { ssr: false }
)

interface Props {
  onReady: () => void
  onSelectLocal: () => void
  onSelectSample: () => void
  embedded?: boolean
}

export function CloudFreeKeyStep({ onReady, onSelectLocal, onSelectSample, embedded = false }: Props) {
  const { t, i18n } = useTranslation()
  const access = useModelSetupAccess()
  const lang = i18n?.language?.toLowerCase().startsWith('en') ? 'en' : 'zh'
  const admin = Boolean(access?.admin)
  const selection = useCloudSelection(admin, lang)
  const { busy, doneMessage, applyApiKeyPreset } = useCloudApplication(selection, admin, lang, onReady)
  const s = selection
  const [silentDiscovery, setSilentDiscovery] = useState<SilentLocalDiscoveryResponse | null>(null)
  const [localBusy, setLocalBusy] = useState(false)
  const [parentModalOpen, setParentModalOpen] = useState(false)
  const [oauthState, setOauthState] = useState('')
  const [oauthPhase, setOauthPhase] = useState<'idle' | 'waiting' | 'completed' | 'error'>('idle')
  const [oauthError, setOauthError] = useState('')
  const [oauthManualInput, setOauthManualInput] = useState('')
  const [oauthManualBusy, setOauthManualBusy] = useState(false)
  const [showAllProviders, setShowAllProviders] = useState(false)
  const [clipboardFilledNote, setClipboardFilledNote] = useState('')
  const oauthPollRef = useRef<number | null>(null)
  const mountedRef = useRef(true)
  const lastAutoClipboardRef = useRef('')
  const autoEnteredKeyRef = useRef('')
  const handleSmartPasteRef = useRef(s.handleSmartPasteInput)
  handleSmartPasteRef.current = s.handleSmartPasteInput
  const apiKeyRef = useRef(s.apiKey)
  apiKeyRef.current = s.apiKey
  const busyRef = useRef(busy)
  busyRef.current = busy
  const applyPresetRef = useRef(applyApiKeyPreset)
  applyPresetRef.current = applyApiKeyPreset

  const stopOauthPoll = useCallback(() => {
    if (oauthPollRef.current !== null) {
      window.clearInterval(oauthPollRef.current)
      oauthPollRef.current = null
    }
  }, [])

  useEffect(() => {
    mountedRef.current = true
    if (!admin) {
      return () => {
        mountedRef.current = false
        stopOauthPoll()
      }
    }
    const controller = new AbortController()
    void fetchSilentLocalDiscovery(false, { signal: controller.signal })
      .then((res) => {
        if (!controller.signal.aborted && mountedRef.current && res?.detected_any) {
          setSilentDiscovery(res)
        }
      })
      .catch(() => {})
    return () => {
      mountedRef.current = false
      controller.abort()
      stopOauthPoll()
    }
  }, [admin, stopOauthPoll])

  // Zero-friction clipboard auto-fill: watch mount, Electron BrowserWindow focus,
  // DOM focus/visibility/pointer events, and a lightweight 1s onboarding-only poll
  // while the input is still empty (even works side-by-side without switching windows).
  useEffect(() => {
    if (!admin || embedded || typeof window === 'undefined') return
    let active = true
    let inFlight = false
    const tryReadClipboard = async () => {
      if (!active || !mountedRef.current || inFlight) return
      if (busyRef.current || apiKeyRef.current.trim()) return
      inFlight = true
      try {
        const candidate = await readClipboardApiKeyCandidate()
        if (!active || !mountedRef.current || !candidate) return
        if (busyRef.current || apiKeyRef.current.trim()) return
        if (lastAutoClipboardRef.current === candidate) return
        lastAutoClipboardRef.current = candidate
        setClipboardFilledNote(
          t('wizard.clipboardAutofilledHint', {
            defaultValue: '已从剪贴板自动读取 API 密钥，正在识别并验证…',
          })
        )
        await handleSmartPasteRef.current(candidate)
      } finally {
        inFlight = false
      }
    }
    const onTrigger = () => {
      void tryReadClipboard()
    }
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        void tryReadClipboard()
      }
    }
    void tryReadClipboard()
    const unsubDesktopFocus = onDesktopWindowFocus(onTrigger)
    const pollTimer = window.setInterval(() => {
      if (document.visibilityState === 'visible' && !apiKeyRef.current.trim() && !busyRef.current) {
        void tryReadClipboard()
      }
    }, 1000)
    window.addEventListener('focus', onTrigger)
    window.addEventListener('pointerdown', onTrigger)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      active = false
      unsubDesktopFocus()
      window.clearInterval(pollTimer)
      window.removeEventListener('focus', onTrigger)
      window.removeEventListener('pointerdown', onTrigger)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [admin, embedded, t])

  // Direct auto-enter: as soon as the API key's provider is auto-detected &
  // verified on first-run onboarding, bind and enter Lucern with zero extra clicks.
  const trimmedApiKey = s.apiKey.trim()
  const keyMatchesVerified = Boolean(
    trimmedApiKey &&
      s.autoDetectState === 'matched' &&
      s.autoDetectVerified &&
      s.matchesDetectedKey(trimmedApiKey)
  )
  useEffect(() => {
    if (embedded || !admin || busy || s.error || !keyMatchesVerified) return
    if (autoEnteredKeyRef.current === trimmedApiKey) return
    autoEnteredKeyRef.current = trimmedApiKey
    void applyPresetRef.current({ skipProbe: true })
  }, [admin, busy, embedded, keyMatchesVerified, s.error, trimmedApiKey])

  const handleUseDetectedLocal = async () => {
    if (!silentDiscovery || localBusy) return
    const first = silentDiscovery.runtimes.find((r) => r.reachable && r.models.length > 0)
    const runtimeId = silentDiscovery.recommended_runtime || first?.id || ''
    const model = silentDiscovery.recommended_model || first?.models?.[0] || ''
    const baseUrl = silentDiscovery.recommended_base_url || first?.base_url || ''
    const binding = silentDiscovery.recommended_binding || first?.binding || 'openai'
    if (!runtimeId || !model || !baseUrl) {
      onSelectLocal()
      return
    }
    setLocalBusy(true)
    try {
      await activateLocalDiscoveryRuntime({
        id: runtimeId,
        label: first?.label || runtimeId,
        base_url: baseUrl,
        binding,
        model,
      })
      invalidateLLMOptionsCache()
      onReady()
    } catch {
      onSelectLocal()
    } finally {
      setLocalBusy(false)
    }
  }

  const handleStartOpenRouterOAuth = async () => {
    stopOauthPoll()
    setOauthError('')
    setOauthPhase('waiting')
    try {
      const started = await startOpenRouterOAuth()
      if (!mountedRef.current) return
      setOauthState(started.state)
      if (typeof window !== 'undefined' && started.authorize_url) {
        window.open(started.authorize_url, '_blank', 'noopener,noreferrer')
      }
      oauthPollRef.current = window.setInterval(() => {
        if (!mountedRef.current) {
          stopOauthPoll()
          return
        }
        void getOpenRouterOAuthStatus(started.state)
          .then((statusRes) => {
            if (!mountedRef.current) return
            if (statusRes.status === 'completed') {
              stopOauthPoll()
              setOauthPhase('completed')
              invalidateLLMOptionsCache()
              onReady()
            } else if (statusRes.status === 'expired' || statusRes.status === 'error') {
              stopOauthPoll()
              setOauthPhase('error')
              setOauthError(
                statusRes.error_code ||
                  t('v1_1_p2.openRouterOAuthError', {
                    defaultValue: 'OpenRouter 授权未完成，请重试或手动粘贴回调码。',
                  })
              )
            }
          })
          .catch(() => {})
      }, 1500)
    } catch (err) {
      if (!mountedRef.current) return
      setOauthPhase('error')
      setOauthError(
        err instanceof Error
          ? err.message
          : t('v1_1_p2.openRouterOAuthError', {
              defaultValue: 'OpenRouter 授权未完成，请重试或手动粘贴回调码。',
            })
      )
    }
  }

  const handleCompleteOpenRouterManual = async () => {
    const trimmed = oauthManualInput.trim()
    if (!trimmed || oauthManualBusy) return
    setOauthManualBusy(true)
    setOauthError('')
    try {
      const isUrl = /^https?:\/\//i.test(trimmed) || trimmed.includes('code=')
      let resolvedState = oauthState
      if (!resolvedState && isUrl) {
        try {
          const parsed = new URL(
            trimmed.startsWith('http') ? trimmed : `http://127.0.0.1/?${trimmed}`
          )
          resolvedState = parsed.searchParams.get('state') ?? ''
        } catch {
          // Backend validates state
        }
      }
      await completeOpenRouterOAuth(
        isUrl
          ? { state: resolvedState, callback_url: trimmed }
          : { state: resolvedState, code: trimmed }
      )
      stopOauthPoll()
      setOauthPhase('completed')
      setOauthManualInput('')
      invalidateLLMOptionsCache()
      onReady()
    } catch (err) {
      setOauthPhase('error')
      setOauthError(
        err instanceof Error
          ? err.message
          : t('v1_1_p2.openRouterOAuthError', {
              defaultValue: 'OpenRouter 授权未完成，请重试或手动粘贴回调码。',
            })
      )
    } finally {
      setOauthManualBusy(false)
    }
  }

  if (!access) return null
  if (!admin)
    return (
      <Button variant="secondary" onClick={onSelectSample}>
        {t('wizard.tabSample')}
      </Button>
    )

  const offers = s.resolvedPresets.filter(
    preset => preset.keyUrl && preset.pricing && preset.pricing.tier_kind !== 'low_cost_paid'
  )
  const fallback = s.resolvedPresets.find(preset => preset.id === 'zhipu')
  const gridPresets = embedded
    ? [
        ...offers,
        ...s.resolvedPresets.filter(
          preset => preset.keyUrl && !offers.some(o => o.id === preset.id)
        ),
      ].slice(0, 8)
    : offers.length
      ? offers
      : fallback
        ? [fallback]
        : []
  const openIssuer = (preset: ProviderQuickPreset) => {
    // The student is about to obtain a new key. A previous issuer's key must
    // never follow navigation to a different provider.
    if (s.apiKey.trim() && (s.presetId !== preset.id || !s.providerManualOverride)) {
      void s.handleSmartPasteInput('')
    }
    s.selectPreset(preset.id, { manual: true })
  }
  const canApply =
    !busy && Boolean(s.apiKey.trim()) && (!s.providerManualOverride || Boolean(s.modelName.trim()))

  const detectedLocalRuntime = silentDiscovery?.runtimes.find(
    (r) => r.reachable && r.models.length > 0
  )
  const detectedLocalLabel =
    detectedLocalRuntime?.label || silentDiscovery?.recommended_runtime || ''
  const detectedLocalModel =
    silentDiscovery?.recommended_model || detectedLocalRuntime?.models?.[0] || ''

  return (
    <section
      className="space-y-4"
      data-testid="wizard-cloud-step"
      aria-label={t('wizard.pasteAnyKeyLabel')}
    >
      {silentDiscovery?.detected_any && detectedLocalLabel && (
        <div
          data-testid="wizard-silent-local-banner"
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--success-surface)] px-4 py-3 text-[13px] text-[var(--success-foreground)]"
        >
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <Cpu size={15} aria-hidden="true" className="shrink-0" />
            <span className="font-medium leading-snug">
              {t('v1_1_p2.silentDiscoveryBanner', {
                runtime: detectedLocalLabel,
                model: detectedLocalModel,
                defaultValue: '已发现本机 {{runtime}}（{{model}}），可零费用离线使用',
              })}
            </span>
          </div>
          <button
            type="button"
            data-testid="wizard-silent-local-use-btn"
            disabled={localBusy}
            onClick={() => void handleUseDetectedLocal()}
            className="inline-flex min-h-[44px] items-center rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-100 disabled:bg-[var(--muted)] disabled:text-[var(--muted-foreground)] disabled:border-[var(--border)] disabled:shadow-none"
          >
            {t('v1_1_p2.silentDiscoveryUseBtn', {
              defaultValue: '立即启用本机模型',
            })}
          </button>
        </div>
      )}
      <fieldset disabled={busy} className="space-y-3">
        <Field label={t('wizard.pasteAnyKeyLabel')} hint={t('wizard.autoDetectIdleHint')}>
          <input
            data-testid="wizard-apikey-input"
            type="password"
            autoComplete="off"
            spellCheck={false}
            className={inputClass}
            value={s.apiKey}
            placeholder={t('wizard.apiKeyAutoPlaceholder')}
            onChange={event => {
              if (!event.target.value.trim()) {
                setClipboardFilledNote('')
              }
              void s.handleSmartPasteInput(event.target.value)
            }}
            onPaste={event => {
              const raw = event.clipboardData.getData('text')
              if (raw && /[\r\n=]/.test(raw)) {
                event.preventDefault()
                void s.handleSmartPasteInput(raw)
              }
            }}
            onKeyDown={event => {
              if (event.key === 'Enter' && !isImeComposing(event) && canApply) {
                event.preventDefault()
                void applyApiKeyPreset()
              }
            }}
          />
        </Field>
        {clipboardFilledNote &&
          !s.smartPasteNote &&
          !s.error &&
          (s.autoDetectState === 'idle' || s.autoDetectState === 'detecting') && (
            <p
              role="status"
              data-testid="wizard-clipboard-autofill-note"
              className="text-xs text-[var(--muted-foreground)]"
            >
              {clipboardFilledNote}
            </p>
          )}
        {s.smartPasteNote && (
          <p role="status" data-testid="wizard-smart-paste-note">
            {s.smartPasteNote}
          </p>
        )}
        {s.autoDetectState === 'detecting' && (
          <p role="status" data-testid="wizard-autodetect-loading">
            {t('wizard.autoDetectingHint')}
          </p>
        )}
        {!embedded && keyMatchesVerified && !s.error && (
          <p role="status" data-testid="wizard-auto-entering-note" className="text-xs font-medium text-[var(--primary)]">
            {t('wizard.autoEnteringHint', {
              provider: s.activePreset.label,
              defaultValue: '已自动识别 {{provider}}，正在配置并进入 Lucern…',
            })}
          </p>
        )}
        {s.autoDetectState === 'unmatched' && !s.providerManualOverride && (
          <p role="status" data-testid="wizard-autodetect-unmatched">
            {t('wizard.autoDetectUnmatchedInline')}
          </p>
        )}
        {(s.autoDetectState === 'matched' || s.providerManualOverride) && (
          <div data-testid="wizard-detected-provider-card">
            <p>
              {t(
                s.providerManualOverride
                  ? 'wizard.manualProviderSelected'
                  : 'wizard.autoDetectedProviderBadge',
                { provider: s.activePreset.label }
              )}
            </p>
            {s.fetchedModels.length > 0 && (
              <WarmSelect
                testId="wizard-inline-live-models"
                searchable
                value={s.modelName}
                onChange={s.setModelName}
                ariaLabel={t('wizard.manualModelIdLabel')}
                options={s.fetchedModels.map(id => ({ value: id, label: id }))}
              />
            )}
            {s.activePreset.keyUrl && !offers.some(p => p.id === s.presetId) && (
              <a
                href={s.activePreset.keyUrl}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => openIssuer(s.activePreset)}
                className="text-primary underline"
              >
                {t('wizard.claimIssuerKey', { provider: s.activePreset.label })}
              </a>
            )}
          </div>
        )}
        <CloudProviderOptions selection={s} />
        <Button
          data-testid="wizard-apply-apikey-btn"
          loading={busy}
          disabled={!canApply}
          onClick={() => void applyApiKeyPreset()}
        >
          {s.providerManualOverride
            ? t('wizard.applySelectedProviderBtn', {
                provider: s.activePreset.label,
                defaultValue: '启用 {{provider}}',
              })
            : t('wizard.autoDetectAndApplyBtn')}
        </Button>
      </fieldset>
      {s.probeUnavailableWarning && (
        <InlineAlert
          tone="warning"
          data-testid="wizard-probe-unavailable-warning"
          action={
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              data-testid="wizard-save-anyway-btn"
              onClick={() => void applyApiKeyPreset({ skipProbe: true })}
            >
              {t('wizard.saveAnyway')}
            </Button>
          }
        >
          {s.probeUnavailableWarning}
        </InlineAlert>
      )}
      {s.error && (
        <InlineAlert
          tone="danger"
          action={
            !embedded ? (
              <Button size="sm" variant="secondary" onClick={onSelectLocal}>
                {t('r89.wizard.tabLocal')}
              </Button>
            ) : undefined
          }
        >
          {s.error}
        </InlineAlert>
      )}
      {doneMessage && <InlineAlert tone="success">{doneMessage}</InlineAlert>}
      <div className="flex flex-wrap items-center gap-2" data-testid="wizard-free-shortcuts-row">
        <button
          type="button"
          data-testid="wizard-openrouter-oauth-btn"
          onClick={() => void handleStartOpenRouterOAuth()}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <Sparkles size={14} aria-hidden="true" />
          <span>
            {t('v1_1_p2.openRouterOAuthBtn', {
              defaultValue: 'OpenRouter 一键登录（免费层）',
            })}
          </span>
        </button>
        <button
          type="button"
          data-testid="wizard-parent-setup-btn"
          onClick={() => setParentModalOpen(true)}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <ShieldCheck size={14} aria-hidden="true" />
          <span>
            {t('v1_1_p2.parentSetupTrigger', {
              defaultValue: '使用家长/老师代配口令',
            })}
          </span>
        </button>
      </div>
      {oauthPhase === 'waiting' && (
        <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-[13px]">
          <p role="status" className="text-[var(--muted-foreground)]">
            {t('v1_1_p2.openRouterOAuthWaiting', {
              defaultValue: '正在等待浏览器完成 OpenRouter 授权…',
            })}
          </p>
          <details className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5">
            <summary className="flex min-h-[44px] cursor-pointer list-none items-center text-[13px] font-medium text-[var(--foreground)] select-none">
              {t('v1_1_p2.openRouterManualToggle', {
                defaultValue: '浏览器未自动回跳？手动粘贴回调码',
              })}
            </summary>
            <div className="mt-2 flex flex-wrap items-center gap-2 pb-1">
              <input
                type="text"
                autoComplete="off"
                spellCheck={false}
                className={`${inputClass} min-w-[200px] flex-1`}
                value={oauthManualInput}
                onChange={(e) => setOauthManualInput(e.target.value)}
                placeholder={t('v1_1_p2.openRouterManualPlaceholder', {
                  defaultValue: '粘贴回调 URL 或授权码 code',
                })}
              />
              <button
                type="button"
                disabled={oauthManualBusy || !oauthManualInput.trim()}
                onClick={() => void handleCompleteOpenRouterManual()}
                className="inline-flex min-h-[44px] items-center rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-100 disabled:bg-[var(--muted)] disabled:text-[var(--muted-foreground)] disabled:border-[var(--border)] disabled:shadow-none"
              >
                {t('v1_1_p2.openRouterManualSubmit', {
                  defaultValue: '提交授权码',
                })}
              </button>
            </div>
          </details>
        </div>
      )}
      {oauthPhase === 'completed' && (
        <InlineAlert tone="success">
          {t('v1_1_p2.openRouterOAuthSuccess', {
            defaultValue: 'OpenRouter 免费层已连接',
          })}
        </InlineAlert>
      )}
      {oauthPhase === 'error' && oauthError && (
        <InlineAlert tone="danger">{oauthError}</InlineAlert>
      )}
      <div className="space-y-2 border-t border-[var(--border)] pt-3" data-testid="wizard-claim-grid-section">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs font-medium text-[var(--muted-foreground)]">{t('wizard.claimKey')}</p>
          {gridPresets.length > 4 && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid="wizard-claim-grid-toggle"
              aria-expanded={showAllProviders}
              onClick={() => setShowAllProviders(prev => !prev)}
            >
              {showAllProviders
                ? t('v1_1_polish_a.trackB.showFewerProviders', {
                    defaultValue: '收起部分服务商',
                  })
                : t('v1_1_polish_a.trackB.showAllProviders', {
                    count: gridPresets.length,
                    defaultValue: '展开全部 {{count}} 家服务商',
                  })}
            </Button>
          )}
        </div>
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {(showAllProviders ? gridPresets : gridPresets.slice(0, 4)).map(preset => (
            <li key={preset.id}>
              <a
                className="flex min-h-[44px] flex-col justify-center rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-left transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                href={preset.keyUrl}
                data-testid={'wizard-claim-key-' + preset.id}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => openIssuer(preset)}
              >
                <span className="text-xs font-medium leading-snug text-[var(--foreground)]">
                  {t('wizard.claimIssuerKey', { provider: preset.label })}
                </span>
                {preset.pricing && (
                  <span className="mt-0.5 text-xs leading-snug text-[var(--muted-foreground)]">
                    {lang === 'zh' ? preset.pricing.cost_hint_zh : preset.pricing.cost_hint_en}
                  </span>
                )}
              </a>
            </li>
          ))}
        </ul>
        <p className="text-xs leading-relaxed text-[var(--muted-foreground)]" data-testid="wizard-claim-grid-footnote">
          {t('wizard.claimGridFootnote', {
            defaultValue: 'Supports official free-tier keys and OpenAI/Anthropic-compatible custom relays.',
          })}
        </p>
      </div>
      {parentModalOpen && (
        <ParentSetupModal
          open={parentModalOpen}
          onClose={() => setParentModalOpen(false)}
          initialTab="shortcode"
          onApplied={() => {
            invalidateLLMOptionsCache()
            setParentModalOpen(false)
            onReady()
          }}
        />
      )}
    </section>
  )
}
export default CloudFreeKeyStep
