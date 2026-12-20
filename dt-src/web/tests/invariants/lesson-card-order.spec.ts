import { describe, expect, it } from "vitest";
import { lessonFrames, lessonPrediction } from "@/features/whiteboard/lib/lessonFrames";
import type { WhiteboardLessonDeck } from "@/features/whiteboard/transport/whiteboard-api";

function makeDeck(): WhiteboardLessonDeck {
  return {
    source_mode: "offline_s2d_a3",
    frames: ["同一种元素能组成几种单质", "看分散质粒径", "沸水制胶体与渗析"].map((title, index) => ({
      frame_id: "f" + (index + 1),
      keypoint_zh: title,
      narration: { duration_ms: 13000 },
      blocks: [
        { kind: "concept_heading", id: "head" + index, title },
        ...(index === 0 ? [{
          kind: "micro_chart", id: "f1_anatomy", chart_type: "formula_anatomy_card", title_zh: "看分散质粒径",
        }] : []),
        { kind: "board_markdown", id: "b" + index, markdown: title },
        { kind: "quick_check_anchor", id: "qc" + index, check_id: "check" + index },
      ],
    })),
  } as unknown as WhiteboardLessonDeck;
}

describe("offline whiteboard topic cards", () => {
  it("follows the matching explanation without moving the narration or check", () => {
    const deck = makeDeck();
    const before = JSON.stringify(deck);
    const shown = lessonFrames(deck);
    expect(shown[0].blocks.map((b) => b.id)).toEqual(["head0", "b0", "qc0"]);
    expect(shown[1].blocks.map((b) => b.id)).toEqual(["head1", "b1", "f1_anatomy", "qc1"]);
    expect(shown.map((frame) => frame.frame_id)).toEqual(["f1", "f2", "f3"]);
    expect(shown[1].narration).toBe(deck.frames[1].narration);
    expect(shown[2]).toBe(deck.frames[2]);
    expect(JSON.stringify(deck)).toBe(before);
    expect(lessonFrames({ ...deck, frames: shown })).toBe(shown);
  });

  it("does not guess when headings repeat, or move unrelated live visuals", () => {
    const deck = makeDeck();
    deck.frames[2].keypoint_zh = "看分散质粒径";
    expect(lessonFrames(deck)).toBe(deck.frames);
    const live = { ...makeDeck(), source_mode: "cloud_llm_stream" as const };
    expect(lessonFrames(live)[1].blocks.some((b) => b.id === "f1_anatomy")).toBe(true);
    live.frames[1].keypoint_zh = "溶液";
    live.frames[1].blocks = live.frames[1].blocks.filter((b) => b.kind !== "concept_heading");
    expect(lessonFrames(live)).toBe(live.frames);
  });

  it("only invites a prediction grounded in the current narration", () => {
    const frame = makeDeck().frames[0];
    frame.lesson_phase = "p1_hook";
    frame.narration.spoken_narration_zh = "气液两态能说明有两种物质吗？这两种状态下都是氧分子。";
    expect(lessonPrediction(frame)).toEqual({
      question: "气液两态能说明有两种物质吗？", reason: "这两种状态下都是氧分子。",
    });
    frame.narration.spoken_narration_zh = "只介绍了一条性质。";
    expect(lessonPrediction(frame)).toBeNull();
    frame.narration.spoken_narration_zh = "Two phases? Same molecule.";
    frame.lesson_phase = "p2_build";
    expect(lessonPrediction(frame)).toBeNull();
  });
});
