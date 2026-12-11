import type { BrowserContext } from '@playwright/test'
import { sourceModuleInventory } from './modules'

/** Deterministic UI-only data. Every API request is intercepted, including writes. */
export async function mockUiRuntime(
  context: BrowserContext,
  options: { theme?: string; language?: string; preserveStoredPreferences?: boolean } = {}
) {
  const theme = options.theme ?? 'light'
  const language = options.language ?? 'en'
  await context.routeWebSocket('**/ws*', socket => socket.close())
  await context.addInitScript(
    ({ theme, language, preserveStoredPreferences }) => {
      for (const [key, value] of Object.entries({
        'deeptutor-theme': theme,
        'deeptutor-language': language,
        'deeptutor-response-language': language,
      })) {
        if (!preserveStoredPreferences || localStorage.getItem(key) === null) localStorage.setItem(key, value)
      }
    },
    { theme, language, preserveStoredPreferences: options.preserveStoredPreferences ?? false }
  )
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    if (!['GET', 'HEAD'].includes(route.request().method())) {
      return route.fulfill({ status: 405, json: { detail: 'UI fixture does not write data' } })
    }
    const ui = { theme, language, response_language: language, chat_response_timeout: 300 }
    const responses: Record<string, unknown> = {
      '/api/modules': sourceModuleInventory,
      '/api/auth/status': {
        enabled: false,
        authenticated: true,
        role: 'admin',
        user_id: 'ui-fixture',
      },
      '/api/settings/ui': ui,
      '/api/settings/page-customization': { chat: { hidden_modes: [], controls: { skills: true, mcp: true, partners: true, preferences: true, voice: true }, starters: {} }, learning: { hidden_features: [] } },
      '/api/settings': {
        ui,
        catalog: {
          version: 1,
          connections: [],
          services: Object.fromEntries(
            ['llm', 'task', 'embedding', 'search', 'tts', 'stt', 'imagegen', 'videogen'].map(
              service => [service, { active_profile_id: null, active_model_id: null, profiles: [] }]
            )
          ),
        },
        providers: {},
        connection_targets: [],
      },
      '/api/settings/llm-options': {
        active: { profile_id: 'fixture', model_id: 'local' },
        options: [{ profile_id: 'fixture', model_id: 'local', profile_name: 'Local fixture',
          model_name: 'Fixture model', model: 'local', provider: 'local', is_active_default: true }],
      },
      '/api/settings/workspace/registrations': { workspaces: [] },
      '/api/settings/workspace/resources': { skills: [], mcp: [], knowledge_bases: [] },
      '/api/settings/readiness': {
        schema_version: 'deeptutor.settings-readiness/v2',
        ok: true,
        summary: {},
        rows: [],
        notices: [],
      },
      '/api/settings/chat-starters': {
        settings: { trace_count: 5 },
        bounds: { trace_count: { min: 1, max: 50 } },
      },
      '/api/system/status': { backend: { status: 'online' } },
      '/api/system/runtime': {
        worker_id: 'ui-fixture',
        worker_count: 1,
        coordination_mode: 'memory',
        redis_configured: false,
        redis_status: 'not_configured',
        leader_id: null,
        leader_healthy: true,
        lease_ttl_seconds: 30,
        renew_interval_seconds: 10,
        recovery_interval_seconds: 10,
      },
      '/api/sessions': { sessions: [] },
      '/api/sessions/capabilities': { supports_delete: true },
      '/api/notebooks': { notebooks: [] },
      '/api/mastery-paths/topics': { topics: [] },
      '/api/mastery-paths/topics/index': { topics: [] },
      '/api/reading/materials': [],
      '/api/reading/workspaces': { workspaces: [] },
      '/api/reading/library/materials': { materials: [], counts: { total: 0 } },
      '/api/knowledge-bases/rag-providers': { providers: [] },
      '/api/knowledge-bases/supported-file-types': { extensions: [] },
      '/api/reading/folders': [],
      '/api/documents': { documents: [] },
      '/api/dashboard/suggestions': { suggestions: [], stale: false, status: 'no-material' },
      '/api/dashboard/continue-learning': { resume: null, session: null },
      '/api/courses': { courses: [] },
      '/api/knowledge': { knowledge_bases: [] },
      '/api/knowledge-bases': { knowledge_bases: [] },
      '/api/knowledge-bases/list': { knowledge_bases: [] },
    }
    if (path.startsWith('/api/dashboard/learning-library/')) {
      return route.fulfill({
        status: 200,
        json: { items: [], unavailable_workspaces: [], can_create: true },
      })
    }
    if (path in responses) return route.fulfill({ status: 200, json: responses[path] })
    return route.fulfill({ status: 404, json: { detail: 'Not configured in UI fixture' } })
  })
}
