import { render, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";

it("renders the doubled-command probability formula as real math inside an answer button", async () => {
  const view = render(<button type="button"><RichInlineMarkdown content={String.raw`B. $Z=\\frac{X-\\mu}{\\sigma}$`} /></button>);
  await waitFor(() => expect(view.container.querySelector(".katex")).not.toBeNull());
  expect(view.container.querySelector(".katex-error")).toBeNull();
  expect(view.container.querySelector("annotation")?.textContent).toBe(String.raw`Z=\frac{X-\mu}{\sigma}`);
  expect(view.container.querySelector("button p, button a, button button")).toBeNull();
});

it("keeps model-written links noninteractive inside an answer option", () => {
  const view = render(<button type="button"><RichInlineMarkdown content="A. [Mean](https://example.com)" /></button>);
  expect(view.container.textContent).toContain("A. Mean");
  expect(view.container.querySelector("a")).toBeNull();
});
