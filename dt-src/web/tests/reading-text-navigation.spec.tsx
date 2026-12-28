import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createInstance } from "i18next";
import { I18nextProvider } from "react-i18next";

import en from "@/locales/en/app.json";
import zh from "@/locales/zh/app.json";
import { TextUnitView } from "@/components/reading/TextUnitView";
import { getMaterialMedia, getUnitText } from "@/lib/reading-api";

vi.mock("@/lib/reading-api", () => ({
  getUnitText: vi.fn(),
  getMaterialMedia: vi.fn(),
  materialMediaUrl: vi.fn(),
}));
vi.mock("@/components/common/RichMarkdownRenderer", () => ({ default: () => null }));
vi.mock("@recogito/text-annotator", () => ({
  createTextAnnotator: () => ({ destroy: vi.fn(), setAnnotations: vi.fn(), on: vi.fn() }),
}));

describe.each([
  { lng: "en", previous: "Previous Section", next: "Next Section" },
  { lng: "zh", previous: "上一节", next: "下一节" },
])("Markdown section navigation (#1641, $lng)", ({ lng, previous, next }) => {
  beforeEach(() => {
    vi.mocked(getMaterialMedia).mockResolvedValue([]);
  });

  it.each([true, false])("reaches the final unit and returns with headings=%s", async (headings) => {
    const units = [
      (headings ? "# Opening\n\n" : "") + "Opening paragraph.",
      "````markdown\n```python\n# This is code\n```\n````\nMiddle paragraph.",
      (headings ? "## Last section\n\n" : "") + "END OF DOCUMENT",
    ];
    vi.mocked(getUnitText).mockImplementation(async (_id, locator) => ({
      locator, unit: "section", text: units[locator - 1],
    }));
    const user = userEvent.setup();
    const i18n = createInstance();
    await i18n.init({
      lng,
      fallbackLng: false,
      keySeparator: false,
      resources: { en: { translation: en }, zh: { translation: zh } },
    });
    render(
      <I18nextProvider i18n={i18n}>
        <TextUnitView materialId="long-markdown" unit="section" unitCount={units.length}
          annotations={[]} jump={null} onSelection={vi.fn()} />
      </I18nextProvider>,
    );

    await screen.findByText("Opening paragraph.");
    expect(screen.getByRole("button", { name: previous })).toBeDisabled();
    for (let locator = 2; locator <= units.length; locator++) {
      await user.click(screen.getByRole("button", { name: next }));
      await waitFor(() => expect(getUnitText).toHaveBeenLastCalledWith("long-markdown", locator));
      const expected = locator === 2 ? "Middle paragraph." : "END OF DOCUMENT";
      await waitFor(() => expect(screen.getByRole("article")).toHaveTextContent(expected));
    }
    await screen.findByText("END OF DOCUMENT");
    expect(screen.getByRole("button", { name: next })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: previous }));
    await waitFor(() => expect(screen.getByRole("article")).toHaveTextContent("Middle paragraph."));
    expect(screen.getByRole("button", { name: next })).toBeEnabled();
  });
});
