import React, { useLayoutEffect } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import {
  getPdfInkModeSnapshot,
  getServerPdfInkModeSnapshot,
  hydrateStudioChrome,
  resetStudioChromeForTest,
  setPdfInkMode,
} from "@/lib/studio-chrome";
import { ReadingRangeRegion } from "@/components/reading/workspace/ReadingLocatorRegion";

afterEach(() => {
  cleanup();
  window.localStorage.removeItem("deeptutor.studio.pdfInkMode");
  resetStudioChromeForTest();
});

describe("PDF desktop resume", () => {
  it("follows dark ink by default and respects an explicit original-paper setting on reload", () => {
    resetStudioChromeForTest();
    expect(getServerPdfInkModeSnapshot()).toBe("adaptive");
    hydrateStudioChrome();
    expect(getPdfInkModeSnapshot()).toBe("adaptive");
    expect(document.documentElement.dataset.pdfInk).toBe("adaptive");
    setPdfInkMode("paper");
    resetStudioChromeForTest();
    hydrateStudioChrome();
    expect(getPdfInkModeSnapshot()).toBe("paper");
    expect(document.documentElement.dataset.pdfInk).toBeUndefined();
  });

  it("does not miss a restore that completes between render and subscription", () => {
    let page = 1;
    const store = {
      get: () => page,
      set: (value: number) => { page = value; },
      subscribe: () => () => {},
    };
    function Resume() {
      useLayoutEffect(() => { store.set(5); }, []);
      return null;
    }
    render(
      <>
        <Resume />
        <ReadingRangeRegion store={store} material={null}>
          {(locator) => <output>{locator}</output>}
        </ReadingRangeRegion>
      </>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("5");
  });
});
