import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import { buildNoteHtmlEmbedSrcDoc } from "@/lib/note-html-embed";
import { setTheme, THEME_STORAGE_KEY } from "@/lib/theme";
import type {
  MathAnimatorResult,
} from "@/lib/math-animator-types";
import type {
  VisualizeCanvasResult,
  VisualizeResult,
} from "@/lib/visualize-types";

const fixture = vi.hoisted(() => ({
  t: (key: string, opts?: Record<string, unknown>) =>
    opts
      ? key.replace(/\{\{(\w+)\}\}/g, (_match, name: string) =>
          String(opts[name] ?? ""),
        )
      : key,
  mermaidRender: vi.fn(),
  chartInstances: [] as Array<{ config: Record<string, unknown> }>,
  destroyedCharts: 0,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: fixture.t, i18n: { language: "zh" } }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("mermaid", () => ({
  default: {
    initialize: vi.fn(),
    render: fixture.mermaidRender,
  },
}));

vi.mock("chart.js/auto", async () => {
  return {
    default: class MockChart {
      constructor(_el: unknown, config: Record<string, unknown>) {
        fixture.chartInstances.push({ config });
      }
      destroy() {
        fixture.destroyedCharts += 1;
      }
    },
  };
});

vi.mock("next/dynamic", async () => {
  const React = await import("react");
  return {
    default: (
      loader: () => Promise<{ default: React.ComponentType<unknown> }>,
    ) => {
      const Loaded = React.lazy(loader);
      const DynamicComponent = (props: Record<string, unknown>) =>
        React.createElement(
          React.Suspense,
          { fallback: null },
          React.createElement(Loaded, props),
        );
      return DynamicComponent;
    },
  };
});

vi.mock("@/components/math-animator/MathAnimatorViewer", async () => {
  const React = await import("react");
  return {
    default: (props: { result: MathAnimatorResult }) =>
      React.createElement(
        "div",
        { "data-testid": "math-animator-stub" },
        props.result.output_mode,
      ),
  };
});

vi.mock("@/components/Geogebra", async () => {
  const React = await import("react");
  return {
    default: (props: { title?: string }) =>
      React.createElement(
        "div",
        { "data-testid": "geogebra-stub" },
        props.title ?? "",
      ),
  };
});

// The Mermaid child debounces renders by 600ms; fake timers let tests step
// past it deterministically.
const MERMAID_DEBOUNCE_MS = 700;

async function renderPastMermaidDebounce(result: VisualizeResult) {
  vi.useFakeTimers();
  const utils = render(<VisualizationViewer result={result} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(MERMAID_DEBOUNCE_MS);
  });
  return utils;
}

function canvasResult(
  overrides: Partial<VisualizeCanvasResult> = {},
): VisualizeCanvasResult {
  return {
    schema_version: "deeptutor.visualization/v1",
    response: "",
    render_type: "mermaid",
    renderer: {
      id: "mermaid",
      version: "1.0.0",
      target: "native",
      native_renderer: "mermaid",
      entry_url: "",
    },
    payload: { format: "text/plain", data: "graph TD;A-->B" },
    presentation: {
      title: "Flow",
      description: "",
      alt_text: "",
      aspect_ratio: "",
    },
    interaction: { events: [] },
    fallback: {},
    code: { language: "mermaid", content: "graph TD;A-->B" },
    analysis: {
      render_type: "mermaid",
      description: "",
      data_description: "",
      chart_type: "flowchart",
      visual_elements: [],
      rationale: "",
    },
    review: { optimized_code: "", changed: false, review_notes: "" },
    ...overrides,
  };
}

const manimResult: VisualizeResult = {
  render_type: "manim_video",
  manim: {
    response: "",
    output_mode: "video",
    code: { language: "python", content: "scene = Scene()" },
    artifacts: [
      {
        type: "video",
        url: "https://example.test/scene.mp4",
        filename: "scene.mp4",
      },
    ],
    timings: {},
    render: {},
  },
};

beforeEach(() => {
  fixture.chartInstances.length = 0;
  fixture.destroyedCharts = 0;
});

afterEach(() => {
  vi.useRealTimers();
});

it("shows a loading placeholder while the mermaid diagram is pending", async () => {
  vi.useFakeTimers();
  render(<VisualizationViewer result={canvasResult()} />);
  expect(screen.getByText("Rendering diagram...")).toBeInTheDocument();
  expect(fixture.mermaidRender).not.toHaveBeenCalled();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(MERMAID_DEBOUNCE_MS);
  });
});

it("renders a valid mermaid chart and hides the loading state", async () => {
  fixture.mermaidRender.mockResolvedValue({
    svg: '<svg data-testid="mermaid-output"><g /></svg>',
  });
  await renderPastMermaidDebounce(canvasResult());

  expect(screen.getByTestId("mermaid-output")).toBeInTheDocument();
  expect(screen.queryByText("Rendering diagram...")).not.toBeInTheDocument();
  expect(screen.queryByText("Diagram rendering error")).not.toBeInTheDocument();
  expect(fixture.mermaidRender).toHaveBeenCalledWith(
    expect.stringContaining("mermaid-"),
    "graph TD;A-->B",
  );
  expect(screen.getByText("Mermaid · flowchart")).toBeInTheDocument();
});

it("renders an error fallback when mermaid rejects invalid syntax", async () => {
  fixture.mermaidRender.mockRejectedValue(new Error("Syntax error in text"));
  await renderPastMermaidDebounce(canvasResult());

  expect(screen.getByText("Diagram rendering error")).toBeInTheDocument();
  expect(screen.getByText("Syntax error in text")).toBeInTheDocument();
  expect(screen.getByText("graph TD;A-->B")).toBeInTheDocument();
  expect(screen.queryByTestId("mermaid-output")).not.toBeInTheDocument();
});

it("never calls mermaid for empty chart content and shows no error", async () => {
  await renderPastMermaidDebounce(
    canvasResult({
      payload: { format: "text/plain", data: "" },
      code: { language: "mermaid", content: "" },
    }),
  );

  expect(fixture.mermaidRender).not.toHaveBeenCalled();
  expect(screen.queryByText("Rendering diagram...")).not.toBeInTheDocument();
  expect(screen.queryByText("Diagram rendering error")).not.toBeInTheDocument();
});

it("toggles the code panel with the source and language", () => {
  render(<VisualizationViewer result={canvasResult()} />);
  expect(screen.queryByText("Hide code")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Show code" }));
  expect(screen.getByText("Hide code")).toBeInTheDocument();
  expect(screen.getByText("mermaid")).toBeInTheDocument();
  expect(screen.getByText("graph TD;A-->B")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Hide code" }));
  expect(screen.queryByText("graph TD;A-->B")).not.toBeInTheDocument();
});

it("copies the chart source to the clipboard", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  try {
    render(<VisualizationViewer result={canvasResult()} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy code" }));
    await waitFor(() =>
      expect(screen.getByText("Copied")).toBeInTheDocument(),
    );
    expect(writeText).toHaveBeenCalledWith("graph TD;A-->B");
  } finally {
    Reflect.deleteProperty(navigator, "clipboard");
  }
});

it("opens a fullscreen overlay and closes it on Escape", () => {
  render(<VisualizationViewer result={canvasResult()} />);
  fireEvent.click(screen.getByRole("button", { name: "Fullscreen" }));

  const closeButtons = screen.getAllByRole("button", { name: "Close" });
  expect(closeButtons).toHaveLength(1);
  expect(
    screen.getAllByText("Mermaid · flowchart").length,
  ).toBeGreaterThanOrEqual(2);
  expect(document.body.style.overflow).toBe("hidden");

  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("button", { name: "Close" })).not.toBeInTheDocument();
  expect(document.body.style.overflow).not.toBe("hidden");
});

it("shows review notes when the review changed the output", () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        review: {
          optimized_code: "",
          changed: true,
          review_notes: "colors adjusted for contrast",
        },
      })}
    />,
  );
  expect(
    screen.getByText("Review: colors adjusted for contrast"),
  ).toBeInTheDocument();
});

it("renders sanitized inline svg with scripts stripped", () => {
  const { container } = render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "svg",
        renderer: {
          id: "svg",
          version: "1.0.0",
          target: "native",
          native_renderer: "svg",
          entry_url: "",
        },
        code: {
          language: "svg",
          content:
            '<svg id="arrow-1"><script>alert(1)</script><circle r="4" /></svg>',
        },
      })}
    />,
  );

  const svg = container.querySelector(".dt-svg-root svg");
  expect(svg).toBeInTheDocument();
  expect(container.querySelector("script")).not.toBeInTheDocument();
});

it("shows an error card for content that is not svg", () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "svg",
        renderer: {
          id: "svg",
          version: "1.0.0",
          target: "native",
          native_renderer: "svg",
          entry_url: "",
        },
        code: { language: "svg", content: "plain text, not a figure" },
      })}
    />,
  );
  expect(screen.getByText("SVG rendering error")).toBeInTheDocument();
  expect(
    screen.getByText("Invalid SVG: does not start with <svg"),
  ).toBeInTheDocument();
});

it("splits concatenated svg blocks into separate figures", () => {
  const { container } = render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "svg",
        renderer: {
          id: "svg",
          version: "1.0.0",
          target: "native",
          native_renderer: "svg",
          entry_url: "",
        },
        code: {
          language: "svg",
          content:
            '<svg><circle r="1" /></svg><svg><rect width="2" height="2" /></svg>',
        },
      })}
    />,
  );
  expect(container.querySelectorAll(".dt-svg-root svg")).toHaveLength(2);
});

it("renders a chartjs chart from a parsed JSON config", async () => {
  const config = { type: "bar", data: { labels: ["a"], datasets: [] } };
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "chartjs",
        renderer: {
          id: "chartjs",
          version: "1.0.0",
          target: "native",
          native_renderer: "chartjs",
          entry_url: "",
        },
        analysis: {
          render_type: "chartjs",
          description: "",
          data_description: "",
          chart_type: "bar",
          visual_elements: [],
          rationale: "",
        },
        code: { language: "json", content: JSON.stringify(config) },
      })}
    />,
  );

  await waitFor(() => expect(fixture.chartInstances).toHaveLength(1));
  expect(fixture.chartInstances[0].config).toEqual(config);
  expect(screen.getByText("Chart.js · bar")).toBeInTheDocument();
});

it("strips markdown fences before parsing a chartjs config", async () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "chartjs",
        renderer: {
          id: "chartjs",
          version: "1.0.0",
          target: "native",
          native_renderer: "chartjs",
          entry_url: "",
        },
        code: {
          language: "json",
          content: '```json\n{"type":"line"}\n```',
        },
      })}
    />,
  );
  await waitFor(() => expect(fixture.chartInstances).toHaveLength(1));
  expect(fixture.chartInstances[0].config).toEqual({ type: "line" });
});

it("shows an error card when the chartjs config cannot be parsed", async () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "chartjs",
        renderer: {
          id: "chartjs",
          version: "1.0.0",
          target: "native",
          native_renderer: "chartjs",
          entry_url: "",
        },
        code: { language: "json", content: "{not json at all::" },
      })}
    />,
  );
  expect(await screen.findByText("Chart rendering error")).toBeInTheDocument();
  expect(fixture.chartInstances).toHaveLength(0);
});

it("destroys the chartjs instance on unmount", async () => {
  const { unmount } = render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "chartjs",
        renderer: {
          id: "chartjs",
          version: "1.0.0",
          target: "native",
          native_renderer: "chartjs",
          entry_url: "",
        },
        code: { language: "json", content: '{"type":"bar"}' },
      })}
    />,
  );
  await waitFor(() => expect(fixture.chartInstances).toHaveLength(1));
  unmount();
  expect(fixture.destroyedCharts).toBeGreaterThan(0);
});

it("renders html in a sandboxed iframe and opens it in a new tab", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("<style data-dt-katex></style>"));
  const openSpy = vi.spyOn(window, "open").mockReturnValue(null);
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "html",
        renderer: {
          id: "html",
          version: "1.0.0",
          target: "native",
          native_renderer: "html",
          entry_url: "",
        },
        code: { language: "html", content: "<p>hello figure</p>" },
      })}
    />,
  );

  const iframe = screen.getByTitle("HTML visualization");
  expect(iframe).toBeInTheDocument();
  await waitFor(() => expect(iframe.getAttribute("srcdoc")).toContain("<p>hello figure</p>"));
  expect(
    screen.queryByRole("button", { name: "Fullscreen" }),
  ).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Open in new tab" }));
  expect(openSpy).toHaveBeenCalledWith(
    expect.stringContaining("blob:"),
    "_blank",
    "noopener,noreferrer",
  );
});

it("grows the html iframe via bridge height reports and ignores foreign sources", async () => {
  const { container } = render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "html",
        renderer: {
          id: "html",
          version: "1.0.0",
          target: "native",
          native_renderer: "html",
          entry_url: "",
        },
        code: { language: "html", content: "<p>hi</p>" },
      })}
    />,
  );
  const iframe = screen.getByTitle("HTML visualization") as HTMLIFrameElement;
  await waitFor(() => expect(iframe.srcdoc).toContain("data-dt-bridge"));

  // A message from another window must not resize the iframe.
  fireEvent(
    window,
    new MessageEvent("message", {
      source: window,
      data: { type: "dt:visualize-height", height: 4000 },
    }),
  );
  expect(iframe.style.height).not.toBe("2400px");

  fireEvent(
    window,
    new MessageEvent("message", {
      source: iframe.contentWindow,
      data: { type: "dt:visualize-height", height: 4000 },
    }),
  );
  expect(iframe.style.height).toBe("2400px");

  const promptEvents: string[] = [];
  const onPrompt = (event: Event) => {
    promptEvents.push((event as CustomEvent<string>).detail);
  };
  window.addEventListener("dt:visualize-prompt", onPrompt);
  fireEvent(
    window,
    new MessageEvent("message", {
      source: iframe.contentWindow,
      data: { type: "dt:visualize-prompt", text: "explain this figure" },
    }),
  );
  window.removeEventListener("dt:visualize-prompt", onPrompt);
  expect(promptEvents).toEqual(["explain this figure"]);
  expect(container.querySelector("iframe")).not.toBeNull();
});

it("embeds a plugin renderer iframe when an entry url is present", () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "desmos",
        renderer: {
          id: "desmos-plugin",
          version: "1.0.0",
          target: "iframe",
          native_renderer: "",
          entry_url: "https://plugins.example/render",
        },
        presentation: {
          title: "Sorting demo",
          description: "",
          alt_text: "",
          aspect_ratio: "",
        },
      })}
    />,
  );

  const iframe = screen.getByTitle("Sorting demo") as HTMLIFrameElement;
  expect(iframe).toBeInTheDocument();
  expect(iframe.getAttribute("src")).toBe("https://plugins.example/render");
  expect(
    screen.queryByRole("button", { name: "Fullscreen" }),
  ).not.toBeInTheDocument();
});

it("shows a fallback when the plugin renderer entry url is missing", () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "desmos",
        renderer: {
          id: "desmos-plugin",
          version: "1.0.0",
          target: "iframe",
          native_renderer: "",
          entry_url: "",
        },
      })}
    />,
  );
  expect(
    screen.getByText("Visualizer renderer is unavailable"),
  ).toBeInTheDocument();
});

it("delegates the geogebra renderer to the geogebra component", async () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "geogebra",
        renderer: {
          id: "geogebra",
          version: "1.0.0",
          target: "native",
          native_renderer: "geogebra",
          entry_url: "",
        },
        presentation: {
          title: "Parabola",
          description: "",
          alt_text: "",
          aspect_ratio: "",
        },
      })}
    />,
  );
  expect(await screen.findByTestId("geogebra-stub")).toBeInTheDocument();
  expect(screen.getByText("Parabola")).toBeInTheDocument();
});

it("renders an unknown native renderer as an explicit error", () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "particle3d",
        renderer: {
          id: "particle3d",
          version: "1.0.0",
          target: "native",
          native_renderer: "",
          entry_url: "",
        },
      })}
    />,
  );
  expect(
    screen.getByText("No native renderer is registered for particle3d."),
  ).toBeInTheDocument();
});

it("renders the native Mafs-inspired interactive_math canvas with tangent and integral metrics", async () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "interactive_math",
        presentation: {
          title: "Harmonic Oscillator Intuition",
          description: "",
          alt_text: "",
          aspect_ratio: "",
        },
        renderer: {
          id: "interactive_math",
          version: "1.0.0",
          target: "native",
          native_renderer: "interactive_math",
          entry_url: "",
        },
        payload: {
          format: "application/vnd.deeptutor.mathlab+json",
          data: {
            view: { x_min: -4, x_max: 4, y_min: -3, y_max: 3 },
            params: [
              { name: "omega", label: "Angular freq ω", min: 0.5, max: 3, step: 0.1, initial: 1.5 },
            ],
            functions: [
              { expr: "sin(omega * x)", label: "sin(ωx)", color: "cobalt" },
            ],
            tangent: { enabled: true, func_index: 0, initial_x: 0.8 },
            integral: { enabled: true, func_index: 0, from: 0, to: 2.0 },
            vectors: [{ x: 1.5, y: 1.0, label: "v₁", color: "emerald" }],
          },
        },
      })}
    />,
  );
  const mathLab = await screen.findByTestId("interactive-math-lab");
  expect(mathLab).toBeInTheDocument();
  expect(mathLab).toHaveTextContent(/\\sin\(\\omega\s*x\)/);
  expect(screen.getByRole("slider", { name: "Angular freq ω" })).toBeInTheDocument();
});

it("renders the Marimo-inspired reactive_notebook STEM lab with topological DAG outputs", async () => {
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "reactive_notebook",
        presentation: {
          title: "Central Limit Standard Error",
          description: "",
          alt_text: "",
          aspect_ratio: "",
        },
        renderer: {
          id: "reactive_notebook",
          version: "1.0.0",
          target: "native",
          native_renderer: "reactive_notebook",
          entry_url: "",
        },
        payload: {
          format: "application/vnd.deeptutor.reactive-notebook+json",
          data: {
            title: "Central Limit Standard Error",
            controls: [
              { name: "sigma", label: "Std Dev σ", min: 1, max: 20, step: 1, initial: 10 },
              { name: "n", label: "Sample Size n", min: 16, max: 400, step: 4, initial: 100 },
            ],
            cells: [
              { id: "se", title: "Standard Error", code: "se = sigma / sqrt(n)", outputVar: "se", expr: "sigma / sqrt(n)" },
              { id: "ci", title: "95% CI Half-Width", code: "margin = 1.96 * se", outputVar: "margin", expr: "1.96 * se" },
            ],
          },
        },
      })}
    />,
  );
  expect(await screen.findByTestId("reactive-notebook-lab", {}, { timeout: 5000 })).toBeInTheDocument();
  expect(screen.getByTestId("reactive-output-ci").textContent).toContain("1.96");
});

it("sends target Night Study and Warm Paper tokens synchronously even when startViewTransition delays DOM .dark flip", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("<style data-dt-katex></style>"));
  localStorage.clear();
  document.documentElement.className = "";
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.themeMode;

  const origSvt = (document as Document & { startViewTransition?: unknown }).startViewTransition;
  // Mock startViewTransition so the DOM callback is deliberately NOT invoked synchronously.
  Object.defineProperty(document, "startViewTransition", {
    configurable: true,
    value: () => ({
      ready: Promise.resolve(),
      updateCallbackDone: Promise.resolve(),
      finished: Promise.resolve(),
    }),
  });

  try {
    setTheme("light");
    const { container } = render(
      <VisualizationViewer
        result={canvasResult({
          render_type: "html",
          renderer: {
            id: "html",
            version: "1.0.0",
            target: "native",
            native_renderer: "html",
            entry_url: "",
          },
          code: { language: "html", content: '<html data-register="paper"><body><p>Test</p></body></html>' },
        })}
      />,
    );
    const iframe = container.querySelector("iframe[title='HTML visualization']") as HTMLIFrameElement;
    await waitFor(() => expect(iframe.srcdoc).toContain("data-dt-bridge"));

    let srcdocWrites = 0;
    let currentSrcdoc = iframe.srcdoc;
    Object.defineProperty(iframe, "srcdoc", {
      configurable: true,
      get: () => currentSrcdoc,
      set: (value: string) => {
        srcdocWrites += 1;
        currentSrcdoc = value;
      },
    });
    const postMessage = vi.fn();
    Object.defineProperty(iframe, "contentWindow", {
      configurable: true,
      value: { postMessage },
    });

    act(() => {
      setTheme("dark");
      setTheme("light");
      setTheme("dark");
    });

    expect(srcdocWrites).toBe(0);
    expect(postMessage).toHaveBeenCalledTimes(3);
    expect(postMessage).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        type: "dt:theme-change",
        mode: "dark",
        bg: "#181614",
        fg: "#ede9e2",
        accent: "#e0834f",
        border: "#342f2a",
      }),
      "*",
    );
    expect(postMessage).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        type: "dt:theme-change",
        mode: "light",
        bg: "#f7f5f0",
        fg: "#1e1b18",
        accent: "#a84b18",
        border: "#e3ddd1",
      }),
      "*",
    );
    expect(postMessage).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({
        type: "dt:theme-change",
        mode: "dark",
        bg: "#181614",
        fg: "#ede9e2",
        accent: "#e0834f",
        border: "#342f2a",
      }),
      "*",
    );
  } finally {
    if (origSvt === undefined) {
      Reflect.deleteProperty(document, "startViewTransition");
    } else {
      Object.defineProperty(document, "startViewTransition", {
        configurable: true,
        value: origSvt,
      });
    }
    localStorage.removeItem(THEME_STORAGE_KEY);
    document.documentElement.className = "";
    delete document.documentElement.dataset.theme;
    delete document.documentElement.dataset.themeMode;
  }
});

it("guards dt:visualize-prompt against non-string payloads and truncates to 500 chars", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("<style data-dt-katex></style>"));
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "html",
        renderer: {
          id: "html",
          version: "1.0.0",
          target: "native",
          native_renderer: "html",
          entry_url: "",
        },
        code: { language: "html", content: "<p>hi</p>" },
      })}
    />,
  );
  const iframe = screen.getByTitle("HTML visualization") as HTMLIFrameElement;
  await waitFor(() => expect(iframe.srcdoc).toContain("data-dt-bridge"));

  const captured: string[] = [];
  const handler = (ev: Event) => captured.push((ev as CustomEvent<string>).detail);
  window.addEventListener("dt:visualize-prompt", handler);
  try {
    fireEvent(
      window,
      new MessageEvent("message", {
        source: iframe.contentWindow,
        data: { type: "dt:visualize-prompt", text: 12345 },
      }),
    );
    expect(captured).toEqual([]);

    fireEvent(
      window,
      new MessageEvent("message", {
        source: iframe.contentWindow,
        data: { type: "dt:visualize-prompt", text: "  " + "x".repeat(620) + "  " },
      }),
    );
    expect(captured).toHaveLength(1);
    expect(captured[0]).toHaveLength(500);
  } finally {
    window.removeEventListener("dt:visualize-prompt", handler);
  }
});

it("exports live theme in handleOpenInNewTab after theme switches", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("<style data-dt-katex></style>"));
  const blobPayloads: string[] = [];
  const origBlob = globalThis.Blob;
  vi.spyOn(globalThis, "Blob").mockImplementation(function (
    parts?: BlobPart[],
    opts?: BlobPropertyBag,
  ) {
    if (parts && typeof parts[0] === "string") blobPayloads.push(parts[0]);
    return new origBlob(parts, opts);
  } as unknown as typeof Blob);
  vi.spyOn(window, "open").mockReturnValue(null);

  document.documentElement.classList.remove("dark");
  document.documentElement.dataset.themeMode = "light";
  render(
    <VisualizationViewer
      result={canvasResult({
        render_type: "html",
        renderer: {
          id: "html",
          version: "1.0.0",
          target: "native",
          native_renderer: "html",
          entry_url: "",
        },
        code: { language: "html", content: "<!doctype html><html><head></head><body><p>live</p></body></html>" },
      })}
    />,
  );
  const iframe = screen.getByTitle("HTML visualization") as HTMLIFrameElement;
  await waitFor(() => expect(iframe.srcdoc).toContain("data-dt-bridge"));

  document.documentElement.classList.add("dark");
  document.documentElement.dataset.themeMode = "dark";
  blobPayloads.length = 0;

  fireEvent.click(screen.getByRole("button", { name: "Open in new tab" }));
  expect(blobPayloads.length).toBeGreaterThanOrEqual(1);
  expect(blobPayloads[0]).toContain('data-dt-theme-mode="dark"');
  expect(blobPayloads[0]).toContain("#181614");

  vi.restoreAllMocks();
  document.documentElement.classList.remove("dark");
  delete document.documentElement.dataset.themeMode;
});

it("buildNoteHtmlEmbedSrcDoc preserves strict sandbox safety, strips refresh/base, follows theme, and avoids Quirks Mode", () => {
  const src =
    '<!doctype html><html><head><meta http-equiv="refresh" content="0;url=https://evil.test"><base href="https://evil.test/"></head><body><h1>Note</h1></body></html>';
  const darkOut = buildNoteHtmlEmbedSrcDoc(src, "dark");
  expect(darkOut.startsWith("<!doctype html>")).toBe(true);
  expect(darkOut).not.toMatch(/http-equiv="refresh"/i);
  expect(darkOut).not.toMatch(/<base\b/i);
  expect(darkOut).toContain("default-src 'none'");
  expect(darkOut).toContain("#181614");
  expect(darkOut).toContain("#ede9e2");

  const fragOut = buildNoteHtmlEmbedSrcDoc("<p>fragment</p>", "light");
  expect(fragOut.startsWith("<!doctype html>")).toBe(true);
  expect(fragOut).toContain("#f7f5f0");

  const commentedHead = buildNoteHtmlEmbedSrcDoc("<!-- <head> --><p>hello</p>", "light");
  expect(commentedHead).toContain("<!-- <head> -->");
  expect(commentedHead.indexOf("Content-Security-Policy")).toBeLessThan(
    commentedHead.indexOf("<!-- <head> -->"),
  );

  const scriptedHead = buildNoteHtmlEmbedSrcDoc('<script>const h="<head>";</script><p>hi</p>', "light");
  expect(scriptedHead).toContain('const h="<head>";');
  expect(scriptedHead.indexOf("Content-Security-Policy")).toBeLessThan(
    scriptedHead.indexOf('const h="<head>";'),
  );

  const obfuscatedRefresh = buildNoteHtmlEmbedSrcDoc(
    '<meta http-equiv=" refresh " content="0;url=https://evil.test">' +
      '<meta http-equiv="&#x72;efresh" content="0;url=https://evil.test">' +
      '<meta/http-equiv=refresh content="0;url=https://evil.test"><p>ok</p>',
    "light",
  );
  expect(obfuscatedRefresh).not.toMatch(/url=https:\/\/evil\.test/i);
  expect(obfuscatedRefresh).toContain("<p>ok</p>");

  // Bug 1: unquoted `<` and `"` inside attribute value must not abort meta refresh stripping
  const unquotedLtNote = buildNoteHtmlEmbedSrcDoc(
    '<div data-x=1<2></div><div data-y=1"><meta http-equiv="refresh" content="0;url=https://evil.test"><p>hi</p>',
    "dark",
  );
  expect(unquotedLtNote).not.toMatch(/url=https:\/\/evil\.test/i);
  expect(unquotedLtNote).toContain("<p>hi</p>");

  // Bug 2: duplicate http-equiv (first attribute wins per HTML5)
  const dupRefreshNote = buildNoteHtmlEmbedSrcDoc(
    '<meta http-equiv="refresh" http-equiv="x" content="0;url=https://evil.test"><p>hi</p>',
    "dark",
  );
  expect(dupRefreshNote).not.toMatch(/url=https:\/\/evil\.test/i);
  expect(dupRefreshNote).toContain("<p>hi</p>");

  // Bug 3: HTML5 non-void <script/> raw-text must still be masked before <head> search
  const selfClosingScriptNote = buildNoteHtmlEmbedSrcDoc(
    '<script/>const h = "<head>";</script><p>hello</p>',
    "dark",
  );
  expect(selfClosingScriptNote).toContain('const h = "<head>";</script>');
  expect(selfClosingScriptNote.indexOf("Content-Security-Policy")).toBeLessThan(
    selfClosingScriptNote.indexOf('const h = "<head>";'),
  );

  // Iteration 4: HTML5 abrupt & bang comments must not bypass meta refresh stripping or head injection
  for (const comment of ["<!-->", "<!--->", "<!-- --!>"]) {
    const abruptOut = buildNoteHtmlEmbedSrcDoc(
      `${comment}<meta http-equiv="refresh" content="0;url=https://evil.test"><base href="https://evil.test/"><head></head><body><p>hi</p></body>`,
      "dark",
    );
    expect(abruptOut).not.toMatch(/url=https:\/\/evil\.test/i);
    expect(abruptOut).not.toMatch(/<base\b/i);
    expect(abruptOut).toContain("<p>hi</p>");
    const headOpen = abruptOut.indexOf("<head>");
    const headClose = abruptOut.indexOf("</head>");
    const cspIdx = abruptOut.indexOf("Content-Security-Policy");
    expect(headOpen).toBeGreaterThan(-1);
    expect(cspIdx).toBeGreaterThan(headOpen);
    expect(cspIdx).toBeLessThan(headClose);
  }
});
