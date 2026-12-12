import { Dialog } from "@/shared/ui/Dialog";
import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AddMaterialsDialog } from "@/components/reading/library/AddMaterialsDialog";

const mock = vi.hoisted(() => ({
  addMaterial: vi.fn(),
  checkDuplicates: vi.fn(),
  createWorkspace: vi.fn(),
  importUrls: vi.fn(),
  listLibrary: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/components/watching/WatchingBrowser", () => ({
  WatchingBrowser: ({ onSelectUrl, onDismiss }: {
    onSelectUrl?(url: string): void;
    onDismiss(): void;
  }) => (
    <button
      type="button"
      onClick={() => {
        onSelectUrl?.("https://youtu.be/abc123xyz00");
        onDismiss();
      }}
    >
      Select video
    </button>
  ),
}));

vi.mock("@/lib/reading-api", () => ({
  uploadMaterial: vi.fn(),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  addReadingWorkspaceMaterial: mock.addMaterial,
  checkReadingDuplicates: mock.checkDuplicates,
  createReadingWorkspace: mock.createWorkspace,
  importReadingUrls: mock.importUrls,
  listReadingLibraryMaterials: mock.listLibrary,
  readingContentId: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  mock.checkDuplicates.mockResolvedValue([]);
  mock.importUrls.mockResolvedValue({
    workspace: { workspace_id: "workspace-1" },
  });
});

describe("Reading Add Materials Invidious entry", () => {
  it("imports a selected video through Reading instead of the Watching route", async () => {
    const onDone = vi.fn();
    render(
      <AddMaterialsDialog
        mode="add"
        workspaceId="workspace-1"
        onClose={vi.fn()}
        onDone={onDone}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Browse Invidious" }));
    fireEvent.click(screen.getByRole("button", { name: "Select video" }));
    await waitFor(() =>
      expect(mock.importUrls).toHaveBeenCalledWith({
        urls: ["https://youtu.be/abc123xyz00"],
        workspace_id: "workspace-1",
      }),
    );
    await waitFor(() =>
      expect(onDone).toHaveBeenCalledWith({
        workspace: { workspace_id: "workspace-1" },
      }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Select video" }),
      ).toBeNull(),
    );
    expect(mock.addMaterial).not.toHaveBeenCalled();
  });
});

describe("P0-01 upload keyboard boundary", () => {
  it.each(["upload", "add", "create", "video"] as const)("traps and restores focus in %s", async mode => {
    const onClose = vi.fn();
    const { rerender } = render(<button>Launch</button>);
    const trigger = screen.getByRole("button", { name: "Launch" });
    trigger.focus();
    rerender(<><button>Launch</button><AddMaterialsDialog mode={mode === "video" ? "upload" : mode}
      videoOnly={mode === "video"} workspaceId="workspace-1" onClose={onClose} onDone={vi.fn()} /></>);
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
    const close = dialog.querySelector<HTMLElement>("[data-dialog-close]")!;
    const last = screen.getByRole("button", { name: "Cancel" });
    act(() => close.focus());
    fireEvent.keyDown(close, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(close).toHaveFocus();
    fireEvent.keyDown(close, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    rerender(<button>Launch</button>);
    expect(screen.getByRole("button", { name: "Launch" })).toHaveFocus();
  });
});

it("P0-01 only the topmost idle dialog accepts Escape", () => {
  const onParentClose = vi.fn(), onChildClose = vi.fn();
  const tree = (busy: boolean) => (
    <Dialog open title="Parent" onClose={onParentClose}>
      <Dialog open title="Child" busy={busy} onClose={onChildClose}>Body</Dialog>
    </Dialog>
  );
  const view = render(tree(true));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(onChildClose).not.toHaveBeenCalled();
  view.rerender(tree(false));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(onChildClose).toHaveBeenCalledTimes(1);
  expect(onParentClose).not.toHaveBeenCalled();
});
