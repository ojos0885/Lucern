import React from "react";
import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { browserStorage } from "@/shared/storage";
import { LAB_DRAFT_STATE_KEY } from "@/features/lab/model/lab-contracts";
import { LabWorkspaceShell } from "@/features/lab/components/LabWorkspaceShell";
import { MATH_LAB_PRESETS, matchBuiltinMathPresetId } from "@/features/lab/model/lab-presets";
import { labExprToLatex, mapLabParameterSymbols } from "@/features/lab/model/lab-math-format";

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
});

describe("desktop lab draft recovery", () => {
  it.each(MATH_LAB_PRESETS)("recognizes $id from a serialized payload", ({ payload, id }) => {
    const copy = JSON.parse(JSON.stringify(payload));
    copy.params[0].initial += 0.1;
    expect(matchBuiltinMathPresetId(copy)).toBe(id);
  });

  it("selects the integral tab from its saved graph, even if the old title says tangent", async () => {
    const payload = MATH_LAB_PRESETS.find((row) => row.id === "integral")!.payload;
    const mathPayload = { ...payload, integral: { ...payload.integral!, riemann_n: 43 } };
    browserStorage.write(LAB_DRAFT_STATE_KEY, {
      version: 1, mode: "math", title: "Tangent", updatedAt: Date.now(), mathPayload,
    });
    const { container } = render(<LabWorkspaceShell />);
    await waitFor(() => {
      const tabs = container.querySelectorAll('[data-testid="lab-mode-math"] [role="tab"]');
      expect(tabs[2]).toHaveAttribute("aria-selected", "true");
      expect(tabs[0]).toHaveAttribute("aria-selected", "false");
    });
    expect(browserStorage.read(LAB_DRAFT_STATE_KEY)?.mathPayload?.integral?.riemann_n).toBe(43);
  });

  it("declines to label edited curves as a built-in preset", () => {
    expect(matchBuiltinMathPresetId(undefined)).toBeNull();
    expect(matchBuiltinMathPresetId({
      ...MATH_LAB_PRESETS[0].payload, functions: [{ expr: "x^3" }],
    })).toBeNull();
  });

  it("displays slider symbols in the visual editor without changing the evaluation keys", () => {
    const payload = MATH_LAB_PRESETS.find((row) => row.id === "integral")!.payload;
    const latex = labExprToLatex(payload.functions![0].expr);
    const shown = mapLabParameterSymbols(latex, payload.params, "display");
    expect(shown).toContain("\\mu");
    expect(shown).toContain("\\sigma");
    expect(mapLabParameterSymbols(shown, payload.params, "source")).toBe(latex);
    expect(mapLabParameterSymbols("m+s", [{ name: "m", label: "mass" }], "display")).toBe("m+s");
    expect(mapLabParameterSymbols("\\sum s + ms", payload.params, "display")).toBe("\\sum \\sigma + ms");
    expect(mapLabParameterSymbols("m", [...payload.params!, {name: "mu", label: "mu"}], "display")).toBe("m");
  });
});
