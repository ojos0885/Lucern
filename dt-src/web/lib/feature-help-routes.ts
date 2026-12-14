/** Route-only index: guide copy is loaded only on the help page. */
export function helpTopicFor(path: string) {
  if (path.startsWith('/knowledge-bases')) return 'knowledge';
  if (path.startsWith('/learning/practice')) return 'practice';
  if (path.startsWith('/learning/study/')) return 'materials';
  if (path.startsWith('/reading') || path.startsWith('/learning/reading') || path.startsWith('/learning/watching')) return 'materials';
  if (path.startsWith('/space/personas')) return 'personas';
  if (path.startsWith('/space/questions')) return 'review';
  if (path.startsWith('/memory')) return 'memory';
  if (path.startsWith('/notebooks') || path.startsWith('/space')) return 'notes';
  if (path.startsWith('/settings/usage') || path.startsWith('/settings/status')) return 'billing';
  if (
    path.startsWith('/settings/llm') ||
    path.startsWith('/settings/routing') ||
    path.startsWith('/settings/embedding') ||
    path.startsWith('/settings/connections') ||
    path.startsWith('/settings/network') ||
    path.startsWith('/settings/voice') ||
    path.startsWith('/settings/multimodal') ||
    path.startsWith('/settings/tts') ||
    path.startsWith('/settings/stt')
  ) {
    return 'models';
  }
  if (path.startsWith('/settings')) return 'settings';
  if (path.startsWith('/learning')) return 'quickstart';
  return 'chat';
}

export function helpHref(path: string) {
  return `/help?topic=${helpTopicFor(path)}&from=${encodeURIComponent(path)}`;
}

const SAFE_RETURN_PATTERN =
  /^\/(chat|reading|learning|notebooks|space|memory|knowledge-bases|courses|settings|personalization|profile|session-handoff|handoff)(\/[^\\?#]*)?$/;

export function safeHelpReturn(path: string | null) {
  return path && SAFE_RETURN_PATTERN.test(path) ? path : '/chat';
}
