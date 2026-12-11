import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import Geogebra from "@/components/Geogebra";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";

describe("Geogebra offline fallback (G-09)", () => {
  beforeAll(() => {
    const i18n = initI18n("en");
    i18n.addResourceBundle("en", "app", appEn, true, true);
    i18n.addResourceBundle("zh", "app", appZh, true, true);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    delete window.GGBApplet;
    document.head
      .querySelectorAll('script[src*="geogebra.org"]')
      .forEach((node) => node.remove());
  });

  it("renders warm-paper offline fallback immediately when navigator.onLine is false", async () => {
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);

    render(
      <Geogebra
        title="Triangle Construction"
        payload={{
          app_name: "geometry",
          commands: ["A=(0,0)", "B=(4,0)", "s=Segment[A,B]"],
        }}
      />
    );

    const card = await screen.findByTestId("geogebra-offline-fallback");
    expect(card).toBeInTheDocument();
    expect(card.textContent).toContain("GeoGebra CDN is unavailable offline");
    expect(card.textContent).toContain("A=(0,0)");
    expect(card.textContent).toContain("s=Segment[A,B]");
    // Must not inject external GeoGebra CDN script when offline
    expect(document.head.querySelector('script[src*="geogebra.org"]')).toBeNull();
  });

  it("renders warm-paper offline fallback when CDN script fails to load", async () => {
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(true);

    const origAppend = document.head.appendChild.bind(document.head);
    vi.spyOn(document.head, "appendChild").mockImplementation(((node: Node) => {
      const appended = origAppend(node);
      if (node instanceof HTMLScriptElement && node.src.includes("geogebra.org")) {
        queueMicrotask(() => {
          node.onerror?.(new Event("error"));
        });
      }
      return appended;
    }) as typeof document.head.appendChild);

    render(
      <Geogebra
        script={"# comment\nP=(1,2)\nQ=(3,4)"}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("geogebra-offline-fallback")).toBeInTheDocument();
    });
    const card = screen.getByTestId("geogebra-offline-fallback");
    expect(card.textContent).toContain("P=(1,2)");
    expect(card.textContent).toContain("Q=(3,4)");
  });
});
