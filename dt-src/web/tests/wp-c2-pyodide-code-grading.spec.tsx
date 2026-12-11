import { afterEach, describe, expect, it, vi } from "vitest";
import {
  buildSandboxIframeHtml,
  gradePythonCodeInPyodide,
  isAllowedPyodideIndexUrl,
  resetPyodideWorker,
} from "../lib/pyodide-sandbox";

function installMockSandboxIframe(
  responder: (payload: { channel: string; id: string; code: string }) => Record<string, unknown>,
) {
  const originalAppendChild = document.body.appendChild.bind(document.body);
  let capturedIframe: HTMLIFrameElement | null = null;

  const spy = vi.spyOn(document.body, "appendChild").mockImplementation(((node: Node) => {
    const result = originalAppendChild(node);
    if (node instanceof HTMLIFrameElement) {
      capturedIframe = node;
      const srcdoc = node.srcdoc || "";
      const match = srcdoc.match(/const CHANNEL = "([^"]+)"/);
      const channel = match?.[1] || "";
      const fakeWindow = {
        postMessage(msg: { channel: string; id: string; code: string }) {
          queueMicrotask(() => {
            const reply = responder(msg);
            window.dispatchEvent(
              new MessageEvent("message", {
                data: { channel: msg.channel, id: msg.id, ...reply },
                source: fakeWindow as unknown as MessageEventSource,
              }),
            );
          });
        },
      };
      Object.defineProperty(node, "contentWindow", {
        configurable: true,
        get: () => fakeWindow,
      });
      queueMicrotask(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { channel, ready: true },
            source: fakeWindow as unknown as MessageEventSource,
          }),
        );
      });
    }
    return result;
  }) as typeof document.body.appendChild);

  return {
    getIframe: () => capturedIframe,
    restore: () => spy.mockRestore(),
  };
}

describe("WP-C2: Cross-platform opaque-origin Pyodide code grading", () => {
  afterEach(() => {
    resetPyodideWorker();
    vi.restoreAllMocks();
  });

  it("enforces HTTPS mirror allowlist and strict CSP without localhost access", () => {
    expect(isAllowedPyodideIndexUrl("https://cdn.jsdelivr.net/pyodide/v0.27.5/full/")).toBe(true);
    expect(isAllowedPyodideIndexUrl("http://cdn.jsdelivr.net/pyodide/v0.27.5/full/")).toBe(false);
    expect(isAllowedPyodideIndexUrl("https://evil.example.com/pyodide/")).toBe(false);

    const html = buildSandboxIframeHtml(
      "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/",
      "chan-1",
    );
    expect(html).toContain("default-src 'none'");
    expect(html).toContain("connect-src https://cdn.jsdelivr.net");
  });

  it("grades passing and failing harnesses in an opaque-origin allow-scripts iframe", async () => {
    const channels = new Set<string>();
    const mock = installMockSandboxIframe(({ code, channel }) => {
      channels.add(channel);
      return {
        ok: true,
        stdout: JSON.stringify([{value:"2"}, {value:code.includes("BUGGY") ? "3" : "4"}, {value:"6"}]),
        stderr: "", result: "", elapsedMs: 4,
      };
    });
    const plan = (student: string) => JSON.stringify({
      format: "lucern.grade.v2", runner: "test_runner", labels: ["1", "2", "3"], optional: [false, false, false],
      reference: {source:"REFERENCE",expressions:[]}, student:{source:student,expressions:[]},
    });
    try {
      const okVerdict = await gradePythonCodeInPyodide(plan("STUDENT"));
      expect(okVerdict.ok).toBe(true);
      expect(okVerdict.passed).toBe(true);
      expect(okVerdict.tests_run).toBe(3);
      expect(okVerdict.counterexample).toBeNull();

      const iframe = mock.getIframe();
      expect(iframe).not.toBeNull();
      expect(iframe?.getAttribute("sandbox")).toBe("allow-scripts");
      expect(iframe?.getAttribute("sandbox")).not.toContain("allow-same-origin");

      const failVerdict = await gradePythonCodeInPyodide(plan("BUGGY"));
      expect(failVerdict.ok).toBe(true);
      expect(failVerdict.passed).toBe(false);
      expect(failVerdict.tests_run).toBe(2);
      expect(channels.size).toBe(4);
      expect(document.querySelector("iframe")).toBeNull();
      expect(failVerdict.counterexample).toEqual({ input: "2", expected: "4", actual: "3" });
    } finally {
      mock.restore();
    }
  });
});
