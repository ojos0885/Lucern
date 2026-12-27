import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render, waitFor } from "@testing-library/react";
import ts from "typescript";
import { afterEach, describe, expect, it } from "vitest";

import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import { initI18n } from "@/i18n/init";

initI18n("en");
afterEach(cleanup);

// Verify the real TeX annotations. A broken delimiter can silently turn prose
// into math without ever producing a KaTeX error element.
const renderers = {
  "components/common/RichInlineMarkdown.tsx": (text: string) => <RichInlineMarkdown content={text} />,
  "components/common/RichMarkdownRenderer.tsx": (text: string) => (
    <RichMarkdownRenderer content={text} enableMath />
  ),
};

describe("currency in math-enabled Markdown", () => {
  it("covers each production entry point that loads remark-math", () => {
    const files: string[] = [];
    function visit(dir: string) {
      for (const item of readdirSync(dir, { withFileTypes: true })) {
        const file = join(dir, item.name);
        if (item.isDirectory()) {
          visit(file);
        } else if (item.isFile() && /\.[cm]?[jt]sx?$/.test(item.name)) {
          const source = readFileSync(file, "utf8");
          if (!source.includes("remark-math")) continue;
          const imports = ts.preProcessFile(source, true, true).importedFiles;
          if (imports.some((entry) => entry.fileName === "remark-math")) files.push(file.replaceAll("\\", "/"));
        }
      }
    }

    for (const root of ["app", "components", "context", "features", "hooks", "i18n", "lib", "shared"]) visit(root);
    expect(files.sort()).toEqual(Object.keys(renderers).sort());
  });

  it.each(Object.entries(renderers))("keeps the price, explanation and change distinct in %s", async (_, view) => {
    const text = "You paid $\\$12$ for a $\\$9$ ticket, so your change is $12 - 9 = \\$3$.";
    const { container } = render(view(text));
    const formulas = () =>
      Array.from(container.querySelectorAll('.katex annotation[encoding="application/x-tex"]'), (el) => el.textContent);
    await waitFor(() => expect(formulas()).toEqual(["\\$12", "\\$9", "12 - 9 = \\$3"]));
    expect(container).toHaveTextContent("ticket, so your change is");
    expect(container.querySelector(".katex-error, .dt-math-error")).toBeNull();
  });
});
