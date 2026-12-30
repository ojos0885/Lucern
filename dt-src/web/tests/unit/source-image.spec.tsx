import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createMarkdownComponents, isSafeLocalImage } from "@/components/common/markdown-components";
import { SourceImage } from "@/shared/ui/SourceImage";

it("never creates an image for an empty or whitespace-only source", () => {
  const view = render(<SourceImage src="" alt="Preview" />);
  expect(view.container.querySelector("img")).toBeNull();
  view.rerender(<SourceImage src="   " alt="Preview" />);
  expect(view.container.querySelector("img")).toBeNull();
});

it.each([
  "/api/knowledge-bases/kb/visual-assets/known",
  "blob:https://example.org/4fbaf509",
  "data:image/png;base64,AAAA",
])("keeps original source, accessible text, dimensions and error handling for %s", (src) => {
  const onError = vi.fn();
  render(
    <SourceImage src={src} alt="Source page" width={184} height={112} onErrorCapture={onError} />,
  );
  const image = screen.getByRole("img", { name: "Source page" });
  expect(image).toHaveAttribute("src", src);
  expect((image as HTMLImageElement).src).toBe(new URL(src, document.baseURI).href);
  expect(image).not.toHaveAttribute("srcset");
  expect(image).toHaveAttribute("width", "184");
  expect(image).toHaveAttribute("height", "112");
  fireEvent.error(image);
  expect(onError).toHaveBeenCalledOnce();
});

it("retains a loaded image when its error callback changes", () => {
  const first = vi.fn();
  const second = vi.fn();
  const view = render(<SourceImage src="/figure.png" alt="Scan" onErrorCapture={first} />);
  const image = screen.getByRole("img", { name: "Scan" }) as HTMLImageElement;
  const assign = vi.spyOn(image, "src", "set");
  view.rerender(<SourceImage src="/figure.png" alt="Scan" onErrorCapture={second} />);
  expect(screen.getByRole("img", { name: "Scan" })).toBe(image);
  expect(assign).not.toHaveBeenCalled();
  fireEvent.error(image);
  expect(first).not.toHaveBeenCalled();
  expect(second).toHaveBeenCalledOnce();
});

it("keeps the markdown allowlist, source lines and lazy loading", () => {
  const { img: Image } = createMarkdownComponents({
    imagePolicy: isSafeLocalImage,
    trackSourceLines: true,
  });
  if (!Image || typeof Image === "string") throw new Error("Missing image renderer");
  const position = { start: { line: 3, column: 1 }, end: { line: 3, column: 7 } };
  const view = render(
    <Image
      src=" /asset.png "
      node={{ type: "element", tagName: "img", properties: {}, children: [], position }}
      alt="Scan"
    />,
  );
  const image = screen.getByRole("img", { name: "Scan" });
  expect(image).toHaveAttribute("src", "/asset.png");
  expect(image).toHaveAttribute("data-source-line", "3");
  expect(image).toHaveAttribute("loading", "lazy");
  for (const src of ["", "  ", "//other.example/asset.jpg", "https://other.example/asset.jpg"]) {
    view.rerender(<Image src={src} alt="Blocked" />);
    expect(view.container.querySelector("img")).toBeNull();
    expect(screen.getByText("Blocked")).toBeVisible();
  }
});
