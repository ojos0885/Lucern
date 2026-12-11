import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { LazyMotion, domAnimation } from "framer-motion";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { WorkspaceValueDialog } from "@/components/reading/workspace/dialogs";
import ToastViewport from "@/components/common/ToastViewport";
import { notify } from "@/lib/notifications";
import { initI18n } from "@/i18n/init";

vi.mock("@/shared/auth/auth-expired", () => ({
  readAuthResume: () => null,
  clearAuthResume: vi.fn(),
}));

initI18n("en");

function RenameHarness() {
  const [open, setOpen] = useState(false);
  return (
    <LazyMotion features={domAnimation}>
      <button onClick={() => setOpen(true)}>Rename collection</button>
      {open && (
        <WorkspaceValueDialog
          title="Rename collection"
          label="Name"
          initialValue="Course notes"
          actionLabel="Save"
          onClose={() => setOpen(false)}
          onSubmit={async () => setOpen(false)}
        />
      )}
      <ToastViewport />
    </LazyMotion>
  );
}

it("traps rename focus and consumes Escape before the toast, then restores the trigger", async () => {
  render(<RenameHarness />);
  const trigger = screen.getByRole("button", { name: "Rename collection" });
  act(() => {
    notify("Reader locator failed", { tone: "error" });
    trigger.focus();
  });
  fireEvent.click(trigger);
  const dialog = screen.getByRole("dialog", { name: "Rename collection" });
  expect(dialog).toHaveAttribute("aria-modal", "true");
  const input = within(dialog).getByRole("textbox", { name: "Name" });
  await waitFor(() => expect(input).toHaveFocus());
  const close = within(dialog).getByRole("button", { name: "Close" });
  const save = within(dialog).getByRole("button", { name: "Save" });
  act(() => save.focus());
  fireEvent.keyDown(save, { key: "Tab" });
  expect(close).toHaveFocus();
  fireEvent.keyDown(close, { key: "Tab", shiftKey: true });
  expect(save).toHaveFocus();
  fireEvent.keyDown(save, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("Reader locator failed");
  expect(trigger).toHaveFocus();
  expect(document.body.style.overflow).not.toBe("hidden");
  fireEvent.keyDown(trigger, { key: "Escape" });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
