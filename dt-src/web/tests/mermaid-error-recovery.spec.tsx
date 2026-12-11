import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Mermaid } from "@/components/Mermaid";
import { extractMermaidSteps } from "@/features/pedagogy/model/mermaid-fallback";

const renderer = vi.hoisted(() => ({ render: vi.fn(), initialize: vi.fn() }));
const translation = vi.hoisted(() => ({ t: (value: string) => value }));
vi.mock("mermaid", () => ({ default: renderer }));
vi.mock("react-i18next", () => ({ useTranslation: () => translation }));

describe("Mermaid rendering recovery", () => {
  it("renders a corrected chart after a renderer error", async () => {
    const invalidChart = "flowchart TD; A[";
    const correctedChart = "flowchart TD; A-->B";
    // Rendering may be cancelled while the changed chart is debounced. Every
    // attempt must receive the result for its chart, not a call-order fixture.
    renderer.render.mockReset().mockImplementation(async (_id: string, chart: string) => {
      if (chart === invalidChart) throw new Error("Parse error");
      if (chart === correctedChart) {
        return { svg: '<svg aria-label="corrected diagram"></svg>' };
      }
      throw new Error(`Unexpected chart: ${chart}`);
    });
    const { rerender } = render(<Mermaid chart={invalidChart} />);
    await screen.findByText("Diagram rendering error", {}, { timeout: 2500 });
    expect(screen.getByText("Parse error")).toBeVisible();
    expect(renderer.render).toHaveBeenCalledWith(expect.any(String), invalidChart);

    rerender(<Mermaid chart={correctedChart} />);
    const diagram = await screen.findByLabelText("corrected diagram", {}, { timeout: 2500 });
    expect(diagram.tagName.toLowerCase()).toBe("svg");
    expect(diagram).toBeVisible();
    expect(renderer.render).toHaveBeenCalledWith(expect.any(String), correctedChart);
    expect(screen.queryByText("Diagram rendering error")).not.toBeInTheDocument();
  });

  it("caps extractMermaidSteps fallback output at 16 steps for edge-rich diagrams", () => {
    const edges = Array.from({ length: 25 }, (_, i) => `N${i}[Step ${i}] --> N${i + 1}[Step ${i + 1}]`);
    const chart = `flowchart TD\n${edges.join("\n")}`;
    const steps = extractMermaidSteps(chart);
    expect(steps).toHaveLength(16);
    expect(steps[0]).toBe("Step 0 → Step 1");
    expect(steps[15]).toBe("Step 15 → Step 16");
  });
});
