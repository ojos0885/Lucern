import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import OrganizedSessionList from "@/components/sessions/OrganizedSessionList";
import { displaySessionTitle } from "@/lib/session-title";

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
