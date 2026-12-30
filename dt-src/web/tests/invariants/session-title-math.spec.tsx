import { fireEvent, render, screen } from "@testing-library/react";
import SessionList from "@/components/SessionList";
import { expect, it, vi } from "vitest";
import OrganizedSessionList from "@/components/sessions/OrganizedSessionList";
import { displaySessionTitle } from "@/lib/session-title";

it.each([
  ["$-dfrac13×sqrt2$", "-1/3×√(2)"],
  ["$-\frac12\times\\sqrt2$", "-1/2 × √(2)"],
  ["$\\sqrt2$", "√(2)"],
])("retains the meaning of compact commands in the title %s", (formula, expected) => {
  expect(displaySessionTitle(formula, "New")).toBe(expected);
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "zh" } }),
}));

it("keeps curriculum math readable in recents without changing the stored or editable title", () => {
  const original = "大学微积分 · 数列极限 $\\varepsilon$-$N$ 量词顺序";
  const session = {
    id: "s", session_id: "s", title: original, created_at: 1, updated_at: 1,
    message_count: 2, last_message: "", content_workspace_id: "math",
    preferences: { mastery_path_id: "course" },
  };
  const label = displaySessionTitle(original, "新对话");
  expect(label).not.toMatch(/[$\\]/);
  expect(label).toMatch(/(ε|ϵ)-N/);
  const props = {
    sessions: [session], activeSessionId: null,
    onSelect: vi.fn(), onRename: vi.fn(), onDelete: vi.fn(), onOrganize: vi.fn(),
  };
  const { rerender } = render(<OrganizedSessionList {...props} recents />);
  expect(screen.getByText(label)).toBeVisible();
  const timeline = {
    sort: "updatedAt" as const, searching: true, limit: 30,
    setSort: vi.fn(), setSearching: vi.fn(), setQuery: vi.fn(), more: vi.fn(),
  };
  for (const query of ["\\varepsilon", label]) {
    rerender(<OrganizedSessionList {...props} timeline={{ ...timeline, query }} />);
    expect(screen.getByText(label)).toBeVisible();
  }
  rerender(<OrganizedSessionList {...props} timeline={{ ...timeline, query: "polar" }} />);
  expect(screen.queryByText(label)).toBeNull();
  expect(session.title).toBe(original);
  for (const plain of ["C:\\Users\\class_A", "Budget $10 to $20", "Lab_report_03"]) {
    expect(displaySessionTitle(plain, "New")).toBe(plain);
  }
  expect(displaySessionTitle("model_v2 (cost $12)", "新对话")).toBe("model_v2 (cost $12)");
});

it("renders grouped function arguments without treating two prices as math", () => {
  expect(displaySessionTitle(String.raw`导数 \(f(x)=x^2\)`, "New")).toBe("导数 f(x)=x²");
  expect(displaySessionTitle(String.raw`值域 \[f([0,1])\]`, "New")).toBe("值域 f([0,1])");
  for (const title of ["$10+$20", "A_$12/$18", "Cost $3.50 to $4.50", "C:\\class_A\\unit_1"]) {
    expect(displaySessionTitle(title, "New")).toBe(title);
  }
});

it("leads with the chapter only for a matching course in compact recents", () => {
  const course = "大学微积分/高等数学";
  const original = course + " · 逐次核验 $0/0$ 与 $\\infty/\\infty$ 的洛必达法则";
  const session = {
    id: "s", session_id: "s", title: original, created_at: 1, updated_at: 1,
    message_count: 2, last_message: "", content_workspace_id: "math",
    preferences: { workspace_mode: "mastery_path" as const, mastery_path_id: "course" },
  };
  const props = {
    compact: true, sessions: [session], activeSessionId: "s",
    masteryTopics: [{ path_id: "course", name: course, content_workspace_id: "math", emoji: "" }],
    onSelect: vi.fn(), onRename: vi.fn(), onDelete: vi.fn(),
  };
  const { rerender } = render(<SessionList {...props} />);
  const chapter = screen.getByText("逐次核验 0/0 与 ∞/∞ 的洛必达法则");
  expect(chapter).toBeVisible();
  expect(chapter.nextElementSibling).toHaveTextContent(course);
  fireEvent.click(screen.getByRole("button", { name: "Rename chat" }));
  expect(screen.getByRole("textbox")).toHaveValue(original);
  fireEvent.keyDown(screen.getByRole("textbox"), { key: "Escape" });
  rerender(<SessionList {...props} sessions={[{ ...session, title: "我的错题 · 待订正" }]} />);
  expect(screen.getByText("我的错题 · 待订正")).toBeVisible();
  rerender(<SessionList {...props} sessions={[{ ...session, preferences: {} }]} />);
  expect(screen.getByText(displaySessionTitle(original, ""))).toBeVisible();
  rerender(<SessionList {...props} sessions={[{ ...session, content_workspace_id: "elsewhere" }]} />);
  expect(screen.getByText(displaySessionTitle(original, ""))).toBeVisible();
});

it("keeps already-clipped math legible in older sidebar titles without parsing dollar prices", () => {
  const clipped = "求极限 $\\lim_{x \\to 0} \\frac{\\int_0^x (e^{t^2}-1)\\sin...";
  expect(displaySessionTitle(clipped, "新对话")).toMatch(/^求极限 lim\(x → 0\).*∫\[0, x\].*…/);
  const full = clipped.slice(0, -3) + " t\\,dt}{x^4}$";
  expect(displaySessionTitle(full, "新对话")).toContain("exp(t²)");
  expect(displaySessionTitle("$\\frac{x^{2}}{x^{3}}$", "New")).toBe("x²/x³");
  expect(displaySessionTitle(full, "新对话")).toMatch(/^求极限 lim\(x → 0\).*∫\[0, x\].*\/x⁴$/);
  expect(displaySessionTitle("积分 \\(\\int_0^1 x dx...", "New")).toBe("积分 ∫[0, 1] x dx…");
  expect(displaySessionTitle(clipped, "新对话")).not.toMatch(/[$\\{}_]|frac/);
  expect(displaySessionTitle("Price $25 and $35...", "Untitled")).toBe("Price $25 and $35...");
  expect(displaySessionTitle("路径 C:\\temp\\work...", "新对话")).toBe("路径 C:\\temp\\work...");
  expect(displaySessionTitle("原样保留 $x_1$", "新对话")).toBe("原样保留 x1");
});
