import { fireEvent, render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ComposerMathPreview from "@/components/common/math/ComposerMathPreview";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

describe("numbered formula previews", () => {
  it.each(["$", "$$"])("renders the number inside %s without changing the editing source", (delimiter) => {
    const tex = String.raw`P(B\mid A)=\frac{P(AB)}{P(A)}\tag{QA}`;
    const value = delimiter + tex + delimiter;
    const onEditFormula = vi.fn();
    const { container, getByRole } = render(<ComposerMathPreview value={value} onEditFormula={onEditFormula} />);
    expect(container.querySelector('[data-math-preview-status="warning"]')).toBeNull();
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(container.querySelector(".tag")).toHaveTextContent("QA");
    fireEvent.click(getByRole("button", { name: tex }));
    expect(onEditFormula).toHaveBeenCalledWith({ latex: tex, displayMode: delimiter === "$$", start: 0, end: value.length });
  });

  it("retains the warning for an incomplete fraction", () => {
    const { container } = render(<ComposerMathPreview value={String.raw`$\frac{1}{\tag{QA}$`} />);
    expect(container.querySelector('[data-math-preview-status="warning"]')).not.toBeNull();
  });
});
