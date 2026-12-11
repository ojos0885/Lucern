import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MathVisualField } from "@/components/common/math/MathVisualField";
import MathSymbolPalette, {
  computeSnappedGridMaxHeight,
} from "@/components/common/math/MathSymbolPalette";

vi.mock("react-i18next", () => {
  const t = (key: string) => key;
  return { useTranslation: () => ({ t }) };
});
vi.mock("mathlive", () => {
  class FakeMathfield extends HTMLElement {
    value = "";
    static fontsDirectory: string;
    static soundsDirectory: string | null;
  }
  customElements.define("b55-mathfield", FakeMathfield);
  return { MathfieldElement: FakeMathfield };
});
afterEach(() => vi.restoreAllMocks());

describe("visual formula IME boundaries", () => {
  for (const native of [false, true]) {
    it(`keeps IME Enter and Escape inside the ${native ? "native" : "fallback"} editor`, async () => {
      if (native) vi.spyOn(navigator, "userAgent", "get").mockReturnValue("native-test");
      const onCommit = vi.fn();
      const onEscape = vi.fn();
      const { container } = render(<MathVisualField value="x" onChange={vi.fn()} onCommit={onCommit} onEscape={onEscape} />);
      if (native) await waitFor(() => expect(container.querySelector("[data-math-visual-field]")).not.toBeNull());
      const editor = native ? container.querySelector("[data-math-visual-field]")! : screen.getByRole("textbox");
      fireEvent.keyDown(editor, { key: "Enter", isComposing: true });
      fireEvent.keyDown(editor, { key: "Enter", keyCode: 229 });
      fireEvent.keyDown(editor, { key: "Escape", isComposing: true });
      expect(onCommit).not.toHaveBeenCalled();
      expect(onEscape).not.toHaveBeenCalled();
      fireEvent.keyDown(editor, { key: "Enter" });
      expect(onCommit).toHaveBeenCalledTimes(1);
      fireEvent.keyDown(editor, { key: "Escape" });
      expect(onEscape).toHaveBeenCalledTimes(1);
    });
  }

  it("does not insert or close the formula palette while choosing an IME candidate", () => {
    const onClose = vi.fn();
    const onInsertRawLatex = vi.fn();
    render(<MathSymbolPalette onClose={onClose} onInsert={vi.fn()} onInsertRawLatex={onInsertRawLatex}
      editTarget={{ latex: "x", displayMode: false, start: 0, end: 3 }} />);
    fireEvent.click(screen.getByRole("button", { name: "LaTeX" }));
    const source = screen.getByRole("textbox", { name: "LaTeX source" });
    fireEvent.keyDown(source, { key: "Enter", isComposing: true });
    fireEvent.keyDown(source, { key: "Enter", keyCode: 229 });
    fireEvent.keyDown(source, { key: "Escape", isComposing: true });
    expect(onClose).not.toHaveBeenCalled();
    expect(onInsertRawLatex).not.toHaveBeenCalled();
    fireEvent.keyDown(source, { key: "Enter" });
    expect(onInsertRawLatex).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("unifies the visual formula canvas background with the enclosing popover surface", () => {
    const { container } = render(
      <MathSymbolPalette onClose={vi.fn()} onInsert={vi.fn()} onInsertRawLatex={vi.fn()} />,
    );
    const canvas = container.querySelector('[data-math-visual-canvas="true"]') as HTMLElement | null;
    expect(canvas).not.toBeNull();
    expect(canvas?.className).toContain("bg-transparent");
    expect(canvas?.className).not.toContain("bg-secondary/");
  });

  it("snaps the symbol grid viewport to exact complete rows with zero vertical card clipping", () => {
    // 8px top/bottom padding + N * (58px card + 8px gap) = 8 + 66*N
    expect(computeSnappedGridMaxHeight(60)).toBe(74); // minimum 1 complete row
    expect(computeSnappedGridMaxHeight(139)).toBe(74); // does not clip a partial 2nd row
    expect(computeSnappedGridMaxHeight(140)).toBe(140); // exact 2 complete rows
    expect(computeSnappedGridMaxHeight(205)).toBe(140); // does not clip a partial 3rd row
    expect(computeSnappedGridMaxHeight(206)).toBe(206); // exact 3 complete rows
    expect(computeSnappedGridMaxHeight(320)).toBe(272); // caps cleanly at 4 complete rows
  });
});
