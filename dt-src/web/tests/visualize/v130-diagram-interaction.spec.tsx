import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import { InlineVisualCard } from "@/components/visualize/InlineVisualCard";
import type { VisualizeCanvasResult } from "@/lib/visualize-types";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/iframe-html", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/iframe-html")>();
  return {
    ...actual,
    loadIframeMathHead: vi.fn().mockResolvedValue(""),
  };
});

const INTERACTIVE_PHYSICS_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 260" ' +
  'data-params-json="[{&quot;name&quot;:&quot;theta_deg&quot;,&quot;label&quot;:&quot;倾角 θ&quot;,&quot;min&quot;:15,&quot;max&quot;:60,&quot;step&quot;:1,&quot;value&quot;:30,&quot;unit&quot;:&quot;°&quot;}]">' +
  '<rect x="0" y="0" width="400" height="260" fill="#ffffff" data-role="canvas-bg" />' +
  '<line x1="200" y1="130" x2="200" y2="210" stroke="#ad342a" stroke-width="2.5" data-elem-id="vec_G" data-elem-label="mg" data-elem-value="19.60 N" data-elem-relation="Vertical gravity" data-rel-group="gravity" />' +
  '<line x1="200" y1="130" x2="155" y2="156" stroke="#8c4f00" stroke-width="1.5" stroke-dasharray="5 4" data-aux="true" data-elem-id="vec_Gx" data-elem-label="mg sinθ" data-elem-value="9.80 N" data-elem-relation="Downslope component" data-rel-group="gravity" />' +
  '<line x1="200" y1="130" x2="160" y2="62" stroke="#255e8f" stroke-width="2.4" data-elem-id="vec_N" data-elem-label="N" data-elem-value="16.97 N" data-elem-relation="N = mg cosθ" data-rel-group="normal" />' +
  "</svg>";

function makeSvgResult(svg: string, title = "斜面受力分解"): VisualizeCanvasResult {
  return {
    schema_version: "deeptutor.visualization/v1",
    response: "",
    render_type: "svg",
    renderer: {
      id: "svg",
      version: "1.0.0",
      target: "native",
      native_renderer: "svg",
      entry_url: "",
    },
    payload: { format: "svg", data: svg },
    presentation: { title, description: "", alt_text: title, aspect_ratio: "" },
    interaction: { events: [] },
    fallback: {},
    code: { language: "svg", content: svg },
    analysis: {
      render_type: "svg",
      description: "",
      data_description: "",
      chart_type: "diagram",
      visual_elements: [],
      rationale: "",
    },
    review: { optimized_code: "", changed: false, review_notes: "" },
  };
}

function makeHtmlResult(html: string, title = "物理交互图"): VisualizeCanvasResult {
  return {
    schema_version: "deeptutor.visualization/v1",
    response: "",
    render_type: "html",
    renderer: {
      id: "html",
      version: "1.0.0",
      target: "native",
      native_renderer: "html",
      entry_url: "",
    },
    payload: { format: "html", data: html },
    presentation: { title, description: "", alt_text: title, aspect_ratio: "" },
    interaction: { events: ["prompt", "resize"] },
    fallback: {},
    code: { language: "html", content: html },
    analysis: {
      render_type: "html",
      description: "",
      data_description: "",
      chart_type: "",
      visual_elements: [],
      rationale: "",
    },
    review: { optimized_code: "", changed: false, review_notes: "" },
  };
}

describe("Lucern v1.3.0 frameless textbook diagram light interactions", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("keeps frameless surface without code bar, highlights clicked force vector & group, toggles aux lines, and updates micro-sliders", () => {
    const { container } = render(
      <InlineVisualCard
        segmentKey="seg-v130-1"
        data={{
          result: makeSvgResult(INTERACTIVE_PHYSICS_SVG),
          title: "斜面受力分解",
          visualizer: "svg",
          description: "",
          loadingMessages: [],
          streaming: false,
        }}
      />,
    );

    // Frameless aesthetic: zero Show code / Copy code toolbar, transparent frameless surface
    expect(screen.getByTestId("viz-frameless-surface")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show code" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Copy code" })).toBeNull();

    // Click gravity force vector -> highlights both vec_G and grouped vec_Gx, shows relation & value pill
    const vecG = container.querySelector('[data-elem-id="vec_G"]');
    expect(vecG).not.toBeNull();
    fireEvent.click(vecG!);

    const relationBadge = screen.getByTestId("v130-selected-relation");
    expect(relationBadge.textContent).toContain("mg");
    expect(relationBadge.textContent).toContain("19.60 N");
    expect(relationBadge.textContent).toContain("Vertical gravity");
    expect(container.querySelector('[data-elem-id="vec_G"]')?.classList.contains("dt-diagram-selected")).toBe(true);
    expect(container.querySelector('[data-elem-id="vec_Gx"]')?.classList.contains("dt-diagram-selected")).toBe(true);
    expect(container.querySelector('[data-elem-id="vec_N"]')?.classList.contains("dt-diagram-selected")).toBe(false);

    // Clear highlight button works cleanly
    fireEvent.click(screen.getByRole("button", { name: "v130Diagram.clearSelection" }));
    expect(screen.queryByTestId("v130-selected-relation")).toBeNull();

    // Toggle auxiliary lines off -> on
    const svgRoot = container.querySelector(".dt-svg-root");
    expect(svgRoot?.getAttribute("data-hide-aux")).toBe("false");
    const auxBtn = screen.getByTestId("v130-aux-toggle");
    expect(auxBtn.textContent).toContain("v130Diagram.hideAux");
    fireEvent.click(auxBtn);
    expect(svgRoot?.getAttribute("data-hide-aux")).toBe("true");
    expect(auxBtn.textContent).toContain("v130Diagram.showAux");
    fireEvent.click(auxBtn);
    expect(svgRoot?.getAttribute("data-hide-aux")).toBe("false");

    // Parameter micro-slider dispatches dt:diagram-param-change and Reset restores defaults
    const paramEvents: unknown[] = [];
    const onParam = (ev: Event) => paramEvents.push((ev as CustomEvent).detail);
    window.addEventListener("dt:diagram-param-change", onParam);
    const slider = screen.getByRole("slider", { name: "倾角 θ" }) as HTMLInputElement;
    expect(slider.value).toBe("30");
    fireEvent.change(slider, { target: { value: "45" } });
    expect(slider.value).toBe("45");
    expect(paramEvents).toHaveLength(1);
    expect(paramEvents[0]).toMatchObject({ param: "theta_deg", value: 45 });

    fireEvent.click(screen.getByTestId("v130-reset-params"));
    expect(slider.value).toBe("30");
    expect(paramEvents).toHaveLength(2);
    window.removeEventListener("dt:diagram-param-change", onParam);
  });

  it("never clears an already-rendered SVG when a subsequent 429 or malformed update arrives", () => {
    const { container, rerender } = render(
      <VisualizationViewer result={makeSvgResult(INTERACTIVE_PHYSICS_SVG)} frameless visualId="viz-429-svg" />,
    );
    expect(container.querySelector('[data-elem-id="vec_G"]')).not.toBeNull();

    // Simulate subsequent 429 / corrupted empty response
    rerender(
      <VisualizationViewer result={makeSvgResult("HTTP 429 Too Many Requests")} frameless visualId="viz-429-svg" />,
    );

    // Previously rendered SVG stays intact & calm notice is shown instead of blanking
    expect(container.querySelector('[data-elem-id="vec_G"]')).not.toBeNull();
    expect(screen.getByTestId("v130-preserved-notice")).toBeTruthy();
    expect(screen.queryByText("SVG rendering error")).toBeNull();
  });

  it("never clears an already-rendered healthy HTML diagram when a 429/rate-limit error occurs", async () => {
    const htmlDoc = "<!doctype html><html><body><div id='ok'>Rendered Diagram</div></body></html>";
    render(
      <VisualizationViewer
        result={makeHtmlResult(htmlDoc)}
        visualId="viz-429-html"
        onRequestRepair={vi.fn(async () => ({ ok: false, reason: "429 Too Many Requests" }))}
      />,
    );

    const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
    const nonce = iframe.getAttribute("data-bridge-nonce") || "";
    await waitFor(() => expect(iframe.srcdoc).toContain("Rendered Diagram"));

    // Mark diagram as healthy first
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframe.contentWindow,
          data: { type: "dt:visualize-health", nonce, status: "ok", phase: "mounted" },
        }),
      );
    });

    // Subsequent 429 error must preserve the rendered iframe and never degrade to blank
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframe.contentWindow,
          data: {
            type: "dt:visualize-health",
            nonce,
            status: "error",
            phase: "runtime_error",
            message: "HTTP 429 Too Many Requests",
          },
        }),
      );
    });

    expect(screen.getByTitle("HTML visualization")).toBeTruthy();
    expect(screen.getByTestId("v130-preserved-notice")).toBeTruthy();
    expect(screen.queryByTestId("viz-honest-degradation")).toBeNull();
  });

  it("resets stale selection and slider state when a new valid SVG replaces the previous diagram", () => {
    const secondSvg =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 260" ' +
      'data-params-json="[{&quot;name&quot;:&quot;theta_deg&quot;,&quot;label&quot;:&quot;倾角 θ&quot;,&quot;min&quot;:15,&quot;max&quot;:60,&quot;step&quot;:1,&quot;value&quot;:25,&quot;unit&quot;:&quot;°&quot;}]">' +
      '<rect x="0" y="0" width="400" height="260" fill="#ffffff" data-role="canvas-bg" />' +
      '<circle cx="200" cy="130" r="4" fill="#a84b18" data-elem-id="pt_T" data-elem-label="T" data-elem-value="(1, 1.732)" data-elem-relation="tangent point" />' +
      "</svg>";
    const { container, rerender } = render(
      <VisualizationViewer result={makeSvgResult(INTERACTIVE_PHYSICS_SVG)} frameless visualId="viz-switch-1" />,
    );
    fireEvent.click(container.querySelector('[data-elem-id="vec_G"]')!);
    expect(screen.getByTestId("v130-selected-relation")).toBeTruthy();
    const slider1 = screen.getByRole("slider", { name: "倾角 θ" }) as HTMLInputElement;
    fireEvent.change(slider1, { target: { value: "50" } });
    expect(slider1.value).toBe("50");

    rerender(<VisualizationViewer result={makeSvgResult(secondSvg)} frameless visualId="viz-switch-2" />);
    expect(screen.queryByTestId("v130-selected-relation")).toBeNull();
    const slider2 = screen.getByRole("slider", { name: "倾角 θ" }) as HTMLInputElement;
    expect(slider2.value).toBe("25");
  });

  it("preserves rendered HTML iframe when incoming html prop degrades to a 429 text payload", async () => {
    const htmlDoc = "<!doctype html><html><body><div id='ok'>Healthy HTML Diagram</div></body></html>";
    const { rerender } = render(
      <VisualizationViewer result={makeHtmlResult(htmlDoc)} visualId="viz-html-prop-429" />,
    );
    const iframe = (await screen.findByTitle("HTML visualization")) as HTMLIFrameElement;
    await waitFor(() => expect(iframe.srcdoc).toContain("Healthy HTML Diagram"));

    rerender(
      <VisualizationViewer result={makeHtmlResult("HTTP 429 Too Many Requests")} visualId="viz-html-prop-429" />,
    );
    expect(iframe.srcdoc).toContain("Healthy HTML Diagram");
    expect(screen.getByTestId("v130-preserved-notice")).toBeTruthy();
  });
});
