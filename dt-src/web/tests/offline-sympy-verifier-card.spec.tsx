import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OfflineSympyVerifierCard } from "@/features/lab/components/OfflineSympyVerifierCard";
import { verifyLabEquation, verifyLabSteps } from "@/features/lab/transport/lab-client";

vi.mock("@/features/lab/transport/lab-client", () => ({
  verifyLabEquation: vi.fn(),
  verifyLabSteps: vi.fn(),
}));
vi.mock("@/features/lab/components/LabFormulaInput", () => ({
  LabFormulaInput: ({ value, onChange, ariaLabel }: {
    value: string; onChange: (value: string) => void; ariaLabel: string;
  }) => <input aria-label={ariaLabel} value={value} onChange={(e) => onChange(e.target.value)} />,
}));
vi.mock("@/components/common/math/MathTextareaAssist", () => ({ MathTextareaBar: () => null }));

type Result = Awaited<ReturnType<typeof verifyLabSteps>>;
const check = vi.mocked(verifyLabSteps);
const success = "All derivation steps are consistent.";
const failure = /Earliest inconsistency at step/;

function result(count: number, error: number | null = null): Result {
  return {
    steps: Array.from({ length: count }, (_, i) => ({
      index: i + 1,
      text: error === i + 1 ? "x=3" : "x=2",
      status: !error || i + 1 < error ? "valid" : i + 1 === error ? "error" : "unverified",
      hint: "",
    })),
    all_valid: error === null,
    earliest_error_step: error,
    error_category: error === null ? "complete" : "algebra_slip",
    verification_tier: "deterministic_sympy",
    socratic_followup: "",
  };
}

function openSteps() {
  render(<OfflineSympyVerifierCard />);
  fireEvent.click(screen.getByRole("button", { name: "Step-by-Step Check" }));
  return {
    input: screen.getByRole("textbox", { name: /Enter one derivation/ }),
    target: screen.getByRole("textbox", { name: /Expected answer/ }),
    submit: screen.getByRole("button", { name: "Check steps" }),
  };
}

function deferred() {
  let resolve!: (value: Result) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<Result>((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}

describe("Offline step verification", () => {
  it.each([3, 15, 16])("uses returned step boundaries for %i steps and a sole final error", async (n) => {
    const { input, submit } = openSteps();
    const lines = Array(n).fill("x=2");
    const text = n === 15 ? lines.join(" => ") : lines.slice(0, 2).join(" ⇒ ") + "\n" + lines.slice(2).join("\n");
    fireEvent.change(input, { target: { value: text } });
    check.mockResolvedValueOnce(result(n));
    fireEvent.click(submit);
    expect(await screen.findByText(success)).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(n);
    fireEvent.change(input, { target: { value: text.slice(0, -1) + "3" } });
    expect(screen.queryByText(success)).toBeNull();
    check.mockResolvedValueOnce(result(n, n));
    fireEvent.click(submit);
    expect(await screen.findByText(failure)).toHaveTextContent(`step ${n}.`);
    expect(screen.getAllByRole("listitem")[n - 1]).toHaveAttribute("aria-current", "step");
  });

  it.each([null, 0, -1, 1.5, 4, "2", true])("does not invent an error from %s", async (index) => {
    const { submit } = openSteps();
    check.mockResolvedValueOnce({
      ...result(3, 1),
      earliest_error_step: index as number | null,
      socratic_followup: index === null ? "" : "Invalid diagnosis",
    });
    fireEvent.click(submit);
    expect(await screen.findByText("Inconclusive")).toBeInTheDocument();
    expect(screen.queryByText(failure)).toBeNull();
    expect(screen.queryByRole("listitem", { current: "step" })).toBeNull();
    expect(screen.queryByText("Invalid diagnosis")).toBeNull();
    expect(screen.getAllByRole("listitem")[0]).toHaveAttribute("data-step-status", "unverified");
  });

  it("rejects an index that disagrees with the per-step evidence", async () => {
    const { submit } = openSteps();
    check.mockResolvedValueOnce({ ...result(3, 2), earliest_error_step: 3 });
    fireEvent.click(submit);
    expect(await screen.findByText("Inconclusive")).toBeInTheDocument();
    expect(screen.queryByText(failure)).toBeNull();
  });

  it("retains the offline tier and per-step uncertainty even with a legacy complete category", async () => {
    const { submit } = openSteps();
    const response = result(3);
    response.steps.forEach((s) => { s.status = "unverified"; });
    check.mockResolvedValueOnce({
      ...response, all_valid: false, verification_tier: "heuristic", socratic_followup: "Try again.",
    });
    fireEvent.click(submit);
    expect(await screen.findByText("Inconclusive")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveAttribute("data-verification-tier", "heuristic");
    expect(screen.getByText("Try again.")).toBeInTheDocument();
    for (const item of screen.getAllByRole("listitem")) {
      expect(item).toHaveAttribute("data-step-status", "unverified");
    }
  });

  it.each([17, 24])("retains all %i submitted steps and shows the server's split guidance", async (count) => {
    const { input, submit } = openSteps();
    const draft = [...Array(count - 1).fill("x=2"), "x=3"].join("\n");
    fireEvent.change(input, { target: { value: draft } });
    check.mockRejectedValueOnce(new Error("Split your derivation into sections of at most 16 steps."));
    fireEvent.click(submit);
    expect(await screen.findByRole("alert")).toHaveTextContent("Split your derivation");
    expect(input).toHaveValue(draft);
    expect(screen.queryByText(failure)).toBeNull();
    expect(screen.queryByText(success)).toBeNull();
  });

  it("clears results on resubmit and ignores stale successes and failures after edits", async () => {
    const { input, target, submit } = openSteps();
    const old = deferred();
    const stale = deferred();
    check.mockResolvedValueOnce(result(3)).mockReturnValueOnce(old.promise)
      .mockReturnValueOnce(stale.promise).mockResolvedValueOnce(result(2, 2));
    fireEvent.click(submit);
    await screen.findByText(success);
    fireEvent.click(submit);
    expect(screen.queryByText(success)).toBeNull();
    fireEvent.change(target, { target: { value: "2" } });
    fireEvent.click(submit);
    fireEvent.change(input, { target: { value: "x=2\nx=3" } });
    fireEvent.click(submit);
    await screen.findByText(failure);
    await act(async () => {
      old.resolve(result(3));
      stale.reject(new Error("stale"));
    });
    expect(screen.getByText(failure)).toHaveTextContent("step 2.");
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(target, { target: { value: "3" } });
    expect(screen.queryByText(failure)).toBeNull();
  });

  it("does not let an equation response replace step feedback after a tab switch", async () => {
    const old = deferred();
    vi.mocked(verifyLabEquation).mockImplementationOnce(async () => {
      await old.promise;
      throw new Error("stale equation");
    });
    render(<OfflineSympyVerifierCard />);
    fireEvent.click(screen.getByTestId("lab-sympy-verify-eq-btn"));
    fireEvent.click(screen.getByRole("button", { name: "Step-by-Step Check" }));
    check.mockResolvedValueOnce(result(3, 1));
    fireEvent.click(screen.getByTestId("lab-sympy-verify-steps-btn"));
    expect(await screen.findByText(failure)).toHaveTextContent("step 1.");
    await act(async () => old.resolve(result(3)));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
