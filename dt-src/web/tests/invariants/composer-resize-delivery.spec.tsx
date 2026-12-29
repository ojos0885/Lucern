import { act, cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useMeasuredHeight } from "@/hooks/useMeasuredHeight";

function Composer() {
  const { ref, height } = useMeasuredHeight<HTMLDivElement>();
  return <div data-testid="composer" ref={ref}>{height}</div>;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("measures the reading, chat and practice composer once per frame outside resize delivery", () => {
  const frames = new Map<number, FrameRequestCallback>();
  let serial = 0;
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    frames.set(serial, callback);
    return serial++;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
  const flush = () => act(() => {
    const callbacks = [...frames.values()];
    frames.clear();
    callbacks.forEach((callback) => callback(performance.now()));
  });
  let deliver!: () => void;
  let observed: Element | undefined;
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { deliver = callback; }
    observe(element: Element) { observed = element; }
    disconnect = disconnect;
  });
  let height = 148.75;
  const read = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect")
    .mockImplementation(() => ({ height }) as DOMRect);
  const view = render(<Composer />);
  const composer = view.getByTestId("composer");
  expect(observed).toBe(composer);
  flush();
  expect(composer.textContent).toBe("148.75");
  read.mockClear();

  act(() => {
    height = 183;
    deliver();
    height = 0;
    deliver();
  });
  expect(read).not.toHaveBeenCalled();
  expect(composer.textContent).toBe("148.75");
  expect(frames.size).toBe(1);
  flush();
  expect(read).toHaveBeenCalledTimes(1);
  expect(composer.textContent).toBe("0");

  act(() => { deliver(); });
  view.unmount();
  expect(disconnect).toHaveBeenCalledTimes(1);
  expect(frames.size).toBe(0);
  flush();
  expect(read).toHaveBeenCalledTimes(1);
});
