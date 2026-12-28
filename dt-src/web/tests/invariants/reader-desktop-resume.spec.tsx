import React, { useLayoutEffect } from "react";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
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
  vi.useRealTimers();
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

  it("cancels pending chapter updates when switching documents", () => {
    vi.useFakeTimers();
    function makeStore(initial: number) {
      let page = initial;
      const listeners = new Set<() => void>();
      return {
        get: () => page,
        set(next: number) { page = next; listeners.forEach(notify => notify()); },
        subscribe(notify: () => void) {
          listeners.add(notify);
          return () => { listeners.delete(notify); };
        },
      };
    }
    const a = makeStore(1);
    const b = makeStore(7);
    const view = (store: typeof a) => (
      <ReadingRangeRegion store={store} material={null}>
        {locator => <output>{locator}</output>}
      </ReadingRangeRegion>
    );
    const { rerender } = render(view(a));
    act(() => a.set(5));
    rerender(view(b));
    expect(screen.getByRole("status")).toHaveTextContent("7");
    act(() => vi.advanceTimersByTime(300));
    expect(screen.getByRole("status")).toHaveTextContent("7");
    act(() => b.set(9));
    act(() => vi.advanceTimersByTime(299));
    expect(screen.getByRole("status")).toHaveTextContent("7");
    act(() => vi.advanceTimersByTime(1));
    expect(screen.getByRole("status")).toHaveTextContent("9");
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
