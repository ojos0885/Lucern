import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StickyPinTray, READER_PIN_SNIP_EVENT } from "@/components/reading/StickyPinTray";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (_key: string, opts?: Record<string, unknown>) =>
      (typeof opts?.defaultValue === "string" ? opts.defaultValue : _key),
    i18n: { language: "en" },
  }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("R82-B2 Reader StickyPinTray", () => {
  it("renders StickyPinTray on READER_PIN_SNIP_EVENT and jumps back on click", () => {
    const onJump = vi.fn();
    render(<StickyPinTray onJumpToLocator={onJump} />);

    act(() => {
      window.dispatchEvent(
        new CustomEvent(READER_PIN_SNIP_EVENT, {
          detail: {
            locator: 3,
            label: "Fig 2 · p.3",
            imageDataUrl: "data:image/png;base64,AAAA",
            bbox: [100, 100, 500, 400],
          },
        }),
      );
    });

    expect(screen.getByTestId("sticky-pin-tray")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Fig 2/i }));
    expect(onJump).toHaveBeenCalledWith(3, [100, 100, 500, 400]);
  });
});
