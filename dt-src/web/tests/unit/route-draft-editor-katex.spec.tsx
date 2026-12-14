import React, { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { initI18n } from "@/i18n/init";
import { RouteDraftEditor } from "@/components/space/learning/RouteDraftEditor";
import type { TopicDraft } from "@/lib/learning-api";

beforeAll(() => {
  initI18n("zh");
});

afterEach(() => {
  cleanup();
});

function StatefulRouteDraftHarness({ initial }: { initial: TopicDraft }) {
  const [draft, setDraft] = useState(initial);
  return <RouteDraftEditor draft={draft} onChange={setDraft} compact showDescription={false} />;
}

describe("RouteDraftEditor inline KaTeX rendering and click-to-edit", () => {
  it("renders LaTeX formulas via KaTeX at rest and switches to an editable input with live preview on click", () => {
    const initial: TopicDraft = {
      description: "",
      modules: [
        {
          id: "m1",
          name: "第1章 函数、极限与连续",
          order: 0,
          knowledge_points: [
            {
              id: "kp1",
              name: "数列极限 $\\varepsilon$-$N$ 量词顺序与唯一性",
              type: "concept",
              module_id: "m1",
            },
            {
              id: "kp2",
              name: "第一重要极限 $\\lim_{\\square\\to 0}\\frac{\\sin\\square}{\\square}=1$ 成立边界",
              type: "concept",
              module_id: "m1",
            },
          ],
        },
      ],
    };

    const { container } = render(<StatefulRouteDraftHarness initial={initial} />);

    // Resting state renders KaTeX spans instead of raw `$\\varepsilon$` input boxes
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(3);
    expect(container.querySelectorAll("input").length).toBe(0);
    expect(container.textContent).not.toContain("$\\varepsilon$");

    // Clicking the first knowledge point opens an editable input + live KaTeX preview
    const kp1Button = screen.getByRole("button", {
      name: /Knowledge point 1 name in module 1|第 1 个模块中第 1 个知识点的名称/,
    });
    fireEvent.click(kp1Button);

    const input = screen.getByRole("textbox");
    expect(input).toHaveValue("数列极限 $\\varepsilon$-$N$ 量词顺序与唯一性");
    expect(screen.getByTestId("route-draft-math-preview").querySelectorAll(".katex").length).toBeGreaterThan(0);

    // Editing and pressing Enter commits and returns to KaTeX rendering
    fireEvent.change(input, {
      target: { value: "函数极限 $\\varepsilon$-$\\delta$ 去心邻域" },
    });
    for (const composition of [{ isComposing: true }, { keyCode: 229 }]) {
      for (const key of ["Enter", "Escape"]) {
        expect(fireEvent.keyDown(input, { key, ...composition })).toBe(true);
        expect(input).toBeInTheDocument();
      }
    }
    fireEvent.keyDown(input, { key: "Enter" });

    expect(container.querySelectorAll("input").length).toBe(0);
    expect(container.textContent).not.toContain("$\\delta$");
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(3);
  });
});
