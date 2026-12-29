import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import CustomLectureHostLazy from "@/features/whiteboard/components/CustomLectureHostLazy";
import { dispatchOpenCustomLecture, questionForChatLecture } from "@/features/whiteboard/model/custom-lecture-events";

const deferred = vi.hoisted(() => ({
  pending: null as Promise<void> | null,
  attempted: vi.fn(),
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (k: string) => k, i18n: { language: "zh" } }),
}));
vi.mock("@/features/whiteboard/components/CustomLectureHostModal", () => ({
  CustomLectureHostModal: ({ open, onClose, request }: {
    open: boolean; onClose: () => void;
    request: { question_text: string };
  }) => {
    if (!open) return null;
    deferred.attempted(request.question_text);
    if (deferred.pending) throw deferred.pending;
    return <div role="dialog">{request.question_text}<button onClick={onClose}>Close</button></div>;
  },
}));

function start(question: string) {
  dispatchOpenCustomLecture({ request: { source_kind: "free_question", question_text: question } });
}

afterEach(() => {
  cleanup();
  deferred.pending = null;
  deferred.attempted.mockClear();
});

it("does not consume the first request during a suspended render", async () => {
  let resume!: () => void;
  deferred.pending = new Promise<void>(resolve => { resume = resolve; });
  render(<StrictMode><CustomLectureHostLazy /></StrictMode>);
  act(() => start("Explain the limit"));
  // The module import and the suspended modal are different boundaries.
  // Wait for the real import before releasing the deliberately pending render.
  await act(async () => { await vi.dynamicImportSettled(); });
  expect(deferred.attempted).toHaveBeenCalledWith("Explain the limit");
  expect(screen.getByRole("status")).toHaveTextContent("whiteboard.customLecture.loading");
  expect(screen.queryByRole("dialog")).toBeNull();
  await act(async () => {
    deferred.pending = null;
    resume();
  });
  expect(await screen.findByRole("dialog")).toHaveTextContent("Explain the limit");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  act(() => start("Differentiate"));
  expect(await screen.findByRole("dialog")).toHaveTextContent("Differentiate");
});

it("accepts a click before the global host mounts and uses the latest question once", async () => {
  start("Previous exercise");
  start("Current exercise");
  const view = render(<CustomLectureHostLazy />);
  await act(async () => { await vi.dynamicImportSettled(); });
  const dialog = await screen.findByRole("dialog");
  expect(dialog).toHaveTextContent("Current exercise");
  expect(dialog).not.toHaveTextContent("Previous exercise");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  view.unmount();
  render(<CustomLectureHostLazy />);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("carries only the visible exercise from an upload and respects the lecture request limit", () => {
  const answer = "求极限 " + String.raw`\lim_{x\to 0}f(x)`;
  expect(questionForChatLecture("拆解附件", answer, true)).toContain(answer);
  expect(questionForChatLecture("拆解我选中的这道题", answer, false)).toContain(answer);
  expect(questionForChatLecture("Find x", "answer", false)).toBe("Find x");
  expect(questionForChatLecture("x".repeat(7000), answer, true).length).toBeLessThanOrEqual(6000);
});

it("labels an unsolved limit as calculus without claiming symbolic verification", async () => {
  const { resolveBadgeSubject } = await import("@/features/whiteboard/components/CustomLectureTheaterHost");
  expect(resolveBadgeSubject("", "conceptual", "求极限 $\\lim_{x\\to0}f(x)$")).toBe("u_calc");
  expect(resolveBadgeSubject("", "conceptual", "信用卡积分")).not.toBe("u_calc");
  expect(resolveBadgeSubject("h_phys", "conceptual", "求极限")).toBe("h_phys");
  expect(resolveBadgeSubject("", "physics_circuit", "求极限")).toBe("h_phys");
});
