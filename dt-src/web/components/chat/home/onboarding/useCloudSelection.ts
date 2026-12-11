import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { apiFetch, apiUrl } from '@/lib/api'
import { detectSmartPaste } from '@/lib/onboarding-api'
import { reportInternationalNetworkFailure } from '@/lib/network-reachability'
import { useCloudCatalog } from './useCloudCatalog'
import {
  QUICK_PRESETS,
  detectPresetFromApiKey,
  normalizeWizardBaseUrl,
  pickBestLiveModel,
  isPresetOfficialAllInOneHost,
  type AutoDetectKeyResponse,
  type ProviderProbePayload,
  type ProviderQuickPreset,
} from './provider-presets'

export function useCloudSelection(admin: boolean, lang: 'zh' | 'en') {
  const { t } = useTranslation()
  const catalog = useCloudCatalog(admin, lang)
  const { resolvedPresets } = catalog
  const [error, setError] = useState('')
  const [smartPasteNote, setSmartPasteNote] = useState('')
  const [probeUnavailableWarning, setProbeUnavailableWarning] = useState('')
  const [presetId, setPresetId] = useState<ProviderQuickPreset['id']>('siliconflow')
  const activePreset = resolvedPresets.find(p => p.id === presetId) ?? resolvedPresets[0]
  const liveCatalogAllModels = catalog.liveCatalog[presetId]?.all_models ?? []
  const [providerManualOverride, setProviderManualOverride] = useState(false)
  const [autoDetectState, setAutoDetectState] = useState<'idle' | 'detecting' | 'matched' | 'unmatched'>(
    'idle'
  )
  const [autoDetectVerified, setAutoDetectVerified] = useState(false)
  const autoDetectKeyRef = useRef('')
  const autoDetectSeqRef = useRef(0)
  const [apiKey, setApiKey] = useState('')
  const [modelName, setModelName] = useState(QUICK_PRESETS[0].defaultModel)
  const [baseUrl, setBaseUrl] = useState(QUICK_PRESETS[0].baseUrl)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [customProtocol, setCustomProtocol] = useState<'openai' | 'anthropic'>('openai')
  const [modelCatalogTab, setModelCatalogTab] = useState<'curated' | 'live'>('curated')
  const [fetchedModels, setFetchedModels] = useState<string[]>([])
  const [fetchingModels, setFetchingModels] = useState(false)
  const [fetchModelsFeedback, setFetchModelsFeedback] = useState<{
    tone: 'ok' | 'error'
    text: string
  } | null>(null)
  const modelInputRef = useRef<HTMLInputElement | null>(null)
  const attachModelInput = useCallback((node: HTMLInputElement | null) => { modelInputRef.current = node }, [])
  const [localEmbedAlive, setLocalEmbedAlive] = useState<boolean | null>(null)
  const [bindAllInOne, setBindAllInOne] = useState(true)
  const [siliconEmbedKey, setSiliconEmbedKey] = useState('')

  const effectiveBinding = presetId === 'custom' ? customProtocol : activePreset.binding

  // Probe optional local-embed only when the user explicitly selects DeepSeek
  useEffect(() => {
    if (presetId !== 'deepseek' || !admin || localEmbedAlive !== null) {
      return
    }
    let cancelled = false
    void apiFetch(apiUrl('/api/settings/test-provider'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        service: 'embedding',
        binding: 'openai',
        base_url: 'http://127.0.0.1:8123/v1',
        api_key: 'local',
      }),
    })
      .then(async res => {
        if (cancelled) return
        if (!res.ok) {
          setLocalEmbedAlive(false)
          return
        }
        const payload = (await res.json()) as ProviderProbePayload
        const alive =
          payload?.status === 'connected' || (payload?.status === undefined && Boolean(payload?.ok))
        setLocalEmbedAlive(alive)
      })
      .catch(() => {
        if (!cancelled) setLocalEmbedAlive(false)
      })
    return () => {
      cancelled = true
    }
  }, [admin, localEmbedAlive, presetId])
  const runAutoDetectForKey = useCallback(
    async function detect(
      trimmedKey: string,
      hint?: ProviderQuickPreset['id'],
      signal?: AbortSignal
    ): Promise<{
      detected: boolean
      verified: boolean
      preset: ProviderQuickPreset | null
      baseUrl: string
      model: string
      models: string[]
    }> {
      const seq = ++autoDetectSeqRef.current
      setAutoDetectState('detecting')
      setFetchingModels(true)
      try {
        const res = await apiFetch(apiUrl('/api/settings/auto-detect-key'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal,
          body: JSON.stringify({ api_key: trimmedKey, hint_provider_id: hint }),
        })
        if (!res.ok) {
          if (seq === autoDetectSeqRef.current) {
            setAutoDetectState('unmatched')
            setAutoDetectVerified(false)
          }
          return { detected: false, verified: false, preset: null, baseUrl: '', model: '', models: [] }
        }
        const data = (await res.json().catch(() => ({}))) as AutoDetectKeyResponse
        if (signal?.aborted)
          return { detected: false, verified: false, preset: null, baseUrl: '', model: '', models: [] }
        const matched = data.provider_id
          ? (resolvedPresets.find(p => p.id === data.provider_id) ?? null)
          : null
        if (data.detected && matched && (!hint || hint === matched.id)) {
          if (matched.group === 'global' && ['timeout', 'unreachable'].includes(data.probe_status ?? '')) {
            reportInternationalNetworkFailure()
          }
          const liveIds = (data.models ?? []).map(item => String(item || '').trim()).filter(Boolean)
          const resolvedBase = normalizeWizardBaseUrl(matched.id, data.base_url || matched.baseUrl)
          const bestModel = pickBestLiveModel(matched, liveIds)
          const verified = Boolean(data.verified)
          if (seq === autoDetectSeqRef.current) {
            setPresetId(matched.id)
            setBaseUrl(resolvedBase)
            setModelName(bestModel)
            setFetchedModels(liveIds)
            setModelCatalogTab(liveIds.length > 0 && matched.models.length === 0 ? 'live' : 'curated')
            setFetchModelsFeedback(
              liveIds.length > 0
                ? {
                    tone: 'ok',
                    text: t('wizard.fetchModelsSuccess', { count: liveIds.length }),
                  }
                : null
            )
            setAutoDetectState('matched')
            setAutoDetectVerified(verified)
            autoDetectKeyRef.current = trimmedKey
          }
          return {
            detected: true,
            verified,
            preset: matched,
            baseUrl: resolvedBase,
            model: bestModel,
            models: liveIds,
          }
        }
        if (seq === autoDetectSeqRef.current) {
          if (data.needs_provider_choice) setAdvancedOpen(true)
          setAutoDetectState('unmatched')
          setAutoDetectVerified(false)
          autoDetectKeyRef.current = ''
        }
        return { detected: false, verified: false, preset: null, baseUrl: '', model: '', models: [] }
      } catch {
        if (seq === autoDetectSeqRef.current) {
          setAutoDetectState('unmatched')
          setAutoDetectVerified(false)
        }
        return { detected: false, verified: false, preset: null, baseUrl: '', model: '', models: [] }
      } finally {
        if (seq === autoDetectSeqRef.current) {
          setFetchingModels(false)
        }
      }
    },
    [resolvedPresets, t]
  )

  // Zero-friction auto-detection: as soon as any plausible API key is pasted,
  // automatically detect the provider & sync live models unless the user manually
  // picked a provider/custom relay in Advanced Settings.
  useEffect(() => {
    const trimmedKey = apiKey.trim()
    if (!admin || trimmedKey.length < 16 || /[=\s]/.test(trimmedKey) || trimmedKey.includes('://')) {
      return
    }

    const hint = providerManualOverride ? presetId : undefined
    // Custom URLs are tested only by the explicit test/apply controls.
    if (hint === 'custom' || (hint && baseUrl !== activePreset.baseUrl)) return
    if (autoDetectKeyRef.current === trimmedKey) return
    const controller = new AbortController()
    const timer = window.setTimeout(
      () => void runAutoDetectForKey(trimmedKey, hint, controller.signal),
      450
    )
    return () => {
      controller.abort()
      window.clearTimeout(timer)
      autoDetectSeqRef.current += 1
    }
  }, [admin, activePreset.baseUrl, apiKey, baseUrl, presetId, providerManualOverride, runAutoDetectForKey])

  const selectPreset = (nextId: ProviderQuickPreset['id'], opts?: { manual?: boolean }) => {
    const found = resolvedPresets.find(p => p.id === nextId) ?? resolvedPresets[0]
    if (opts?.manual) {
      ++smartPasteVersion.current
      const sameSiliconFlowFamily =
        !autoDetectVerified &&
        ((presetId === 'siliconflow' && nextId === 'siliconflow-global') ||
          (presetId === 'siliconflow-global' && nextId === 'siliconflow'))
      if (
        nextId !== presetId &&
        !sameSiliconFlowFamily &&
        (providerManualOverride || autoDetectState === 'matched')
      ) {
        setApiKey('')
        setSmartPasteNote('')
      }
      ++autoDetectSeqRef.current
      autoDetectKeyRef.current = ''
      setProviderManualOverride(true)
      setAutoDetectVerified(false)
    }
    setPresetId(nextId)
    setBaseUrl(found.baseUrl)
    setModelName(found.defaultModel)
    setFetchedModels([])
    setFetchModelsFeedback(null)
    setModelCatalogTab(nextId === 'custom' ? 'live' : 'curated')
    if (nextId === 'custom') {
      setAdvancedOpen(true)
    }
    setError('')
    setProbeUnavailableWarning('')
  }

  const resetToAutoDetect = () => {
    setProviderManualOverride(false)
    setAutoDetectState('idle')
    setAutoDetectVerified(false)
    autoDetectKeyRef.current = ''
    setFetchedModels([])
    setFetchModelsFeedback(null)
    setError('')
    setProbeUnavailableWarning('')
  }

  async function handleFetchProviderModels() {
    if (!providerManualOverride && autoDetectState !== 'matched') return
    const issuer = detectPresetFromApiKey(apiKey)
    const issuerCompatible = !issuer || issuer === presetId || (issuer === 'siliconflow' && presetId === 'siliconflow-global')
    if (presetId !== 'custom' && !issuerCompatible) {
      setError(t('wizard.autoDetectUnmatchedError'))
      return
    }
    const cleanBase = normalizeWizardBaseUrl(presetId, baseUrl)
    if (!admin || !cleanBase || !apiKey.trim() || fetchingModels) return
    setFetchingModels(true)
    setFetchModelsFeedback(null)
    try {
      const res = await apiFetch(apiUrl('/api/settings/fetch-models'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          service: 'llm',
          binding: effectiveBinding,
          base_url: cleanBase,
          api_key: apiKey.trim(),
        }),
      })
      const data = (await res.json().catch(() => ({}))) as {
        models?: Array<{ id?: string; name?: string }>
        detail?: string
      }
      if (!res.ok) {
        setFetchModelsFeedback({
          tone: 'error',
          text: data.detail || t('wizard.fetchModelsFailed'),
        })
        return
      }
      const ids = (data.models ?? []).map(item => String(item.id || item.name || '').trim()).filter(Boolean)
      setFetchedModels(ids)
      if (ids.length === 0) {
        setFetchModelsFeedback({
          tone: 'error',
          text: t('wizard.fetchModelsEmpty'),
        })
      } else {
        setModelCatalogTab('live')
        if (!modelName.trim()) {
          setModelName(ids[0])
        }
        setFetchModelsFeedback({
          tone: 'ok',
          text: t('wizard.fetchModelsSuccess', { count: ids.length }),
        })
      }
    } catch {
      setFetchModelsFeedback({
        tone: 'error',
        text: t('wizard.fetchModelsFailed'),
      })
    } finally {
      setFetchingModels(false)
    }
  }
  const smartPasteVersion = useRef(0)
  async function handleSmartPasteInput(rawVal: string) {
    const version = ++smartPasteVersion.current
    ++autoDetectSeqRef.current
    setApiKey(rawVal)
    setSmartPasteNote('')
    setProbeUnavailableWarning('')
    setError('')
    const trimmedRaw = rawVal.trim()
    if (!trimmedRaw) {
      setAutoDetectState('idle')
      setAutoDetectVerified(false)
      autoDetectKeyRef.current = ''
      setFetchedModels([])
      setFetchModelsFeedback(null)
      return
    }
    if (trimmedRaw !== autoDetectKeyRef.current) {
      autoDetectKeyRef.current = ''
      setAutoDetectVerified(false)
      if (!providerManualOverride) {
        setAutoDetectState('idle')
        setFetchedModels([])
        setFetchModelsFeedback(null)
      }
    }
    const direct = detectPresetFromApiKey(trimmedRaw)
    if (direct && !providerManualOverride) {
      const found = resolvedPresets.find(p => p.id === direct)
      if (found) {
        setPresetId(found.id)
        setBaseUrl(found.baseUrl)
        setModelName(found.defaultModel)
      }
    }
    const looksLikeBareUrl = /^https?:\/\/\S+$/i.test(trimmedRaw)
    if (looksLikeBareUrl || rawVal.includes(' ') || rawVal.includes('\n') || rawVal.includes('=')) {
      try {
        const res = await detectSmartPaste(rawVal)
        if (version !== smartPasteVersion.current) return
        if (res.extracted_key) {
          const matched = resolvedPresets.find(p => p.id === res.provider_id)
          if (providerManualOverride && matched && matched.id !== presetId) {
            setApiKey('')
            setAdvancedOpen(true)
            setError(t('wizard.autoDetectUnmatchedError'))
            return
          }
          setApiKey(res.extracted_key)
          if (matched) {
            selectPreset(matched.id, { manual: true })
            setApiKey(res.extracted_key)
            if (res.base_url) setBaseUrl(res.base_url)
            if (res.recommended_model) setModelName(res.recommended_model)
          } else if (res.provider_id === 'custom' || res.base_url) {
            // Custom relay URLs must NOT silently overwrite model inside a collapsed panel
            setProviderManualOverride(true)
            setPresetId('custom')
            if (res.base_url) setBaseUrl(res.base_url)
            setModelName(res.recommended_model || '')
            setAdvancedOpen(true)
            window.setTimeout(() => modelInputRef.current?.focus(), 60)
          } else {
            resetToAutoDetect()
            setAdvancedOpen(true)
          }
          setSmartPasteNote(lang === 'zh' ? res.hint_zh : res.hint_en)
        } else if (res.base_url) {
          // URL-only paste MUST NOT stay in the API key input
          setApiKey('')
          setProviderManualOverride(true)
          const matched = resolvedPresets.find(p => p.id === res.provider_id)
          if (matched) {
            selectPreset(matched.id, { manual: true })
            setBaseUrl(res.base_url)
            if (res.recommended_model) setModelName(res.recommended_model)
          } else {
            setPresetId('custom')
            setBaseUrl(res.base_url)
            setModelName(res.recommended_model || '')
          }
          setAdvancedOpen(true)
          setSmartPasteNote(lang === 'zh' ? res.hint_zh : res.hint_en)
        }
      } catch {
        // Ignore network errors during paste helper; user can still submit manually.
      }
    }
  }

  function editModelName(value: string) {
    setProviderManualOverride(true)
    setError('')
    setModelName(value)
  }

  function editBaseUrl(value: string) {
    ++autoDetectSeqRef.current
    autoDetectKeyRef.current = ''
    setProviderManualOverride(true)
    setAutoDetectVerified(false)
    setProbeUnavailableWarning('')
    setFetchedModels([])
    setFetchingModels(false)
    setBaseUrl(value)
  }

  return {
    ...catalog,
    presetId,
    activePreset,
    liveCatalogAllModels,
    providerManualOverride,
    autoDetectState,
    autoDetectVerified,
    matchesDetectedKey: (key: string) => autoDetectKeyRef.current === key,
    apiKey,
    modelName,
    setModelName,
    editModelName,
    baseUrl,
    setBaseUrl,
    editBaseUrl,
    advancedOpen,
    setAdvancedOpen,
    customProtocol,
    setCustomProtocol,
    modelCatalogTab,
    setModelCatalogTab,
    fetchedModels,
    fetchingModels,
    fetchModelsFeedback,
    attachModelInput,
    localEmbedAlive,
    bindAllInOne,
    setBindAllInOne,
    siliconEmbedKey,
    setSiliconEmbedKey,
    effectiveBinding,
    official: isPresetOfficialAllInOneHost(activePreset, baseUrl),
    error,
    setError,
    smartPasteNote,
    probeUnavailableWarning,
    setProbeUnavailableWarning,
    runAutoDetectForKey,
    selectPreset,
    resetToAutoDetect,
    handleFetchProviderModels,
    handleSmartPasteInput,
  }
}
export type CloudSelection = ReturnType<typeof useCloudSelection>
