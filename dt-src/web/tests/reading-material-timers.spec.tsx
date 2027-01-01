import { render, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { expect, it, vi } from "vitest";

import { ReaderPane } from "@/components/reading/ReaderPane";
import type { TextUnitViewProps } from "@/components/reading/TextUnitView";
import { initI18n } from "@/i18n/init";
import { loadReadingHistory } from "@/lib/reading-location-history";

initI18n("en");

const first = "aaaaaaaaaaaaaaaa";
const second = "bbbbbbbbbbbbbbbb";
const book = (id: string) => ({
  material_id: id, title: id, filename: id + ".md", mime: "text/markdown",
  render_mode: "text", unit: "section", unit_count: 2, has_raw_view: false, unit_refs: [],
});
const reading = {
  material: book(first), annotations: [], loading: false, error: "",
  openMaterial: vi.fn(), closeMaterial: vi.fn(), reportViewport: vi.fn(),
  saveMark: vi.fn(), removeMark: vi.fn(), mergeMark: vi.fn(),
  dismissError: vi.fn(), setError: vi.fn(),
};

vi.mock("@/context/ReadingContext", () => ({ useReading: () => reading }));
vi.mock("@/lib/reading-api", async (load) => ({
  ...(await load<Record<string, unknown>>()),
  getReadingPosition: vi.fn(async () => ({ locator: 1, source_anchor: "" })),
  saveReadingPosition: vi.fn(async () => ({ locator: 1 })),
}));
vi.mock("@/components/reading/TextUnitView", () => ({
  unitLabel: () => "section",
  TextUnitView: function TextUnitView({ onVisibleLocatorChange, jump }: TextUnitViewProps) {
    // As in the real view, the new, material-keyed child reports on mount.
    const locator = jump?.locator ?? 1;
    useEffect(() => { onVisibleLocatorChange?.(locator); }, [locator, onVisibleLocatorChange]);
    return null;
  },
}));

it("preserves the first viewport report when switching books after a section jump", async () => {
  const sessionId = "reader-timer-ownership";
  const onClose = vi.fn();
  const locations = () =>
    loadReadingHistory(sessionId).entries.map(({ materialId, locator }) => [materialId, locator]);
  const view = render(<ReaderPane sessionId={sessionId} onClose={onClose} />);
  await waitFor(() => expect(locations()).toEqual([[first, 1]]));
  const jump = { nonce: 1, locator: 2 };
  const pane = () => <ReaderPane sessionId={sessionId} onClose={onClose} externalJump={jump} />;
  view.rerender(pane());
  await waitFor(() => expect(locations()).toEqual([[first, 1], [first, 2]]));
  reading.material = book(second);
  view.rerender(pane());
  await waitFor(() => expect(locations()).toEqual([[first, 1], [first, 2], [second, 1]]));
  expect(loadReadingHistory(sessionId).index).toBe(2);
});
