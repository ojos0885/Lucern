import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OperationUsageDetails } from "@/components/common/OperationUsageDetails";
import { readOperationUsageReceipt, receiptSessionId, type OperationUsageReceipt } from "@/lib/operation-usage";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

const receipt: OperationUsageReceipt = {
  schema_version: 1, operation_id: "operation-first", task_kind: "reading_quiz", status: "completed", session_id: "original-session", complete: true, pending_calls: 0,
  source_reference: { material_id: "material-first", locator: 4, revision: 2 },
  call_details: [
    { call_id: "failed", requested_model: "same-request", provider: "first-provider", status: "failed", total_tokens: 1, estimated: true },
    { call_id: "retry", requested_model: "same-request", reported_model: "provider-response-id", provider: "second-provider", status: "completed", total_tokens: 5, estimated: false },
  ],
};

describe("operation receipt evidence", () => {
  it("keeps attempts separate and labels requested/reported identity and measurement", () => {
    render(<OperationUsageDetails receipt={receipt} />);
    fireEvent.click(screen.getByText("Model request details"));
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("first-provider");
    expect(rows[0]).toHaveTextContent("Failed");
    expect(rows[0]).toHaveTextContent("Estimated tokens");
    expect(rows[1]).toHaveTextContent("second-provider");
    expect(rows[1]).toHaveTextContent("Provider-reported model: provider-response-id");
    expect(rows[1]).toHaveTextContent("Reported tokens");
    expect(screen.getByText("operation-first")).toBeVisible();
    expect(screen.getByText("Reading quiz generation")).toBeVisible();
    expect(screen.getByText("original-session")).toBeVisible();
  });

  it("does not infer missing identities or token provenance from another request", () => {
    render(<OperationUsageDetails receipt={{ ...receipt, call_details: [
      { model: "legacy-model" },
      { model: "must-not-use-legacy-fallback", requested_model: null },
    ] }} />);
    fireEvent.click(screen.getByText("Model request details"));
    const rows = screen.getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("legacy-model");
    expect(rows[1]).toHaveTextContent("Model not recorded");
    expect(rows[1]).not.toHaveTextContent("must-not-use-legacy-fallback");
    expect(within(rows[1]).getByText(/Token measurement not recorded/)).toBeVisible();
  });

  it("distinguishes legacy absence from a recorded operation with zero calls", () => {
    const view = render(<OperationUsageDetails />);
    fireEvent.click(screen.getByText("Model request details"));
    expect(screen.getByText("Request details were not recorded for this action.")).toBeVisible();
    view.rerender(<OperationUsageDetails receipt={{ ...receipt, call_details: [] }} />);
    expect(screen.getByText("No model requests were recorded for this operation.")).toBeVisible();
  });

  it("uses receipt identity, respects explicit unbound sessions and rejects malformed receipt envelopes", () => {
    expect(receiptSessionId(receipt, "wrong-current-session")).toBe("original-session");
    expect(receiptSessionId({ ...receipt, session_id: null }, "wrong-current-session")).toBe("");
    expect(receiptSessionId(undefined, "captured-legacy-session")).toBe("captured-legacy-session");
    expect(readOperationUsageReceipt({ ...receipt, call_details: "invalid" })).toBeUndefined();
    expect(readOperationUsageReceipt(undefined)).toBeUndefined();
  });

  it("marks timed-out operations with pending provider work as incomplete instead of zero model calls", () => {
    render(<OperationUsageDetails receipt={{ ...receipt, status: "failed", complete: false, pending_calls: 1, call_details: [], total_calls: 0 }} />);
    fireEvent.click(screen.getByText("Model request details"));
    expect(screen.getByText("Some model requests have not finished; usage may be incomplete.")).toBeVisible();
    expect(screen.getByText("Call details are not available yet.")).toBeVisible();
    expect(screen.queryByText("No model requests were recorded for this operation.")).toBeNull();
  });
});
