import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { reportInternationalNetworkFailure } from '@/lib/network-reachability'
import { notify } from '@/lib/notifications'
import { apiFetch, apiUrl } from '@/lib/api'
import { invalidateLLMOptionsCache } from '@/lib/llm-options'
import { recordBetaEvent } from '@/lib/beta-telemetry'
import { translateConnectionError } from '@/lib/onboarding-api'
import { bindCloudProfiles } from './cloud-bindings'
import {
  detectPresetFromApiKey,
  classifyProviderProbe,
  isPresetOfficialAllInOneHost,
  normalizeWizardBaseUrl,
  type ProviderQuickPreset,
  type ProviderProbePayload,
} from './provider-presets'
import type { CloudSelection } from './useCloudSelection'

export function useCloudApplication(
  selection: CloudSelection,
  admin: boolean,
  lang: 'zh' | 'en',
  onReady: () => void
) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const submitting = useRef<AbortController | null>(null)
  useEffect(() => () => submitting.current?.abort(), [])
  const [doneMessage, setDoneMessage] = useState('')
  const {
    apiKey,
    providerManualOverride,
    modelName,
    activePreset,
    presetId,
    baseUrl,
    effectiveBinding,
    autoDetectVerified,
    matchesDetectedKey,
    autoDetectState,
    bindAllInOne,
    localEmbedAlive,
    siliconEmbedKey,
    setError,
    setProbeUnavailableWarning,
    setAdvancedOpen,
    setBaseUrl,
    runAutoDetectForKey,
  } = selection
  async function applyApiKeyPreset(opts?: { skipProbe?: boolean }) {
    const trimmedKey = apiKey.trim()
    if (
      !admin ||
      !trimmedKey ||
      submitting.current ||
      /[=\s]/.test(trimmedKey) ||
      trimmedKey.includes('://')
    )
      return
    if (providerManualOverride && !modelName.trim()) return
    const issuer = detectPresetFromApiKey(trimmedKey)
    const issuerCompatible = !issuer || issuer === presetId || (issuer === 'siliconflow' && presetId === 'siliconflow-global')
    if (providerManualOverride && presetId !== 'custom' && !issuerCompatible) {
      setError(t('wizard.autoDetectUnmatchedError'))
      setAdvancedOpen(true)
      return
    }
    const controller = new AbortController()
    const { signal } = controller
    const startedAt = Date.now()
    submitting.current = controller
    setBusy(true)
    setError('')
    setProbeUnavailableWarning('')
    try {
      let resolvedPreset = activePreset
      let resolvedPresetId: ProviderQuickPreset['id'] = presetId
      let resolvedBase = normalizeWizardBaseUrl(presetId, baseUrl)
      let resolvedModel = modelName.trim()
      let resolvedBinding = effectiveBinding
      let alreadyVerified = autoDetectVerified && matchesDetectedKey(trimmedKey)

      if (
        !providerManualOverride &&
        (autoDetectState !== 'matched' || !matchesDetectedKey(trimmedKey))
      ) {
        const detected = await runAutoDetectForKey(trimmedKey, undefined, signal)
        if (signal.aborted) return
        if (!detected.detected || !detected.preset) {
          setAdvancedOpen(true)
          setError(t('wizard.autoDetectUnmatchedError'))
          return
        }
        resolvedPreset = detected.preset
        resolvedPresetId = detected.preset.id
        resolvedBase = detected.baseUrl
        resolvedModel = detected.model || detected.preset.defaultModel
        resolvedBinding = detected.preset.binding
        alreadyVerified = detected.verified
      }

      if (!resolvedModel) {
        setAdvancedOpen(true)
        setError(t('wizard.quickBindCustomHint'))
        return
      }

      setBaseUrl(resolvedBase)
      const resolvedOfficialAllInOne = isPresetOfficialAllInOneHost(resolvedPreset, resolvedBase)

      if (!opts?.skipProbe && !alreadyVerified) {
        const probeRes = await apiFetch(apiUrl('/api/settings/test-provider'), {
          method: 'POST',
          signal,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            service: 'llm',
            binding: resolvedBinding,
            base_url: resolvedBase,
            api_key: trimmedKey,
          }),
        })
        const probeJson = (await probeRes.json().catch(() => ({}))) as ProviderProbePayload
        if (
          resolvedPreset.group === 'global' &&
          resolvedPreset.id !== 'custom' &&
          ['timeout', 'unreachable'].includes(probeJson.status ?? '') &&
          new URL(resolvedBase).origin === new URL(resolvedPreset.baseUrl).origin
        ) {
          reportInternationalNetworkFailure()
        }
        if (signal.aborted) return
        const verdict = classifyProviderProbe(probeRes.ok, probeJson, t, t('wizard.probeFailed'))
        if (verdict.outcome === 'unavailable') {
          setProbeUnavailableWarning(verdict.message)
          return
        }
        if (verdict.outcome === 'error') {
          const translated = await translateConnectionError({
            status_code: probeJson.http_status,
            raw_error: String(probeJson.message || probeJson.detail || verdict.message),
            language: lang,
          }).catch(() => null)
          setError(
            translated?.title && translated?.action
              ? `${translated.title} — ${translated.action}`
              : verdict.message
          )
          return
        }
      }

      if (signal.aborted) return
      const incomplete = await bindCloudProfiles({
        signal,
        resolvedPreset,
        resolvedBinding,
        resolvedBase,
        resolvedModel,
        trimmedKey,
        resolvedOfficialAllInOne,
        bindAllInOne,
        localEmbedAlive,
        siliconEmbedKey,
        t,
      })
      if (signal.aborted) return
      const elapsedMs = Date.now() - startedAt
      void recordBetaEvent('onboarding_mode_selected', {
        statusCode: 'byok',
        meta: { mode: 'byok', provider: resolvedPresetId, ui_language: lang },
      })
      void recordBetaEvent('key_verified', {
        elapsedMs,
        statusCode: 'ok',
        meta: {
          mode: 'byok',
          provider: resolvedPresetId,
          all_in_one_bound: resolvedOfficialAllInOne && bindAllInOne && !incomplete.length,
          ui_language: lang,
        },
      })

      if (incomplete.length) {
        notify(t('wizard.extrasIncomplete', { services: incomplete.join(lang === 'zh' ? '、' : ', ') }), {
          tone: 'info',
        })
      }
      invalidateLLMOptionsCache()
      setDoneMessage(t('wizard.readySuccess'))
      onReady()
    } catch (cause) {
      if (!signal.aborted) setError(cause instanceof Error ? cause.message : t('wizard.applyFailed'))
    } finally {
      submitting.current = null
      if (!signal.aborted) setBusy(false)
    }
  }
  return { busy, doneMessage, applyApiKeyPreset }
}
