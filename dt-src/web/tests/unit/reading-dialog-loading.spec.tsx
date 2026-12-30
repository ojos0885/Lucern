import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FeynmanHost, useFeynmanRubricOpen } from "@/features/feynman/FeynmanHost";
import { FEYNMAN_RUBRIC_OPEN_EVENT } from "@/features/feynman/events";
import {
  FormulaAnatomyHost,
  useFormulaAnatomyOpen,
} from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import { FORMULA_ANATOMY_OPEN_EVENT } from "@/features/formula-anatomy/model/events";

// Hold both imports at the loading boundary until the test dismisses them.
vi.mock("next/dynamic", () => ({
  default: (_load: unknown, options: { loading?: () => null }) =>
    options?.loading ?? (() => null),
}));

function Hosts() {
  const formula = useFormulaAnatomyOpen();
  const rubric = useFeynmanRubricOpen();
  return (
    <>
      <FeynmanHost />
      <FormulaAnatomyHost />
      <output data-testid="open" data-formula={formula} data-rubric={rubric} />
    </>
  );
}

it("dismisses only the last pending dialog and respects composition", () => {
  render(<Hosts />);
  const state = screen.getByTestId("open");
  act(() => {
    window.dispatchEvent(new CustomEvent(FORMULA_ANATOMY_OPEN_EVENT, { detail: { latex: "x" } }));
  });
  act(() => {
    window.dispatchEvent(new CustomEvent(FEYNMAN_RUBRIC_OPEN_EVENT, { detail: { conceptTitle: "Energy" } }));
  });
  fireEvent.keyDown(document, { key: "Escape", isComposing: true });
  expect(state).toHaveAttribute("data-rubric", "true");
  expect(state).toHaveAttribute("data-formula", "true");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(state).toHaveAttribute("data-rubric", "false");
  expect(state).toHaveAttribute("data-formula", "true");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(state).toHaveAttribute("data-formula", "false");
  expect(fireEvent.keyDown(document, { key: "Escape" })).toBe(true);
});
