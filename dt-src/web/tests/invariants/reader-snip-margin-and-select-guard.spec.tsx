import { useRef } from "react";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PdfMarqueeLayer } from "@/components/reading/PdfMarqueeLayer";

vi.mock("@/lib/notifications", () => ({ notify: vi.fn() }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function SnipHarness({ snipMode }: { snipMode: boolean }) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  return (
    <div ref={scrollRef} data-testid="desk" data-snip-mode={snipMode ? "true" : undefined}>
      <div data-testid="desk-margin">margin</div>
      <div data-reader-unit="5" data-testid="page-5">
        <div data-reader-page-box="true">
          <div className="textLayer">
            <span>Example 2</span>
          </div>
        </div>
      </div>
      <PdfMarqueeLayer
        scrollRef={scrollRef}
        materialId="mat-mvt"
        snipMode={snipMode}
      />
    </div>
  );
}

describe("PdfMarqueeLayer snipMode text-selection & margin guards", () => {
  it("prevents browser selectstart inside the reader desk while snipMode is active", () => {
    const { getByTestId } = render(<SnipHarness snipMode />);
    const span = getByTestId("page-5").querySelector("span")!;
    const selectEvent = new Event("selectstart", { bubbles: true, cancelable: true });
    span.dispatchEvent(selectEvent);
    expect(selectEvent.defaultPrevented).toBe(true);
  });

  it("does not block selectstart when snipMode is off", () => {
    const { getByTestId } = render(<SnipHarness snipMode={false} />);
    const span = getByTestId("page-5").querySelector("span")!;
    const selectEvent = new Event("selectstart", { bubbles: true, cancelable: true });
    span.dispatchEvent(selectEvent);
    expect(selectEvent.defaultPrevented).toBe(false);
  });

  it("resolves the adjacent page and draws a marquee when dragging from the desk margin in snipMode", () => {
    const { getByTestId } = render(<SnipHarness snipMode />);
    const page = getByTestId("page-5");
    vi.spyOn(page, "getBoundingClientRect").mockReturnValue({
      x: 100,
      y: 120,
      left: 100,
      top: 120,
      right: 700,
      bottom: 820,
      width: 600,
      height: 700,
      toJSON: () => ({}),
    });

    const margin = getByTestId("desk-margin");
    const down = new PointerEvent("pointerdown", {
      bubbles: true,
      cancelable: true,
      button: 0,
      pointerId: 1,
      clientX: 60,
      clientY: 300,
    });
    act(() => {
      margin.dispatchEvent(down);
    });
    expect(down.defaultPrevented).toBe(true);

    act(() => {
      fireEvent(
        window,
        new PointerEvent("pointermove", {
          bubbles: true,
          pointerId: 1,
          clientX: 460,
          clientY: 500,
        }),
      );
    });

    expect(getByTestId("pdf-area-snip-box")).toBeTruthy();
  });
});
