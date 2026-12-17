/**
 * Mathpix-style LaTeX formatting and local backend OCR recognition with
 * graceful offline/unconfigured-model degradation.
 */

import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

export const LATEX_DELIMITER_MODES = Object.freeze([
  'inline-dollar',
  'block-dollar',
  'inline-paren',
  'block-bracket',
]);

/**
 * Strip markdown fences and outer LaTeX math delimiters to obtain clean core LaTeX.
 */
export function extractCoreLatex(rawText) {
  if (typeof rawText !== 'string') return '';
  let text = rawText.trim();
  if (!text) return '';

  // Strip fenced ```latex ... ``` or ```tex ... ``` or ``` ... ``` wrapper
  const fenceMatch = text.match(/^```(?:latex|tex|math)?\s*\r?\n([\s\S]*?)\r?\n?```$/i);
  if (fenceMatch) {
    text = fenceMatch[1].trim();
  }

  // Strip matching outer delimiters iteratively (at most twice to handle wrapped output)
  for (let i = 0; i < 2; i += 1) {
    if (text.startsWith('$$') && text.endsWith('$$') && text.length > 4) {
      text = text.slice(2, -2).trim();
    } else if (text.startsWith('\\[') && text.endsWith('\\]') && text.length > 4) {
      text = text.slice(2, -2).trim();
    } else if (text.startsWith('\\(') && text.endsWith('\\)') && text.length > 4) {
      text = text.slice(2, -2).trim();
    } else if (text.startsWith('$') && text.endsWith('$') && !text.startsWith('$$') && text.length > 2) {
      // Only strip single $...$ if there are no unescaped interior $ delimiters
      const inner = text.slice(1, -1);
      if (!/(?<!\\)\$/.test(inner)) {
        text = inner.trim();
      } else {
        break;
      }
    } else {
      break;
    }
  }
  return text;
}

/**
 * Format core LaTeX string using one of the 4 Mathpix-style delimiter modes:
 * - 'inline-dollar': `$...$`
 * - 'block-dollar': `$$...$$`
 * - 'inline-paren': `\(...\)`
 * - 'block-bracket': `\[...\]`
 */
export function formatLatexWithDelimiter(rawLatex, mode = 'inline-dollar') {
  const core = extractCoreLatex(rawLatex);
  if (!core) return '';
  const multiline = core.includes('\n');
  switch (mode) {
    case 'block-dollar':
      return multiline ? `$$\n${core}\n$$` : `$$${core}$$`;
    case 'inline-paren':
      return `\\(${core.replace(/\s*\r?\n\s*/g, ' ')}\\)`;
    case 'block-bracket':
      return multiline ? `\\[\n${core}\n\\]` : `\\[${core}\\]`;
    case 'inline-dollar':
    default:
      return `$${core.replace(/\s*\r?\n\s*/g, ' ')}$`;
  }
}

/**
 * Parse SSE stream text emitted by Lucern's `/api/chat/btw/stream` endpoint.
 */
export function parseBtwSsePayload(sseText) {
  let deltaText = '';
  let donePayload = null;
  let errorPayload = null;

  const blocks = String(sseText || '').split(/\r?\n\r?\n/);
  for (const block of blocks) {
    if (!block.trim()) continue;
    let eventName = 'message';
    const dataLines = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) continue;
    const rawData = dataLines.join('\n');
    let parsed;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      continue;
    }
    if (eventName === 'delta' && typeof parsed?.text === 'string') {
      deltaText += parsed.text;
    } else if (eventName === 'done') {
      donePayload = parsed;
    } else if (eventName === 'error') {
      errorPayload = parsed;
    }
  }

  return {
    deltaText,
    donePayload,
    errorPayload,
  };
}

/**
 * Save captured PNG bytes inside the workspace captures directory (`<runtimeHome>/data/user/captures/`).
 */
export async function saveCapturedScreenshot({ pngBuffer, runtimeHome, now = Date.now() }) {
  if (!pngBuffer || !Buffer.isBuffer(pngBuffer) || pngBuffer.length === 0) {
    throw new Error('Empty capture image buffer');
  }
  if (!runtimeHome || typeof runtimeHome !== 'string') {
    return null;
  }
  const capturesDir = path.join(runtimeHome, 'data', 'user', 'captures');
  await mkdir(capturesDir, { recursive: true });
  const stamp = new Date(now).toISOString().replace(/[:.]/g, '-');
  const filePath = path.join(capturesDir, `snip-${stamp}.png`);
  await writeFile(filePath, pngBuffer);
  return filePath;
}

/**
 * Attempt OCR / LaTeX recognition via local Lucern backend `/api/chat/btw/stream`.
 * On offline backend, unconfigured LLM, timeout, or non-OK response, degrades gracefully
 * into `offline_fallback` mode and persists the screenshot for direct main-window handoff.
 */
export async function recognizeCapturedImage({
  pngBuffer,
  backendOrigin,
  runtimeHome,
  fetchImpl = globalThis.fetch,
  language = 'zh',
  timeoutMs = 20_000,
  now = Date.now(),
} = {}) {
  const savedPath = await saveCapturedScreenshot({ pngBuffer, runtimeHome, now }).catch(() => null);
  const fallback = (reason, detail = '') => ({
    ok: false,
    mode: 'offline_fallback',
    fallback: true,
    reason,
    detail,
    latex: '',
    coreLatex: '',
    rawText: '',
    savedPath,
  });

  if (!pngBuffer || !Buffer.isBuffer(pngBuffer) || pngBuffer.length === 0) {
    return fallback('empty_image');
  }
  if (!backendOrigin || typeof fetchImpl !== 'function') {
    return fallback('backend_offline');
  }

  const base64Png = pngBuffer.toString('base64');
  // Respect BtwStreamRequest max_length (4_500_000)
  if (base64Png.length > 4_400_000) {
    return fallback('image_too_large');
  }

  const lang = language === 'en' ? 'en' : 'zh';
  const prompt =
    lang === 'zh'
      ? '请准确识别截图中的数学公式或题干，直接输出干净的 LaTeX 代码（不要多余解释）。'
      : 'Accurately transcribe the mathematical formula or problem text in this screenshot into clean LaTeX. Output only the LaTeX without extra commentary.';

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const endpoint = new URL('/api/chat/btw/stream', backendOrigin).href;
    const response = await fetchImpl(endpoint, {
      method: 'POST',
      credentials: 'include',
      redirect: 'error',
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({
        question: prompt,
        image_base64: base64Png,
        image_mime_type: 'image/png',
        language: lang,
      }),
    });

    if (!response || !response.ok) {
      return fallback(response?.status === 401 || response?.status === 403 ? 'auth_required' : 'http_error', `HTTP ${response?.status ?? 0}`);
    }

    const sseBody = await response.text();
    const { deltaText, donePayload, errorPayload } = parseBtwSsePayload(sseBody);
    if (errorPayload) {
      return fallback(errorPayload.code || 'ocr_error', String(errorPayload.message || ''));
    }

    const status = donePayload?.status;
    if (status === 'no_llm_configured') {
      return fallback('no_llm_configured');
    }
    if (status && status !== 'ok') {
      return fallback(String(status));
    }
    // Reject non-vision backend fallbacks (`prebaked_offline` / `fallback`) so generic offline text
    // is never mistaken for real screenshot OCR LaTeX.
    const source = donePayload?.source;
    if (source === 'prebaked_offline' || source === 'fallback') {
      return fallback('no_llm_configured', `source=${source}`);
    }

    const rawText = String(donePayload?.answer || deltaText || '').trim();
    const coreLatex = extractCoreLatex(rawText);
    if (!coreLatex) {
      return fallback('empty_recognition');
    }

    return {
      ok: true,
      mode: 'ocr',
      fallback: false,
      reason: '',
      latex: formatLatexWithDelimiter(coreLatex, 'inline-dollar'),
      coreLatex,
      rawText,
      savedPath,
    };
  } catch (error) {
    const reason = error?.name === 'AbortError' ? 'timeout' : 'backend_offline';
    return fallback(reason, error?.message || '');
  } finally {
    clearTimeout(timer);
  }
}
