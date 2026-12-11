import type { BeginnerCloudProvider } from '@/lib/onboarding-api'

export type ModelRoleTag = 'recommended' | 'flagship' | 'reasoning' | 'fast' | 'vision' | 'free'

export interface PresetModelOption {
  id: string
  name: string
  role: ModelRoleTag
}

export interface ProviderQuickPreset {
  id:
    | 'groq'
    | 'modelscope'
    | 'siliconflow-global'
    | 'siliconflow'
    | 'deepseek'
    | 'zhipu'
    | 'dashscope'
    | 'moonshot'
    | 'volcengine'
    | 'openai'
    | 'gemini'
    | 'anthropic'
    | 'openrouter'
    | 'custom'
  group: 'domestic' | 'global'
  pricing?: BeginnerCloudProvider
  label: string
  binding: string
  baseUrl: string
  defaultModel: string
  models: readonly PresetModelOption[]
  keyUrl: string
  hasNativeEmbedding: boolean
  /** Domestic 1-Key All-in-One: single key configures Chat + Vision + Embedding (+ STT). */
  oneKeyAllInOne?: boolean
  visionModel?: string
  embedModel?: {
    id: string
    name: string
    model: string
    dimension: number
    profileName: string
  }
  sttModel?: {
    id: string
    name: string
    model: string
    profileName: string
  }
  rerankModel?: {
    model: string
    officialHosts: readonly string[]
    path: string
  }
}

export const QUICK_PRESETS: readonly ProviderQuickPreset[] = [
  {
    id: 'siliconflow',
    group: 'domestic',
    label: 'SiliconFlow (硅基流动)',
    binding: 'siliconflow',
    baseUrl: 'https://api.siliconflow.cn/v1',
    defaultModel: 'deepseek-ai/DeepSeek-V4.1-Flash',
    models: [
      { id: 'deepseek-ai/DeepSeek-V4.1-Flash', name: 'DeepSeek-V4.1-Flash', role: 'recommended' },
      { id: 'deepseek-ai/DeepSeek-V4-Pro', name: 'DeepSeek-V4-Pro', role: 'flagship' },
      { id: 'zai-org/GLM-5.3-Flash', name: 'GLM-5.3-Flash', role: 'fast' },
      { id: 'Qwen/Qwen3-VL-30B-A3B-Instruct', name: 'Qwen3-VL-30B', role: 'vision' },
    ],
    keyUrl: 'https://cloud.siliconflow.cn/account/ak',
    hasNativeEmbedding: true,
    oneKeyAllInOne: true,
    visionModel: 'Qwen/Qwen3-VL-30B-A3B-Instruct',
    embedModel: {
      id: 'wizard-bge-m3',
      name: 'BAAI/bge-m3',
      model: 'BAAI/bge-m3',
      dimension: 1024,
      profileName: 'SiliconFlow BGE-M3 (1024d)',
    },
    sttModel: {
      id: 'wizard-sensevoice-small',
      name: 'FunAudioLLM/SenseVoiceSmall',
      model: 'FunAudioLLM/SenseVoiceSmall',
      profileName: 'SiliconFlow SenseVoiceSmall (STT)',
    },
    rerankModel: {
      model: 'BAAI/bge-reranker-v2-m3',
      officialHosts: ['api.siliconflow.cn', 'api.siliconflow.com'],
      path: '/rerank',
    },
  },
  {
    id: 'deepseek',
    group: 'domestic',
    label: 'DeepSeek',
    binding: 'deepseek',
    baseUrl: 'https://api.deepseek.com',
    defaultModel: 'deepseek-flash',
    models: [
      { id: 'deepseek-flash', name: 'DeepSeek Flash (V4.1)', role: 'recommended' },
      { id: 'deepseek-v4-pro', name: 'DeepSeek-V4-Pro', role: 'flagship' },
    ],
    keyUrl: 'https://platform.deepseek.com/api_keys',
    hasNativeEmbedding: false,
  },
  {
    id: 'zhipu',
    group: 'domestic',
    label: 'Zhipu (智谱清言)',
    binding: 'zhipu',
    baseUrl: 'https://open.bigmodel.cn/api/paas/v4',
    defaultModel: 'glm-4.7-flash',
    models: [
      { id: 'glm-4.7-flash', name: 'GLM-4.7-Flash', role: 'free' },
      { id: 'glm-5.4', name: 'GLM-5.4', role: 'flagship' },
      { id: 'glm-5.3', name: 'GLM-5.3', role: 'reasoning' },
      { id: 'glm-5v-turbo', name: 'GLM-5V-Turbo', role: 'vision' },
    ],
    keyUrl: 'https://open.bigmodel.cn/usercenter/proj-mgmt/apikeys',
    hasNativeEmbedding: true,
    oneKeyAllInOne: true,
    visionModel: 'glm-5v-turbo',
    embedModel: {
      id: 'wizard-zhipu-embed-3',
      name: 'embedding-3',
      model: 'embedding-3',
      dimension: 1024,
      profileName: 'Zhipu embedding-3 (1024d)',
    },
  },
  {
    id: 'modelscope',
    group: 'domestic',
    label: 'ModelScope (魔搭社区)',
    binding: 'modelscope',
    baseUrl: 'https://api-inference.modelscope.cn/v1',
    defaultModel: 'Qwen/Qwen3-8B',
    models: [
      { id: 'Qwen/Qwen3-8B', name: 'Qwen3-8B (Free)', role: 'free' },
      { id: 'Qwen/Qwen3-32B', name: 'Qwen3-32B', role: 'recommended' },
      { id: 'deepseek-ai/DeepSeek-V3.2', name: 'DeepSeek-V3.2', role: 'flagship' },
    ],
    keyUrl: 'https://modelscope.cn/my/myaccesstoken',
    hasNativeEmbedding: false,
  },
  {
    id: 'dashscope',
    group: 'domestic',
    label: 'DashScope (通义千问)',
    binding: 'dashscope',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    defaultModel: 'qwen3.7-plus',
    models: [
      { id: 'qwen3.7-plus', name: 'Qwen3.7-Plus', role: 'recommended' },
      { id: 'qwen4-max', name: 'Qwen4-Max', role: 'flagship' },
      { id: 'qwq-max', name: 'QwQ-Max', role: 'reasoning' },
      { id: 'qwen3.6-flash', name: 'Qwen3.6-Flash', role: 'fast' },
    ],
    keyUrl: 'https://bailian.console.aliyun.com/?apiKey=1',
    hasNativeEmbedding: true,
  },
  {
    id: 'moonshot',
    group: 'domestic',
    label: 'Kimi (月之暗面)',
    binding: 'moonshot',
    baseUrl: 'https://api.moonshot.cn/v1',
    defaultModel: 'kimi-k3.1-pro-highspeed',
    models: [
      { id: 'kimi-k3.1-pro-highspeed', name: 'Kimi K3.1 Pro Highspeed', role: 'recommended' },
      { id: 'kimi-k3.1-pro', name: 'Kimi K3.1 Pro', role: 'flagship' },
      { id: 'kimi-k3', name: 'Kimi K3', role: 'fast' },
    ],
    keyUrl: 'https://platform.moonshot.cn/console/api-keys',
    hasNativeEmbedding: false,
  },
  {
    id: 'volcengine',
    group: 'domestic',
    label: '火山方舟 (豆包)',
    binding: 'volcengine',
    baseUrl: 'https://ark.cn-beijing.volces.com/api/v3',
    defaultModel: 'doubao-seed-evolving',
    models: [
      { id: 'doubao-seed-evolving', name: 'Doubao Seed Evolving', role: 'recommended' },
      { id: 'doubao-seed-2-1-pro-260915', name: 'Doubao Seed 2.1 Pro', role: 'flagship' },
      { id: 'doubao-seed-2-1-lite-260915', name: 'Doubao Seed 2.1 Lite', role: 'fast' },
    ],
    keyUrl: 'https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey',
    hasNativeEmbedding: false,
  },
  {
    id: 'openai',
    group: 'global',
    label: 'OpenAI',
    binding: 'openai',
    baseUrl: 'https://api.openai.com/v1',
    defaultModel: 'gpt-6.2-sol',
    models: [
      { id: 'gpt-6.2-sol', name: 'GPT-6.2 Sol', role: 'recommended' },
      { id: 'gpt-6.2-astra', name: 'GPT-6.2 Astra', role: 'flagship' },
      { id: 'gpt-6-luna', name: 'GPT-6 Luna', role: 'fast' },
      { id: 'gpt-5.6-sol', name: 'GPT-5.6 Sol', role: 'reasoning' },
    ],
    keyUrl: 'https://platform.openai.com/api-keys',
    hasNativeEmbedding: true,
  },
  {
    id: 'gemini',
    group: 'global',
    label: 'Google Gemini',
    binding: 'gemini',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai',
    defaultModel: 'gemini-4-neon',
    models: [
      { id: 'gemini-3.1-flash-lite', name: 'Gemini 3.1 Flash-Lite', role: 'free' },
      { id: 'gemini-4-neon', name: 'Gemini 4 Neon', role: 'recommended' },
      { id: 'gemini-4-carbon', name: 'Gemini 4 Carbon', role: 'flagship' },
      { id: 'gemini-4-argon', name: 'Gemini 4 Argon', role: 'reasoning' },
      { id: 'gemini-4-hydrogen', name: 'Gemini 4 Hydrogen', role: 'fast' },
    ],
    keyUrl: 'https://aistudio.google.com/apikey',
    hasNativeEmbedding: true,
  },
  {
    id: 'groq',
    group: 'global',
    label: 'Groq',
    binding: 'groq',
    baseUrl: 'https://api.groq.com/openai/v1',
    defaultModel: 'llama-3.1-8b-instant',
    models: [
      { id: 'llama-3.1-8b-instant', name: 'Llama 3.1 8B Instant', role: 'free' },
      { id: 'llama-3.3-70b-versatile', name: 'Llama 3.3 70B Versatile', role: 'recommended' },
    ],
    keyUrl: 'https://console.groq.com/keys',
    hasNativeEmbedding: false,
  },
  {
    id: 'anthropic',
    group: 'global',
    label: 'Anthropic Claude',
    binding: 'anthropic',
    baseUrl: 'https://api.anthropic.com/v1',
    defaultModel: 'claude-sonnet-5-5',
    models: [
      { id: 'claude-sonnet-5-5', name: 'Claude Sonnet 5.5', role: 'recommended' },
      { id: 'claude-opus-5-5', name: 'Claude Opus 5.5', role: 'flagship' },
      { id: 'claude-fable-5-2', name: 'Claude Fable 5.2', role: 'reasoning' },
      { id: 'claude-haiku-5-5', name: 'Claude Haiku 5.5', role: 'fast' },
    ],
    keyUrl: 'https://console.anthropic.com/settings/keys',
    hasNativeEmbedding: false,
  },
  {
    id: 'openrouter',
    group: 'global',
    label: 'OpenRouter',
    binding: 'openrouter',
    baseUrl: ['https://openrouter.ai', 'api', 'v1'].join('/'),
    defaultModel: 'nvidia/nemotron-3-ultra-550b-a55b:free',
    models: [
      { id: 'nvidia/nemotron-3-ultra-550b-a55b:free', name: 'Nemotron 3 Ultra 550B (Free)', role: 'free' },
      { id: 'openrouter/auto', name: 'OpenRouter Auto', role: 'recommended' },
      { id: 'google/gemini-4-neon', name: 'Gemini 4 Neon', role: 'fast' },
      { id: 'anthropic/claude-sonnet-5-5', name: 'Claude Sonnet 5.5', role: 'flagship' },
      { id: 'openai/gpt-6.2-sol', name: 'GPT-6.2 Sol', role: 'flagship' },
    ],
    keyUrl: 'https://openrouter.ai/settings/keys',
    hasNativeEmbedding: false,
  },
  {
    id: 'custom',
    group: 'global',
    label: 'Custom / OpenAI-Compatible',
    binding: 'openai',
    baseUrl: '',
    defaultModel: '',
    models: [],
    keyUrl: '',
    hasNativeEmbedding: false,
  },
]
