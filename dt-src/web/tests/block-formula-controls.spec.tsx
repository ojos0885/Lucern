import { render } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { expect, it } from "vitest";
import { InlineMathText } from "@/shared/ui/InlineMathText";

it("P1-12 typesets immediately and exposes just one local scrollport beside copy", () => {
  const formula = <InlineMathText text="$$x^2+y^2=z^2$$" />;
  expect(renderToString(formula)).toContain('class="katex"');
  const { container } = render(<>{formula}<button>{formula}</button></>);
  const [block, nested] = Array.from(container.querySelectorAll(".dt-math-display"));
  expect(block.querySelectorAll(".katex-display")).toHaveLength(1);
  const scroll = block.querySelector(".katex-display")!;
  expect(scroll).toHaveAttribute("tabindex", "0");
  expect(scroll).toHaveAccessibleName();
  expect(scroll.querySelector("button")).toBeNull();
  expect(block.querySelector("button")).toBeTruthy();
  expect(nested.querySelector("button, [tabindex]")).toBeNull();
});
