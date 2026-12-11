import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { ActivityHeader } from "@/components/activity/ActivityHeader";
import { ActivityRow } from "@/components/activity/ActivityRow";
import { ActivityFold } from "@/components/activity/ActivityFold";

it("announces phase changes without putting elapsed seconds in the live region", () => {
  const { rerender } = render(
    <ActivityHeader orb="working" label="Finding sources" duration="1s" showOrb={false} />,
  );
  const live = screen.getByRole("status");
  expect(live).toHaveTextContent(/^Finding sources$/);
  rerender(<ActivityHeader orb="working" label="Finding sources" duration="2s" showOrb={false} />);
  expect(live).toHaveTextContent(/^Finding sources$/);
  expect(screen.getByText(/2s/)).not.toHaveAttribute("aria-live");
  rerender(<ActivityHeader orb="working" label="Preparing explanation" duration="3s" showOrb={false} />);
  expect(live).toHaveTextContent(/^Preparing explanation$/);
});

it("keeps disclosure status available without announcing its changing metadata", () => {
  render(<ActivityHeader orb="working" label="Finding sources" duration="8s" summary="3 sources" expandable showOrb={false} />);
  expect(screen.getByRole("button", { name: /Finding sources.*8s.*3 sources/ })).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByRole("status")).toHaveTextContent(/^Finding sources$/);
});

it("lets keyboard users open, read and close an activity row", async () => {
  const user = userEvent.setup();
  render(<ActivityRow state="done" title="Reading textbook" detail="Chapter 1"><a href="#source">Open source</a></ActivityRow>);
  const row = screen.getByRole("button", { name: /Reading textbook/ });
  await user.tab();
  expect(row).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(row).toHaveAttribute("aria-expanded", "true");
  const link = screen.getByRole("link", { name: "Open source" });
  expect(link.closest("[id]")?.id).toBe(row.getAttribute("aria-controls"));
  await user.tab();
  expect(link).toHaveFocus();
  await user.tab({ shift: true });
  await user.keyboard(" ");
  expect(row).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("link", { name: "Open source" })).not.toBeInTheDocument();
});

it("keeps mounted folded content out of the accessibility and focus trees", () => {
  const { container, rerender } = render(<ActivityFold open={false}><button>Retry tool</button></ActivityFold>);
  const fold = container.firstElementChild;
  expect(fold).toHaveAttribute("inert");
  expect(fold).toHaveAttribute("aria-hidden", "true");
  expect(screen.queryByRole("button", { name: "Retry tool" })).not.toBeInTheDocument();
  rerender(<ActivityFold open><button>Retry tool</button></ActivityFold>);
  expect(fold).not.toHaveAttribute("inert");
  expect(screen.getByRole("button", { name: "Retry tool" })).toBeInTheDocument();
});
