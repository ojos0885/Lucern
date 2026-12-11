const MAX_CLIPBOARD_KEY_CHARS = 2048;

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
];

const ENV_ASSIGNMENT_RE =
  /(?:^|[\r\n])\s*(?:export\s+)?[A-Z0-9_]*(?:OPENAI|DEEPSEEK|SILICONFLOW|ANTHROPIC|CLAUDE|GEMINI|GOOGLE|ZHIPU|BIGMODEL|DASHSCOPE|QWEN|GROQ|OPENROUTER|MOONSHOT|KIMI|MODELSCOPE|VOLCENGINE|ARK|LLM)[A-Z0-9_]*_KEY\s*=\s*["']?[^\s"']{12,256}["']?/i;

/**
 * Filter clipboard text inside the trusted host so non-key clipboard contents
 * (prose, passwords, notes, URLs) are never exposed to the web renderer.
 */
export function extractClipboardApiKeyCandidate(raw) {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > MAX_CLIPBOARD_KEY_CHARS) return '';
  if (!/\s/.test(trimmed) && EXACT_KEY_PATTERNS.some((pattern) => pattern.test(trimmed))) {
    return trimmed;
  }
  if (ENV_ASSIGNMENT_RE.test(trimmed)) {
    return trimmed;
  }
  return '';
}
