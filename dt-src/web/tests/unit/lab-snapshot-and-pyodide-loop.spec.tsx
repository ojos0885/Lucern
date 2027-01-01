import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import LabPage from "@/app/(workspace)/learning/lab/page";
import Geogebra from "@/components/Geogebra";
import ReactiveNotebookLab from "@/components/visualize/ReactiveNotebookLab";
import { MATH_LAB_PRESETS } from "@/features/lab/model/lab-presets";
import type { ReactiveNotebookPayload } from "@/lib/reactive-notebook-runtime";

const api = vi.hoisted(() => ({
  search: "",
  replace: vi.fn(),
  get: vi.fn(),
  create: vi.fn(),
  notify: vi.fn(),
  copy: vi.fn(),
  run: vi.fn(),
  kernel: vi.fn(),
  runtime: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(api.search),
  useRouter: () => ({ replace: api.replace }),
  usePathname: () => "/learning/lab",
}));
vi.mock("@/components/learning/LearningShell", () => ({
  LearningShell: ({ children }: React.PropsWithChildren) => <>{children}</>,
}));
vi.mock("@/features/lab/transport/lab-client", () => ({
  getLabSnapshot: api.get, createLabSnapshot: api.create, getLabRuntimeStatus: api.runtime,
}));
vi.mock("@/lib/clipboard", () => ({ copyText: api.copy }));
vi.mock("@/lib/notifications", () => ({ notify: api.notify }));
vi.mock("@/lib/pyodide-runtime", async original => ({
  ...await original<typeof import("@/lib/pyodide-runtime")>(),
  runPyodideCode: api.run,
  getPyodideKernelState: api.kernel,
  subscribePyodideKernelState: () => () => {},
}));

const A = "lab_" + "1".repeat(26);
const B = "lab_" + "2".repeat(26);
const math = MATH_LAB_PRESETS[0].payload;
const record = (id: string, state: unknown = math, mode = "math") => ({
  snapshot_id: id, title: "Restored " + id, state_json: JSON.stringify(state), mode, origin: {},
});
const control = { name: "a", label: "a", initial: 2, min: 0, max: 10, step: 1 };
const notebook: ReactiveNotebookPayload = {
  title: "Notebook",
  controls: [control],
  cells: [{
    id: "first", outputVar: "y", title: "First", code: "y = a*2", expr: "a*2",
    series: { xMin: 0, xMax: 4, expr: "x^2+a*x" },
  }],
};
const hybrid: ReactiveNotebookPayload = {
  ...notebook, controls: [control, { ...control, name: "b", label: "b" }],
  cells: [{ ...notebook.cells[0], kind: "pyodide", pyCode: "y = a * 2", series: undefined }],
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}

beforeEach(() => {
  vi.clearAllMocks();
  api.search = "snapshot=" + A;
  api.kernel.mockReturnValue({ status: "ready" });
  api.run.mockResolvedValue({ ok: true, stdout: "4" });
  api.create.mockResolvedValue({ snapshot_id: B, replay_url: "/learning/lab?snapshot=" + B });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete window.GGBApplet;
  window.history.replaceState(null, "", "/");
});

describe("Snapshot navigation and live save", () => {
  it.each([
    ["malformed JSON", { ...record(A), state_json: "{" }],
    ["wrong ID", record(B)],
    ["array root", record(A, [])],
    ["missing viewport", record(A, { params: [] })],
    ["bad controls", record(A, { ...notebook, controls: [{}] }, "reactive")],
    ["no cells", record(A, { controls: [], cells: [] }, "reactive")],
    ["missing code", record(A, {}, "pyodide")],
    ["infinite nested value", { ...record(A), state_json: '{"step":1e999}' }],
    ["invalid matrix", record(A, { ...math, matrix: { entries: [null] } })],
  ])("shows an explicit recovery choice for %s", async (_, bad) => {
    api.get.mockResolvedValueOnce(bad);
    render(<LabPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not be restored/i);
    expect(screen.queryByTestId("lab-save-snapshot-btn")).toBeNull();
  });

  it("rejects empty and malformed IDs before GET, then starts only an explicitly blank lab", async () => {
    api.search = "snapshot=";
    const ui = render(<LabPage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    api.search = "snapshot=bad";
    ui.rerender(<LabPage />);
    fireEvent.click(await screen.findByRole("button", { name: /start a blank lab/i }));
    expect(api.get).not.toHaveBeenCalled();
    expect(api.replace).toHaveBeenCalledWith("/learning/lab");
    api.search = "";
    ui.rerender(<LabPage />);
    expect(await screen.findByTestId("interactive-math-lab")).toBeInTheDocument();
    expect(screen.queryByRole("slider", { name: "a" })).toBeNull();
  });

  it("keeps a missing snapshot out of the default workspace", async () => {
    api.get.mockRejectedValueOnce(new Error("404"));
    render(<LabPage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByTestId("interactive-math-lab")).toBeNull();
  });

  it("ignores A resolving after B and never flashes an unrelated preset", async () => {
    const slow = deferred<ReturnType<typeof record>>();
    api.get.mockReturnValueOnce(slow.promise).mockResolvedValueOnce(record(B, notebook, "reactive"));
    const ui = render(<LabPage />);
    expect(screen.queryByTestId("interactive-math-lab")).toBeNull();
    api.search = "snapshot=" + B;
    ui.rerender(<LabPage />);
    expect(await screen.findByTestId("reactive-output-first")).toHaveTextContent("4");
    await act(async () => slow.resolve(record(A)));
    expect(screen.queryByTestId("interactive-math-lab")).toBeNull();
    expect(screen.getByTestId("reactive-output-first")).toHaveTextContent("4");
  });

  it("saves a slider and a pending tangent move before pointerup and replays the same plot", async () => {
    api.get.mockResolvedValueOnce(record(A));
    const ui = render(<LabPage />);
    const slider = await screen.findByRole("slider", { name: "a" });
    const handle = ui.container.querySelector("[data-lab-interactive-only]")!;
    const svg = handle.closest("svg")!;
    vi.stubGlobal("PointerEvent", MouseEvent);
    vi.spyOn(svg, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 600, 300));
    fireEvent.change(slider, { target: { value: "1.4" } });
    fireEvent.pointerDown(handle, { clientX: 300 });
    fireEvent.pointerMove(svg, { clientX: 200 });
    fireEvent.click(screen.getByTestId("lab-save-snapshot-btn"));
    await waitFor(() => expect(api.create).toHaveBeenCalledOnce());
    const saved = api.create.mock.calls[0][0];
    const state = JSON.parse(saved.state_json);
    expect(state.params[0].initial).toBe(1.4);
    expect(state.tangent.initial_x).toBeLessThan(0);
    expect(saved.svg_preview).not.toMatch(/data-lab-interactive-only| style=/);
    const preview = new DOMParser().parseFromString(saved.svg_preview, "image/svg+xml");
    expect(svg).toHaveAttribute("role", "group");
    expect(preview.documentElement.getAttribute("role")).toBe("img");
    expect(preview.documentElement.getAttribute("aria-label")).toBe(svg.getAttribute("aria-label"));
    expect(preview.querySelector('[role="slider"]')).toBeNull();
    const curves = (node: ParentNode) => [...node.querySelectorAll(".dt-lab-curve")].map(n => n.outerHTML);
    expect(curves(preview).length).toBeGreaterThan(0);
    const geometry = (node: ParentNode) => [...node.querySelectorAll(".dt-lab-curve")].map(n =>
      ["points", "d", "x1", "x2", "y1", "y2"].map(k => n.getAttribute(k)));
    expect(geometry(preview)).toEqual(geometry(svg));
    ui.unmount();
    api.search = "snapshot=" + B;
    api.get.mockResolvedValueOnce(record(B, state));
    const replay = render(<LabPage />);
    expect(await screen.findByRole("slider", { name: "a" })).toHaveValue("1.4");
    expect(replay.container.querySelector("[data-lab-interactive-only]")).toHaveAttribute(
      "aria-valuenow", String(Number(state.tangent.initial_x.toFixed(2))),
    );
    expect(geometry(replay.container.querySelector(".dt-lab-plot-box svg")!)).toEqual(geometry(preview));
  });

  it("round-trips a live reactive override, evaluated readout and series SVG", async () => {
    api.get.mockResolvedValueOnce(record(A, notebook, "reactive"));
    const ui = render(<LabPage />);
    fireEvent.change(await screen.findByTestId("reactive-slider-a"), { target: { value: "7" } });
    expect(screen.getByTestId("reactive-output-first")).toHaveTextContent("14");
    fireEvent.click(screen.getByTestId("lab-save-snapshot-btn"));
    await waitFor(() => expect(api.create).toHaveBeenCalledOnce());
    const saved = api.create.mock.calls[0][0];
    const state = JSON.parse(saved.state_json);
    expect(state.controls[0].initial).toBe(7);
    expect(saved.summary_metrics).toContainEqual({ label: "y", value: "14" });
    expect(saved.svg_preview).toContain("<polyline");
    ui.unmount();
    api.search = "snapshot=" + B;
    api.get.mockResolvedValueOnce(record(B, state, "reactive"));
    const replay = render(<LabPage />);
    expect(await screen.findByTestId("reactive-slider-a")).toHaveValue("7");
    expect(screen.getByTestId("reactive-output-first")).toHaveTextContent("14");
    const points = replay.container.querySelector("svg[data-lab-series] polyline")!.getAttribute("points");
    expect(saved.svg_preview).toContain(`points="${points}"`);
  });

  it("can save the first interactive frame before passive replay effects settle", async () => {
    api.get.mockResolvedValueOnce(record(A));
    let submitted = false;
    render(
      <React.Profiler id="lab" onRender={() => {
        const button = screen.queryByTestId("lab-save-snapshot-btn");
        if (button && !submitted) {
          submitted = true;
          button.click();
        }
      }}>
        <LabPage />
      </React.Profiler>,
    );
    await waitFor(() => expect(api.create).toHaveBeenCalledOnce());
    expect(window.location.search).toBe("?snapshot=" + B);
    expect(api.get).toHaveBeenCalledOnce();
  });

  it("does not replace the new location after navigating away during a save", async () => {
    const pending = deferred<{ snapshot_id: string; replay_url: string }>();
    api.get.mockResolvedValueOnce(record(A));
    api.create.mockReturnValueOnce(pending.promise);
    const ui = render(<LabPage />);
    fireEvent.click(await screen.findByTestId("lab-save-snapshot-btn"));
    expect(api.create).toHaveBeenCalledOnce();
    api.search = "";
    window.history.replaceState(null, "", "/learning/lab");
    ui.rerender(<LabPage />);
    await act(async () => pending.resolve({ snapshot_id: B, replay_url: "/learning/lab?snapshot=" + B }));
    expect(window.location.search).toBe("");
    expect(api.get).toHaveBeenCalledOnce();
  });

  it("keeps edits made during a save when history updates to the new ID", async () => {
    const pending = deferred<{ snapshot_id: string; replay_url: string }>();
    api.get.mockResolvedValueOnce(record(A));
    api.create.mockReturnValueOnce(pending.promise);
    const ui = render(<LabPage />);
    const slider = await screen.findByRole("slider", { name: "a" });
    fireEvent.click(screen.getByTestId("lab-save-snapshot-btn"));
    fireEvent.change(slider, { target: { value: "1.9" } });
    await act(async () => pending.resolve({ snapshot_id: B, replay_url: "/learning/lab?snapshot=" + B }));
    api.search = window.location.search;
    expect(api.search).toContain(B);
    ui.rerender(<LabPage />);
    expect(screen.getByRole("slider", { name: "a" })).toHaveValue("1.9");
    expect(api.get).toHaveBeenCalledOnce();
  });

  it.each([true, false])("keeps the snapshot ID available on demand (clipboard available: %s)", async (canCopy) => {
    api.get.mockResolvedValueOnce(record(A));
    if (canCopy) api.copy.mockResolvedValueOnce(undefined);
    else api.copy.mockRejectedValueOnce(new Error("blocked"));
    render(<LabPage />);
    fireEvent.click(await screen.findByTestId("lab-save-snapshot-btn"));
    await waitFor(() => expect(api.notify).toHaveBeenCalledOnce());
    const [notice, options] = api.notify.mock.calls[0];
    expect(notice).not.toContain(B);
    expect(options.tone).toBe("success");
    expect(options.action.label).toMatch(/copy/i);
    expect(api.copy).not.toHaveBeenCalled();
    await act(async () => options.action.onClick());
    expect(api.copy).toHaveBeenCalledWith(B);
    const [result, feedback] = api.notify.mock.calls[1];
    if (canCopy) {
      expect(feedback.tone).toBe("success");
      expect(result).not.toContain(B);
    } else {
      expect(feedback.tone).toBe("error");
      expect(result).toContain(B);
    }
    expect(window.location.search).toBe("?snapshot=" + B);
  });

  it("reports quota rejection without claiming a saved URL", async () => {
    api.get.mockResolvedValueOnce(record(A));
    api.create.mockRejectedValueOnce({ status: 409 });
    render(<LabPage />);
    fireEvent.click(await screen.findByTestId("lab-save-snapshot-btn"));
    await waitFor(() => expect(api.notify).toHaveBeenCalledWith(expect.stringMatching(/limit reached/i), { tone: "error" }));
    expect(window.location.search).toBe("");
  });
});

async function advance(ms: number) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

describe("Lab memory recovery and offline availability", () => {
  async function openPython() {
    api.get.mockResolvedValueOnce(record(A, { code: "print(1)" }, "pyodide"));
    render(<LabPage />);
    await screen.findByTestId("lab-mode-pyodide", {}, { timeout: 6000 });
    return screen.getByRole("button", { name: /free memory|释放内存/i });
  }

  it("reads actual pressure on release, ignores stale responses and does not run a script", async () => {
    const release = await openPython();
    const slow = deferred<{ pressure_level: string }>();
    api.runtime.mockResolvedValueOnce({ pressure_level: "CRITICAL", local_pyodide_hint: false })
      .mockReturnValueOnce(slow.promise)
      .mockResolvedValueOnce({ pressure_level: "NORMAL", local_pyodide_hint: false });
    fireEvent.click(release);
    expect(await screen.findByText(/CRITICAL/)).toBeInTheDocument();
    const hint = /offline formula verification|改用离线公式验算/i;
    expect(await screen.findByText(hint)).toHaveAttribute("role", "status");
    fireEvent.click(release);
    expect(screen.getByText(/checking available system memory|正在检查系统可用内存/i)).toBeVisible();
    fireEvent.click(release);
    await waitFor(() => expect(screen.queryByText(/CRITICAL/)).toBeNull());
    await act(async () => slow.resolve({ pressure_level: "CRITICAL" }));
    expect(screen.queryByText(/CRITICAL/)).toBeNull();
    expect(screen.queryByText(hint)).toBeNull();
    expect(screen.getByText(/^(Python reset\.|已重置 Python 环境。)$/)).toBeVisible();
    expect(api.runtime).toHaveBeenCalledTimes(3);
    expect(api.run).not.toHaveBeenCalled();
  });

  it("acknowledges a reset without claiming the host recovered after a failed reading", async () => {
    const release = await openPython();
    api.runtime.mockRejectedValueOnce(new Error("unavailable"));
    fireEvent.click(release);
    expect(await screen.findByText(/memory status is currently unavailable|暂时无法获取系统内存状态/i))
      .toHaveAttribute("role", "status");
    expect(api.run).not.toHaveBeenCalled();
  });

  it("does not offer a broken local mirror, but finds a later installation", async () => {
    await openPython();
    api.runtime.mockResolvedValueOnce({ pressure_level: "NORMAL", local_pyodide_hint: false })
      .mockResolvedValueOnce({ pressure_level: "NORMAL", local_pyodide_hint: true });
    const toggle = screen.getByRole("button", { name: /runtime source|运行源设置/i });
    fireEvent.click(toggle);
    expect(await screen.findByText(/no local runtime|未检测到本地计算包/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /\/pyodide\// })).toBeNull();
    fireEvent.click(toggle);
    fireEvent.click(toggle);
    expect(await screen.findByRole("button", { name: /\/pyodide\// })).toBeInTheDocument();
    expect(api.run).not.toHaveBeenCalled();
  });
});

describe("Warm Pyodide input scheduling", () => {
  beforeEach(() => vi.useFakeTimers());

  it("runs once over 5 seconds and ignores unused controls and its own result", async () => {
    const ui = render(<React.StrictMode><ReactiveNotebookLab payload={hybrid} /></React.StrictMode>);
    await advance(349);
    expect(api.run).not.toHaveBeenCalled();
    await advance(1);
    expect(screen.getByTestId("reactive-output-first")).toHaveTextContent("4");
    fireEvent.change(screen.getByTestId("reactive-slider-b"), { target: { value: "7" } });
    ui.rerender(<React.StrictMode><ReactiveNotebookLab payload={{ ...hybrid }} /></React.StrictMode>);
    await advance(5000);
    expect(api.run).toHaveBeenCalledOnce();
    expect(api.run.mock.calls[0][0]).not.toContain('\\"b\\"');
    fireEvent.change(screen.getByTestId("reactive-slider-a"), { target: { value: "7" } });
    await advance(200);
    fireEvent.change(screen.getByTestId("reactive-slider-a"), { target: { value: "8" } });
    await advance(350);
    await advance(5000);
    expect(api.run).toHaveBeenCalledTimes(2);
  });

  it("invalidates an in-flight result on a new topic even when IDs and code are reused", async () => {
    const old = deferred<{ ok: boolean; stdout: string }>();
    api.run.mockReturnValueOnce(old.promise).mockResolvedValueOnce({ ok: true, stdout: "31" });
    const ui = render(<ReactiveNotebookLab payload={hybrid} />);
    await advance(350);
    api.kernel.mockReturnValue({ status: "running" });
    ui.rerender(<ReactiveNotebookLab payload={{ ...hybrid, title: "A new question" }} />);
    await advance(350);
    await act(async () => old.resolve({ ok: true, stdout: "999" }));
    await advance(5000);
    expect(api.run).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("reactive-output-first")).toHaveTextContent("31");
  });

  it("discards stale responses before debounce and waits for Python parents", async () => {
    const old = deferred<{ ok: boolean; stdout: string }>();
    api.run.mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce({ ok: true, stdout: "6" })
      .mockResolvedValueOnce({ ok: true, stdout: "12" });
    const child = { ...hybrid.cells[0], id: "second", outputVar: "z", pyCode: "z = y * 2" };
    render(<ReactiveNotebookLab payload={{ ...hybrid, cells: [...hybrid.cells, child] }} />);
    await advance(350);
    expect(api.run).toHaveBeenCalledOnce();
    fireEvent.change(screen.getByTestId("reactive-slider-a"), { target: { value: "3" } });
    await act(async () => old.resolve({ ok: true, stdout: "999" }));
    expect(screen.getByTestId("reactive-output-first")).not.toHaveTextContent("999");
    await advance(350);
    await advance(350);
    await advance(5000);
    expect(api.run).toHaveBeenCalledTimes(3);
    expect(screen.getByTestId("reactive-output-second")).toHaveTextContent("12");
  });
});

describe("GeoGebra recovery", () => {
  const script = () => document.head.querySelector<HTMLScriptElement>('script[src*="geogebra.org"]');
  const inject = vi.fn();
  const remove = vi.fn();
  const evalCommand = vi.fn(() => true);
  const callbacks: Array<(api: { evalCommand: typeof evalCommand; remove: typeof remove }) => void> = [];
  beforeEach(() => {
    callbacks.length = 0;
    vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(true);
  });

  function install() {
    window.GGBApplet = class {
      constructor(params: Record<string, unknown>) {
        callbacks.push(params.appletOnLoad as typeof callbacks[number]);
      }
      inject = inject;
      remove = remove;
    };
  }

  it("removes the failed script and its handlers, then remounts with a new successful request", async () => {
    const first = render(<Geogebra script="P=(1,2)" />);
    const bad = script()!;
    expect(bad.dataset.ggbState).toBe("loading");
    fireEvent.error(bad);
    expect(await screen.findByTestId("geogebra-offline-fallback")).toHaveTextContent("P=(1,2)");
    expect(script()).toBeNull();
    expect(bad.onerror).toBeNull();
    expect(bad.onload).toBeNull();
    first.unmount();
    const next = render(<Geogebra script="Q=(2,3)" />);
    expect(script()).not.toBe(bad);
    install();
    fireEvent.load(script()!);
    await waitFor(() => expect(inject).toHaveBeenCalledOnce());
    act(() => callbacks[0]({ evalCommand, remove }));
    expect(script()!.dataset.ggbState).toBe("ready");
    expect(evalCommand).toHaveBeenCalledWith("Q=(2,3)");
    expect(screen.queryByTestId("geogebra-offline-fallback")).toBeNull();
    next.unmount();
    expect(remove).toHaveBeenCalledOnce();
    script()?.remove();
  });

  it("shares an in-flight script and leaves unrelated script elements intact", async () => {
    const foreign = document.createElement("script");
    foreign.src = "https://www.geogebra.org/apps/deployggb.js";
    document.head.appendChild(foreign);
    try {
      const one = render(<Geogebra script="A=(1,1)" />);
      render(<Geogebra script="B=(1,2)" />);
      one.unmount();
      fireEvent.error(foreign);
      expect(await screen.findByTestId("geogebra-offline-fallback")).toHaveTextContent("B=(1,2)");
      expect(foreign.isConnected).toBe(true);
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      const owned = document.head.querySelector<HTMLScriptElement>('script[data-ggb-state="loading"]')!;
      expect(owned).not.toBe(foreign);
      install();
      fireEvent.load(owned);
      await waitFor(() => expect(inject).toHaveBeenCalledOnce());
      act(() => callbacks[0]({ evalCommand, remove }));
      expect(evalCommand).toHaveBeenCalledWith("B=(1,2)");
      owned.remove();
    } finally {
      foreign.remove();
    }
  });

  it("times out both stages, retries in place, and ignores the old applet callback", async () => {
    vi.useFakeTimers();
    render(<Geogebra script="A=(1,2)" />);
    await advance(12_001);
    expect(script()).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    install();
    fireEvent.load(script()!);
    await advance(1);
    expect(inject).toHaveBeenCalledOnce();
    await advance(20_001);
    expect(remove).toHaveBeenCalledOnce();
    expect(screen.getByTestId("geogebra-offline-fallback")).toHaveTextContent("A=(1,2)");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await advance(1);
    expect(inject).toHaveBeenCalledTimes(2);
    expect(inject.mock.calls[0][0]).not.toEqual(inject.mock.calls[1][0]);
    const staleRemove = vi.fn();
    act(() => callbacks[0]({ evalCommand, remove: staleRemove }));
    expect(staleRemove).toHaveBeenCalledOnce();
    expect(evalCommand).not.toHaveBeenCalled();
    act(() => callbacks[1]({ evalCommand, remove }));
    expect(evalCommand).toHaveBeenCalledOnce();
    script()?.remove();
  });
});
