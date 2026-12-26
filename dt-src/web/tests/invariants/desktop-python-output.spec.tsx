import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LabWorkspaceShell } from "@/features/lab/components/LabWorkspaceShell";

const run = vi.hoisted(() => vi.fn());
vi.mock("@/lib/pyodide-runtime", async original => ({
  ...await original<typeof import("@/lib/pyodide-runtime")>(),
  runPyodideCode: run,
  getPyodideKernelState: () => ({ status: "ready", loadedPackages: [] }),
  subscribePyodideKernelState: () => () => {},
}));

const first = {
  ok: true, stdout: "original output", elapsedMs: 20,
  svgs: ['<svg viewBox="0 0 1 1"><circle r="1"/></svg>'],
};

async function openLab() {
  const save = vi.fn();
  const ask = vi.fn();
  render(
    <LabWorkspaceShell
      initialIntent={{
        version: 1, origin: { source: "direct" }, mode: "pyodide",
        pyodide: { code: 'print("old")' },
      }}
      onSaveSnapshot={save}
      onAskTutor={ask}
    />,
  );
  const panel = await screen.findByTestId("lab-mode-pyodide", {}, { timeout: 6000 });
  const start = () => fireEvent.click(screen.getByTestId("lab-pyodide-run-btn"));
  const edit = () => fireEvent.change(within(panel).getByRole("textbox"), {
    target: { value: "print(6 * 7)" },
  });
  async function inspectDraft() {
    fireEvent.click(screen.getByTestId("lab-shell-ask-btn"));
    fireEvent.click(screen.getByTestId("lab-save-snapshot-btn"));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0][0]).toMatchObject({
      stdoutExcerpt: "", svgPreview: "", summaryMetrics: [{ label: "status", value: "draft" }],
    });
    const code = JSON.parse(save.mock.calls[0][0].stateJson).code;
    expect(ask.mock.calls[0][0].summaryLines).toEqual([code.split("\n").slice(0, 3).join(" | ")]);
    expect(screen.getByTestId("lab-pyodide-output-surface").textContent).not.toContain(first.stdout);
  }
  return { panel, save, ask, start, edit, inspectDraft };
}

afterEach(() => {
  cleanup();
  run.mockReset();
});

describe("Python output belongs to a single lab run", () => {
  it.each(["edit", "preset", "reset"])("drops console, snapshot and tutor output on %s", async change => {
    run.mockResolvedValue(first);
    const lab = await openLab();
    lab.start();
    await screen.findByText(first.stdout);
    if (change === "edit") lab.edit();
    if (change === "preset") fireEvent.click(within(lab.panel).getAllByRole("tab")[1]);
    if (change === "reset") fireEvent.click(screen.getByRole("button", { name: /^(reset|重置)$/i }));
    await lab.inspectDraft();
    expect(JSON.parse(lab.save.mock.calls[0][0].stateJson).code).not.toBe('print("old")');
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("has no old output to send or save while rerunning unchanged code", async () => {
    let finish!: (value: typeof first) => void;
    run.mockResolvedValueOnce(first);
    run.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    const lab = await openLab();
    lab.start();
    await screen.findByText(first.stdout);
    lab.start();
    await lab.inspectDraft();
    await act(async () => { finish(first); });
    await screen.findByText(first.stdout);
  });

  it.each(["stop", "leave"])("discards an unfinished job on %s without auto-running", async action => {
    let finish!: (value: typeof first) => void;
    run.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    const lab = await openLab();
    lab.start();
    const signal = run.mock.calls[0][1].signal as AbortSignal;
    if (action === "stop") {
      fireEvent.click(screen.getByTestId("lab-pyodide-stop-btn"));
    } else {
      fireEvent.click(screen.getByTestId("lab-tab-math"));
      fireEvent.click(screen.getByTestId("lab-tab-pyodide"));
      await screen.findByTestId("lab-mode-pyodide");
    }
    expect(signal.aborted).toBe(true);
    await act(async () => { finish(first); });
    await lab.inspectDraft();
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("ignores a late completion even after a newer run has finished", async () => {
    let finish!: (value: typeof first) => void;
    run.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    run.mockResolvedValueOnce({ ok: true, stdout: "42", elapsedMs: 2 });
    const lab = await openLab();
    lab.start();
    const signal = run.mock.calls[0][1].signal as AbortSignal;
    lab.edit();
    expect(signal.aborted).toBe(true);
    lab.start();
    await screen.findByText("42");
    await act(async () => { finish(first); });
    fireEvent.click(screen.getByTestId("lab-shell-ask-btn"));
    fireEvent.click(screen.getByTestId("lab-save-snapshot-btn"));
    await waitFor(() => expect(lab.save).toHaveBeenCalledTimes(1));
    expect(lab.save.mock.calls[0][0]).toMatchObject({
      stdoutExcerpt: "42", svgPreview: "", summaryMetrics: [{ label: "status", value: "ok" }],
    });
    expect(lab.ask.mock.calls[0][0].summaryLines).toEqual(["print(6 * 7)", "stdout: 42"]);
    expect(screen.queryByText(first.stdout)).toBeNull();
    expect(screen.getByText("42")).toBeDefined();
  });
});
