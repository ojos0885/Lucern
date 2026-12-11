import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import BillingSettingsSection from "@/features/settings/sections/BillingSettingsSection";
import RoutingSettingsSection from "@/features/settings/sections/RoutingSettingsSection";
import BillingPolicyEditor from "@/components/settings/BillingPolicyEditor";
import { defaultCatalog } from "@/features/settings/store/settings-model";
import { resolveSettingsKey } from "@/features/settings/navigation/settings-nav";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  saveBudget: vi.fn(),
  fetchPolicy: vi.fn(),
  admin: true,
}));
vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "reader", admin: mocks.admin }),
}));
vi.mock("@/shared/api/client", async (load) => ({
  ...(await load<typeof import("@/shared/api/client")>()),
  requestJson: mocks.request,
}));
vi.mock("@/lib/billing", async (load) => ({
  ...(await load<typeof import("@/lib/billing")>()),
  saveBudget: mocks.saveBudget,
  fetchBillingPolicy: mocks.fetchPolicy,
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ i18n: { language: "en" }, t: (key: string) => key }),
}));
vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => {
    const catalog = defaultCatalog();
    catalog.services.llm.profiles.push({
      id: "profile",
      name: "Local",
      binding: "custom",
      api_key: "",
      base_url: "",
      api_version: "",
      models: [{ id: "model", name: "Tutor", model: "tutor-v1" }],
    });
    return { catalog, taskKinds: [{ id: "chat", group: "chat" }] };
  },
}));

const policy = { strategy: "single", tasks: {}, models: [], version: 4 };
beforeEach(() => {
  mocks.admin = true;
});

it("keeps unified AI model family redirects and saves versioned task and model tiers", async () => {
  expect(resolveSettingsKey("llm")).toBe("llm");
  expect(resolveSettingsKey("routing")).toBe("routing");
  expect(resolveSettingsKey("usage")).toBe("usage");
  expect(resolveSettingsKey("connections")).toBe("llm");
  expect(resolveSettingsKey("embedding")).toBe("llm");
  expect(resolveSettingsKey("models")).toBe("llm");
  expect(resolveSettingsKey("task-models")).toBe("routing");
  expect(resolveSettingsKey("billing")).toBe("usage");
  expect(resolveSettingsKey("media-search")).toBe("voice");
  mocks.request.mockImplementation(async (url: string, options: RequestInit) => {
    if (url === "/api/routing/health") return { providers: [] };
    if (options.method === "PUT") return { ...JSON.parse(String(options.body)), version: 5 };
    return policy;
  });
  render(<RoutingSettingsSection />);
  expect(await screen.findByTestId("routing-single-summary")).toBeVisible();
  expect(screen.queryByTestId("routing-scenarios-grid")).toBeNull();
  expect(screen.queryByTestId("routing-advanced-drawer")).toBeNull();

  fireEvent.click(screen.getByTestId("routing-strategy-card-custom"));
  expect(screen.getByTestId("routing-scenarios-grid")).toBeVisible();
  const drawer = screen.getByTestId("routing-advanced-drawer");
  expect(drawer).not.toHaveAttribute("open");
  fireEvent.click(drawer.querySelector("summary")!);

  const chatSelect = screen.getByLabelText("routing.task.chat");
  expect(chatSelect.textContent).not.toContain("T2_BALANCED");
  expect(chatSelect.textContent).not.toContain("M_RERANK");
  fireEvent.change(chatSelect, { target: { value: "T2_BALANCED" } });
  fireEvent.change(screen.getByLabelText("Local · Tutor"), { target: { value: "T0_LOCAL" } });
  fireEvent.click(screen.getByRole("button", { name: "Save routing policy" }));
  expect(await screen.findByText("Routing policy saved.")).toBeVisible();
  const [, options] = mocks.request.mock.calls.find(([, options]) => options.method === "PUT")!;
  expect(JSON.parse(options.body)).toEqual({
    strategy: "custom",
    tasks: { chat: "T2_BALANCED" },
    models: [{ profile_id: "profile", model_id: "model", tier: "T0_LOCAL" }],
    expected_version: 4,
  });
});

it("keeps a standard account's ledger unpriced and separate by currency", async () => {
  mocks.admin = false;
  mocks.request.mockImplementation(async (url: string) => {
    if (url.startsWith("/api/billing/overview"))
      return {
        currencies: [
          { currency: "USD", lower: "1", upper: "2" },
          { currency: "CNY", lower: "3", upper: "3" },
        ],
        total_calls: 3,
        total_tokens: 200,
        unknown_cost_calls: 1,
      };
    if (url.startsWith("/api/billing/ledger"))
      return {
        rows: [{ call_id: "a", started_at: 100, task_kind: "chat", model: "Sample", cost: null }],
        has_more: false,
      };
    return { prices: [], builtin_prices: [] };
  });
  render(<BillingSettingsSection />);
  expect(await screen.findByText("USD 1–2")).toBeVisible();
  expect(screen.getByText("CNY 3")).toBeVisible();
  expect(screen.getByText("Unpriced")).toBeVisible();
  expect(mocks.fetchPolicy).not.toHaveBeenCalled();
});

it("keeps an existing budget's currency and version when enabling its monthly hard stop", async () => {
  const onSaved = vi.fn();
  mocks.saveBudget.mockResolvedValue({});
  render(
    <BillingPolicyEditor
      onSaved={onSaved}
      policy={{
        version: 3,
        prices: [],
        budget: { amount: "15", currency: "USD", timezone: "UTC", threshold_percent: 80 },
      }}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: /budget/i }));
  const toggle = screen.getByRole("checkbox", { name: "Stop paid calls at the monthly budget" });
  expect(toggle).not.toBeChecked();
  fireEvent.click(toggle);
  fireEvent.click(screen.getByRole("button", { name: /^save/i }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
  expect(mocks.saveBudget.mock.calls[0].slice(0, 3)).toEqual([
    3,
    expect.any(String),
    { amount: "15", currency: "USD", timezone: "UTC", threshold_percent: 80, hard_stop: true },
  ]);
});
