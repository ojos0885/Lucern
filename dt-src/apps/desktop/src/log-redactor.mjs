import { StringDecoder } from 'node:string_decoder';

export const REDACTED = '[REDACTED]';
const TOKEN = /(?:lucern-vault:v\d+:[0-9a-f]{8}:|lucern-dpapi:v\d+:|enc:(?:dpapi|local):v\d+:)[A-Za-z0-9+/=_-]+|lucern:\/\/setup\?[^\s'"<>)}\]]+|LUCERN-SETUP-1:[A-Za-z0-9_-]+|(?:dt_clip_|dt_lan_)[A-Za-z0-9_-]{12,}|(?:dc_|lxp_)[A-Za-z0-9_-]{16,}|sk-(?!no-key-required\b)(?:(?:proj-|ant-(?:api\d+-)?|or-v1-)[A-Za-z0-9_-]+|[A-Za-z0-9_-]{16,})|pk-[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{35,}|(?:gsk_|ms-|tvly-)[A-Za-z0-9_-]{16,}|(?:hf_|gh[pousr]_)[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{22,}|AKIA[0-9A-Z]{16}|\b[0-9a-fA-F]{32}\.[A-Za-z0-9]{12,32}\b|\bSCT[0-9A-Za-z]{16,}\b|\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/g;
const WEBHOOK = /https?:\/\/(?:api\.day\.app\/|(?:open\.feishu\.cn|open\.larksuite\.com)\/open-apis\/bot\/v2\/hook\/|qyapi\.weixin\.qq\.com\/cgi-bin\/webhook\/send\?|sctapi\.ftqq\.com\/|(?:oapi|api)\.dingtalk\.com\/robot\/send\?|hooks\.slack\.com\/services\/|(?:canary\.|ptb\.)?discord(?:app)?\.com\/api\/(?:v\d+\/)?webhooks\/)[^\s'"<>)}\]]+/gi;
const HEADER = /(["']?\b(?:proxy-authorization|authorization|cookie|set-cookie|x-goog-api-key|x-api-key|api-key|x-deeptutor-instance)\b["']?\s*[:=]\s*)(?:\[REDACTED\]|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|[^\r\n}\]]+)/gi;
const QUERY = /([?&](?:api[_-]?key|api[_-]?token|access[_-]?token|id[_-]?token|refresh[_-]?token|token|secret|password|passwd|pwd|key|sig|sign|ticket|code|samlresponse|samlrequest|auth|st|session[_-]?id|sessdata|bili_jct|bduss|x-amz-signature|x-amz-credential|x-amz-security-token)=)(?:\[REDACTED\]|[^&#\s'"<>)}\]]+)/gi;
const SECRET_FIELD = /(["']?\b(?:api[_-]?key|api[_-]?token|access[_-]?token|reranker_api_key|webhook_url|password|passwd|passphrase|client_secret|auth_secret|send_key|kek_b64|dt_lan_token)\b["']?\s*[:=]\s*)(?:\[REDACTED\]|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|[^\s,;}&\]]+)/gi;
const PRIVATE_KEY = /-----BEGIN (?:[A-Z0-9 -]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 -]+ )?PRIVATE KEY-----|$)/g;
const PEM_MARKERS = /-----(BEGIN|END) (?:[A-Z0-9 -]+ )?PRIVATE KEY-----/g;

const live = new Map();

// Only values already present in this Node process are registered. Backend
// provider credentials stay inside the Python process.
export function registerLogSecret(value) {
  if (typeof value !== 'string' || value.length < 6 || value.length > 8192 ||
      ['***REDACTED***', REDACTED, 'no-key', 'sk-no-key-required'].includes(value)) return;
  live.delete(value);
  const variants = [value, ...value.split(/\r?\n/).filter(line => line.length >= 6)];
  try { variants.push(encodeURIComponent(value)); } catch { /* Unpaired UTF-16 code unit. */ }
  live.set(value, [...new Set(variants)]);
  if (live.size > 256) live.delete(live.keys().next().value);
}
export function clearLogSecrets() { live.clear(); }

const CONTAINER_FIELD = /(["']?\b(?:api[_-]?key|api[_-]?token|tokens|credentials|extra_headers|headers|password|passwords|secret|client_secret|kek_b64)\b["']?\s*[:=]\s*)(?=[\[{])/gi;

function maskContainers(text, state) {
  let out = '', offset = 0;
  while (offset < text.length) {
    if (!state.depth) {
      CONTAINER_FIELD.lastIndex = offset;
      const field = CONTAINER_FIELD.exec(text);
      if (!field) return out + text.slice(offset);
      out += text.slice(offset, field.index) + field[1] + REDACTED;
      offset = CONTAINER_FIELD.lastIndex;
    }
    for (; offset < text.length; offset++) {
      const ch = text[offset];
      if (state.quote) {
        if (state.escape) state.escape = false;
        else if (ch === '\\\\') state.escape = true;
        else if (ch === state.quote) state.quote = '';
      } else if (ch === '"' || ch === "'") state.quote = ch;
      else if (ch === '[' || ch === '{') state.depth++;
      else if (ch === ']' || ch === '}') {
        if (--state.depth === 0) { offset++; break; }
      }
    }
  }
  return out;
}

export function redactText(input) {
  let value = maskContainers(String(input ?? ''), { depth: 0, quote: '', escape: false });
  for (const secret of [...live.values()].flat().sort((a, b) => b.length - a.length)) {
    value = value.replaceAll(secret, REDACTED);
  }
  value = value.replace(PRIVATE_KEY, REDACTED).replace(WEBHOOK, REDACTED)
    .replace(/\b([A-Za-z][A-Za-z0-9+.-]*:\/\/)[^/@\s'"<>]+@/g, '$1' + REDACTED + '@')
    .replace(HEADER, (_, prefix) => prefix + REDACTED)
    .replace(QUERY, (_, prefix) => prefix + REDACTED).replace(SECRET_FIELD, (_, prefix) => prefix + REDACTED)
    .replace(TOKEN, REDACTED);
  return value;
}

export function createRedactingWriter(writeFn, { flushMs = 250, maxLineBytes = 65536 } = {}) {
  const decoder = new StringDecoder('utf8');
  const container = { depth: 0, quote: '', escape: false };
  let pending = '', size = 0, timer, discarded = false, inPem = false, scanTail = '';

  function updatePem(text) {
    const input = scanTail + text;
    for (const match of input.matchAll(PEM_MARKERS)) inPem = match[1] === 'BEGIN';
    scanTail = input.slice(-100);
  }
  function drop() {
    if (!discarded) {
      updatePem(pending);
      writeFn(REDACTED);
      pending = ''; size = 0; discarded = true;
    }
  }
  function line(ending) {
    if (discarded) {
      if (ending) writeFn(ending);
    } else {
      let visible = '', offset = 0;
      for (const match of pending.matchAll(PEM_MARKERS)) {
        if (!inPem) visible += pending.slice(offset, match.index);
        if (match[1] === 'BEGIN') { if (!inPem) visible += REDACTED; inPem = true; }
        else inPem = false;
        offset = match.index + match[0].length;
      }
      if (!inPem) visible += pending.slice(offset);
      if (visible || ending) writeFn(redactText(maskContainers(visible, container)) + ending);
    }
    pending = ''; scanTail = ''; size = 0; discarded = false;
  }
  function accept(text) {
    let start = 0;
    while (start < text.length) {
      const newline = text.indexOf('\n', start);
      const part = text.slice(start, newline < 0 ? undefined : newline);
      if (!discarded && size + Buffer.byteLength(part) > maxLineBytes) drop();
      if (discarded) updatePem(part);
      else { pending += part; size += Buffer.byteLength(part); }
      if (newline < 0) break;
      line('\n');
      start = newline + 1;
    }
  }
  return {
    write(chunk) {
      clearTimeout(timer);
      accept(decoder.write(Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk))));
      // Never publish an unfinished prefix on a timeout or length boundary.
      // Its continuation might make it a credential, header or bearer value.
      if (!discarded && size && flushMs > 0) { timer = setTimeout(drop, flushMs); timer.unref?.(); }
    },
    flush() {
      clearTimeout(timer);
      accept(decoder.end());
      if (pending || discarded) line('');
    },
  };
}
