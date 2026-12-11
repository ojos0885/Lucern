import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ParseCompareSlider } from "@/components/reading/ParseCompareSlider";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/components/reading/useReducedMotion", () => ({ useReducedMotion: () => false }));

it("preserves a draft on the same page and resets it when the external locator changes", () => {
  const props = { locator: 3, pageCount: 20, text: "Parsed page", imageUrl: null, onNavigate: vi.fn(), onClose: vi.fn() };
  const { rerender } = render(<ParseCompareSlider {...props} />);
  const input = screen.getByRole("spinbutton", { name: "Jump to a page" });
  fireEvent.change(input, { target: { value: "12" } });
  rerender(<ParseCompareSlider {...props} text="Updated extraction" />);
  expect(input).toHaveValue(12);
  rerender(<ParseCompareSlider {...props} locator={7} />);
  expect(input).toHaveValue(7);
  expect(props.onNavigate).not.toHaveBeenCalled();
});

it("clamps a submitted page and retains the comparison split across page navigation", () => {
  const props = { locator: 3, pageCount: 20, text: "Parsed page", imageUrl: null, onNavigate: vi.fn(), onClose: vi.fn() };
  const { rerender } = render(<ParseCompareSlider {...props} />);
  const slider = screen.getByRole("slider");
  fireEvent.keyDown(slider, { key: "ArrowRight", shiftKey: true });
  expect(slider).toHaveAttribute("aria-valuenow", "60");
  const input = screen.getByRole("spinbutton", { name: "Jump to a page" });
  fireEvent.change(input, { target: { value: "99" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(props.onNavigate).toHaveBeenCalledWith(20);
  rerender(<ParseCompareSlider {...props} locator={20} />);
  expect(input).toHaveValue(20);
  expect(slider).toHaveAttribute("aria-valuenow", "60");
});
