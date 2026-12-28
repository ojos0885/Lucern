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
  render(<OrganizedSessionList sessions={[session]} recents activeSessionId={null}
    onSelect={vi.fn()} onRename={vi.fn()} onDelete={vi.fn()} onOrganize={vi.fn()} />);
  expect(screen.getByText(label)).toBeVisible();
  expect(session.title).toBe(original);
  for (const plain of ["C:\\Users\\class_A", "Budget $10 to $20", "Lab_report_03"]) {
    expect(displaySessionTitle(plain, "New")).toBe(plain);
  }
  expect(displaySessionTitle("model_v2 (cost $12)", "新对话")).toBe("model_v2 (cost $12)");
});
