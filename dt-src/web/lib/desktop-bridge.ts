'use client'

interface DesktopBridge {
  setProgressBar?: (progress: number) => Promise<boolean>
  readClipboardKeyCandidate?: () => Promise<string>
}

const EXACT_KEY_PATTERNS = [
  /^AIza[0-9A-Za-z_-]{20,256}$/,
  /^gsk_[0-9A-Za-z_-]{16,256}$/,
  /^ms-[0-9A-Za-z_-]{16,256}$/,
  /^sk-ant-[0-9A-Za-z_-]{20,256}$/,
  /^sk-or-v1-[0-9A-Za-z_-]{20,256}$/,
  /^sk-(?:proj|svcacct|admin)-[0-9A-Za-z_-]{20,256}$/,
  /^sk-[0-9A-Za-z_-]{20,256}$/,
  /^[0-9a-fA-F]{24,48}\.[0-9A-Za-z]{8,32}$/,
  /^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$/,
]

const ENV_KEY_ASSIGNMENT_RE =
  /(?:^|[\r\n])\s*(?:export\s+)?[A-Z0-9_]*(?:OPENAI|DEEPSEEK|SILICONFLOW|ANTHROPIC|CLAUDE|GEMINI|GOOGLE|ZHIPU|BIGMODEL|DASHSCOPE|QWEN|GROQ|OPENROUTER|MOONSHOT|KIMI|MODELSCOPE|VOLCENGINE|ARK|LLM)[A-Z0-9_]*_KEY\s*=\s*["']?[^\s"']{12,256}["']?/i

export function extractClipboardApiKeyCandidate(raw: string | null | undefined): string {
  if (typeof raw !== 'string') return ''
  const trimmed = raw.trim()
  if (!trimmed || trimmed.length > 2048) return ''
  if (!/\s/.test(trimmed) && EXACT_KEY_PATTERNS.some((pattern) => pattern.test(trimmed))) {
    return trimmed
  }
  return ENV_KEY_ASSIGNMENT_RE.test(trimmed) ? trimmed : ''
}

export function setDesktopTaskbarProgress(progress: number): void {
  if (typeof window === 'undefined') return
  const bridge = (window as unknown as { deeptutorDesktop?: DesktopBridge }).deeptutorDesktop
  if (!bridge?.setProgressBar) return
  void bridge.setProgressBar(progress).catch(() => {})
}

/**
 * Safely read an API key candidate from the clipboard when the onboarding
 * window mounts or regains focus. Uses the filtered Electron host bridge when
 * available, falling back to browser Clipboard API when permitted.
 */
export async function readClipboardApiKeyCandidate(): Promise<string> {
  if (typeof window === 'undefined') return ''
  const bridge = (window as unknown as { deeptutorDesktop?: DesktopBridge }).deeptutorDesktop
  if (bridge?.readClipboardKeyCandidate) {
    try {
      const value = await bridge.readClipboardKeyCandidate()
      return extractClipboardApiKeyCandidate(value)
    } catch {
      return ''
    }
  }
  if (typeof navigator !== 'undefined' && navigator.clipboard?.readText) {
    try {
      const value = await navigator.clipboard.readText()
      return extractClipboardApiKeyCandidate(value)
    } catch {
      return ''
    }
  }
  return ''
}
