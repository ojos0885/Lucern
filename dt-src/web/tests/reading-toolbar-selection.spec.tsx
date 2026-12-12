import {
  act,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getReadingPosition, saveReadingPosition } from "@/lib/reading-api";
import { initI18n } from "@/i18n/init";

initI18n("en");

const api = vi.hoisted(() => ({
  runReadingExtension: vi.fn(
    async (
      _materialId: string,
      _extensionId: string,
      _actionId: string,
      _body: { locator: number; selection: string; locale: string },
    ) => ({
      type: "card",
      title: "Translation",
      message: "",
      payload: { translation: "斜率" },
    }),
  ),
  listReadingExtensions: vi.fn(async () => [
    {
      id: "translation",
      version: "1.0.0",
      name: "Translation",
      actions: [
        {
          id: "translate_zh",
          label: "Translate to Chinese",
          requires: ["selection"],
        },
      ],
      result_types: ["card"],
    },
  ]),
}));

/** The document view is stubbed down to "report this selection upward". */
const view = vi.hoisted(() => ({
  mark: null as null | ((annotation: import("@/lib/reading-api").AnnotationItem) => void),
  select: null as null | ((payload: unknown) => void),
  locate: null as null | ((locator: number) => void),
  progress: null as null | ((percentage: number | null) => void),
}));

vi.mock("@/lib/reading-api", async (importOriginal) => ({
  ...(await importOriginal<Record<string, unknown>>()),
  ...api,
  fetchExport: vi.fn(),
  getMaterial: vi.fn(async () => null),
  getReadingPosition: vi.fn(async () => ({ locator: 1, source_anchor: "" })),
  saveReadingPosition: vi.fn(),
}));

vi.mock("@/components/reading/PdfDocumentView", () => ({
  PdfDocumentView: ({
    onSelection,
    onAnnotationClick,
    onVisibleLocatorChange,
    jump,
  }: {
    jump?: { locator: number } | null;
    onSelection: (payload: unknown) => void;
    onAnnotationClick: (annotation: import("@/lib/reading-api").AnnotationItem) => void;
    onVisibleLocatorChange?: (locator: number) => void;
  }) => {
    view.select = onSelection;
    view.mark = onAnnotationClick;
    if (onVisibleLocatorChange) view.locate = onVisibleLocatorChange;
    return <div data-testid="doc" data-jump={jump?.locator} />;
  },
}));

// The workspace provider asks who the learner is; an adult reader is the
// case under test, so there is no learner policy to find.
vi.mock("@/lib/auth", () => ({
  fetchAuthStatus: vi.fn(async () => null),
}));

vi.mock("@/components/reading/EpubDocumentView", () => ({
  EpubDocumentView: ({ onVisibleLocatorChange, onProgressChange }: {
    onVisibleLocatorChange: (locator: number) => void;
    onProgressChange: (percentage: number | null) => void;
  }) => {
    view.locate = onVisibleLocatorChange;
    view.progress = onProgressChange;
    return <div data-testid="epub" />;
  },
}));

vi.mock("@/components/reading/TextUnitView", () => ({
  TextUnitView: () => null,
  unitLabel: () => "page",
}));

vi.mock("@/components/reading/AnnotationList", () => ({
  AnnotationList: () => null,
}));

const material = {
  material_id: "m1",
  title: "Understanding Deep Learning",
  filename: "udl.pdf",
  unit: "page",
  mime: "application/pdf",
  render_mode: "raw",
  has_raw_view: true,
  unit_count: 10,
  unit_refs: [{ locator: 1, title: "Opening" }, { locator: 2, title: "Final chapter" }],
};

const mark = {
  annotation_id: "saved-mark", locator: 4, kind: "highlight" as const,
  color: "yellow" as const, quote: "A selected passage", note: "", rects: [],
  source_anchor: "", author: "user" as const, created_at: 1, updated_at: 1,
};
const markApi = vi.hoisted(() => ({ save: vi.fn(), remove: vi.fn(), merge: vi.fn() }));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material,
    annotations: [mark],
    loading: false,
    error: "",
    openMaterial: vi.fn(),
    closeMaterial: vi.fn(),
    saveMark: markApi.save,
    removeMark: markApi.remove,
    mergeMark: markApi.merge,
    dismissError: vi.fn(),
    setError: vi.fn(),
    reportViewport: vi.fn(),
  }),
}));

const { READER_ASK_EVENT, ReaderPane } = await import(
  "@/components/reading/ReaderPane"
);
const { READER_ACTION_EVENT, READER_TURN_END_EVENT } = await import(
  "@/lib/reading-reader-action"
);
const { ReadingActionsProvider } = await import(
  "@/components/reading/ReadingActionsProvider"
);

describe("reading toolbar with a live selection", () => {
  beforeEach(() => {
    window.localStorage.removeItem("dt.reader.autoJump");
    api.runReadingExtension.mockClear();
    view.select = null;
    view.mark = null;
    view.locate = null;
    markApi.merge.mockReset();
    markApi.remove.mockReset().mockResolvedValue(true);
    markApi.save.mockReset().mockImplementation(async (_draft, _optimistic, onSaved) => { onSaved?.(mark); return true; });
  });

  it("offers direct deletion when a page highlight is clicked, even without the sidebar", async () => {
    render(<ReaderPane onClose={() => undefined} ownAnnotationList={false} />);
    await waitFor(() => expect(view.mark).not.toBeNull());
    act(() => view.mark?.(mark));
    const actions = screen.getByRole("region", { name: "Annotation actions" });
    await userEvent.click(within(actions).getByRole("button", { name: "Delete annotation" }));
    expect(markApi.remove).toHaveBeenCalledWith(mark);
    await waitFor(() => expect(screen.queryByRole("region", { name: "Annotation actions" })).toBeNull());
  });

  it("keeps the action available after a failed deletion", async () => {
    markApi.remove.mockResolvedValue(false);
    render(<ReaderPane onClose={() => undefined} ownAnnotationList={false} />);
    await waitFor(() => expect(view.mark).not.toBeNull());
    act(() => view.mark?.(mark));
    await userEvent.click(screen.getByRole("button", { name: "Delete annotation" }));
    expect(screen.getByRole("button", { name: "Delete annotation" })).toBeEnabled();
  });

  it("undoes a newly saved mark using the server id instead of the temporary id", async () => {
    render(<ReaderPane onClose={() => undefined} ownAnnotationList={false} />);
    await waitFor(() => expect(view.select).not.toBeNull());
    act(() => view.select?.({ locator: 4, quote: "A selected passage", rects: [], anchor: { x: 100, y: 200 } }));
    await userEvent.click(screen.getByRole("button", { name: /^Highlight$/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Undo mark" }));
    expect(markApi.remove).toHaveBeenCalledWith(expect.objectContaining({ annotation_id: "saved-mark" }));
  });

  it("dismisses actions without deleting the mark on Escape", async () => {
    render(<ReaderPane onClose={() => undefined} ownAnnotationList={false} />);
    await waitFor(() => expect(view.mark).not.toBeNull());
    act(() => view.mark?.(mark));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("region", { name: "Annotation actions" })).toBeNull();
    expect(markApi.remove).not.toHaveBeenCalled();
  });

  /**
   * The regression. `AnnotationPopover` dismisses itself on a document-level,
   * CAPTURE-phase pointerdown, and that used to clear the reader's selection.
   * Pressing a toolbar button therefore disabled it between `pointerdown` and
   * `click` — and a disabled control receives neither — so 翻译成中文 and the
   * three other selection-gated actions did nothing at all, silently.
   */
  it("runs a selection-gated action when the button is pressed", async () => {
    const user = userEvent.setup();
    render(<ReaderPane onClose={() => undefined} />);

    await waitFor(() => expect(view.select).not.toBeNull());
    act(() =>
      view.select?.({
        locator: 4,
        quote: "the slope of the line",
        rects: [],
        anchor: { x: 100, y: 200 },
      }),
    );

    const button = await screen.findByRole("button", {
      name: "Translate to Chinese",
    });
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);

    await waitFor(() => expect(api.runReadingExtension).toHaveBeenCalled());
    const call = api.runReadingExtension.mock.calls[0];
    expect(call).toBeDefined();
    const [materialId, extensionId, actionId, body] = call;
    expect(materialId).toBe("m1");
    expect(extensionId).toBe("translation");
    expect(actionId).toBe("translate_zh");
    expect(body.selection).toBe("the slope of the line");
    // The selection's own unit, not the scroll-derived viewport locator: the
    // server verifies the quote against the text of the unit it is told about
    // and 400s when they disagree.
    expect(body.locator).toBe(4);
  });

  it("keeps secondary reading tools behind the more menu", async () => {
    const user = userEvent.setup();
    render(
      <ReaderPane
        onClose={() => undefined}
        onToggleBookmark={() => undefined}
      />,
    );

    const more = await screen.findByRole("button", { name: "More" });
    // At every width now, not only on phones: history, auto-jump and export
    // are settings and once-a-session actions, not toolbar buttons.
    expect(more.className).not.toContain("md:hidden");
    expect(
      screen.queryByRole("button", { name: /Export annotated file/ }),
    ).not.toBeInTheDocument();
    expect(more).toHaveAttribute("aria-haspopup", "menu");
    expect(
      screen.getByRole("button", { name: /Bookmark this page/ }),
    ).toBeVisible();

    await user.click(more);
    const menu = screen.getByRole("menu", { name: "More" });
    const autoJump = within(menu).getByRole("menuitemcheckbox", {
      name: /Auto-jump off/,
    });
    expect(autoJump.getAttribute("aria-checked")).toBe("false");
    expect(within(menu).getAllByRole("menuitemcheckbox")[0]).toHaveFocus();

    await user.click(autoJump);
    expect(
      within(menu).getByRole("menuitemcheckbox", { name: /Auto-jump on/ }),
    ).toHaveAttribute("aria-checked", "true");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu", { name: "More" })).not.toBeInTheDocument();
    expect(more).toHaveFocus();
  });

  it("defaults autoJump to false and ignores background READER_ACTION_EVENT jumps", async () => {
    render(<ReaderPane onClose={() => undefined} />);
    await waitFor(() => expect(view.locate).not.toBeNull());
    act(() => view.locate?.(4));

    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: { material_id: "m1", reader_action: "goto", locator: 9 },
        }),
      );
    });
    expect(screen.getByTestId("doc")).not.toHaveAttribute("data-jump", "9");
  });

  it("protects snip and selection ask turns from READER_ACTION_EVENT and READER_TURN_END_EVENT even when autoJump is enabled", async () => {
    window.localStorage.setItem("dt.reader.autoJump", "1");
    render(
      <div>
        <ReaderPane onClose={() => undefined} />
        <article role="article">
          <a href="#dt-locator-8">p.8</a>
        </article>
      </div>,
    );
    await waitFor(() => expect(view.locate).not.toBeNull());
    act(() => view.locate?.(4));

    // 1. Snip ask arms turn protection; background goto must not hijack page 4, while annotate still merges.
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            locator: 4,
            quote: "[p.4]",
            prompt: "Explain exercise 4",
            attachments: [{ type: "image", filename: "snip.png", base64: "AA==" }],
          },
        }),
      );
    });
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: {
            material_id: "m1",
            reader_action: "annotate",
            locator: 2,
            annotation: { annotation_id: "ann-1", locator: 2, quote: "Thm" },
          },
        }),
      );
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: { material_id: "m1", reader_action: "goto", locator: 9 },
        }),
      );
    });
    expect(markApi.merge).toHaveBeenCalledWith(expect.objectContaining({ annotation_id: "ann-1" }));
    expect(screen.getByTestId("doc")).not.toHaveAttribute("data-jump", "9");

    // 2. Turn-end fallback is also suppressed for the protected turn, then clears for later unprotected turns.
    await act(async () => {
      window.dispatchEvent(
        new CustomEvent(READER_TURN_END_EVENT, { detail: { moved: false } }),
      );
      // Let the pending page prompt settle across the 120ms turn-end fallback.
      await new Promise((resolve) => setTimeout(resolve, 160));
    });
    expect(screen.getByTestId("doc")).not.toHaveAttribute("data-jump", "8");

    // 3. After turn end clears the guard, a normal unprotected turn can auto-jump when autoJump is on.
    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: { material_id: "m1", reader_action: "goto", locator: 7 },
        }),
      );
    });
    expect(screen.getByTestId("doc")).toHaveAttribute("data-jump", "7");

    // 4. Deferred ReadingComposer selection ask also arms turn protection until turn end.
    act(() => {
      window.dispatchEvent(new CustomEvent("dt:reader-ask-submitted", { detail: { locator: 7, quote: "Selected" } }));
      window.dispatchEvent(
        new CustomEvent(READER_ACTION_EVENT, {
          detail: { material_id: "m1", reader_action: "goto", locator: 2 },
        }),
      );
    });
    expect(screen.getByTestId("doc")).toHaveAttribute("data-jump", "7");
  });

  it("jumps on explicit citation clicks and dt:citation-jump pills, showing a 1-click return strip", async () => {
    const user = userEvent.setup();
    render(
      <div>
        <ReaderPane onClose={() => undefined} />
        <a href="#dt-locator-8">Jump p.8</a>
      </div>,
    );
    await waitFor(() => expect(view.locate).not.toBeNull());
    act(() => view.locate?.(4));

    await user.click(screen.getByRole("link", { name: "Jump p.8" }));
    await waitFor(() =>
      expect(screen.getByTestId("doc")).toHaveAttribute("data-jump", "8"),
    );

    const returnBar = await screen.findByTestId("reader-citation-return-bar");
    expect(returnBar).toHaveTextContent("Return to source");
    expect(returnBar).toHaveTextContent("Page 4");

    await user.click(screen.getByTestId("reader-citation-return-btn"));
    expect(screen.getByTestId("doc")).toHaveAttribute("data-jump", "4");
    expect(screen.queryByTestId("reader-citation-return-bar")).toBeNull();

    // Also supports dt:citation-jump pill events
    act(() => view.locate?.(3));
    act(() => {
      window.dispatchEvent(
        new CustomEvent("dt:citation-jump", {
          detail: { source: "Understanding Deep Learning", page: 9 },
        }),
      );
    });
    expect(screen.getByTestId("doc")).toHaveAttribute("data-jump", "9");
    expect(await screen.findByTestId("reader-citation-return-bar")).toHaveTextContent("Page 3");
  });

  /**
   * Inside a workspace the selection's verbs are on the popover, and they
   * are messages in the reading conversation: the popover hands the passage
   * and the words to the workspace instead of running an extension with its
   * own model call and its own result card.
   */
  it("sends selection actions to the reading conversation", async () => {
    const user = userEvent.setup();
    const asks: Array<Record<string, unknown>> = [];
    const onAsk = (event: Event) =>
      asks.push((event as CustomEvent<Record<string, unknown>>).detail);
    window.addEventListener(READER_ASK_EVENT, onAsk);
    render(
      <ReadingActionsProvider materialId="m1" locator={1}>
        <ReaderPane onClose={() => undefined} />
      </ReadingActionsProvider>,
    );

    await waitFor(() => expect(view.select).not.toBeNull());
    act(() =>
      view.select?.({
        locator: 4,
        quote: "the slope of the 3 line",
        // What the page view recovers once the margin line number is gone.
        text: "the slope of the line",
        rects: [],
        anchor: { x: 100, y: 200 },
      }),
    );

    const popover = await screen.findByRole("dialog", {
      name: "Annotate selection",
    });
    const translate = await within(popover).findByRole("button", {
      name: "Translate this passage into Chinese",
    });
    expect(translate).toHaveTextContent("Translate");
    expect(
      within(popover).getByRole("button", { name: "Ask about this" }),
    ).toBeVisible();
    // The extension the prompt replaced is not offered a second time.
    expect(
      within(popover).queryByRole("button", { name: "Translate to Chinese" }),
    ).not.toBeInTheDocument();
    await user.click(translate);

    window.removeEventListener(READER_ASK_EVENT, onAsk);
    expect(asks).toEqual([
      expect.objectContaining({
        quote: "the slope of the line",
        locator: 4,
        prompt: "Translate this passage into Chinese",
      }),
    ]);
    expect(api.runReadingExtension).not.toHaveBeenCalled();
    // The popover closes once the question is on its way.
    expect(
      screen.queryByRole("dialog", { name: "Annotate selection" }),
    ).not.toBeInTheDocument();
  });
});

it("shows real EPUB progress inside the final chapter rather than declaring completion (#1673)", async () => {
  material.render_mode = "epub";
  material.unit_count = 2;
  try {
    render(<ReaderPane onClose={() => undefined} />);
    await waitFor(() => expect(view.locate).not.toBeNull());
    act(() => view.locate?.(2));
    expect(screen.getByText("Final chapter")).toBeVisible();
    expect(screen.queryByText("· 100%")).not.toBeInTheDocument();
    act(() => view.progress?.(0.62));
    expect(screen.getByText("· 62%")).toBeVisible();
    act(() => view.progress?.(0.73));
    expect(screen.getByText("· 73%")).toBeVisible();
    act(() => view.progress?.(1));
    expect(screen.getByText("· 100%")).toBeVisible();
  } finally {
    material.render_mode = "raw";
    material.unit_count = 10;
  }
});

it("reopens the PDF at its saved physical page and keeps the EPUB renderer in charge of its CFI", async () => {
  const read = vi.mocked(getReadingPosition);
  const write = vi.mocked(saveReadingPosition);
  read.mockClear().mockResolvedValueOnce({ locator: 7, source_anchor: "", percentage: 0.6, updated_at: 42 });
  write.mockClear();
  const pdf = render(<ReaderPane onClose={() => undefined} />);
  await waitFor(() => expect(screen.getByTestId("doc")).toHaveAttribute("data-jump", "7"));
  expect(read).toHaveBeenCalledWith("m1");
  expect(write).not.toHaveBeenCalled();
  pdf.unmount();
  read.mockClear();
  material.render_mode = "epub";
  try {
    render(<ReaderPane onClose={() => undefined} />);
    expect(await screen.findByTestId("epub")).toBeVisible();
    expect(read).not.toHaveBeenCalled();
    expect(write).not.toHaveBeenCalled();
  } finally {
    material.render_mode = "raw";
  }
});
