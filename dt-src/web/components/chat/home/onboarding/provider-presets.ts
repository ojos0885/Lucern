import { QUICK_PRESETS, type ProviderQuickPreset, type PresetModelOption } from './provider-options'
export { QUICK_PRESETS } from './provider-options'
export type { ProviderQuickPreset, PresetModelOption, ModelRoleTag } from './provider-options'

export function normalizeWizardBaseUrl(presetId: ProviderQuickPreset['id'], raw: string): string {
  const trimmed = raw.trim().replace(/\/+$/, '')
  if (!trimmed) {
    return QUICK_PRESETS.find(p => p.id === presetId)?.baseUrl ?? ''
  }
  if (presetId === 'deepseek') {
    return trimmed.replace(/\/v1$/i, '')
  }
  return trimmed
}

/** Auto-detect unambiguous provider key formats when pasting an API key. */
export function detectPresetFromApiKey(rawKey: string): ProviderQuickPreset['id'] | null {
  const key = rawKey.trim()
  if (!key) return null
  if (/^gsk_[A-Za-z0-9_-]{16,}$/.test(key)) return 'groq'
  if (/^ms-[A-Za-z0-9_-]{16,}$/.test(key)) return 'modelscope'
  if (/^AIza[0-9A-Za-z_-]{20,}$/.test(key)) return 'gemini'
  if (/^sk-ant-[0-9A-Za-z_-]{20,}$/.test(key)) return 'anthropic'
  if (/^sk-or-v1-[0-9A-Za-z_-]{20,}$/.test(key)) return 'openrouter'
  if (/^sk-(?:proj|svcacct|admin)-[0-9A-Za-z_-]{20,}$/.test(key)) return 'openai'
  if (/^(?:sk|pk)-(?=[a-z]*[g-z])[a-z]{48}$/.test(key)) return 'siliconflow'
  if (/^[0-9a-fA-F]{24,48}\.[0-9A-Za-z_-]{8,64}$/.test(key)) return 'zhipu'
  if (/^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/.test(key)) {
    return 'volcengine'
  }
  return null
}

const NON_CHAT_MODEL_RE =
  /(?:embed|embedding|rerank|bge-|whisper|sensevoice|cosyvoice|tts|speech|audio|flux|stable-diffusion|dall-e|moderation|kolors|wan2|video)/i

export function pickBestLiveModel(preset: ProviderQuickPreset, liveIds: string[]): string {
  // A private model list can include paid siblings alongside the introductory model.
  if (preset.id === 'zhipu' || preset.pricing?.tier_kind === 'permanent_free_model')
    return preset.defaultModel
  if (liveIds.length === 0) return preset.defaultModel
  if (preset.defaultModel && liveIds.includes(preset.defaultModel)) {
    return preset.defaultModel
  }
  for (const item of preset.models) {
    if (liveIds.includes(item.id)) return item.id
  }
  const firstChatLike = liveIds.find(id => !NON_CHAT_MODEL_RE.test(id))
  return firstChatLike || liveIds[0]
}

export function isPresetOfficialAllInOneHost(preset: ProviderQuickPreset, rawBaseUrl: string): boolean {
  if (!preset.oneKeyAllInOne) return false
  const raw = rawBaseUrl.trim()
  if (!raw) return true
  try {
    const url = new URL(raw)
    if (url.protocol !== 'https:' || url.port || url.username || url.password) return false
    if (url.origin === new URL(preset.baseUrl).origin) return true
    if (preset.rerankModel?.officialHosts.includes(url.hostname)) return true
    return false
  } catch {
    return false
  }
}

export interface AutoDetectKeyResponse {
  detected: boolean
  verified?: boolean
  needs_provider_choice?: boolean
  probe_status?: string
  provider_id?: string | null
  binding?: string | null
  base_url?: string
  models?: string[]
  method?: string
}

export interface LiveProviderCatalogEntry {
  default_model?: string
  models?: PresetModelOption[]
  all_models?: string[]
}

export interface LiveProviderCatalogResponse {
  providers?: Record<string, LiveProviderCatalogEntry>
  updated_at?: number
  source?: string
}

/**
 * Only auto-bind Cloud Rerank from the 1-Key wizard when the user is targeting
 * the preset's official host (avoid blindly appending `/rerank` onto a custom
 * third-party proxy base URL that may not expose `/rerank`).
 */
export function resolveWizardRerankTarget(
  preset: ProviderQuickPreset,
  cleanBaseUrl: string
): { url: string; model: string } | null {
  if (!preset.rerankModel || !isPresetOfficialAllInOneHost(preset, cleanBaseUrl)) return null
  try {
    const parsed = new URL(cleanBaseUrl)
    const host = parsed.hostname.toLowerCase()
    if (!preset.rerankModel.officialHosts.includes(host)) return null
    const base = cleanBaseUrl.replace(/\/+$/, '')
    const suffix = preset.rerankModel.path.startsWith('/')
      ? preset.rerankModel.path
      : `/${preset.rerankModel.path}`
    return {
      url: `${base}${suffix}`,
      model: preset.rerankModel.model,
    }
  } catch {
    return null
  }
}

export type ProviderProbePayload = {
  status?: string
  ok?: boolean
  http_status?: number
  message?: string
  detail?: string
}

export function classifyProviderProbe(
  httpOk: boolean,
  payload: ProviderProbePayload,
  t: (key: string, opts?: Record<string, unknown>) => string,
  fallbackMessage: string
): { outcome: 'ok' | 'unavailable' | 'error'; message: string } {
  if (!httpOk) {
    return {
      outcome: 'error',
      message: String(payload.message || payload.detail || fallbackMessage),
    }
  }
  const status = typeof payload.status === 'string' ? payload.status.trim().toLowerCase() : ''
  if (status === 'connected') {
    return { outcome: 'ok', message: '' }
  }
  if (status === 'unavailable') {
    return {
      outcome: 'unavailable',
      message: t('wizard.probeUnavailable'),
    }
  }
  if (!status) {
    if (payload.ok === true) return { outcome: 'ok', message: '' }
    return {
      outcome: 'error',
      message: String(payload.message || payload.detail || fallbackMessage),
    }
  }
  switch (status) {
    case 'auth_error':
      return {
        outcome: 'error',
        message: String(payload.message || t('wizard.probeAuthError')),
      }
    case 'invalid_url':
      return {
        outcome: 'error',
        message: t('wizard.probeInvalidUrl'),
      }
    case 'timeout':
    case 'unreachable':
      return {
        outcome: 'error',
        message: t('wizard.probeUnreachable'),
      }
    case 'rate_limited':
      return {
        outcome: 'error',
        message: t('wizard.probeRateLimited'),
      }
    default: {
      const code = payload.http_status ? ` (HTTP ${payload.http_status})` : ''
      return {
        outcome: 'error',
        message: String(payload.message || payload.detail || t('wizard.probeFailedHttp', { code })),
      }
    }
  }
}
