'use client'

export interface ClipboardHint {
  detected: true
  providerHint: string
  maskedPreview: string
  fingerprint: string
}

type Credential = { key: string; issuer?: string }
const dismissed = new Set<string>()

interface DesktopBridge {
  setProgressBar?: (progress: number) => Promise<boolean>
  readClipboardKeyCandidate?: () => Promise<ClipboardHint | null>
  confirmClipboardKey?: (fingerprint: string) => Promise<Credential | null>
  onWindowFocus?: (callback: () => void) => () => void
}

const EXACT_KEY_PATTERNS = [
  /^AIza[0-9A-Za-z_-]{20,256}$/,
  /^gsk_[0-9A-Za-z_-]{16,256}$/,
  /^ms-[0-9A-Za-z_-]{16,256}$/,
  /^nvapi-[0-9A-Za-z_-]{16,256}$/,
  /^xai-[0-9A-Za-z_-]{16,256}$/,
  /^pplx-[0-9A-Za-z_-]{16,256}$/,
  /^hf_[0-9A-Za-z_-]{16,256}$/,
  /^csk-[0-9A-Za-z_-]{16,256}$/,
  /^sk-ant-[0-9A-Za-z_-]{16,256}$/,
  /^sk-or-v1-[0-9A-Za-z_-]{16,256}$/,
  /^sk-(?:proj|svcacct|admin)-[0-9A-Za-z_-]{16,256}$/,
  /^sk-[0-9A-Za-z_-]{16,256}$/,
  /^pk-[0-9A-Za-z_-]{16,256}$/,
  /^[0-9a-fA-F]{24,48}\.[0-9A-Za-z_-]{8,64}$/,
]

const ENV_KEY_ASSIGNMENT_RE =
  /^(?:[ \t]*export[ \t]+)?[ \t]*(?:[A-Z0-9]+_)*(OPENAI|DEEPSEEK|SILICONFLOW|ANTHROPIC|CLAUDE|GEMINI|GOOGLE|ZHIPU|BIGMODEL|DASHSCOPE|QWEN|GROQ|OPENROUTER|MOONSHOT|KIMI|MODELSCOPE|VOLCENGINE|ARK|LLM)(?:_[A-Z0-9]+)*?_(?:KEY|TOKEN)[ \t]*=[ \t]*(["']?)([A-Za-z0-9_.+/=-]{12,256})\2[ \t]*(?:#.*)?$/im

function stripWrappingQuotes(value: string): string {
  let token = value.trim()
  if (
    (token.startsWith('"') && token.endsWith('"')) ||
    (token.startsWith("'") && token.endsWith("'")) ||
    (token.startsWith('`') && token.endsWith('`'))
  ) {
    token = token.slice(1, -1).trim()
  }
  return token
}

function unwrapClipboardToken(raw: string): string {
  let token = stripWrappingQuotes(raw)
  if (/^bearer\s+/i.test(token)) {
    token = stripWrappingQuotes(token.replace(/^bearer\s+/i, ''))
  }
  return token
}

export function extractClipboardApiKeyCandidate(raw: string | null | undefined): string {
  if (typeof raw !== 'string') return ''
  const trimmed = raw.trim()
  if (!trimmed || trimmed.length > 2048) return ''
  const unwrapped = unwrapClipboardToken(trimmed)
  if (unwrapped && !/\s/.test(unwrapped) && EXACT_KEY_PATTERNS.some((pattern) => pattern.test(unwrapped))) {
    return unwrapped
  }
  return ENV_KEY_ASSIGNMENT_RE.exec(trimmed)?.[3] ?? ''
}

export function onDesktopWindowFocus(callback: () => void): () => void {
  if (typeof window === 'undefined') return () => {}
  const bridge = (window as unknown as { deeptutorDesktop?: DesktopBridge }).deeptutorDesktop
  if (!bridge?.onWindowFocus) return () => {}
  return bridge.onWindowFocus(callback)
}

export function setDesktopTaskbarProgress(progress: number): void {
  if (typeof window === 'undefined') return
  const bridge = (window as unknown as { deeptutorDesktop?: DesktopBridge }).deeptutorDesktop
  if (!bridge?.setProgressBar) return
  void bridge.setProgressBar(progress).catch(() => {})
}

function providerHint(key: string) {
  if (key.startsWith('AIza')) return 'GEMINI'
  if (key.startsWith('sk-ant-')) return 'ANTHROPIC'
  if (key.startsWith('sk-or-v1-')) return 'OPENROUTER'
  if (key.startsWith('ms-')) return 'MODELSCOPE'
  if (key.startsWith('gsk_')) return 'GROQ'
  return 'API'
}

async function browserCandidate() {
  const raw = await navigator.clipboard.readText()
  const key = extractClipboardApiKeyCandidate(raw)
  if (!key) return null
  const issuer = ENV_KEY_ASSIGNMENT_RE.exec(raw.trim())?.[1].toUpperCase()
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw))
  const hint: ClipboardHint = {
    detected: true, providerHint: issuer || providerHint(key),
    maskedPreview: `${key.startsWith('sk-') ? 'sk-' : ''}…${key.slice(-4)}`,
    fingerprint: Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, '0')).join(''),
  }
  return { hint, credential: { key, issuer } }
}

function desktop() {
  return (window as unknown as { deeptutorDesktop?: DesktopBridge }).deeptutorDesktop
}

export function dismissClipboardKey(hint: ClipboardHint) {
  dismissed.add(hint.fingerprint)
}

export async function readClipboardApiKeyCandidate(): Promise<ClipboardHint | null> {
  try {
    const bridge = desktop()
    const hint = bridge ? await bridge.readClipboardKeyCandidate?.() : (await browserCandidate())?.hint
    if (!hint?.detected || !hint.fingerprint || dismissed.has(hint.fingerprint)) return null
    return hint
  } catch {
    return null
  }
}

export async function confirmClipboardKey(hint: ClipboardHint): Promise<string> {
  if (dismissed.has(hint.fingerprint) || navigator.userActivation?.isActive === false) return ''
  dismissClipboardKey(hint)
  try {
    const bridge = desktop()
    let credential: Credential | null | undefined
    if (bridge) credential = await bridge.confirmClipboardKey?.(hint.fingerprint)
    else {
      const current = await browserCandidate()
      if (current?.hint.fingerprint === hint.fingerprint) credential = current.credential
    }
    if (!credential?.key) return ''
    const { key, issuer } = credential
    // Preserve the issuer for smart paste without forwarding other .env entries.
    return issuer ? `${issuer}_API_KEY=${key}` : key
  } catch {
    return ''
  }
}
