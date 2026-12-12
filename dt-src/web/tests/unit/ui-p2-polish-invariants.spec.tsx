import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import {
  SLIDE_FILMSTRIP_COPY,
  VideoSlideFilmstrip,
} from "@/components/reading/workspace/VideoSlideFilmstrip";
import { ensureLanguage, initI18n } from "@/i18n/init";
import { hydrateDesktopShellBridge, resetStudioChromeForTest } from "@/lib/studio-chrome";

afterEach(cleanup);

describe("P2-02 slide filmstrip", () => {
  it.each(["en", "zh"] as const)("keeps metadata below the image and follows playback (%s)", async (lang) => {
    const i18n = initI18n(lang);
    await ensureLanguage(lang);
    const copy = SLIDE_FILMSTRIP_COPY[lang];
    const props = {
      materialId: "lecture",
      canExtractLocalVideo: true,
      canCaptureLive: false,
      onItemsUpdated: vi.fn(),
      onSeek: vi.fn(),
      onCaptureCurrent: vi.fn(),
      onAskSlide: vi.fn(),
      items: [
        { id: "one", timestamp: 3, time_label: "00:03", locator: 1, kind: "slide",
          image_url: "/api/slide/1", sharpness: 95, caption: "Matrix" },
        { id: "two", timestamp: 65, time_label: "01:05", locator: 7, kind: "captured",
          image_url: "/api/slide/2", sharpness: 93, caption: "Determinant" },
        { id: "three", timestamp: 130, time_label: "02:10", locator: 11, kind: "milestone",
          image_url: null, sharpness: 0, caption: "Summary" },
      ],
    };
    const { container, rerender } = render(<VideoSlideFilmstrip {...props} activeTime={4} />);
    const cards = container.querySelectorAll("[data-slide-card]");
    const labels = [copy.kindSlide, copy.kindCaptured, copy.kindMilestone];
    expect(cards).toHaveLength(3);
    expect(container.querySelectorAll("img")).toHaveLength(2);
    cards.forEach((card, i) => {
      const preview = card.querySelector("[data-slide-preview]")!;
      const meta = card.querySelector("[data-slide-meta]");
      expect(preview.nextElementSibling).toBe(meta);
      expect(meta).toHaveClass("dt-caption");
      expect(meta).toHaveTextContent(props.items[i].time_label);
      expect(meta).toHaveTextContent(labels[i]);
      expect(meta).not.toHaveClass("absolute");
      expect(card).toHaveClass("duration-short", "motion-reduce:transition-none");
      expect(card.outerHTML).not.toMatch(
        /backdrop-blur|scale-|transition-(?:all|transform)|duration-300|slate-|text-\[(?:9|10|11)(?:\.\d+)?px\]/,
      );
    });
    const current = () => container.querySelectorAll<HTMLButtonElement>('[aria-current="time"]');
    expect(current()).toHaveLength(1);
    expect(cards[0]).toContainElement(current()[0]);
    expect(cards[0]).toHaveClass("border-primary");
    expect(current()[0]).toHaveTextContent(i18n.t("studio.state.active"));
    fireEvent.click(cards[1].querySelector("[data-slide-meta]")!);
    expect(props.onSeek).toHaveBeenCalledWith(65, 7);
    rerender(<VideoSlideFilmstrip {...props} activeTime={66} />);
    expect(current()).toHaveLength(1);
    expect(cards[1]).toContainElement(current()[0]);
    expect(cards[0]).not.toHaveTextContent(i18n.t("studio.state.active"));
  });
});

describe("P2-04 desktop title bar", () => {
  const host = window as Window & { deeptutorDesktop?: unknown };
  const root = document.documentElement;

  afterEach(() => {
    delete host.deeptutorDesktop;
    resetStudioChromeForTest();
  });

  it("applies the same safe area to all title bars and removes it on a native or browser remount", () => {
    const { container } = render(
      <>
        <style>{readFileSync("app/studio-shell.css", "utf8")}</style>
        <nav className="dt-studio-header" />
        <div className="dt-mobile-toolbar" />
        <section className="reading-v2"><header /></section>
        <header data-desktop-titlebar="true" />
      </>,
    );
    const bars = container.querySelectorAll("nav, .dt-mobile-toolbar, header");
    const verify = (overlay: boolean) => {
      hydrateDesktopShellBridge();
      expect(root.hasAttribute("data-desktop-overlay")).toBe(overlay);
      bars.forEach((bar) => {
        expect(getComputedStyle(bar).paddingInlineEnd === "144px").toBe(overlay);
      });
    };
    host.deeptutorDesktop = { platform: "win32", hasTitleBarOverlay: false };
    verify(false);
    expect(root.dataset.desktopShell).toBe("true");
    expect(root.dataset.desktopPlatform).toBe("win32");

    host.deeptutorDesktop = { platform: "win32", hasTitleBarOverlay: true };
    verify(true);
    expect(root.dataset.desktopOverlay).toBe("true");
    host.deeptutorDesktop = { platform: "win32", hasTitleBarOverlay: false };
    verify(false);
    host.deeptutorDesktop = { platform: "darwin" };
    verify(false);
    expect(root.dataset.desktopPlatform).toBe("darwin");
    host.deeptutorDesktop = { hasTitleBarOverlay: "false" };
    verify(false);
    expect(root.dataset.desktopPlatform).toBeUndefined();

    host.deeptutorDesktop = { platform: "win32", hasTitleBarOverlay: true };
    verify(true);
    delete host.deeptutorDesktop;
    verify(false);
    expect(root.dataset.desktopPlatform).toBeUndefined();
    expect(root.dataset.desktopShell).toBeUndefined();
  });
});

describe("P2-05 synchronous chemistry", () => {
  const water = "$\\ce{H2O}$";

  it("produces the KaTeX glyphs before any effect can run", () => {
    initI18n("en");
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(<RichMarkdownRenderer content={water} enableMath />);
    expect(host.querySelector(".katex-html")).toHaveTextContent(/H.*2.*O/);
    expect(host.querySelector(".katex-error, .dt-math-error")).toBeNull();
    // MathML annotations intentionally retain TeX for copy and accessibility.
    host.querySelectorAll("annotation").forEach((node) => node.remove());
    expect(host).not.toHaveTextContent("\\ce{");
  });

  it("keeps source hidden while the outer Markdown chunk loads", async () => {
    const { container } = render(<MarkdownRenderer content={water} />);
    const visibleText = () => {
      const copy = container.cloneNode(true) as HTMLElement;
      copy.querySelectorAll("annotation").forEach((node) => node.remove());
      return copy.textContent;
    };
    expect(visibleText()).not.toContain("\\ce{");
    await waitFor(() => expect(container.querySelector(".katex-html")).toBeInTheDocument());
    expect(visibleText()).not.toContain("\\ce{");
  });
});
