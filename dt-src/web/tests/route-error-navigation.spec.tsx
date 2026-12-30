import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import AppErrorBoundary from "@/app/error";
import { initI18n } from "@/i18n/init";

it("keeps an ordinary home link and a separate retry action after a route error", () => {
  initI18n("en");
  const log = vi.spyOn(console, "error").mockImplementation(() => {});
  const reset = vi.fn();
  try {
    render(<AppErrorBoundary error={new Error("route failure")} reset={reset} />);
    expect(screen.getByRole("link", { name: "Return home" })).toHaveAttribute("href", "/chat");
    expect(reset).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Retry loading" }));
    expect(reset).toHaveBeenCalledOnce();
  } finally {
    log.mockRestore();
  }
});
