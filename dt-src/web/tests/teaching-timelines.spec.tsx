import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PrerequisiteGraph } from "@/components/space/learning/PrerequisiteGraph";
import InteractiveMathLab from "@/components/visualize/InteractiveMathLab";
import { initI18n } from "@/i18n/init";
import type { MapKnowledgePoint, MasteryMap } from "@/lib/learning-api";

initI18n("en");

function point(id: string, prerequisite_ids: string[] = []): MapKnowledgePoint {
  return {
    id, name: id, prerequisite_ids, type: "concept", topic_source_ids: [],
    status: "new", mastery: 0, mastery_source: "", override_note: "",
  };
}

const target = point("Velocity", ["Distance", "Time"]);
const map: MasteryMap = {
  name: "Mechanics", counts: { mastered: 0, learning: 0, new: 4, total: 4 }, due_reviews: 0, complete: false,
  modules: [{ id: "m", name: "Mechanics", objective: "", order: 0, mastered: 0, total: 4,
    knowledge_points: [point("Distance"), point("Time"), point("Unrelated point"), target] }],
};

const payload = {
  view: { x_min: -3, x_max: 3, y_min: -3, y_max: 3 },
  functions: [{ expr: "a*x" }], params: [{ name: "a", label: "Slope", step: 0.1, min: -1, max: 1, initial: 0 }],
};

function controlledAnimation() {
  let finish!: () => void;
  let reject!: () => void;
  const finished = new Promise<void>((resolve, fail) => { finish = resolve; reject = fail; });
  return {
    effect: { getComputedTiming: () => ({ progress }) },
    finished,
    finish,
    cancel: vi.fn(() => reject()),
  };
}

const originalAnimate = Object.getOwnPropertyDescriptor(Element.prototype, "animate");
const animations: ReturnType<typeof controlledAnimation>[] = [];
const animate = vi.fn((_frames: Keyframe[], _options: KeyframeAnimationOptions) => {
  const animation = controlledAnimation();
  animations.push(animation);
  return animation;
});
const frames = new Map<number, FrameRequestCallback>();
const listeners = new Set<() => void>();
let reduced = false;
let progress = 0;

beforeEach(() => {
  reduced = false;
  progress = 0;
  let nextFrame = 1;
  frames.clear();
  listeners.clear();
  animations.length = 0;
  animate.mockClear();
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
  vi.stubGlobal("matchMedia", () => ({
    get matches() { return reduced; },
    addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
  }));
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
    const id = nextFrame++;
    frames.set(id, cb);
    return id;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
});

afterEach(() => {
  vi.unstubAllGlobals();
  if (originalAnimate) Object.defineProperty(Element.prototype, "animate", originalAnimate);
  else Reflect.deleteProperty(Element.prototype, "animate");
});

it("traces only the prerequisite edges and finishes after the final staggered edge", async () => {
  const graph = render(<PrerequisiteGraph map={map} point={target} />);
  const button = screen.getByRole("button", { name: "Trace prerequisites" });
  const edge = graph.container.querySelector("path");
  expect(screen.queryByText("Unrelated point")).toBeNull();
  expect(animate).not.toHaveBeenCalled();
  fireEvent.click(button);
  expect(animate.mock.calls.map(([, timing]) => timing.delay)).toEqual([0, 120]);
  expect(animate.mock.calls[0][0]).toEqual([{ strokeDashoffset: "1", opacity: 1 }, { strokeDashoffset: "0", opacity: 1 }]);
  await act(async () => { animations[0].finish(); });
  expect(edge).toHaveAttribute("stroke-width", "1");
  await act(async () => { animations[1].finish(); });
  expect(edge).toHaveAttribute("stroke-width", "2");
  expect(listeners.size).toBe(0);

  fireEvent.click(button);
  fireEvent.click(button);
  await act(async () => { animations[2].finish(); animations[3].finish(); });
  expect(edge).toHaveAttribute("stroke-width", "1");
  graph.unmount();
  expect(animations.every(animation => animation.cancel.mock.calls.length === 1)).toBe(true);
  expect(listeners.size).toBe(0);
});

it("drives the curve from native progress, respects manual edits and settles on reduced motion", async () => {
  const lab = render(<InteractiveMathLab payload={payload} />);
  const sweep = screen.getByRole("button", { name: "Sweep Slope" });
  const slider = screen.getByRole("slider", { name: "Slope" });
  const curve = lab.container.querySelector("polyline");
  const initialCurve = curve?.getAttribute("points");
  expect(initialCurve).toBeTruthy();
  expect(animate).not.toHaveBeenCalled();

  fireEvent.click(sweep);
  expect(slider).toHaveValue("-1");
  act(() => {
    progress = 0.25;
    const pending = [...frames.values()];
    frames.clear();
    pending.forEach(frame => frame(350));
  });
  expect(slider).toHaveValue("-0.5");
  expect(curve?.getAttribute("points")).not.toBe(initialCurve);
  fireEvent.change(slider, { target: { value: "0.7" } });
  await act(async () => { animations[0].finish(); });
  expect(slider).toHaveValue("0.7");
  expect(frames.size).toBe(0);

  fireEvent.click(sweep);
  act(() => { reduced = true; listeners.forEach(fn => fn()); });
  expect(slider).toHaveValue("1");
  expect(frames.size).toBe(0);
  expect(listeners.size).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Reset" }));
  expect(slider).toHaveValue("0");
  fireEvent.click(sweep);
  expect(slider).toHaveValue("1");
  expect(animate).toHaveBeenCalledTimes(2);
});

it("renders the completed teaching state when the platform lacks native animation", () => {
  Reflect.deleteProperty(Element.prototype, "animate");
  const graph = render(<PrerequisiteGraph map={map} point={target} />);
  fireEvent.click(screen.getByRole("button", { name: "Trace prerequisites" }));
  expect(graph.container.querySelector("path")).toHaveAttribute("stroke-width", "2");
  expect(listeners.size).toBe(0);
});
