import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { SlideRichMathText } from "@/components/shared/SlideRichMathText";
import SlideDeckPreview from "@/components/chat/preview/previewers/SlideDeckPreview";

describe("M6 SlideRichMathText & SlideDeckPreview KaTeX Support", () => {
  it("renders inline **bold**, *italic*, `code`, and KaTeX without raw marker leaks", () => {
    const { container } = render(
      <div data-testid="slide-rich-math-host">
        <SlideRichMathText
          text="**Key Result**: reaches $95.4\\%$ on **MMLU**.\nOptimal $x^* + y^*$ achieves *strong* gain with `adam_w` ($100 to $50)."
          accentHex="#A84B18"
        />
      </div>,
    );

    const host = screen.getByTestId("slide-rich-math-host");
    const strongTexts = Array.from(host.querySelectorAll("strong")).map(
      (el) => el.textContent,
    );
    expect(strongTexts).toContain("Key Result");
    expect(strongTexts).toContain("MMLU");
    expect(host.querySelector("em")?.textContent).toBe("strong");
    expect(host.querySelector("code")?.textContent).toBe("adam_w");
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(host.textContent).toContain("$100 to $50");
    expect(host.textContent).not.toContain("**");
    expect(host.textContent).not.toContain("`adam_w`");
  });

  it("handles CJK/punctuation currency + compact math, nested emphasis, and escaped stars", () => {
    const { container } = render(
      <div data-testid="slide-rich-math-adv">
        <SlideRichMathText
          text={
            "预算$100实现$x^*+y^*$优化，在**MMLU**上达到$95.4\\%$\nCost $100—$a*b*c$ with **bold with *italic* inside** and **\\*star\\***"
          }
          accentHex="#A84B18"
        />
      </div>,
    );

    const host = screen.getByTestId("slide-rich-math-adv");
    expect(container.querySelectorAll(".katex").length).toBe(3);
    expect(host.textContent).toContain("预算$100实现");
    expect(host.textContent).toContain("Cost $100—");
    expect(host.querySelector("strong em")?.textContent).toBe("italic");
    expect(host.textContent).toContain("*star*");
    expect(host.textContent).not.toContain("\\*");
    expect(host.textContent).not.toContain("**");
  });

  it("renders bold emphasis and KaTeX cleanly in SlideDeckPreview fallback bullets", () => {
    render(
      <SlideDeckPreview
        filename="journal_club.pptx"
        initialSpec={{
          scenario: "paper_journal_club",
          deck_title: "Evaluation Deck",
          slides: [
            {
              index: 1,
              layout: "bullets",
              title: "**Main** Results with $\\alpha = 0.05$",
              bullets: [
                "**Key Result**: reaches $95.4\\%$ on **MMLU** using `AdamW`.",
              ],
              speaker_notes: "Check **variance** under $\\sigma^2$.",
              anchors: [],
            },
          ],
        }}
      />,
    );

    const stage = screen.getByTestId("slide-deck-stage");
    const previewRoot = screen.getByTestId("slide-deck-preview");
    const strongs = Array.from(stage.querySelectorAll("strong")).map(
      (el) => el.textContent,
    );
    expect(strongs).toContain("Key Result");
    expect(strongs).toContain("MMLU");
    expect(stage.querySelector("code")?.textContent).toBe("AdamW");
    expect(stage.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(stage.textContent).not.toContain("**");
    // Slide tablist and deck title must also parse emphasis without leaking raw `**`
    expect(previewRoot.textContent).not.toContain("**");
  });

  it("renders 16:9 stage, speaker notes, slide navigation, and clickable page anchors", () => {
    const onJump = vi.fn();
    render(
      <SlideDeckPreview
        filename="talk.pptx"
        initialSpec={{
          scenario: "cowriter_talk_deck",
          deck_title: "My Talk",
          slides: [
            {
              index: 1,
              layout: "split_media",
              title: "Architecture",
              bullets: ["Point 1"],
              speaker_notes: "Explain encoder flow carefully.",
              anchors: [
                {
                  kind: "pdf_source",
                  material_id: "mat-9",
                  physical_page: 4,
                  label: "[p.4 Fig.2]",
                  quote: "[Source figure] Fig. 2",
                },
              ],
            },
            {
              index: 2,
              layout: "bullets",
              title: "Results",
              bullets: ["Point 2"],
              anchors: [],
            },
          ],
        }}
        onJumpToAnchor={onJump}
      />,
    );

    expect(screen.getByTestId("slide-deck-stage")).toHaveClass("aspect-video");
    fireEvent.click(screen.getByTestId("slide-speaker-notes-toggle"));
    expect(screen.getByTestId("slide-speaker-notes-body")).toHaveTextContent(
      "Explain encoder flow carefully.",
    );

    fireEvent.click(screen.getByTestId("slide-anchor-btn-0"));
    expect(onJump).toHaveBeenCalledWith(
      expect.objectContaining({
        kind: "pdf_source",
        materialId: "mat-9",
        physicalPage: 4,
      }),
    );

    fireEvent.click(screen.getByTestId("slide-next-btn"));
    expect(screen.getByTestId("slide-deck-stage")).toHaveTextContent("Results");
  });

  it("omits non-table non-latex media items without caption instead of leaking raw snake_case m.kind", () => {
    render(
      <SlideDeckPreview
        filename="deck.pptx"
        initialSpec={{
          scenario: "paper_journal_club",
          deck_title: "Media Test",
          slides: [
            {
              index: 1,
              layout: "split_media",
              title: "Visual Slide",
              bullets: ["Key point"],
              media: [
                {
                  kind: "pdf_crop",
                  material_id: "mat-1",
                  physical_page: 2,
                },
                {
                  kind: "asset_ref",
                  caption: "Figure 1: Energy spectrum",
                },
              ],
              anchors: [],
            },
          ],
        }}
      />,
    );

    const stage = screen.getByTestId("slide-deck-stage");
    expect(stage).toHaveTextContent("Figure 1: Energy spectrum");
    expect(stage.textContent).not.toContain("pdf_crop");
    expect(stage.textContent).not.toContain("asset_ref");
  });
});
