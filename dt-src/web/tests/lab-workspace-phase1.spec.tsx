import MathLabMode from "@/features/lab/modes/MathLabMode";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import InteractiveMathLab from "../components/visualize/InteractiveMathLab";
import ReactiveNotebookLab from "../components/visualize/ReactiveNotebookLab";
import { MathExprEditor } from "../features/lab/components/MathExprEditor";
import { formatTangentEquation, formatTangentValue } from "../features/lab/model/lab-math-format";
import { createLabLiveStore } from "../features/lab/model/lab-live-store";
import { MATH_LAB_PRESETS } from "../features/lab/model/lab-presets";
import type { MathLabPayloadV2 } from "../lib/math-lab-eval";

describe("ADR-LAB-2.0 Phase 1 UI, 60fps Store Isolation & Reactive DAG", () => {
  it("LabLiveStore notifies ONLY the targeted parameter key subscriber (0 sibling re-renders)", () => {
    const store = createLabLiveStore({ a: 1, b: 2 }, 0.5);
    const aHits = vi.fn();
    const bHits = vi.fn();
    const allHits = vi.fn();

    const unsubA = store.subscribeKey("param:a", aHits);
    const unsubB = store.subscribeKey("param:b", bHits);
    const unsubAll = store.subscribeAll(allHits);

    for (let i = 0; i < 20; i++) {
      store.setParam("a", 1 + i * 0.05, { immediate: true });
    }

    expect(aHits).toHaveBeenCalledTimes(19);
    expect(bHits).toHaveBeenCalledTimes(0);
    expect(allHits).toHaveBeenCalledTimes(19);

    unsubA();
    unsubB();
    unsubAll();
    store.dispose();
  });

  it("InteractiveMathLab renders unique useId clipPath with data-mathlab-plot-clip and Sweep a button", () => {
    const { container } = render(
      <InteractiveMathLab payload={MATH_LAB_PRESETS[0].payload} title="Tangent Explorer" />,
    );
    const clip = container.querySelector("clipPath[data-mathlab-plot-clip]");
    expect(clip).not.toBeNull();
    expect(clip?.getAttribute("id")).not.toBe("mathlab-plot-clip");
    expect(screen.getByRole("slider", { name: "a" })).toBeInTheDocument();
  });

  it.each([
    [1.5, "-0.375", "0.50", "1.125"],
    [2.5, "0.625", "1.50", "3.125"],
  ] as const)("keeps the tangent point and equation consistent at x = %s", (x, y, slope, offset) => {
    const { payload, id } = MATH_LAB_PRESETS[0];
    const { container } = render(
      <MathLabMode
        payload={{ ...payload, tangent: { ...payload.tangent!, initial_x: x } }}
        title="Tangent"
        presetId={id}
        embeddedInShell
        onPayloadChange={vi.fn()}
        onSelectPreset={vi.fn()}
      />,
    );
    expect(container.querySelector(".dt-lab-point-pill-text")).toHaveTextContent(
      `(${x.toFixed(2)}, ${y})`,
    );
    const rail = container.querySelector("aside.dt-lab-parameters")!;
    expect(rail).toHaveTextContent(y);
    const line = Array.from(rail.querySelectorAll("annotation")).map((n) => n.textContent);
    expect(line).toContain(`y = ${slope}x - ${offset}`);
    expect(Number(slope) * x - Number(offset)).toBe(Number(y));
  });

  it("marks genuinely rounded tangents and preserves small nonzero slopes", () => {
    expect(formatTangentEquation({ x0: 3, y0: 1, slope: 1 / 3, intercept: 0 }))
      .toBe("$y \\approx 0.333x$");
    expect(formatTangentEquation({ x0: 0, y0: 2, slope: 0, intercept: 2 }))
      .toBe("$y = 2.00$");
    expect(formatTangentEquation({ x0: 0, y0: 1, slope: 0.0025, intercept: 1 }))
      .toBe("$y = 0.0025x + 1.00$");
    expect(formatTangentEquation({ x0: 0, y0: 0, slope: -2e-7, intercept: 0 }))
      .toBe("$y = -2.0\\times 10^{-7}x$");
    expect(formatTangentValue(-0)).toBe("0.00");
  });

  it("P1-15 keeps the mounted plot beside the editor and sliders in the parameter rail", () => {
    const preset = MATH_LAB_PRESETS[0];
    const { container } = render(<MathLabMode payload={preset.payload} title="Tangent"
      presetId={preset.id} embeddedInShell onPayloadChange={vi.fn()} onSelectPreset={vi.fn()} />);
    const svg = container.querySelector(".dt-lab-plot-box svg");
    expect(svg).toBeTruthy();
    fireEvent.click(screen.getByText("Edit formulas"));
    const rail = container.querySelector("aside.dt-lab-parameters")!;
    expect(rail.firstElementChild).toHaveAttribute("data-lab-editor");
    const slider = rail.querySelector<HTMLInputElement>('input[type="range"][aria-label="a"]');
    expect(rail).toContainElement(slider);
    expect(slider).toHaveClass("lk-slider");
    expect(rail).not.toContainElement(svg as SVGElement);
    expect(container.querySelector(".dt-lab-plot-box svg")).toBe(svg);
    fireEvent.click(screen.getByText("Hide editor"));
    expect(rail.querySelector("[data-lab-editor]")).toBeNull();
    expect(rail).toContainElement(slider);
  });

  it("MathExprEditor surfaces learner-friendly diagnostics and auto-discovers free slider variables", () => {
    const onChange = vi.fn();
    const payload: MathLabPayloadV2 = {
      view: { x_min: -5, x_max: 5, y_min: -5, y_max: 5 },
      params: [],
      functions: [{ expr: "k * log(x)", label: "f1" }],
    };
    render(<MathExprEditor payload={payload} onChange={onChange} />);

    // Detects undeclared free variable `k` and offers 1-click "+ Add slider k"
    const addK = screen.getByRole("button", { name: /Add slider k/i });
    fireEvent.click(addK);
    expect(onChange).toHaveBeenCalledTimes(1);
    const nextPayload = onChange.mock.calls[0][0] as MathLabPayloadV2;
    expect(nextPayload.params?.some((p) => p.name === "k")).toBe(true);
  });

  it("ReactiveNotebookLab highlights cycles explicitly via role=alert without silent wrong answers", () => {
    render(
      <ReactiveNotebookLab
        payload={{
          title: "Cyclic Test",
          controls: [],
          cells: [
            { id: "c1", title: "Alpha", code: "a = b + 1", outputVar: "a", expr: "b + 1" },
            { id: "c2", title: "Beta", code: "b = a + 1", outputVar: "b", expr: "a + 1" },
          ],
        }}
      />,
    );
    const alert = screen.getByTestId("reactive-cycle-alert");
    expect(alert).toBeInTheDocument();
    expect(alert.textContent).toMatch(/a\s*→\s*b|b\s*→\s*a/);
  });
});
