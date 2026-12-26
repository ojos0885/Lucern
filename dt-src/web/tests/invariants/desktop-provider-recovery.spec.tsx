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
    if (code === 503) expect(alert.getByRole("button", { name: /direct/i })).toBeVisible();
    if (code === 401) expect(alert.getByTestId("chat-error-update-key-link")).toBeVisible();
  });
});
