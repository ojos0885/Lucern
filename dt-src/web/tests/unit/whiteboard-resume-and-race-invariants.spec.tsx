import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { WhiteboardLectureStage } from "@/features/whiteboard/components/WhiteboardLectureStage";
import type {
  QuickCheckGradeResponse,
  WhiteboardLessonDeck,
} from "@/features/whiteboard/transport/whiteboard-api";

const api = vi.hoisted(() => ({
  fetch: vi.fn(),
  grade: vi.fn(),
  highlights: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/lib/notifications", () => ({ notify: api.notify }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/mastery",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));
vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));
vi.mock("@/features/whiteboard/transport/whiteboard-api", async (orig) => ({
  ...(await orig<typeof import("@/features/whiteboard/transport/whiteboard-api")>()),
  fetchWhiteboardLessonDeck: api.fetch,
  gradeWhiteboardQuickCheck: api.grade,
  listWhiteboardHighlights: api.highlights,
  fetchCoreMemoryCard: vi.fn().mockResolvedValue(null),
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((ok, fail) => {
    resolve = ok;
    reject = fail;
  });
  return { promise, resolve, reject };
}

function lesson(kp = "A", ai = false, checks = true): WhiteboardLessonDeck {
  const phases = ["p1_hook", "p2_build", "p2_build", "p3_l0_demo"] as const;
  const id = kp + (ai ? "-ai" : "-base");
  return {
    schema_version: 1,
    path_id: "path",
    kp_id: kp,
    deck_id: id,
    source_mode: ai ? "cloud_llm_stream" : "offline_compiled",
    total_frames: 4,
    estimated_minutes: 1,
    familiar_progress: 0.1,
    frames: phases.map((phase, i) => ({
      frame_id: "f" + i,
      frame_index: i + 1,
      keypoint_zh: id + i,
      lesson_phase: phase,
      blocks: [{ kind: "board_markdown", id: "b" + i, markdown: "board" + i, tone: "neutral" }],
      narration: {
        spoken_narration_zh: "speak" + i, duration_ms: 2000, captions: [],
        tts_fallback_mode: "silent_timer",
      },
      quick_check: checks ? {
        check_id: "c" + i, kc_id: kp, question_zh: "question" + i,
        expected_answer_canonical: "0", accepted_variants: [],
        anchor_frame_id: "f" + i, anchor_block_id: "b" + i,
      } : null,
    })),
  };
}

function result(kp: string, idx = 0, familiar = 0.95): QuickCheckGradeResponse {
  return {
    check_id: "c" + idx, kp_id: kp, verdict: "correct", tier_hit: "tier1_sympy",
    latency_ms: 1, feedback_zh: kp + "-feedback" + idx, familiar_progress: familiar,
    mutates_verified_mastered: false, mutates_fsrs: false,
  };
}

const progress = vi.fn();
function stage(kp = "A", workspace = "workspace") {
  return (
    <WhiteboardLectureStage
      pathId="path"
      kpId={kp}
      workspaceId={workspace}
      onFamiliarProgressChange={progress}
    />
  );
}
const title = () => screen.getByTestId("wb-top-frame-title").textContent;
const input = () => screen.getByTestId("wb-quick-check-input") as HTMLInputElement;
const submit = () => screen.getByTestId("wb-quick-check-submit-btn") as HTMLButtonElement;
const upgrade = () => screen.getByTestId("wb-upgrade-ai-btn") as HTMLButtonElement;
const feedback = () => screen.queryByTestId("wb-quick-check-feedback")?.textContent;
const next = () => fireEvent.click(screen.getByTestId("wb-subtitle-next-frame-btn"));
const prev = () => fireEvent.click(screen.getByTestId("wb-subtitle-prev-frame-btn"));
const ready = () => screen.findByTestId("whiteboard-lecture-stage");
function answer(value: string) {
  fireEvent.change(input(), { target: { value } });
  fireEvent.click(submit());
}

beforeAll(() => { initI18n("zh"); });
beforeEach(() => {
  window.localStorage.clear();
  vi.clearAllMocks();
  api.fetch.mockReset().mockImplementation(async (_path, kp, options) => lesson(kp, options.aiLive));
  api.highlights.mockReset().mockResolvedValue([]);
  api.grade.mockReset().mockResolvedValue(result("A"));
});
afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("Whiteboard resume and per-frame drafts", () => {
  it("restores a valid checkpoint, caps before comparing and honors a changed server frame", async () => {
    const deck = { ...lesson(), familiar_progress: 0.9, last_frame_id: "f2" };
    api.fetch.mockResolvedValue(deck);
    const first = render(stage());
    await ready();
    expect(title()).toBe("A-base2");
    expect(screen.getByText("90%")).toBeTruthy();
    next();
    expect(title()).toBe("A-base3");
    expect(progress.mock.calls).toEqual([[0.9]]);
    expect(screen.getByText("90%")).toBeTruthy();
    first.unmount();
    const second = render(stage());
    await ready();
    expect(title()).toBe("A-base3");
    second.unmount();
    api.fetch.mockResolvedValue({ ...deck, last_frame_id: "f1" });
    render(stage());
    await ready();
    expect(title()).toBe("A-base1");
    expect(api.grade).not.toHaveBeenCalled();
  });

  it("resumes ordinary no-check browsing only for the same workspace and deck", async () => {
    const deck = lesson("A", false, false);
    api.fetch.mockResolvedValue(deck);
    const first = render(stage());
    await ready();
    next();
    first.unmount();
    const second = render(stage());
    await ready();
    expect(title()).toBe("A-base1");
    second.rerender(stage("A", "other"));
    await ready();
    expect(title()).toBe("A-base0");
    api.fetch.mockResolvedValue({ ...deck, deck_id: "v2", last_frame_id: "expired" });
    second.rerender(stage());
    await ready();
    expect(title()).toBe("A-base0");
    expect(api.grade).not.toHaveBeenCalled();
  });

  it("keeps drafts and receipts in memory and submits the actual deck and question pair", async () => {
    const view = render(stage());
    await ready();
    answer("draft-zero");
    await screen.findByTestId("wb-quick-check-feedback");
    expect(api.grade).toHaveBeenCalledWith("path", expect.objectContaining({
      deck_id: "A-base", kp_id: "A", frame_id: "f0", check_id: "c0", learner_answer: "draft-zero",
    }), "workspace");
    next();
    expect(input().value).toBe("");
    fireEvent.change(input(), { target: { value: "draft-one" } });
    prev();
    expect(input().value).toBe("draft-zero");
    expect(feedback()).toContain("A-feedback0");
    next();
    expect(input().value).toBe("draft-one");
    expect(feedback()).toBeUndefined();
    view.unmount();
    render(stage());
    await ready();
    expect(title()).toBe("A-base1");
    expect(input().value).toBe("");
    expect(JSON.stringify(window.localStorage)).not.toContain("draft-");
  });
});

describe("Whiteboard request identity", () => {
  it.each(["success", "error"])("ignores an obsolete initial load (%s)", async (outcome) => {
    const a = deferred<WhiteboardLessonDeck>();
    api.fetch.mockReturnValueOnce(a.promise);
    const view = render(stage());
    view.rerender(stage("B"));
    await ready();
    await act(async () => {
      if (outcome === "success") a.resolve(lesson());
      else a.reject(new Error("obsolete load"));
    });
    expect(title()).toBe("B-base0");
    expect(progress.mock.calls).toEqual([[0.1]]);
    expect(screen.queryByTestId("wb-stage-error")).toBeNull();
  });

  it.each(["success", "error"])("isolates late AI, highlights and grading across lessons (%s)", async (outcome) => {
    const ai = deferred<WhiteboardLessonDeck>();
    const grade = deferred<QuickCheckGradeResponse>();
    const pins = deferred<{ id: string }[]>();
    api.highlights.mockReturnValueOnce(pins.promise).mockResolvedValue([{ id: "B-1" }]);
    api.grade.mockReturnValueOnce(grade.promise).mockResolvedValue(result("B", 0, 0.8));
    const view = render(stage());
    await ready();
    answer("a");
    api.fetch.mockReturnValueOnce(ai.promise);
    fireEvent.click(upgrade());
    expect(upgrade().disabled).toBe(true);
    view.rerender(stage("B"));
    await ready();
    answer("b");
    await screen.findByTestId("wb-quick-check-feedback");
    await screen.findByTestId("wb-tutor-drawer-badge");
    expect(feedback()).toContain("B-feedback0");
    const calls = progress.mock.calls.length;
    await act(async () => {
      if (outcome === "success") {
        ai.resolve(lesson("A", true));
        grade.resolve(result("A"));
        pins.resolve([{ id: "A-1" }, { id: "A-2" }]);
      } else {
        ai.reject(new Error("obsolete AI"));
        grade.reject(new Error("obsolete grade"));
        pins.reject(new Error("obsolete highlights"));
      }
    });
    expect(title()).toBe("B-base0");
    expect(input().value).toBe("b");
    expect(feedback()).toContain("B-feedback0");
    expect(screen.getByTestId("wb-tutor-drawer-badge").textContent).toBe("1");
    expect(screen.getByText("80%")).toBeTruthy();
    expect(progress).toHaveBeenCalledTimes(calls);
    expect(api.notify).not.toHaveBeenCalled();
    expect(submit().disabled).toBe(false);
    expect(upgrade().disabled).toBe(false);
  });

  it.each(["success", "error"])("does not let a late grade clear a newer busy flag even after a round trip (%s)", async (outcome) => {
    const old = deferred<QuickCheckGradeResponse>();
    const active = deferred<QuickCheckGradeResponse>();
    api.grade.mockReturnValueOnce(old.promise).mockReturnValueOnce(active.promise);
    render(stage());
    await ready();
    answer("old");
    next();
    expect(input().value).toBe("");
    prev();
    expect(input().value).toBe("old");
    expect(submit().disabled).toBe(false);
    answer("new");
    expect(submit().disabled).toBe(true);
    await act(async () => {
      if (outcome === "success") old.resolve(result("A"));
      else old.reject(new Error("late frame"));
    });
    expect(title()).toBe("A-base0");
    expect(feedback()).toBeUndefined();
    expect(submit().disabled).toBe(true);
    expect(screen.getByText("50%")).toBeTruthy();
    await act(async () => active.resolve(result("A", 0, 0.7)));
    expect(submit().disabled).toBe(false);
    expect(screen.getByText("70%")).toBeTruthy();
    expect(feedback()).toContain("A-feedback0");
  });

  it.each(["success", "error"])("keeps the second frame grade and highlights after late first-frame %s", async (outcome) => {
    const firstGrade = deferred<QuickCheckGradeResponse>();
    const firstPins = deferred<{ id: string }[]>();
    api.grade.mockReturnValueOnce(firstGrade.promise).mockResolvedValue(result("A", 1, 0.8));
    api.highlights.mockReturnValueOnce(firstPins.promise).mockResolvedValue([{ id: "new" }]);
    render(stage());
    await ready();
    answer("first");
    next();
    answer("second");
    await screen.findByTestId("wb-quick-check-feedback");
    await screen.findByTestId("wb-tutor-drawer-badge");
    const calls = progress.mock.calls.length;
    await act(async () => {
      if (outcome === "success") {
        firstGrade.resolve(result("A", 0, 1));
        firstPins.resolve([]);
      } else {
        firstGrade.reject(new Error("old grade"));
        firstPins.reject(new Error("old highlights"));
      }
    });
    expect(title()).toBe("A-base1");
    expect(input().value).toBe("second");
    expect(feedback()).toContain("A-feedback1");
    expect(screen.getByText("80%")).toBeTruthy();
    expect(screen.getByTestId("wb-tutor-drawer-badge").textContent).toBe("1");
    expect(progress).toHaveBeenCalledTimes(calls);
    expect(submit().disabled).toBe(false);
  });

  it("invalidates earlier upgrades immediately on navigation and binds the new AI frame", async () => {
    const old = deferred<WhiteboardLessonDeck>();
    const active = deferred<WhiteboardLessonDeck>();
    render(stage());
    await ready();
    api.fetch.mockReturnValueOnce(old.promise).mockReturnValueOnce(active.promise);
    fireEvent.click(upgrade());
    next();
    expect(upgrade().disabled).toBe(false);
    fireEvent.click(upgrade());
    await act(async () => old.resolve(lesson("A", true)));
    expect(title()).toBe("A-base1");
    expect(upgrade().disabled).toBe(true);
    expect(api.notify).not.toHaveBeenCalled();
    await act(async () => active.resolve(lesson("A", true)));
    expect(title()).toBe("A-ai1");
    api.grade.mockResolvedValue(result("A", 1));
    answer("0");
    await screen.findByTestId("wb-quick-check-feedback");
    expect(api.grade).toHaveBeenCalledWith("path", expect.objectContaining({
      deck_id: "A-ai", frame_id: "f1", check_id: "c1", learner_answer: "0",
    }), "workspace");
  });

  it.each(["network", "fallback", "missing", "unordered"])("keeps the original location and draft on %s", async (failure) => {
    render(stage());
    await ready();
    next();
    fireEvent.change(input(), { target: { value: "retain" } });
    const candidate = lesson("A", failure !== "fallback");
    if (failure === "missing") candidate.frames.splice(2, 1);
    if (failure === "unordered") candidate.frames[2].frame_index = 2;
    if (failure === "network") api.fetch.mockRejectedValueOnce(new Error("failed"));
    else api.fetch.mockResolvedValueOnce(candidate);
    fireEvent.click(upgrade());
    await waitFor(() => expect(upgrade().disabled).toBe(false));
    expect(title()).toBe("A-base1");
    expect(input().value).toBe("retain");
    expect(screen.getByText("50%")).toBeTruthy();
    expect(api.notify).toHaveBeenCalledTimes(1);
  });
});
