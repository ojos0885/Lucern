/**
 * ResizeObserver runs before paint. Defer layout writes to the next frame so
 * nested panes cannot invalidate their ancestors during the same delivery.
 * Keep first measurements synchronous in the callers that need them.
 */
export function observeReadingSize(
  elements: readonly (Element | null | undefined)[],
  measure: () => void,
  { watchWindow = false } = {},
) {
  let frame: number | null = null;
  const schedule = () => {
    if (frame !== null) return;
    frame = window.requestAnimationFrame(() => {
      frame = null;
      measure();
    });
  };
  const observer =
    typeof ResizeObserver === "undefined" ? null : new ResizeObserver(schedule);
  for (const element of elements) {
    if (element) observer?.observe(element);
  }
  // Viewport changes also move the snip toolbar without resizing its controls.
  if (watchWindow || !observer) window.addEventListener("resize", schedule);
  return () => {
    observer?.disconnect();
    if (watchWindow || !observer) window.removeEventListener("resize", schedule);
    if (frame !== null) window.cancelAnimationFrame(frame);
  };
}
