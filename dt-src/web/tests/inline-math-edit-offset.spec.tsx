import React, { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { InlineMathEditor } from "@/components/common/math/InlineMathEditor";

describe("inline formula editing after surrounding text changes", () => {
  it("edits the current formula range after typing before it", () => {
    const edit = vi.fn();
    function Composer() {
      const [value, setValue] = useState("原文 $x^2$ 后文");
      return <InlineMathEditor value={value} onChange={setValue} onEditFormula={edit} />;
    }
    render(<Composer />);
    const editor = screen.getByTestId("inline-math-rich-editor");
    const prefix = editor.querySelector('[data-text-seg="true"]')!;
    prefix.textContent = "新添加的前文 ";
    fireEvent.input(editor);
    const chip = editor.querySelector('[data-math-chip="true"]')!;
    fireEvent.mouseDown(chip);
    expect(edit).toHaveBeenCalledWith({ latex: "x^2", displayMode: false, start: 7, end: 12 });
    expect(editor.textContent).toContain("新添加的前文");
    expect(editor.textContent).toContain("后文");
  });
});
