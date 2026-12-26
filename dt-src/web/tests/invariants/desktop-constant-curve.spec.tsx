import { render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import ReactiveNotebookLab from "@/components/visualize/ReactiveNotebookLab";
import { REACTIVE_LAB_PRESETS } from "@/features/lab/model/lab-presets";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ i18n: { language: "zh" }, t: (key: string) => key }),
}));

it.each(["zhPayload", "payload"] as const)("centers a population already at capacity (%s)", variant => {
  const original = REACTIVE_LAB_PRESETS.find(p => p.id === "logistic_growth")![variant];
  const payload = {
    ...original,
    controls: original.controls.map(control =>
      ["K", "N0"].includes(control.name) ? { ...control, initial: 20 } : control,
    ),
  };
  const { container } = render(<ReactiveNotebookLab payload={payload} embeddedInShell />);
  const chart = container.querySelector<SVGSVGElement>("svg[data-lab-series]")!;
  const ticks = [...chart.querySelectorAll("text")].slice(0, 3);
  const [top, middle, bottom] = ticks.map(node => Number(node.textContent));
  expect(top).toBeGreaterThan(20);
  expect(middle).toBe(20);
  expect(bottom).toBeLessThan(20);
  const center = Number(ticks[1].getAttribute("y"));
  const points = chart.querySelector("polyline")!.getAttribute("points")!.trim().split(/\s+/);
  expect(points.length).toBeGreaterThan(30);
  for (const pair of points) expect(Number(pair.split(",")[1])).toBeCloseTo(center, 2);
  expect(chart.getAttribute("aria-label")).toMatch(/time|时间/i);
});

it("describes the quantity and sweep variable of each bilingual science curve", () => {
  for (const item of REACTIVE_LAB_PRESETS) {
    for (const data of [item.payload, item.zhPayload]) {
      const label = data.cells.find(c => c.series)?.series?.label;
      if (item.id === "rlc_oscillator") expect(label).toMatch(/time.*\(s\)|时间.*秒/i);
      if (item.id === "softmax_entropy") expect(label).toMatch(/temperature|温度/i);
    }
  }
});
