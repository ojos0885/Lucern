import type {MessageRequestSnapshot} from "@/features/chat/ChatStateAdapter";
import type {StreamEvent} from "@/features/chat/model/protocol";
import {extractMessageSegments} from "@/components/chat/home/AskUserOptions";
import {parseModelThinkingSegments} from "@/lib/think-segments";
export function videoTaskKind(message?: { content?: string; requestSnapshot?: MessageRequestSnapshot } | null) {
  const snapshot = message?.requestSnapshot;
  const kind = snapshot?.config?.video_study_task;
  if (kind === "points" || kind === "article") return kind;
  const body = (message?.content ?? "").trim();
  if (!body.includes("read_material")) return null;
  if (/^(?:请基于当前视频的字幕提取学习要点。|Extract learning points from this video's transcript\.)/.test(body)) return "points";
  if (/^(?:请把当前视频的字幕整理成一篇可继续修改的学习文章。|Turn this video's transcript into a learning article that we can revise\.)/.test(body)) return "article";
  return null;
}

const AUTO_READING_PROMPT_PATTERNS = [
  /^(?:Explain this passage|解释一下这段|请结合上下文解释我选中的这段内容)$/,
  /^(?:Translate this passage into .+|把这段翻译成.+)$/,
  /^(?:Guide me through this passage step by step, without giving the answer away|一步步引导我读懂这段，先别直接告诉我答案)$/,
  /^(?:请结合第 \d+ 页的框选截图，详细讲解|Please explain the selected region on page \d+)/,
];

/**
 * True when a reading-pane user turn was dispatched automatically by clicking a
 * 1-click selection/snip/quiz action (rather than manually typed by the learner).
 * We hide its synthetic user chat bubble so it never blocks the reading thread.
 */
export function isAutoReadingActionMessage(
  message?: { content?: string; requestSnapshot?: MessageRequestSnapshot } | null,
): boolean {
  if (!message) return false;
  if (message.requestSnapshot?.config?.auto_reading_action === true) return true;
  const body = (message.content ?? "").trim();
  if (!body) return false;
  return AUTO_READING_PROMPT_PATTERNS.some((re) => re.test(body));
}

export function videoAnswerContent(content: string, events: StreamEvent[]) {
  const segments = extractMessageSegments(events, content);
  let start = segments.length;
  while (start > 0 && segments[start - 1].kind === "text") start--;
  const prose = segments.length ? segments.slice(start).flatMap(row => row.kind === "text" ? [row.text] : []).join("\n\n") : content;
  return parseModelThinkingSegments(prose).flatMap(row => row.kind === "text" ? [row.content] : []).join("");
}


