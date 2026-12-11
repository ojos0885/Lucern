import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DeferredInlineMathText } from "@/shared/ui/DeferredInlineMathText";
import { DockedComposerBanner, SemanticCallout } from "@/shared/ui";
import { initI18n } from "@/i18n/init";

initI18n("en");

afterEach(cleanup);

describe("Track 1A: DeferredInlineMathText (Patch #12) & Phase V1 primitives", () => {
  it("skips KaTeX for currency spans ($50 to $100) while rendering real digit-headed math ($0 < x < 1$, $1 + 1 = 2$)", async () => {
    const currencyView = render(<DeferredInlineMathText text="Tickets cost $50 to $100 today." />);
    expect(currencyView.container.querySelector(".katex")).toBeNull();
    expect(currencyView.container.textContent).toBe("Tickets cost $50 to $100 today.");
    currencyView.unmount();

    const mathView = render(
      <DeferredInlineMathText text="Interval $0 < x < 1$ and identity $1 + 1 = 2$ hold." />,
    );
    await waitFor(
      () => {
        expect(mathView.container.querySelectorAll(".katex").length).toBe(2);
      },
      { timeout: 6000 },
    );
  });

  it("renders SemanticCallout tones with semantic surfaces and no thick left border or yellow highlight", () => {
    const { container } = render(
      <>
        <SemanticCallout tone="warning" title="Careful">
          Check citation status.
        </SemanticCallout>
        <SemanticCallout tone="danger">Export blocked.</SemanticCallout>
      </>,
    );
    expect(screen.getByRole("status")).toHaveClass("bg-warning-surface");
    expect(screen.getByRole("alert")).toHaveClass("text-destructive");
    expect(container.innerHTML).not.toContain("border-l-4");
    expect(container.innerHTML).not.toContain("#FFDD00");
  });

  it("renders DockedComposerBanner and guards Escape dismissal against CJK IME composition", () => {
    const onDismiss = vi.fn();
    const onPrimary = vi.fn();
    render(
      <DockedComposerBanner
        tone="info"
        title="Ready to apply"
        description="Review inline changes"
        primaryAction={{ label: "Apply", onClick: onPrimary }}
        onDismiss={onDismiss}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(onPrimary).toHaveBeenCalledTimes(1);

    // During IME composition, Escape must NOT dismiss the banner
    fireEvent.keyDown(window, { key: "Escape", isComposing: true, keyCode: 229 });
    expect(onDismiss).not.toHaveBeenCalled();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
