import { createHmac, randomBytes } from 'node:crypto';

const fingerprintKey = randomBytes(32);
const MAX_CLIPBOARD_KEY_CHARS = 2048;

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
];

const ENV_ASSIGNMENT_RE =
  /^(?:[ \t]*export[ \t]+)?[ \t]*(?:[A-Z0-9]+_)*(OPENAI|DEEPSEEK|SILICONFLOW|ANTHROPIC|CLAUDE|GEMINI|GOOGLE|ZHIPU|BIGMODEL|DASHSCOPE|QWEN|GROQ|OPENROUTER|MOONSHOT|KIMI|MODELSCOPE|VOLCENGINE|ARK|LLM)(?:_[A-Z0-9]+)*?_(?:KEY|TOKEN)[ \t]*=[ \t]*(["']?)([A-Za-z0-9_.+/=-]{12,256})\2[ \t]*(?:#.*)?$/im;

function stripWrappingQuotes(value) {
  let token = value.trim();
  if (
    (token.startsWith('"') && token.endsWith('"')) ||
    (token.startsWith("'") && token.endsWith("'")) ||
    (token.startsWith('`') && token.endsWith('`'))
  ) {
    token = token.slice(1, -1).trim();
  }
  return token;
}

function unwrapToken(raw) {
  let token = stripWrappingQuotes(raw);
  if (/^bearer\s+/i.test(token)) {
    token = stripWrappingQuotes(token.replace(/^bearer\s+/i, ''));
  }
  return token;
}

/**
 * Filter clipboard text inside the trusted host so non-key clipboard contents
 * (prose, passwords, notes, URLs) are never exposed to the web renderer.
 */
export function extractClipboardApiKeyCandidate(raw) {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > MAX_CLIPBOARD_KEY_CHARS) return '';
  const unwrapped = unwrapToken(trimmed);
  if (unwrapped && !/\s/.test(unwrapped) && EXACT_KEY_PATTERNS.some((pattern) => pattern.test(unwrapped))) {
    return unwrapped;
  }
  return ENV_ASSIGNMENT_RE.exec(trimmed)?.[3] ?? '';
}

function providerHint(key) {
  if (key.startsWith('AIza')) return 'GEMINI';
  if (key.startsWith('sk-ant-')) return 'ANTHROPIC';
  if (key.startsWith('sk-or-v1-')) return 'OPENROUTER';
  if (key.startsWith('ms-')) return 'MODELSCOPE';
  if (key.startsWith('gsk_')) return 'GROQ';
  return 'API';
}

// Re-read on consent. Keep neither the text nor a reusable credential in IPC state.
export function inspectClipboardKey(raw) {
  const key = extractClipboardApiKeyCandidate(raw);
  if (!key) return null;
  const issuer = ENV_ASSIGNMENT_RE.exec(raw.trim())?.[1].toUpperCase();
  return {
    detected: true, providerHint: issuer || providerHint(key),
    maskedPreview: `${key.startsWith('sk-') ? 'sk-' : ''}…${key.slice(-4)}`,
    fingerprint: createHmac('sha256', fingerprintKey).update(raw).digest('hex'),
  };
}

export function confirmClipboardKey(raw, fingerprint) {
  const info = inspectClipboardKey(raw);
  if (!info || info.fingerprint !== fingerprint) return null;
  return { key: extractClipboardApiKeyCandidate(raw), issuer: ENV_ASSIGNMENT_RE.exec(raw.trim())?.[1].toUpperCase() };
}
