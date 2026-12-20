import type {
  WhiteboardLessonDeck,
  WhiteboardLessonFrame,
} from "../transport/whiteboard-api";

/**
 * The offline format and earlier AI upgrades put a whole-topic card on frame one.
 * When its title identifies a unique later explanation, display it there.
 * Keep the original deck, block ids, narration cues, checks and resume keys.
 */
export function lessonFrames(deck: WhiteboardLessonDeck | null): WhiteboardLessonFrame[] {
  const frames = deck?.frames ?? [];
  if (!deck || deck.source_mode === "offline_compiled" || frames.length < 2) return frames;
  const cards = frames[0].blocks.filter(
    (block) => block.kind === "micro_chart" && block.chart_type === "formula_anatomy_card",
  );
  const card = cards[0];
  if (cards.length !== 1 || card?.kind !== "micro_chart") return frames;
  const title = card.title_zh.trim();
  if (!title) return frames;
  const matches = frames.filter((frame) =>
    frame.keypoint_zh.trim() === title ||
    frame.blocks.some((block) => block.kind === "concept_heading" && block.title.trim() === title),
  );
  const target = matches[0];
  if (matches.length !== 1 || target === frames[0] ||
      target.blocks.some((block) => block.kind === "micro_chart" && block.chart_type === "formula_anatomy_card")) {
    return frames;
  }
  return frames.map((frame, index) => {
    if (index === 0) {
      return { ...frame, blocks: frame.blocks.filter((block) => block !== card) };
    }
    if (frame !== target) return frame;
    const blocks = [...frame.blocks];
    const afterText = blocks.findIndex((block) =>
      block.kind !== "board_markdown" && block.kind !== "concept_heading",
    );
    blocks.splice(afterText < 0 ? blocks.length : afterText, 0, card);
    return { ...frame, blocks };
  });
}

/** Only use an actual question from this frame, never an unrelated subject preset. */
export function lessonPrediction(frame: WhiteboardLessonFrame) {
  if (frame.lesson_phase !== "p1_hook" || frame.quick_check) return null;
  const text = frame.narration?.spoken_narration_zh?.trim() ?? "";
  const end = text.search(/[?？]/u);
  if (end < 4 || end > 150) return null;
  const question = text.slice(0, end + 1);
  const reason = text.slice(end + 1).trim();
  if (!reason || reason.length > 260 || /^[?？]/u.test(reason)) return null;
  return { question, reason };
}
