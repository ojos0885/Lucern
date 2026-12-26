import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ChatMessageList } from "@/features/chat/messages";
import { initI18n } from "@/i18n/init";

initI18n("en");

function failure(content: string, http_status?: number, error_code?: string) {
  const retry = vi.fn();
  render(
    <ChatMessageList
      messages={[
        { id: 1, role: "user", parentMessageId: null, content: "explain this graph" },
        {
          id: 2,
          parentMessageId: 1,
          role: "assistant",
          content: "",
          events: [{
            type: "error", source: "chat", stage: "", content, timestamp: 0,
            metadata: { turn_terminal: true, status: "failed", retryable: true,
              http_status, error_code, retry_after_seconds: 12 },
          }],
        },
      ]}
      isStreaming={false}
      onCopyAssistantMessage={vi.fn()}
      onRegenerateMessage={retry}
    />,
  );
  return { retry, alert: within(screen.getByRole("alert")) };
}

describe("terminal provider errors", () => {
  it.each([
    ["HTTP 429: quota window exhausted", 429, "rate_limit"],
    ["Too many requests", undefined, undefined],
  ] as const)("offers one working retry and retains the waiting time for %s", async (text, code, reason) => {
    const { retry, alert } = failure(text, code, reason);
    expect(alert.getByText(/12s/)).toBeVisible();
    expect(alert.getByRole("link", { name: "Switch model" })).toHaveAttribute("href", "/settings/llm");
    expect(alert.queryByText(/balance|billing/i)).toBeNull();
    const button = alert.getByRole("button", { name: "Retry" });
    await userEvent.click(button);
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["HTTP 402: insufficient balance", 402, "insufficient_balance"],
    ["Insufficient quota", 429, "insufficient_quota"],
    ["No credits left", undefined, "insufficient_balance"],
  ] as const)("explains %s without suggesting a short wait", (text, code, reason) => {
    const { alert } = failure(text, code, reason);
    expect(alert.getByText(/check your balance/i)).toBeVisible();
    expect(alert.queryByText(/12s/)).toBeNull();
    expect(alert.getByRole("link", { name: "Switch model" })).toHaveAttribute("href", "/settings/llm");
    expect(alert.getAllByRole("button", { name: "Retry" })).toHaveLength(1);
  });

  it.each([
    ["Gateway timeout: connection closed after 429 ms", 503, "unavailable"],
    ["Incorrect API key, 402 bytes", 401, "authentication_error"],
    ["Invalid credential", undefined, undefined],
    ["No connection after 402 ms", undefined, undefined],
    ["local_rate_limit", 429, "free_rate_limit"],
  ] as const)("keeps unrelated recovery paths separate for %s", (text, code, reason) => {
    const { alert } = failure(text, code, reason);
    expect(alert.queryByTestId("chat-error-switch-model-link")).toBeNull();
    expect(alert.queryByText(/model service rate limit reached/i)).toBeNull();
    if (code === 503) expect(alert.queryByRole("button", { name: /direct/i })).toBeNull();
    if (text.startsWith("No connection")) {
      expect(alert.getByRole("button", { name: /direct/i })).toBeVisible();
      expect(alert.getByRole("button", { name: /local proxy/i })).toBeVisible();
    }
    if (code === 401) expect(alert.getByTestId("chat-error-update-key-link")).toBeVisible();
  });

  it.each([
    ["upstream unavailable", 503],
    ["Gateway failure", 502],
    ["HTTP 504: gateway timeout", undefined],
  ] as const)("does not recommend changing the local network on %s", (text, status) => {
    const { alert } = failure(text, status);
    expect(alert.getByText(/temporarily unavailable.*12s/i)).toBeVisible();
    expect(alert.queryByRole("button", { name: /direct|proxy/i })).toBeNull();
    expect(alert.getAllByRole("button", { name: "Retry" })).toHaveLength(1);
  });

  it.each([
    [401, /check the api key/i, "Update API key"],
    [403, /request was denied.*check.*access/i, "Check model access"],
  ] as const)("gives actionable guidance without echoing provider input on %s", (status, hint, label) => {
    const { alert } = failure("Connection rejected: private diagnostic", status);
    expect(alert.queryByText(/private diagnostic/i)).toBeNull();
    expect(alert.getByText(hint)).toBeVisible();
    expect(alert.getByRole("link", { name: label })).toHaveAttribute("href", "/settings/llm");
    expect(alert.queryByRole("button", { name: /direct|proxy/i })).toBeNull();
  });
});
