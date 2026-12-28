import React from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { InlineModelConnectModal } from "@/components/reading/workspace/InlineModelConnectModal";

const chunk = vi.hoisted(() => {
  let resolve!: () => void;
  const ready = new Promise<void>((done) => { resolve = done; });
  return { resolve, ready };
});

vi.mock("@/lib/beta-telemetry", () => ({ recordBetaEvent: vi.fn() }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/shared/ui/Dialog", () => ({ Dialog: ({ open, children }: React.PropsWithChildren<{open: boolean}>) => open ? <div role="dialog">{children}</div> : null }));
vi.mock("@/components/chat/home/FirstRunModelWizard", async () => {
  await chunk.ready;
  return {
    default: ({ initialTab, onReady }: { initialTab: string; onReady: () => void }) =>
      <button type="button" onClick={onReady}>{initialTab}</button>,
  };
});

it("has immediate feedback on a cold reader, can close mid-load, and respects the new tab on re-open", async () => {
  const onClose = vi.fn();
  const onReady = vi.fn();
  const props = { onClose, onReady };
  const { rerender } = render(<InlineModelConnectModal open {...props} />);
  expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
  rerender(<InlineModelConnectModal open={false} {...props} />);
  await act(async () => { chunk.resolve(); await chunk.ready; });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(onReady).not.toHaveBeenCalled();
  rerender(<InlineModelConnectModal open initialTab="local" {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "local" }));
  expect(onReady).toHaveBeenCalledTimes(1);
  expect(onClose).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("status")).toBeNull();
});
