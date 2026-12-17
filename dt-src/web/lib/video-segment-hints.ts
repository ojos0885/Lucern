/**
 * Video timestamp section_id parsing (`ts:125`), inline `mm:ss` mention parsing,
 * STT gibberish suppression, and non-interruptive high-density segment hints.
 */

import { timeFromSourceHref } from "./reading-media-time";

export interface TimedTranscriptLike {
  locator: number;
  text: string;
  sourceHref: string;
  loaded?: boolean;
}

const TS_SECTION_RE = /^ts:(\d+(?:\.\d+)?)$/i;
const INLINE_CLOCK_RE = /\b(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)\b/g;

const CONTROL_CHARS_RE = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]+/;
const REPEAT_CHAR_RUN_RE = /(.)\1{5,}/;
const REPEAT_PHRASE_RE = /(\S{2,16})(?:\s*[,，。!！?？、]?\s*\1){2,}/i;
const STT_BOILERPLATE_RE =
  /^(?:请不吝点赞(?:[\s,，、。!！]*(?:订阅|转发|打赏|支持|收藏|评论|投币|关注))*|(?:一键三连|点赞|订阅|转发|投币|收藏|关注)(?:[\s,，、。!！]*(?:点赞|订阅|转发|投币|收藏|关注|打赏)){1,}|谢谢观看|感谢观看|感谢收看|欢迎订阅|感谢大家观看|我们下期再见|字幕由.*提供|中文字幕|优优独播剧场|请订阅我的频道|thanks?\s+for\s+watching[.!]*|subscribe\s+to\s+(?:our|my)\s+channel[.!]*|subtitles?\s+by\s+amara\.org|mbc\s*뉴스.*)\s*$/i;
const HIGH_DENSITY_MARKERS_RE =
  /(?:定理|引理|推论|证明|推导|公式|定义|边界|条件|核心|结论|例题|重点|注意|易错|总结|归纳|\btheorem\b|\blemma\b|\bcorollary\b|\bproof\b|\bdefinition\b|\bformula\b|\bkey\s+(?:idea|point)\b|\bexample\b|\bwarning\b)/gi;
const MATH_SIGNAL_RE = /[=≈≠≤≥∑∫∂∇√λθπΔαβγ∞→⇒⇔]|\$[^$]+\$|\\[a-zA-Z]+/g;

/** Parse `"ts:125"` -> `125` (non-negative whole seconds), or `null` when not a timestamp section_id. */
export function parseVideoTimestampSectionId(
  sectionId: string | null | undefined,
): number | null {
  if (typeof sectionId !== "string") return null;
  const match = TS_SECTION_RE.exec(sectionId.trim());
  if (!match) return null;
  const seconds = Number(match[1]);
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  return Math.floor(seconds);
}

/** Format seconds into `mm:ss` (or `h:mm:ss` when >= 1 hour). */
export function formatVideoClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0));
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = safe % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export interface ClockMention {
  label: string;
  seconds: number;
}

/** Extract deduplicated `mm:ss` / `hh:mm:ss` timestamps mentioned in an explanation string. */
export function extractClockMentions(text: string | null | undefined): ClockMention[] {
  if (!text) return [];
  INLINE_CLOCK_RE.lastIndex = 0;
  const seen = new Set<number>();
  const out: ClockMention[] = [];
  let match: RegExpExecArray | null;
  while ((match = INLINE_CLOCK_RE.exec(text)) !== null) {
    const hours = match[1] ? Number.parseInt(match[1], 10) : 0;
    const mins = Number.parseInt(match[2], 10);
    const secs = Number.parseInt(match[3], 10);
    const total = hours * 3600 + mins * 60 + secs;
    if (!Number.isFinite(total) || seen.has(total)) continue;
    seen.add(total);
    out.push({ label: formatVideoClock(total), seconds: total });
  }
  return out;
}

/** Augment a reading/watching href with `at=<sec>&videoStart=<sec>` for video timestamp jump. */
export function buildVideoTimestampJumpHref(
  baseHref: string | null | undefined,
  materialId: string | null | undefined,
  timestampSeconds: number,
): string {
  const sec = Math.max(0, Math.floor(timestampSeconds));
  const cleanBase = (baseHref || "").trim();
  if (cleanBase) {
    const [pathAndQuery, hash] = cleanBase.split("#", 2);
    const [pathname, queryStr] = pathAndQuery.split("?", 2);
    const params = new URLSearchParams(queryStr || "");
    params.set("at", String(sec));
    params.set("videoStart", String(sec));
    const rebuilt = `${pathname}?${params.toString()}`;
    return hash ? `${rebuilt}#${hash}` : rebuilt;
  }
  const mid = (materialId || "").trim();
  if (!mid) return "";
  const params = new URLSearchParams({
    material: mid,
    at: String(sec),
    videoStart: String(sec),
  });
  return `/learning/watching?${params.toString()}`;
}

/** Mirror backend Whisper/STT hallucination & gibberish leak detector. */
export function isSttGibberish(text: string | null | undefined): boolean {
  if (typeof text !== "string") return true;
  const raw = text.trim();
  if (!raw) return true;
  if (raw.includes("\ufffd") || CONTROL_CHARS_RE.test(raw)) return true;
  const cleaned = raw.replace(/\s+/g, " ").trim();
  if (STT_BOILERPLATE_RE.test(cleaned)) return true;
  if (REPEAT_CHAR_RUN_RE.test(cleaned)) return true;
  if (REPEAT_PHRASE_RE.test(cleaned)) return true;
  const nonSpace = cleaned.replace(/\s+/g, "");
  const semantic = cleaned.match(/[A-Za-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]/g) ?? [];
  if (nonSpace.length >= 4 && semantic.length / nonSpace.length < 0.35) {
    return true;
  }
  const tokens = cleaned.toLowerCase().match(/[a-z0-9]+|[\u4e00-\u9fff]/g) ?? [];
  if (tokens.length >= 6) {
    const counts = new Map<string, number>();
    let maxCount = 0;
    for (const tok of tokens) {
      const next = (counts.get(tok) ?? 0) + 1;
      counts.set(tok, next);
      if (next > maxCount) maxCount = next;
    }
    if (maxCount / tokens.length >= 0.72) return true;
  }
  return false;
}

export function sanitizeSttText(text: string | null | undefined): string {
  if (typeof text !== "string") return "";
  if (isSttGibberish(text)) return "";
  const cleaned = text.replace(CONTROL_CHARS_RE, "").replace(/\s+/g, " ").trim();
  return !cleaned || isSttGibberish(cleaned) ? "" : cleaned;
}

export interface HighDensitySegmentHint {
  locator: number;
  timestampSeconds: number;
  timeLabel: string;
  label: string;
  reason: "formula" | "concept";
}

export function detectVideoHighDensityHints(
  transcript: readonly TimedTranscriptLike[],
  maxHints = 4,
  minGapSeconds = 45,
): HighDensitySegmentHint[] {
  const scored: Array<HighDensitySegmentHint & { score: number }> = [];
  // Keep scanning O(1) even on 20,000-cue lecture transcripts (<2ms budget).
  const step = transcript.length > 240 ? Math.ceil(transcript.length / 240) : 1;
  for (let i = 0; i < transcript.length; i += step) {
    const row = transcript[i];
    if (row.loaded === false) continue;
    const clean = sanitizeSttText(row.text);
    if (!clean || clean.length < 8) continue;
    const ts = timeFromSourceHref(row.sourceHref) ?? 0;
    let score = 0;
    const markerHits = clean.match(HIGH_DENSITY_MARKERS_RE) ?? [];
    if (markerHits.length) score += 3 + Math.min(2, 0.8 * markerHits.length);
    const mathHits = clean.match(MATH_SIGNAL_RE) ?? [];
    if (mathHits.length) score += 2.2 + Math.min(2, 0.6 * mathHits.length);
    const uniqueTokens = new Set(clean.toLowerCase().match(/[a-z]{3,}|[\u4e00-\u9fff]{2,}/g) ?? []);
    if (uniqueTokens.size >= 5) score += Math.min(2, uniqueTokens.size * 0.22);
    if (score >= 3) {
      scored.push({
        locator: row.locator,
        timestampSeconds: ts,
        timeLabel: formatVideoClock(ts),
        label: clean.slice(0, 44),
        reason: mathHits.length > 0 ? "formula" : "concept",
        score,
      });
    }
  }
  scored.sort((a, b) => b.score - a.score || a.timestampSeconds - b.timestampSeconds);
  const picked: HighDensitySegmentHint[] = [];
  for (const item of scored) {
    if (picked.some((p) => Math.abs(p.timestampSeconds - item.timestampSeconds) < minGapSeconds)) {
      continue;
    }
    picked.push({
      locator: item.locator,
      timestampSeconds: item.timestampSeconds,
      timeLabel: item.timeLabel,
      label: item.label,
      reason: item.reason,
    });
    if (picked.length >= maxHints) break;
  }
  picked.sort((a, b) => a.timestampSeconds - b.timestampSeconds);
  return picked;
}
