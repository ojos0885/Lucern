import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DefaultTextbookSelect } from "@/components/settings/SettingsOverview";

const api = vi.hoisted(() => ({ fetch: vi.fn(), list: vi.fn() }));
vi.mock("@/lib/api", () => ({ apiUrl: (path: string) => path, apiFetch: api.fetch }));
vi.mock("@/features/knowledge/api/catalog", () => ({ listKnowledgeBases: api.list }));
vi.mock("@/lib/learning-library", () => ({ learningLibrary: async () => ({ items: [] }) }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (s: string) => s }) }));
beforeEach(() => {
  api.fetch.mockReset().mockImplementation(async () => Response.json({ ui: { default_knowledge_base: "A" } }));
  api.list.mockReset().mockResolvedValue([{ name: "A" }, { name: "B" }]);
});
afterEach(cleanup);

it("P0-03 rolls back on non-OK and retries the exact unconfirmed textbook", async () => {
  render(<DefaultTextbookSelect />);
  const select = await screen.findByRole("combobox");
  api.fetch.mockResolvedValueOnce(new Response(null, { status: 500 }));
  fireEvent.change(select, { target: { value: "B" } });
  expect(select).toBeDisabled();
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(select).toHaveValue("A");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(select).toBeEnabled());
  expect(select).toHaveValue("B");
  expect(api.fetch.mock.calls.slice(1).map(call => JSON.parse(call[1].body))).toEqual([{ name: "B" }, { name: "B" }]);
});

it("P0-03 distinguishes a failed list from an empty shelf", async () => {
  api.list.mockRejectedValueOnce(new Error("offline"));
  render(<DefaultTextbookSelect />);
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByRole("combobox")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("combobox")).toHaveValue("A");
});
