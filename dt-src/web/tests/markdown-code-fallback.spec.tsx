import { render } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import SimpleMarkdownRenderer from "@/components/common/SimpleMarkdownRenderer";

const raw = "  print(1)\n  print(2)";

describe.each([["simple", SimpleMarkdownRenderer], ["rich", RichMarkdownRenderer]] as const)(
  "%s static code rendering",
  (_, Renderer) => {
    it("preserves indentation and content with highlighting disabled", () => {
      const content = ["~~~python", raw, "~~~"].join("\n");
      const { container, queryByRole } = render(<Renderer content={content} enableCode={false} />);
      const code = container.querySelector(".md-code-block > pre > code.md-code-block__code");
      expect(code?.textContent, container.innerHTML).toBe(raw);
      expect(queryByRole("button", { name: "Copy code" })).toBeNull();
    });
  },
);
