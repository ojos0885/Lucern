import { describe, expect, it } from "vitest";
import {
  extractHoverReferenceTarget,
  shouldAllowHoverPeek,
} from "../lib/pdf-hover-peek";

describe("R90 Phase 2: Hover Peek Gesture Guard", () => {
  it("extracts explicit academic citations/equations/figures without single-letter false fires", () => {
    expect(extractHoverReferenceTarget("As shown in [12] and [1, 2], attention scales.")).toEqual({
      target: "[12]",
      kind: "citation",
    });
    expect(extractHoverReferenceTarget("Prior work (Vaswani et al., 2017) introduced transformers.")).toEqual({
      target: "(Vaswani et al., 2017)",
      kind: "citation",
    });
    expect(extractHoverReferenceTarget("Substituting into Eq. (3) yields the bound.")).toEqual({
      target: "Eq. (3)",
      kind: "equation",
    });
    expect(extractHoverReferenceTarget("See Fig. 2 for latency scaling.")).toEqual({
      target: "Fig. 2",
      kind: "figure",
    });
    // Plain prose and single-letter variables must NEVER trigger Hover Peek
    expect(extractHoverReferenceTarget("x")).toBeNull();
    expect(extractHoverReferenceTarget("where y denotes the gradient norm")).toBeNull();
  });

  it("strictly yields Hover Peek to Apple Pencil (pen), touch, Ink Mode, and Snip Mode", () => {
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "mouse",
      }),
    ).toBe(true);
    expect(
      shouldAllowHoverPeek({
        inkMode: true,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "mouse",
      }),
    ).toBe(false);
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: true,
        hoverPeekEnabled: true,
        pointerType: "mouse",
      }),
    ).toBe(false);
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "pen",
      }),
    ).toBe(false);
    expect(
      shouldAllowHoverPeek({
        inkMode: false,
        snipMode: false,
        hoverPeekEnabled: true,
        pointerType: "touch",
      }),
    ).toBe(false);
  });
});
