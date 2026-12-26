import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SampleExperienceShowcase } from "@/components/reading/workspace/SampleExperienceShowcase";
import en from "@/locales/en/app.json";
import zh from "@/locales/zh/app.json";

vi.mock("@/components/chat/home/onboarding/QuickPdfDropEntry", () => ({
  QuickPdfDropEntry: () => null,
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    i18n: { language: "en" },
    t: (key: string, args: Record<string, string> = {}) =>
      ((en as Record<string, string>)[key] ?? key).replace(
        /\{\{(\w+)\}\}/g,
        (_, k: string) => args[k] ?? k,
      ),
  }),
}));

function pick(name: RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}

it("uses the printed standby fare on the control and computes the break-even point", () => {
  render(<SampleExperienceShowcase kind="business" currentPage={1} unitCount={3} />);
  pick(/approve|accept|sell the seats/i);
  const fare = screen.getByRole("slider") as HTMLInputElement;
  expect(fare).toHaveValue("199");
  expect(fare).toHaveAttribute("aria-valuetext", "$199");
  expect(fare.validity.stepMismatch).toBe(false);
  expect(fare).toHaveAccessibleName();
  expect(screen.getByText("$1,788")).toBeVisible();
  fireEvent.change(fare, { target: { value: "50" } });
  expect(fare).toHaveAttribute("aria-valuetext", "$50");
  expect(screen.getByText("$0")).toBeVisible();
  fireEvent.change(fare, { target: { value: "49" } });
  expect(screen.getByText("-$12")).toBeVisible();
});

it("keeps the same population and exact counts as the workbook", () => {
  render(<SampleExperienceShowcase kind="stem" currentPage={1} unitCount={3} />);
  expect(screen.queryByText("9.0%")).toBeNull();
  pick(/< 10%/);
  expect(screen.getByRole("slider")).toHaveAccessibleName();
  expect(screen.getByText("9.0%")).toBeVisible();
  expect(screen.getByText(/99 true positives.*999 false positives/i)).toBeVisible();
  fireEvent.change(screen.getByRole("slider"), { target: { value: "1" } });
  expect(screen.getByRole("slider")).toHaveAttribute("aria-valuetext", "1.0%");
  expect(screen.getByText("50.0%")).toBeVisible();
});

it("clears a previous intervention when comparing with the original scenario", () => {
  render(<SampleExperienceShowcase kind="humanities" currentPage={1} unitCount={3} />);
  pick(/ban sales|close the stands/i);
  const toggle = screen.getByRole("button", { pressed: true, name: /stand|sale/i });
  expect(screen.getByRole("slider")).toHaveAccessibleName();
  expect(screen.getByText("0")).toBeVisible();
  pick(/hold off|check for/i);
  expect(toggle).toHaveAttribute("aria-pressed", "false");
  expect(screen.queryByText("0")).toBeNull();
});

it.each([en, zh])("keeps printed and interactive teaching examples consistent", (messages) => {
  const related = Object.entries(messages)
    .filter(([key]) => /^(sampleShowcase|p1Hook\.sample|onboarding\.sampleTeaser|wizard\.sample)/.test(key))
    .map(([, text]) => text)
    .join(" ");
  expect(related).not.toMatch(/1949|Harvard|哈佛|小儿麻痹|50 个假阳性|西克斯/);
  expect(messages["p1Hook.sampleBayes.surprise"]).toContain("1,098");
  expect(messages["p1Hook.sampleMarginal.match"]).toContain("1,788");
  for (const outcome of ["match", "review"] as const) {
    expect(messages[`sampleShowcase.test.${outcome}`]).toContain("0.1%");
  }
});
