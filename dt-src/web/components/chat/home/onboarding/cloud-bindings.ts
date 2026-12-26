import { apiFetch, apiUrl } from '@/lib/api'
import { resolveWizardRerankTarget, type ProviderQuickPreset } from './provider-presets'

interface CloudBinding {
  signal: AbortSignal
  resolvedPreset: ProviderQuickPreset
  resolvedBinding: string
  resolvedBase: string
  resolvedModel: string
  trimmedKey: string
  resolvedOfficialAllInOne: boolean
  bindAllInOne: boolean
  localEmbedAlive: boolean | null
  siliconEmbedKey: string
  t: (key: string) => string
}

export async function bindCloudProfiles(input: CloudBinding) {
  const {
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
  } = input
  const resolvedPresetId = resolvedPreset.id
  const profileId = `wizard-${resolvedPresetId}`
  const llmModels: Array<Record<string, unknown>> = [
    {
      id: 'wizard-default-model',
      name: resolvedModel,
      model: resolvedModel,
    },
  ]
  const bindVision = Boolean(resolvedOfficialAllInOne && resolvedPreset.visionModel && bindAllInOne)
  if (bindVision && resolvedPreset.visionModel) {
    llmModels.push({
      id: 'wizard-vision-model',
      name: resolvedPreset.visionModel,
      model: resolvedPreset.visionModel,
      capabilities: { vision: true },
    })
  }

  const llmApplyRes = await apiFetch(apiUrl('/api/settings/apply/provider'), {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      service: 'llm',
      activate: true,
      active_model_id: 'wizard-default-model',
      profile: {
        id: profileId,
        name: resolvedPresetId === 'custom' ? t('wizard.presetCustomLabel') : resolvedPreset.label,
        binding: resolvedBinding,
        provider: resolvedBinding,
        base_url: resolvedBase,
        api_key: trimmedKey,
        api_version: '',
        models: llmModels,
      },
    }),
  })
  if (!llmApplyRes.ok) {
    const { detail } = await llmApplyRes.json().catch(() => ({}))
    const message = typeof detail === 'string' ? detail : detail?.message
    throw new Error(typeof message === 'string' && message ? message : t('wizard.applyFailed'))
  }
  // A working chat profile survives an optional service failure. Report only
  // translated service names, never the provider response or its credentials.
  const incomplete: string[] = []
  const saveOptional = async (label: string, url: string, init: RequestInit) => {
    if (signal.aborted) return
    const saved = await apiFetch(url, init).then(response => response.ok, () => false)
    if (!saved && !signal.aborted) incomplete.push(t(label))
  }
  if (bindVision) {
    await saveOptional('wizard.extrasVision', apiUrl('/api/settings/document-parsing'), {
      method: 'PUT',
      signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_description_model: {
          profile_id: profileId,
          model_id: 'wizard-vision-model',
        },
      }),
    })
  }

  // 1-Key All-in-One Embedding binding (SiliconFlow BGE-M3 1024d / Zhipu embedding-3 1024d / DeepSeek companion)
  if (bindAllInOne) {
    if (resolvedOfficialAllInOne && resolvedPreset.embedModel) {
      const embed = resolvedPreset.embedModel
      await saveOptional('wizard.extrasEmbedding', apiUrl('/api/settings/apply/provider'), {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          service: 'embedding',
          activate: true,
          active_model_id: embed.id,
          profile: {
            id: `wizard-${resolvedPresetId}-embed`,
            name: embed.profileName,
            binding: resolvedPreset.binding,
            provider: resolvedPreset.binding,
            base_url: resolvedBase,
            api_key: trimmedKey,
            api_version: '',
            models: [
              {
                id: embed.id,
                name: embed.name,
                model: embed.model,
                dimension: embed.dimension,
                send_dimensions: true,
              },
            ],
          },
        }),
      })
    } else if (resolvedPresetId === 'deepseek' && localEmbedAlive) {
      await saveOptional('wizard.extrasEmbedding', apiUrl('/api/settings/apply/provider'), {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          service: 'embedding',
          activate: true,
          active_model_id: 'wizard-local-embed-model',
          profile: {
            id: 'wizard-local-embed',
            name: 'Local Embed (127.0.0.1:8123)',
            binding: 'openai',
            provider: 'openai',
            base_url: 'http://127.0.0.1:8123/v1',
            api_key: 'local',
            api_version: '',
            models: [
              {
                id: 'wizard-local-embed-model',
                name: 'local-embed',
                model: 'local-embed',
              },
            ],
          },
        }),
      })
    } else if (resolvedPresetId === 'deepseek' && siliconEmbedKey.trim()) {
      await saveOptional('wizard.extrasEmbedding', apiUrl('/api/settings/apply/provider'), {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          service: 'embedding',
          activate: true,
          active_model_id: 'wizard-bge-m3',
          profile: {
            id: 'wizard-siliconflow-embed',
            name: 'SiliconFlow BGE-M3 (1024d)',
            binding: 'siliconflow',
            provider: 'siliconflow',
            base_url: 'https://api.siliconflow.cn/v1',
            api_key: siliconEmbedKey.trim(),
            api_version: '',
            models: [
              {
                id: 'wizard-bge-m3',
                name: 'BAAI/bge-m3',
                model: 'BAAI/bge-m3',
                dimension: 1024,
                send_dimensions: true,
              },
            ],
          },
        }),
      })
    }
    // R78 Batch 78.3: 1-Key 4-in-1 STT binding (e.g. SiliconFlow SenseVoiceSmall for live lecture ASR)
    if (resolvedOfficialAllInOne && resolvedPreset.sttModel) {
      const stt = resolvedPreset.sttModel
      await saveOptional('wizard.extrasStt', apiUrl('/api/settings/apply/provider'), {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          service: 'stt',
          activate: true,
          active_model_id: stt.id,
          profile: {
            id: `wizard-${resolvedPresetId}-stt`,
            name: stt.profileName,
            binding: resolvedPreset.binding,
            provider: resolvedPreset.binding,
            base_url: resolvedBase,
            api_key: trimmedKey,
            api_version: '',
            models: [
              {
                id: stt.id,
                name: stt.name,
                model: stt.model,
              },
            ],
          },
        }),
      })
    }
    // Only probe the official endpoint when companion services are enabled.
    const rerankTarget = resolvedOfficialAllInOne
      ? resolveWizardRerankTarget(resolvedPreset, resolvedBase)
      : null
    if (rerankTarget && !signal.aborted) {
      try {
        const probeRes = await apiFetch(
          apiUrl('/api/knowledge-bases/rag-pipelines/llamaindex/test-rerank'),
          {
            method: 'POST',
            signal,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              reranker_api_url: rerankTarget.url,
              reranker_model: rerankTarget.model,
              reranker_api_key: trimmedKey,
              timeout_seconds: 2.5,
            }),
          }
        )
        const probeData = probeRes.ok
          ? ((await probeRes.json().catch(() => null)) as { ok?: boolean } | null)
          : null
        if (probeData?.ok) {
          await saveOptional('wizard.extrasRerank', apiUrl('/api/knowledge-bases/rag-pipelines/llamaindex/config'), {
            method: 'PUT',
            signal,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              reranker_model: rerankTarget.model,
              reranker_api_url: rerankTarget.url,
              reranker_api_key: trimmedKey,
            }),
          })
        } else {
          incomplete.push(t('wizard.extrasRerank'))
        }
      } catch {
        if (!signal.aborted) incomplete.push(t('wizard.extrasRerank'))
      }
    }
  }
  return incomplete
}
