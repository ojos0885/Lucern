import { runInNewContext } from "node:vm";
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildPyodideChecklist } from "@/features/lab/model/pyodide-checklist";
import {
  getPyodideKernelState,
  resetPyodideWorker,
  runPyodideCode,
  type PyodideStageEvent,
} from "@/lib/pyodide-runtime";

const code = "import sympy as sp\nsp.Integer(2) + 2";
const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));

// Exercise the shipped worker, not a hand-written sequence of "stage" messages.
// Only the WASM bridge and the iframe transport are replaced by clocked doubles.
function sandbox(download: number, preparation: number, user: number) {
  const steps: PyodideStageEvent[] = [];
  const append = document.body.appendChild.bind(document.body);
  const calls: string[] = [];
  vi.spyOn(document.body, "appendChild").mockImplementation(((node: Node) => {
    const el = append(node);
    if (!(node instanceof HTMLIFrameElement)) return el;
    const channel = JSON.parse(node.srcdoc.match(/const CHANNEL = (.+);/)![1]);
    const source = JSON.parse(node.srcdoc.match(/const WORKER_SCRIPT = (.+);/)![1]);
    const post = (data: object) => window.dispatchEvent(new MessageEvent("message", {
      data: { ...data, channel }, source: node.contentWindow,
    }));
    const py = {
      loadPackage: async () => wait(download),
      pyimport: (name: string) => { calls.push(name); return { destroy() {} }; },
      setStdout() {},
      setStderr() {},
      async runPythonAsync(text: string) {
        if (text === code) {
          calls.push("user");
          await wait(user);
          return 4;
        }
        if (text.includes("_LUCERN_SVGS") && !text.startsWith("_lucern_json.dumps")) {
          calls.push("preamble");
          await wait(preparation);
        }
        return "{}";
      },
    };
    const worker = {
      postMessage: post, importScripts() {}, loadPyodide: async () => py,
      onmessage: (_event: { data: object }) => {},
    };
    runInNewContext(source, { self: worker, Date });
    const peer = {
      postMessage(payload: { code?: string }) {
        if (payload.code) worker.onmessage({ data: { ...payload, type: "run" } });
      },
    };
    Object.defineProperty(node, "contentWindow", { configurable: true, value: peer });
    queueMicrotask(() => post({ ready: true }));
    return el;
  }) as typeof document.body.appendChild);
  const result = runPyodideCode(code, {
    bootTimeoutMs: 90000, execTimeoutMs: 15000, onStage: step => steps.push(step),
  });
  return { steps, result, calls };
}

afterEach(() => {
  resetPyodideWorker();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("lab worker budgets", () => {
  it("times a lost handshake, removes it and retries with a new channel", async () => {
    vi.useFakeTimers();
    const stages: PyodideStageEvent[] = [];
    const failed = runPyodideCode(code, { onStage: step => stages.push(step) });
    await vi.advanceTimersByTimeAsync(1);
    const first = document.querySelector("iframe")!;
    expect(first.getAttribute("sandbox")).toBe("allow-scripts");
    await vi.advanceTimersByTimeAsync(8000);
    expect(await failed).toMatchObject({ ok: false, elapsedMs: 8000 });
    expect(stages.at(-1)?.stage).toBe("error");
    expect(first.isConnected).toBe(false);
    expect(getPyodideKernelState().status).toBe("idle");

    const { result } = sandbox(1, 1, 1);
    await vi.advanceTimersByTimeAsync(80);
    expect(await result).toMatchObject({ ok: true, result: "4" });
    const second = document.querySelector("iframe")!;
    expect(second.srcdoc).not.toBe(first.srcdoc);
    expect(second.getAttribute("sandbox")).toBe("allow-scripts");
  });

  it("releases a pending handshake immediately, even before the worker is active", async () => {
    vi.useFakeTimers();
    const waiting = runPyodideCode(code);
    await vi.advanceTimersByTimeAsync(5);
    resetPyodideWorker();
    const { result } = sandbox(1, 1, 1);
    await vi.advanceTimersByTimeAsync(80);
    expect((await waiting).error).toMatch(/cancelled/);
    expect(await result).toMatchObject({ ok: true });
    await vi.advanceTimersByTimeAsync(8100);
    expect(getPyodideKernelState().status).toBe("ready");
    expect(document.querySelectorAll("iframe")).toHaveLength(1);
  });

  it("isolates an independent failed iframe from a warm interactive kernel", async () => {
    vi.useFakeTimers();
    const { result } = sandbox(1, 1, 1);
    await vi.advanceTimersByTimeAsync(80);
    expect(await result).toMatchObject({ ok: true });
    const warm = document.querySelector("iframe");
    vi.restoreAllMocks();
    const independent = runPyodideCode(code, { fresh: true });
    await vi.advanceTimersByTimeAsync(8010);
    expect((await independent).error).toMatch(/failed to initialize/);
    expect(document.querySelectorAll("iframe")).toHaveLength(1);
    expect(warm?.isConnected).toBe(true);
    expect(getPyodideKernelState().status).toBe("ready");
  });

  it("clears the listener and timer after a synchronous iframe mounting error", async () => {
    vi.useFakeTimers();
    const listen = vi.spyOn(window, "addEventListener");
    const remove = vi.spyOn(window, "removeEventListener");
    vi.spyOn(document.body, "appendChild").mockImplementationOnce(() => {
      throw new Error("Cannot mount");
    });
    expect((await runPyodideCode(code)).error).toBe("Cannot mount");
    const listener = listen.mock.calls.find(([type]) => type === "message")?.[1];
    expect(listener).toBeDefined();
    expect(remove).toHaveBeenCalledWith("message", listener);
    expect(getPyodideKernelState().status).toBe("idle");
  });

  it("allows a long download and initialization before a two-second script", async () => {
    vi.useFakeTimers();
    const { result, steps, calls } = sandbox(18000, 16000, 2000);
    await vi.advanceTimersByTimeAsync(33000);
    expect(steps.at(-1)?.stage).toBe("load_packages");
    expect(calls).not.toContain("user");
    expect(getPyodideKernelState().status).toBe("booting");
    await vi.advanceTimersByTimeAsync(4000);
    expect(await result).toMatchObject({ ok: true, result: "4" });
    expect(calls).toEqual(["sympy", "preamble", "user"]);
    expect(steps.slice(-2).map(step => step.stage)).toEqual(["execute", "done"]);
  });

  it.each([
    [91000, 1, "packages", "initialization"],
    [16000, 17000, "execute", "Execution timed out"],
  ] as const)("identifies the failing stage after %i ms of loading", async (boot, run, failed, reason) => {
    vi.useFakeTimers();
    const { steps, result } = sandbox(boot, 1, run);
    await vi.advanceTimersByTimeAsync(failed === "execute" ? 32000 : 90001);
    const outcome = await result;
    expect(outcome.error).toContain(reason);
    expect(getPyodideKernelState().status).toBe("idle");
    const list = buildPyodideChecklist({
      zh: true, event: steps.at(-1)!, packages: ["sympy"], errorMessage: outcome.error,
    });
    expect(list.steps.filter(step => step.status === "failed").map(step => step.id)).toEqual([failed]);
    expect(list.steps.find(step => step.id === "runtime")?.status).toBe("done");
  });
});
