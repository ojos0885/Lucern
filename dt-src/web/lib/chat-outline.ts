/**
 * Turn-navigator model — "where did I ask that?" for long transcripts.
 *
 * A chat outline is one entry per *user* turn on the currently-visible
 * branch, carrying just enough to render a rail tick plus its hover
 * preview: the question text, the opening of the reply it produced, and
 * a relative weight used to size the tick.
 *
 * Everything here is pure so the navigator's behaviour is testable
 * without a DOM: the only coupling to the rendered transcript is
 * ``turnAnchorKey``, which both this module and ``UserMessage`` use to
 * agree on a stable ``data-turn-key`` per bubble.
 */

import type { MessageItem } from "@/features/chat/ChatStateAdapter";
import { buildVisiblePath } from "@/lib/message-branches";

/**
 * Backend grounding the user never typed (quiz scoring hand-off). It is
 * filtered from the bubble list in ``UserMessage``, so it must not earn
 * a tick either.
 */
const SYNTHETIC_USER_PREFIX = "[Quiz Performance]";

export interface ChatOutlineEntry {
  /** Matches the ``data-turn-key`` attribute on the rendered bubble. */
  key: string;
  messageId?: number;
  /** Position in the visible path (the ``index`` prop of ``UserMessage``). */
  index: number;
  /** 1-based question number, as counted by the user. */
  ordinal: number;
  /** The question, flattened to a single line. */
  title: string;
  /** Opening of the assistant reply this question produced ("" if none). */
  reply: string;
  capability?: string;
  /** 0..1, question length relative to the longest one in this session. */
  weight: number;
  /**
   * Who spoke. Product chat only ever has the user asking, so this is
   * optional and defaults to ``"user"``. A Partner Group also puts an
   * approved Partner-to-Partner question on the rail, and colours it
   * differently so the rhythm of the discussion — where you spoke, where
   * they spoke to each other — is readable at a glance.
   */
  tone?: "user" | "peer";
  /** Small label above the hover preview (Group: who asked whom). */
  badge?: string;
  /** First clean Markdown heading extracted from the paired assistant reply, if any. */
  topicHeading?: string;
  /** Count of numbered derivation steps detected in the paired assistant reply. */
  stepCount?: number;
}

export interface BigPictureMilestone {
  key: string;
  ordinal: number;
  label: string;
  preview: string;
  status: "completed" | "current" | "upcoming";
  stepCount: number;
}

export interface BigPictureOutline {
  goalTitle: string;
  total: number;
  activeOrdinal: number;
  progressPercent: number;
  milestones: BigPictureMilestone[];
}

const OUTLINE_THINK_RE = /<think>[\s\S]*?(?:<\/think>|$)/gi;
const OUTLINE_INTERNAL_KC_RE =
  /\b(?:j|h|u)_(?:math|phys|chem|bio|calc|linalg|prob)\.u\d+(?:\.[a-z0-9_]+)+\b/gi;
const OUTLINE_HEADING_RE = /^\s*#{1,4}\s+(.+)$/m;
const OUTLINE_STEP_LINE_RE =
  /^\s*(?:第\s*[1-9]\d?\s*步|Step\s*[1-9]\d?|[1-9]\d?(?:\.(?!\d)\s+|[、)）]\s*)|[（(][1-9]\d?[)）]|[①②③④⑤⑥])\s*[:：\-—]?\s*\S/i;

export function sanitizeOutlineSurfaceText(raw: string): string {
  if (!raw) return "";
  return raw
    .replace(OUTLINE_THINK_RE, " ")
    .replace(OUTLINE_INTERNAL_KC_RE, " ");
}

/**
 * Stable DOM key for a message bubble. Persisted rows key off their
 * server id; an optimistic (negative-id) or id-less row falls back to
 * its position, which is stable for as long as it is on screen.
 */
export function turnAnchorKey(
  message: Pick<MessageItem, "id">,
  index: number,
): string {
  return message.id != null ? `m${message.id}` : `i${index}`;
}

function looksLikeCurrencySpanForSlice(inner: string): boolean {
  const trimmed = inner.trim();
  if (!/^\d/.test(trimmed)) return false;
  if (/[\\^_{}=<>|()[\]±×÷·+\-*/]/.test(trimmed)) return false;
  return /\s/.test(trimmed) || /[\u4e00-\u9fff]/.test(trimmed);
}

/**
 * Slice `text` to at most `maxLen` characters without bisecting an active
 * `$...$` or `$$...$$` math delimiter. Extends up to 24 chars to include the
 * closing delimiter when possible; otherwise backs off before the opening `$`.
 */
export function safeMathSlice(text: string, maxLen: number): string {
  if (!text || maxLen <= 0) return "";
  if (text.length <= maxLen) return text;

  let i = 0;
  while (i < text.length && i < maxLen) {
    const ch = text[i];
    if (ch === "`") {
      let tickLen = 1;
      while (text[i + tickLen] === "`") tickLen += 1;
      const closeNeedle = "`".repeat(tickLen);
      const closeIdx = text.indexOf(closeNeedle, i + tickLen);
      if (closeIdx !== -1) {
        i = closeIdx + tickLen;
        continue;
      }
      i += tickLen;
      continue;
    }

    if (ch === "\\") {
      i += 2;
      continue;
    }

    if (ch === "$" && text[i + 1] === "$") {
      let closeIdx = -1;
      for (let j = i + 2; j < text.length - 1; j += 1) {
        if (text[j] === "\\") {
          j += 1;
          continue;
        }
        if (text[j] === "$" && text[j + 1] === "$") {
          closeIdx = j;
          break;
        }
      }
      if (closeIdx === -1) {
        return text.slice(0, i).trimEnd();
      }
      const end = closeIdx + 2;
      if (end > maxLen) {
        return end - maxLen <= 24 ? text.slice(0, end) : text.slice(0, i).trimEnd();
      }
      i = end;
      continue;
    }

    if (ch === "$") {
      const lineEnd = text.indexOf("\n", i + 1);
      const limit = lineEnd === -1 ? text.length : lineEnd;
      let closeIdx = -1;
      for (let j = i + 1; j < limit; j += 1) {
        if (text[j] === "\\") {
          j += 1;
          continue;
        }
        if (text[j] === "$") {
          closeIdx = j;
          break;
        }
      }
      if (closeIdx === -1) {
        i += 1;
        continue;
      }
      const inner = text.slice(i + 1, closeIdx);
      const trimmed = inner.trim();
      const nextChar = text[closeIdx + 1] ?? "";
      const currencyAfterDigit =
        /\d/.test(nextChar) && !/\\[a-zA-Z]+|[\^_]/.test(trimmed);
      if (!trimmed || currencyAfterDigit || looksLikeCurrencySpanForSlice(inner)) {
        i += 1;
        continue;
      }
      const end = closeIdx + 1;
      if (end > maxLen) {
        return end - maxLen <= 24 ? text.slice(0, end) : text.slice(0, i).trimEnd();
      }
      i = end;
      continue;
    }

    i += 1;
  }

  return text.slice(0, maxLen);
}

/**
 * Flatten markdown to a single line of readable prose.
 *
 * This is a preview, not a renderer: fenced code, images, tables and
 * link targets carry no signal at 12 px in a 300 px card, so they are
 * dropped rather than escaped. Order matters — block constructs are
 * removed before inline ones so their markers don't survive as debris.
 */
export function plainTextPreview(markdown: string, maxLength = 160): string {
  if (!markdown) return "";
  let text = sanitizeOutlineSurfaceText(markdown);
  // Block level.
  text = text.replace(/```[\s\S]*?(?:```|$)/g, " ");
  text = text.replace(/~~~[\s\S]*?(?:~~~|$)/g, " ");
  text = text.replace(/^\s{0,3}(?:[-*_]\s*){3,}$/gm, " ");
  text = text.replace(/^\s{0,3}>+\s?/gm, "");
  text = text.replace(/^\s{0,3}#{1,6}\s+/gm, "");
  text = text.replace(/^\s{0,3}(?:[-*+]|\d+[.)])\s+/gm, "");
  // Inline.
  text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, " ");
  text = text.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
  text = text.replace(/<[^>\n]{1,120}>/g, " ");
  text = text.replace(/`([^`]*)`/g, "$1");
  text = text.replace(/(\*\*|__|~~)(.*?)\1/g, "$2");
  text = text.replace(/(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])/g, "$1");
  // Artifact / citation annotations the renderer consumes invisibly.
  text = text.replace(/\[\^[^\]]*\]/g, " ");
  text = text.replace(/\{\{[^}]*\}\}/g, " ");
  text = text.replace(/\s+/g, " ").trim();
  if (text.length <= maxLength) return text;
  const sliced = safeMathSlice(text, maxLength).trimEnd();
  return `${sliced || text.slice(0, maxLength).trimEnd()}…`;
}

/**
 * One entry per user turn on the visible branch, in reading order.
 *
 * The walk mirrors ``ChatMessageList``: it runs over the same
 * ``buildVisiblePath`` result, so switching an edit branch reshapes the
 * rail exactly the way it reshapes the transcript, and indices line up
 * with the ``index`` prop each bubble receives.
 */
export function buildChatOutline(
  messages: MessageItem[],
  selectedBranches?: Record<string, number>,
): ChatOutlineEntry[] {
  const { messages: visible } = buildVisiblePath(messages, selectedBranches);
  const entries: ChatOutlineEntry[] = [];

  for (let index = 0; index < visible.length; index += 1) {
    const msg = visible[index];
    if (msg.role !== "user") continue;
    if (msg.content.startsWith(SYNTHETIC_USER_PREFIX)) continue;
    const title = plainTextPreview(msg.content, 160);
    if (!title) continue;

    // The reply is the first assistant row before the next question.
    // Deep Research splits one question across two assistant turns and
    // the planning turn can be content-free, hence the scan.
    let reply = "";
    let topicHeading: string | undefined;
    let stepCount = 0;
    for (let j = index + 1; j < visible.length; j += 1) {
      const next = visible[j];
      if (next.role === "user") break;
      if (next.role !== "assistant") continue;
      const preview = plainTextPreview(next.content, 160);
      if (preview) {
        reply = preview;
        const cleanReply = sanitizeOutlineSurfaceText(next.content).replace(
          /```[\s\S]*?(?:```|$)/g,
          "\n",
        );
        const headingMatch = cleanReply.match(OUTLINE_HEADING_RE);
        if (headingMatch?.[1]) {
          const cleanHeading = plainTextPreview(headingMatch[1], 64);
          if (cleanHeading.length >= 2) {
            topicHeading = cleanHeading;
          }
        }
        for (const line of cleanReply.split(/\r?\n/)) {
          if (OUTLINE_STEP_LINE_RE.test(line)) {
            stepCount += 1;
          }
        }
        break;
      }
    }

    entries.push({
      key: turnAnchorKey(msg, index),
      messageId: msg.id,
      index,
      ordinal: entries.length + 1,
      title,
      reply,
      capability: msg.capability,
      weight: 0,
      ...(topicHeading ? { topicHeading } : {}),
      ...(stepCount > 0 ? { stepCount } : {}),
    });
  }

  // Weight is relative *within the session* so the rail reads as a
  // fingerprint of this conversation rather than of some absolute scale.
  // Square-root compression keeps one long paste from flattening every
  // other tick to the minimum.
  const longest = entries.reduce((max, e) => Math.max(max, e.title.length), 0);
  if (longest > 0) {
    for (const entry of entries) {
      entry.weight = Math.sqrt(entry.title.length / longest);
    }
  }
  return entries;
}

/**
 * Dynamic "The big picture" goal & milestone summary derived from visible chat turns.
 */
export function buildBigPictureOutline(
  entries: readonly ChatOutlineEntry[],
  activeKey: string | null,
): BigPictureOutline {
  const total = entries.length;
  if (total === 0) {
    return {
      goalTitle: "",
      total: 0,
      activeOrdinal: 0,
      progressPercent: 0,
      milestones: [],
    };
  }

  const foundIdx = activeKey
    ? entries.findIndex((entry) => entry.key === activeKey)
    : -1;
  const activeIdx = foundIdx >= 0 ? foundIdx : total - 1;
  const activeOrdinal = entries[activeIdx]?.ordinal ?? total;

  const first = entries[0];
  const rawGoal = (first.topicHeading || first.title || "").trim();
  const goalTitle =
    rawGoal.length > 68 ? `${safeMathSlice(rawGoal, 68).trimEnd()}…` : rawGoal;

  const milestones: BigPictureMilestone[] = entries.map((entry, idx) => {
    const rawLabel = (entry.topicHeading || entry.title || "").trim();
    const label =
      rawLabel.length > 52 ? `${safeMathSlice(rawLabel, 52).trimEnd()}…` : rawLabel;
    const status: BigPictureMilestone["status"] =
      idx < activeIdx
        ? "completed"
        : idx === activeIdx
          ? "current"
          : "upcoming";
    return {
      key: entry.key,
      ordinal: entry.ordinal,
      label,
      preview: entry.reply || entry.title,
      status,
      stepCount: entry.stepCount ?? 0,
    };
  });

  return {
    goalTitle,
    total,
    activeOrdinal,
    progressPercent: Math.round(((activeIdx + 1) / total) * 100),
    milestones,
  };
}

/**
 * Scroll a transcript to the user bubble represented by an outline entry.
 * Workspace shells own the auto-scroll pin, but the DOM lookup, offset, and
 * optional arrival flash must stay identical wherever the outline appears.
 */
export function scrollToChatTurn(
  container: HTMLElement | null,
  key: string,
  options: { topOffset?: number; flash?: boolean } = {},
): boolean {
  const target = container?.querySelector<HTMLElement>(
    `[data-turn-key="${key}"]`,
  );
  if (!container || !target) return false;

  const offset =
    target.getBoundingClientRect().top - container.getBoundingClientRect().top;
  container.scrollTo({
    top: container.scrollTop + offset - (options.topOffset ?? 0),
    behavior: "smooth",
  });

  if (options.flash) {
    const bubble =
      target.querySelector<HTMLElement>("[data-turn-bubble]") ?? target;
    bubble.classList.remove("turn-flash");
    // Force a reflow so choosing the same entry twice replays the animation.
    void bubble.offsetWidth;
    bubble.classList.add("turn-flash");
    window.setTimeout(() => bubble.classList.remove("turn-flash"), 1300);
  }
  return true;
}
