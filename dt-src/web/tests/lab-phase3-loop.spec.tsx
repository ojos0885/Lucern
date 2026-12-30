import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import {
  buildMathPayloadFromFormula,
  consumeLabLaunchIntent,
  looksLikeMathFormula,
  openLabIntent,
} from "../features/lab/model/lab-intent-bridge";
import {
  buildLabFollowupPrompt,
  dispatchLabSocraticFollowup,
} from "../features/lab/model/lab-followup";
import LabCompanionDrawer from "../features/lab/components/LabCompanionDrawer";
import { consumePendingPrompt } from "../lib/pending-prompt";
import {
  hasLearningContent,
  learningKind,
} from "../lib/learning-kinds";

describe("ADR-LAB-2.0 Phase 3 Send-to-Lab, Companion Drawer & 3-Way Socratic Loop", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it("detects textbook formulas and auto-discovers sliders in buildMathPayloadFromFormula", async () => {
    expect(looksLikeMathFormula(String.raw`\frac{\sin(k x)}{x}`)).toBe(true);
    expect(looksLikeMathFormula("f(x) = a*x^2 + b")).toBe(true);
    expect(looksLikeMathFormula("ordinary narrative sentence")).toBe(false);

    const payload = await buildMathPayloadFromFormula("y = a * sin(k * x)");
    expect(payload.functions?.[0]?.expr).toContain("sin");
    expect(payload.params?.map((p) => p.name)).toEqual(["a", "k"]);
  });

  it("enforces autoRun: false and one-shot sessionStorage handoff in openLabIntent / consumeLabLaunchIntent", () => {
    const nav = vi.fn();
    openLabIntent(
      {
        version: 1,
        mode: "pyodide",
        displayTarget: "page",
        origin: { source: "chat_code" },
        pyodide: { code: "print(42)", autoRun: false },
      },
      nav,
    );
    expect(nav).toHaveBeenCalledWith("/learning/lab?mode=pyodide&handoff=1");

    // Consumed exactly once
    const first = consumeLabLaunchIntent("?mode=pyodide&handoff=1");
    expect(first?.mode).toBe("pyodide");
    expect(first?.pyodide?.code).toBe("print(42)");
    expect(first?.pyodide?.autoRun).toBe(false);

    const second = consumeLabLaunchIntent("?mode=pyodide&handoff=1");
    expect(second).toBeNull();
  });

  it("routes dispatchLabSocraticFollowup cleanly across chat, reading (prefillOnly), and lab", () => {
    // 1. Chat inline receipt
    const chatListener = vi.fn((ev: Event) => {
      const detail = (ev as CustomEvent<{ text: string; handled: boolean }>).detail;
      detail.handled = true;
    });
    window.addEventListener("dt:visualize-prompt", chatListener);
    const r1 = dispatchLabSocraticFollowup(
      {
        mode: "math",
        title: "Parabola",
        summaryLines: ["a=1.0"],
        hostSurface: "chat",
      },
      { zh: false },
    );
    expect(r1.route).toBe("chat_inline");
    expect(chatListener).toHaveBeenCalledTimes(1);
    window.removeEventListener("dt:visualize-prompt", chatListener);

    // 2. Reading prefillOnly (never triggers LLM send)
    const readingListener = vi.fn();
    window.addEventListener("dt-reading-ask", readingListener);
    const r2 = dispatchLabSocraticFollowup(
      {
        mode: "math",
        title: "Wave",
        summaryLines: ["A=1.5"],
        hostSurface: "reading",
        origin: { source: "reading_formula", locator: 7 },
      },
      { zh: true },
    );
    expect(r2.route).toBe("reading_prefill");
    expect(readingListener).toHaveBeenCalledTimes(1);
    const readingDetail = (readingListener.mock.calls[0][0] as CustomEvent).detail;
    expect(readingDetail.prefillOnly).toBe(true);
    expect(readingDetail.locator).toBe(7);
    window.removeEventListener("dt-reading-ask", readingListener);

    // 3. Practice remediation locks Socratic anti-spoiler even if caller passes false
    const lockedPrompt = buildLabFollowupPrompt(
      {
        mode: "math",
        title: "Counterexample",
        summaryLines: ["x0=0"],
        socraticAntiSpoiler: false,
        origin: { source: "practice_remediation", entryId: 12 },
      },
      false,
    );
    expect(lockedPrompt).toContain("Socratic guiding questions");

    // 4. Lab route navigates via setPendingPrompt + router
    const navigate = vi.fn();
    const r3 = dispatchLabSocraticFollowup(
      {
        mode: "pyodide",
        title: "Eigenvalues",
        summaryLines: ["det=5"],
        hostSurface: "lab",
        origin: { source: "direct", sessionId: "sess-99" },
      },
      { zh: false, navigate },
    );
    expect(r3.route).toBe("chat_navigate");
    expect(navigate).toHaveBeenCalledWith("/chat/sess-99");
    expect(consumePendingPrompt("chat")).toContain("Eigenvalues");
  });

  it("LabCompanionDrawer opens on dt:lab-open event, handles receipt, and closes on Escape", async () => {
    const onRequestOpen = vi.fn();
    const { unmount } = render(<LabCompanionDrawer onRequestCompanionOpen={onRequestOpen} />);
    expect(screen.queryByTestId("lab-companion-drawer")).toBeNull();

    const nav = vi.fn();
    const mathPayload = await buildMathPayloadFromFormula("sin(a * x)");
    act(() => {
      openLabIntent(
        {
          version: 1,
          mode: "math",
          displayTarget: "drawer",
          title: "Sin Wave",
          origin: { source: "reading_formula", materialId: "m1", locator: 3 },
          mathPayload,
        },
        nav,
      );
    });

    expect(nav).not.toHaveBeenCalled();
    expect(onRequestOpen).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId("lab-companion-drawer")).toHaveTextContent("Sin Wave");
    expect(screen.getByTestId("lab-workspace-shell")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("lab-companion-drawer")).toBeNull();
    unmount();
    const detail = { intent: { mode: "math" }, handled: false };
    window.dispatchEvent(new CustomEvent("dt:lab-open", { detail }));
    expect(detail.handled).toBe(false);
    expect(onRequestOpen).toHaveBeenCalledTimes(1);
  });

  it("registers lab_snapshot in learning-kinds.ts for L3-C Notes compatibility", () => {
    expect(learningKind("lab_snapshot").label).toBe("Lab snapshot");
    expect(
      hasLearningContent("lab_snapshot", "", { lab_snapshot_id: "lab_01J9Z4K5M6N7P8Q9R0S1T2V3W4" }),
    ).toBe(true);
  });
});
