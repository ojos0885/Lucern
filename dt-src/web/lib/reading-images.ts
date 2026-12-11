/** One picture the viewer can show. */
export interface LightboxImage {
  src: string;
  alt: string;
}

/**
 * The pictures a reader can step through, and which one was clicked.
 *
 * Indexed by clicked DOM node rather than `src` so repeated occurrences of the
 * same image step cleanly to the exact clicked instance.
 */
export function collectLightboxImages(
  root: ParentNode | null | undefined,
  clicked: HTMLImageElement,
): { images: LightboxImage[]; index: number } {
  const nodes = Array.from(root?.querySelectorAll("img") ?? []).filter(
    (node) =>
      !node.closest("a[href]") &&
      Boolean(node.currentSrc || node.getAttribute("src")),
  );
  const images = nodes.map((node) => ({
    src: node.currentSrc || node.getAttribute("src") || "",
    alt: node.getAttribute("alt") ?? "",
  }));

  const nodeIndex = nodes.indexOf(clicked);
  const index = nodeIndex < 0 ? 0 : nodeIndex;

  if (images.length === 0) {
    const src = clicked.currentSrc || clicked.getAttribute("src") || "";
    return { images: [{ src, alt: clicked.alt }], index: 0 };
  }
  return { images, index: Math.min(index, images.length - 1) };
}
