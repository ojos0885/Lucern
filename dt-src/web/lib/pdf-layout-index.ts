/** Measured page ratios survive scrolling and resizes outside the mounted window. */
export class PageLayoutIndex {
  readonly ratios: Float32Array;
  readonly tops: Float64Array;
  constructor(
    readonly count: number,
    readonly width: number,
    estimate: number,
    readonly gap = 16,
    private readonly measured?: Map<number, number>,
  ) {
    this.ratios = new Float32Array(count + 1).fill(estimate);
    this.tops = new Float64Array(count + 2);
    for (let n = 1; n <= count; n++) {
      this.ratios[n] = measured?.get(n) ?? estimate;
      this.tops[n + 1] = this.tops[n] + this.height(n) + gap;
    }
  }
  height(page: number) {
    return Math.round(this.width * this.ratios[page]);
  }
  get totalHeight() {
    return this.count ? Math.max(0, this.tops[this.count + 1] - this.gap) : 0;
  }
  setRatio(page: number, ratio: number) {
    if (page < 1 || page > this.count || !Number.isFinite(ratio) || ratio <= 0)
      return 0;
    this.measured?.set(page, ratio);
    const prior = this.height(page);
    this.ratios[page] = ratio;
    const delta = this.height(page) - prior;
    if (delta)
      for (let n = page + 1; n <= this.count + 1; n++) this.tops[n] += delta;
    return delta;
  }
  locatorAt(offset: number) {
    let first = 1;
    let last = this.count;
    while (first < last) {
      const middle = Math.ceil((first + last) / 2);
      if (this.tops[middle] <= offset) first = middle;
      else last = middle - 1;
    }
    return first;
  }
  /** Prefer a neighbour actually visible at an edge over offscreen prefetch. */
  exposedNeighbour(locator: number, scrollTop: number, viewportHeight: number) {
    if (!this.count || !this.width || !viewportHeight) return null;
    const top = this.tops[locator] + this.gap - scrollTop;
    const before = locator > 1 ? top - this.gap : 0;
    const after = locator < this.count ? viewportHeight - top - this.height(locator) - this.gap : 0;
    if (before <= 0 && after <= 0) return null;
    return before > after ? locator - 1 : locator + 1;
  }
  /** Capture against the committed geometry. A CSS zoom preview already
   * changes DOM rects, and a new layout can clamp scrollTop before paint. */
  anchorAt(scrollTop: number, viewportHeight: number) {
    if (!this.count || !this.width) return null;
    const y = scrollTop - this.gap;
    // The reader reports the page under the viewport centre. If only the
    // tail of its predecessor remains above it, pin the current page's top
    // at the same screen offset instead of enlarging that tail.
    let locator = this.locatorAt(y <= 0 ? y : y + viewportHeight / 2);
    if (locator < this.count && y >= this.tops[locator] + this.height(locator)) {
      locator += 1;
    }
    const inside = y - this.tops[locator];
    return {
      locator,
      fraction: Math.max(0, Math.min(1, inside / Math.max(1, this.height(locator)))),
      viewportOffset: Math.max(0, -inside),
    };
  }
  window(locator: number, jump?: number, radius = 3) {
    const safeRadius = Math.max(0, Math.trunc(radius));
    const result = new Set<number>();
    for (
      let p = Math.max(1, locator - safeRadius);
      p <= Math.min(this.count, locator + safeRadius);
      p++
    )
      result.add(p);
    if (jump && jump >= 1 && jump <= this.count) result.add(jump);
    return [...result].sort((a, b) => a - b);
  }
}
