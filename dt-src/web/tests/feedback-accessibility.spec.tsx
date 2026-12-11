import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ToastViewport from "@/components/common/ToastViewport";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { dismissNotification, notify, resetNotificationsForTest } from "@/lib/notifications";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) =>
      key.replace(/\{\{(\w+)\}\}/g, (_, name) => String(values?.[name] ?? "")),
  }),
}));
vi.mock("@/shared/auth/auth-expired", () => ({
  readAuthResume: () => null,
  clearAuthResume: vi.fn(),
}));

beforeEach(() => {
  resetNotificationsForTest();
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

describe("notification queue", () => {
  it.each(["focus", "hover"])(
    "preserves an active retry button on %s when a fourth error arrives",
    (interaction) => {
      const retry = vi.fn();
      render(<ToastViewport />);
      act(() => {
        notify("Oldest failure", {
          tone: "error",
          action: { label: "Retry oldest", onClick: retry },
        });
        notify("Second failure", { tone: "error" });
        notify("Third failure", { tone: "error" });
      });
      const button = screen.getByRole("button", { name: "Retry oldest" });
      if (interaction === "focus") act(() => button.focus());
      else fireEvent.mouseEnter(button);
      act(() => {
        notify("Fourth failure", { tone: "error" });
      });
      expect(screen.getByRole("button", { name: "Retry oldest" })).toBe(button);
      if (interaction === "focus") expect(button).toHaveFocus();
      expect(screen.getAllByRole("alert")).toHaveLength(3);
      expect(screen.queryByText("Fourth failure")).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Newer notifications" }),
      ).toBeEnabled();
      fireEvent.click(button);
      expect(retry).toHaveBeenCalledOnce();
      if (interaction === "hover")
        fireEvent.mouseLeave(
          screen.getByRole("region", { name: "Notifications" }),
        );
      expect(screen.getByText("Fourth failure")).toBeInTheDocument();
    },
  );

  it("does not dismiss a toast when Escape is ignored by a busy confirmation dialog", () => {
    const onCancel = vi.fn();
    render(
      <>
        <ToastViewport />
        <ConfirmDialog
          open
          busy
          title="Deleting"
          confirmLabel="Delete"
          onConfirm={vi.fn()}
          onCancel={onCancel}
        />
      </>,
    );
    act(() => {
      notify("Unsaved changes", { tone: "error" });
    });
    const dialog = screen.getByRole("alertdialog");
    act(() => dialog.focus());
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Unsaved changes");
    expect(dialog).toBeInTheDocument();
  });

  it("keeps at most three visible and lets every queued error be reached", () => {
    render(<ToastViewport />);
    act(() => {
      for (let i = 1; i <= 10; i++) notify(`Failure ${i}`, { tone: "error" });
    });
    const seen = new Set<string>();
    for (let page = 0; page < 4; page++) {
      const alerts = screen.getAllByRole("alert");
      expect(alerts.length).toBeLessThanOrEqual(3);
      alerts.forEach((alert) => seen.add(alert.textContent ?? ""));
      const earlier = screen.getByRole("button", {
        name: "Earlier notifications",
      });
      if (page < 3) fireEvent.click(earlier);
      else expect(earlier).toBeDisabled();
    }
    expect(seen.size).toBe(10);
  });

  it("coalesces repeated failures and supports dismissal by any original id", () => {
    render(<ToastViewport />);
    let second = 0;
    act(() => {
      notify("Offline", { tone: "error" });
      second = notify("Offline", { tone: "error" });
    });
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.getByRole("alert")).toHaveTextContent("Repeated 2 times");
    act(() => dismissNotification(second));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("preserves different task retry actions and uses the latest action for an explicit task key", () => {
    const retryA = vi.fn();
    const retryB = vi.fn();
    const retryUpdated = vi.fn();
    render(<ToastViewport />);
    act(() => {
      notify("Upload failed", {
        tone: "error",
        action: { label: "Retry A", onClick: retryA },
      });
      notify("Upload failed", {
        tone: "error",
        dedupeKey: "upload-b",
        action: { label: "Retry B", onClick: retryB },
      });
      notify("Upload failed", {
        tone: "error",
        dedupeKey: "upload-b",
        action: { label: "Retry B", onClick: retryUpdated },
      });
    });
    expect(screen.getAllByRole("alert")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Retry B" }));
    expect(retryUpdated).toHaveBeenCalledOnce();
    expect(retryB).not.toHaveBeenCalled();
    expect(retryA).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Retry A" })).toBeInTheDocument();
  });

  it("pauses expiry while focused, then resumes the remaining visible time", () => {
    render(<ToastViewport />);
    act(() => {
      notify("Saved", { tone: "success", durationMs: 4000 });
    });
    act(() => vi.advanceTimersByTime(1000));
    const dismiss = screen.getByRole("button", { name: "Dismiss" });
    act(() => dismiss.focus());
    act(() => vi.advanceTimersByTime(10000));
    expect(screen.getByRole("status")).toHaveTextContent("Saved");
    act(() => dismiss.blur());
    act(() => vi.advanceTimersByTime(2999));
    expect(screen.getByRole("status")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("does not expire a success while it is queued behind visible errors", () => {
    render(<ToastViewport />);
    act(() => {
      notify("Saved", { tone: "success" });
      for (let i = 0; i < 3; i++) notify(`Failure ${i}`, { tone: "error" });
    });
    act(() => vi.advanceTimersByTime(10000));
    fireEvent.click(
      screen.getByRole("button", { name: "Earlier notifications" }),
    );
    expect(screen.getByRole("status")).toHaveTextContent("Saved");
  });

  it("buffers notifications emitted before ToastViewport mounts and honors pre-mount dismissals", () => {
    let cancelledId = 0;
    act(() => {
      notify("Early background task finished", { tone: "success", durationMs: 0 });
      cancelledId = notify("Cancelled before mount", { tone: "info" });
      dismissNotification(cancelledId);
    });
    render(<ToastViewport />);
    expect(screen.getByText("Early background task finished")).toBeInTheDocument();
    expect(screen.queryByText("Cancelled before mount")).not.toBeInTheDocument();
  });
});
