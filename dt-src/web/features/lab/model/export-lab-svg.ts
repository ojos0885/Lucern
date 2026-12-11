/**
 * Strip interactive tangent handle elements from a live SVG node to produce a
 * clean, static, self-contained warm-paper SVG preview for snapshots & Notes.
 */
export function exportStaticLabSvg(svgEl: SVGSVGElement | null): string {
  if (!svgEl) return "";
  const clone = svgEl.cloneNode(true) as SVGSVGElement;
  clone.querySelectorAll("[data-lab-interactive-only]").forEach((el) => el.remove());
  clone.removeAttribute("class");
  if (!clone.getAttribute("xmlns")) {
    clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  }
  return clone.outerHTML;
}
