import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import ModelThinkingCard from "@/components/common/ModelThinkingCard";
import { initI18n } from "@/i18n/init";

initI18n("en");
vi.mock("@/components/common/MarkdownRenderer", () => ({ default: ({ content }: { content: string }) => <p>{content}</p> }));

it("does not mount raw reasoning while it streams or when it completes", () => {
  const { rerender } = render(<ModelThinkingCard content="Long internal process" closed={false} />);
  expect(screen.getByText("Model thinking")).toBeVisible();
  expect(screen.queryByText("Long internal process")).toBeNull();
  rerender(<ModelThinkingCard content="Long internal process continued" closed />);
  expect(screen.queryByText("Long internal process continued")).toBeNull();
});

it("lets the reader explicitly open a bounded detail area", () => {
  const { container, rerender } = render(<ModelThinkingCard content="Requested detail" closed={false} />);
  const details = container.querySelector("details")!;
  details.open = true;
  fireEvent(details, new Event("toggle"));
  expect(screen.getByText("Requested detail").parentElement).toHaveClass("max-h-60", "overflow-y-auto");
  rerender(<ModelThinkingCard content="Finished detail" closed />);
  expect(screen.getByText("Finished detail")).toBeVisible();
});
