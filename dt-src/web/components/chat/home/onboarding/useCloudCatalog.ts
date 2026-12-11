import { useCallback, useEffect, useMemo, useState } from 'react'
import { apiFetch, apiUrl } from '@/lib/api'
import { fetchZeroKeyReadiness, type BeginnerCloudProvider } from '@/lib/onboarding-api'
import {
  QUICK_PRESETS,
  type ProviderQuickPreset,
  type LiveProviderCatalogEntry,
  type LiveProviderCatalogResponse,
} from './provider-presets'

export function useCloudCatalog(admin: boolean, lang: 'en' | 'zh') {
  const [liveCatalog, setLiveCatalog] = useState<Record<string, LiveProviderCatalogEntry>>({})
  const [liveCatalogUpdatedAt, setLiveCatalogUpdatedAt] = useState<number>(0)
  const [refreshingCatalog, setRefreshingCatalog] = useState(false)

  const [directory, setDirectory] = useState<BeginnerCloudProvider[]>([])
  const resolvedPresets = useMemo((): ProviderQuickPreset[] => {
    const presets = QUICK_PRESETS.map((preset): ProviderQuickPreset => {
      const live = liveCatalog[preset.id]
      return live?.models?.length
        ? {
            ...preset,
            defaultModel:
              preset.id === 'zhipu' ? preset.defaultModel : live.default_model || preset.defaultModel,
            models: live.models,
          }
        : { ...preset }
    })
    for (const entry of directory) {
      let preset = presets.find(item => item.id === entry.id)
      if (!preset) {
        if (entry.id !== 'groq' && entry.id !== 'modelscope' && entry.id !== 'siliconflow-global') continue
        preset = {
          id: entry.id,
          group: entry.region === 'domestic' ? 'domestic' : 'global',
          label: entry.id,
          binding: entry.binding,
          baseUrl: entry.base_url,
          keyUrl: entry.portal_url,
          defaultModel: entry.recommended_model,
          models: [],
          hasNativeEmbedding: false,
        }
        presets.push(preset)
      }
      preset.label = lang === 'zh' ? entry.name_zh : entry.name_en
      preset.defaultModel = entry.recommended_model
      preset.baseUrl = entry.base_url
      preset.keyUrl = entry.portal_url
      preset.pricing = entry
      if (!preset.models.some(item => item.id === entry.recommended_model)) {
        preset.models = [
          {
            id: entry.recommended_model,
            name: entry.recommended_model,
            role: entry.tier_kind === 'permanent_free_model' ? 'free' : 'recommended',
          },
          ...preset.models,
        ]
      }
    }
    return presets
  }, [directory, lang, liveCatalog])

  const readCatalog = useCallback(
    async (refresh: boolean, signal?: AbortSignal) => {
      if (!admin) return
      if (refresh) setRefreshingCatalog(true)
      try {
        const res = await apiFetch(apiUrl('/api/settings/live-provider-catalog?refresh=' + refresh), {
          signal,
        })
        if (!res.ok) return
        const data: LiveProviderCatalogResponse = await res.json()
        if (!signal?.aborted && data.providers) {
          setLiveCatalog(data.providers)
          setLiveCatalogUpdatedAt(data.updated_at || 0)
        }
      } catch {
        /* Bundled presets work without live catalog access. */
      } finally {
        if (refresh) setRefreshingCatalog(false)
      }
    },
    [admin]
  )

  useEffect(() => {
    if (!admin) return
    const controller = new AbortController()
    void readCatalog(false, controller.signal)
    void fetchZeroKeyReadiness()
      .then(data => {
        if (!controller.signal.aborted && data.beginner_cloud_providers)
          setDirectory(data.beginner_cloud_providers)
      })
      .catch(() => {})
    return () => controller.abort()
  }, [admin, readCatalog])

  return {
    resolvedPresets,
    liveCatalog,
    liveCatalogUpdatedAt,
    refreshingCatalog,
    refreshCatalog: () => readCatalog(true),
  }
}
