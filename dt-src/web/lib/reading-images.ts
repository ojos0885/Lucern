/** One picture the viewer can show. */
export interface LightboxImage {
  src: string;
  alt: string;
}

function imageSource(node: HTMLImageElement) {
  return node.currentSrc?.trim() || node.getAttribute("src")?.trim();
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
  const selected = imageSource(clicked);
  if (!selected) return { images: [], index: 0 };
  const images: LightboxImage[] = [];
  let index = 0;
  for (const node of root?.querySelectorAll("img") ?? []) {
    const src = imageSource(node);
    if (!src || node.closest("a[href]")) continue;
    if (node === clicked) index = images.length;
    images.push({ src, alt: node.alt });
  }
  if (!images.length) images.push({ src: selected, alt: clicked.alt });
  return { images, index };
}
