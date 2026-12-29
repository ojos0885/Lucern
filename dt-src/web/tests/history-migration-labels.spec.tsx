import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { historyVerdictLabel } from "@/features/review/model/history-verdict";
import { ensureLanguage, initI18n } from "@/i18n/init";
import DataMigrationSettingsSection from "@/features/settings/sections/DataMigrationSettingsSection";

vi.mock("@/hooks/useChatWorkspaces", () => ({ useChatWorkspaces: () => ({ workspaces: [] }) }));
vi.mock("@/features/settings/sections/LearningBackupSection", () => ({ default: () => null }));
vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => path,
  apiFetch: async (path: string) => Response.json(path.includes("/discover") ? {
    features: [{ feature: "doc_hub", files: 1, bytes: 32, path: "documents" }],
    historical: [],
    session_backend: "local",
  } : { operations: [] }),
}));

afterEach(cleanup);

it.each([
  ["zh", "共享文档内容"],
  ["en", "Shared document content"],
])("localizes the shared documents row in %s", async (lang, label) => {
  initI18n(lang);
  render(<DataMigrationSettingsSection />);
  expect(await screen.findByRole("checkbox", { name: new RegExp(label) })).toBeEnabled();
  expect(screen.queryByText("doc_hub")).toBeNull();
});

it.each([
  ["independent", "独立做对", "Independent"],
  ["hinted", "提示后做对", "Hinted"],
  ["wrong", "答错", "Wrong"],
  ["revealed", "查看解析", "Revealed"],
  ["appealed", "已申诉", "Appealed"],
  ["cram", "突击重练", "Cram"],
  ["self_report", "自评", "Self-assessed"],
  ["ungraded", "未评分", "Ungraded"],
  ["Legacy label", "Legacy label", "Legacy label"],
])("shows the %s history badge in both languages", async (code, zh, en) => {
  const i18n = initI18n();
  await ensureLanguage("zh");
  expect(historyVerdictLabel(code, i18n.getFixedT("zh"))).toBe(zh);
  expect(historyVerdictLabel(code, i18n.getFixedT("en"))).toBe(en);
});
