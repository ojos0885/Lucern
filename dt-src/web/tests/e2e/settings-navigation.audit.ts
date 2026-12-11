import { sourceModuleInventory } from "./fixtures/modules";
import { expect, test, type Page } from "@playwright/test";

// All writes are intercepted. Regression coverage must never change a developer's settings.
async function mockSettings(
  page: Page,
  options: {
    savedDraft?: boolean;
    restricted?: boolean;
    language?: "en" | "zh";
    theme?: "light" | "dark";
  } = {},
) {
  const profile = (id: string, model: string) => ({
    id,
    name: id === "legacy" ? "My existing provider" : "Other provider",
    binding: "openai",
    base_url: "https://example.invalid/v1",
    api_key: "***",
    api_version: "2025-01-01",
    extra_headers: { "X-Custom-Header": "preserve-me" },
    api_format: "openai_chat",
    models: [
      {
        id: `${id}-model`,
        name: model,
        model,
        context_window: "128000",
        temperature: "0.37",
        custom_future_field: "keep-model-field",
      },
    ],
    custom_future_field: "keep-profile-field",
  });
  let catalog = {
    version: 1,
    connections: [
      {
        id: "saved-connection",
        name: "Existing connection",
        provider: "openai",
        api_key: "***",
        base_url: "https://example.invalid/v1",
        api_version: "",
      },
    ],
    services: Object.fromEntries(
      [
        "llm",
        "task",
        "embedding",
        "search",
        "tts",
        "stt",
        "imagegen",
        "videogen",
      ].map((service) => [
        service,
        service === "llm"
          ? {
              active_profile_id: "legacy",
              active_model_id: "legacy-model",
              profiles: [
                profile("other", "other-model"),
                profile("legacy", "existing-model"),
              ],
            }
          : { active_profile_id: null, active_model_id: null, profiles: [] },
      ]),
    ),
    custom_future_field: { preserved: true },
  };
  const original = structuredClone(catalog);
  let timeout = 321;
  let parked: any = options.savedDraft
    ? {
        version: 1,
        updated_at: "2026-09-16",
        catalog: structuredClone(catalog),
        extensions: { "chat-timeout": { chat_response_timeout: 678 } },
      }
    : null;
  if (parked)
    parked.catalog.services.llm.profiles[1].models[0].model = "parked-model";
  let failWrites = false;
  const writes: { path: string; body: any }[] = [];
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/modules") return route.fulfill({ json: sourceModuleInventory });
    const method = request.method();
    const body = request.postDataJSON();
    const write =
      ["PUT", "POST", "DELETE", "PATCH"].includes(method) &&
      ![
        "/api/settings/model-capabilities",
        "/api/settings/test-provider",
      ].includes(path);
    if (write) {
      writes.push({ path, body });
      if (failWrites)
        return route.fulfill({
          status: 500,
          json: { detail: "Simulated save failure" },
        });
    }
    let json: any;
    if (path === "/api/auth/status")
      json = {
        enabled: !!options.restricted,
        authenticated: true,
        is_admin: !options.restricted,
        preset: options.restricted ? "learner" : null,
      };
    else if (path === "/api/settings" && method === "PATCH") {
      parked = body.pending ? { ...body.pending, version: 1, updated_at: "2026-09-16" } : null;
      json = { pending: parked };
    } else if (path === "/api/settings" || path === "/api/settings/ui")
      json = {
        ui: {
          theme: options.theme ?? "light",
          language: options.language ?? "en",
          response_language: options.language ?? "en",
          chat_response_timeout: timeout,
          code_block_theme: "github",
          code_block_show_line_numbers: true,
          code_block_wrap_long_lines: true,
        },
        pending: parked,
        ...(options.restricted ? {} : { catalog }),
        providers: {
          llm: [
            {
              value: "openai",
              label: "OpenAI",
              base_url: "https://api.openai.com/v1",
              api_formats: ["auto", "openai_chat"],
              default_api_format: "auto",
            },
          ],
        },
        connection_targets: [],
      };
      else if (path === "/api/settings/apply") {
      catalog = structuredClone(body.catalog);
      parked = null;
      json = { catalog };
    } else if (path === "/api/settings/chat-response-timeout") {
      if (write) timeout = body.chat_response_timeout;
      json = { chat_response_timeout: timeout };
    } else if (path === "/api/settings/chat-starters")
      json = {
        settings: { trace_count: 5, ask_hint_enabled: true },
        bounds: { trace_count: { min: 1, max: 50 } },
      };
    else if (path === "/api/system/status")
      json = { backend: { status: "online" } };
    else if (path === "/api/settings/readiness")
      json = {
        schema_version: "deeptutor.settings-readiness/v2",
        ok: true,
        summary: {},
        rows: [],
        notices: [],
      };
    else if (path.includes("llm/options")) json = { options: [] };
    else return route.fulfill({ status: 404, json: {} });
    return route.fulfill({ status: 200, json });
  });
  return {
    writes,
    original,
    catalog: () => catalog,
    draft: () => parked,
    fail: (value: boolean) => {
      failWrites = value;
    },
  };
}

const nav = (page: Page) =>
  page.getByRole("navigation", { name: "Settings sections", exact: true });

test.describe("Independent settings", () => {
  test("loads existing configuration without writes, separates pages, and keeps edits across navigation", async ({
    page,
  }) => {
    const state = await mockSettings(page);
    await page.goto("/settings#llm", { waitUntil: "domcontentloaded" });
    await expect(page).toHaveURL(/\/settings\/llm(?:\?|$)/);
    await page.getByRole("button", { name: /My existing provider/ }).click();
    await expect(page.getByLabel("API key", { exact: true })).toHaveValue("***");
    await expect(
      page
        .getByTestId("provider-models-panel")
        .getByText("existing-model", { exact: true })
        .first(),
    ).toBeVisible();
    await expect(page.locator("[data-settings-page]")).toHaveCount(1);
    await expect(
      page.getByRole("button", { name: "Apply changes", exact: true }),
    ).toHaveCount(0);
    expect(state.writes).toEqual([]);
    await page.getByLabel("API key", { exact: true }).fill("updated-key");
    await expect(
      page.getByText("Unsaved changes", { exact: true }),
    ).toBeVisible();
    await nav(page)
      .getByTestId("settings-advanced-drawer")
      .locator("summary")
      .click();
    await nav(page)
      .getByRole("link", { name: "Appearance", exact: true })
      .click();
    await expect(page).toHaveURL((url) => url.pathname === "/settings/appearance");
    await expect(page.getByLabel("API key", { exact: true })).toHaveCount(0);
    await nav(page)
      .getByRole("link", { name: "Models & Providers", exact: true })
      .click();
    await page.getByRole("button", { name: /My existing provider/ }).click();
    await expect(page.getByLabel("API key", { exact: true })).toHaveValue(
      "updated-key",
    );
    expect(state.catalog()).toEqual(state.original);
    const expected = structuredClone(state.original);
    expected.services.llm.profiles[1].api_key = "updated-key";
    await page
      .getByRole("button", { name: "Apply changes", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "Apply changes", exact: true }),
    ).toHaveCount(0);
    expect(state.catalog()).toEqual(expected);
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: /My existing provider/ }).click();
    await expect(page.getByLabel("API key", { exact: true })).toHaveValue(
      "updated-key",
    );
    await page.screenshot({ path: "test-results/settings-models-desktop.png" });
  });

  test("preserves profile deep links and editing an inactive provider does not activate it", async ({
    page,
  }) => {
    const state = await mockSettings(page);
    await page.goto("/settings#llm?provider=llm%3Aother", {
      waitUntil: "domcontentloaded",
    });
    await expect(
      page.getByRole("heading", { name: "Other provider", exact: true }),
    ).toBeVisible();
    await expect(
      page
        .getByTestId("provider-models-panel")
        .getByText("other-model", { exact: true })
        .first(),
    ).toBeVisible();
    await page.getByLabel("API key", { exact: true }).fill("edited-inactive-key");
    await expect(
      page.getByText("Unsaved changes", { exact: true }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Apply changes", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "Apply changes", exact: true }),
    ).toHaveCount(0);
    expect(state.catalog().services.llm.active_profile_id).toBe("legacy");
    expect(state.catalog().services.llm.active_model_id).toBe("legacy-model");
    expect(state.catalog().services.llm.profiles[1]).toEqual(
      state.original.services.llm.profiles[1],
    );
    expect(state.catalog().services.llm.profiles[0].api_key).toBe(
      "edited-inactive-key",
    );
  });

  test("restores old drafts and preserves non-catalog edits when changing pages", async ({
    page,
  }) => {
    const state = await mockSettings(page, { savedDraft: true });
    await page.goto("/settings/starters", { waitUntil: "domcontentloaded" });
    const timeout = page.getByRole("spinbutton", { name: "Timeout (seconds)" });
    await expect(timeout).toHaveValue("678");
    await timeout.fill("789");
    await nav(page)
      .getByRole("link", { name: "Models & Providers", exact: true })
      .click();
    await page.getByRole("button", { name: /My existing provider/ }).click();
    await expect(
      page
        .getByTestId("provider-models-panel")
        .getByText("parked-model", { exact: true }),
    ).toBeVisible();
    await nav(page)
      .getByTestId("settings-advanced-drawer")
      .locator("summary")
      .click();
    await nav(page)
      .getByRole("link", { name: "Conversation", exact: true })
      .click();
    await expect(timeout).toHaveValue("789");
    await nav(page)
      .getByRole("link", { name: "Appearance", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Apply changes", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "Apply changes", exact: true }),
    ).toHaveCount(0);
    expect(
      state.writes.find(
        (write) => write.path === "/api/settings/chat-response-timeout",
      )?.body,
    ).toEqual({ chat_response_timeout: 789 });
    await nav(page)
      .getByRole("link", { name: "Conversation", exact: true })
      .click();
    await expect(timeout).toHaveValue("789");
  });

  test("failed applies retain the edited values when returning", async ({
    page,
  }) => {
    const state = await mockSettings(page);
    await page.goto("/settings/llm?provider=llm%3Alegacy", {
      waitUntil: "domcontentloaded",
    });
    await page.getByLabel("API key", { exact: true }).fill("do-not-lose-key");
    state.fail(true);
    await page
      .getByRole("button", { name: "Apply changes", exact: true })
      .click();
    await expect(page.getByText(/Could not apply:/)).toBeVisible();
    expect(state.catalog()).toEqual(state.original);
    await page
      .getByRole("button", { name: "Back to app", exact: true })
      .click();
    await page.getByRole("button", { name: "Apply and return" }).click();
    await expect(page.getByRole("dialog").getByRole("alert")).toHaveText(
      /failed|could not|unavailable/i,
    );
    await expect(page).toHaveURL(/\/settings\/llm(?:\?|$)/);
    await page.getByRole("button", { name: "Keep editing" }).click();
    await expect(page.getByLabel("API key", { exact: true })).toHaveValue(
      "do-not-lose-key",
    );
    state.fail(false);
    await page.getByRole("button", { name: "Discard", exact: true }).click();
    await expect(page.getByLabel("API key", { exact: true })).toHaveValue("***");
  });

  test("search reaches nested model settings and legacy links remain usable", async ({
    page,
  }) => {
    await mockSettings(page);
    await page.goto("/settings", { waitUntil: "domcontentloaded" });
    await expect(
      page.getByRole("heading", { name: "General & Appearance", exact: true }),
    ).toBeVisible();
    await nav(page)
      .getByRole("textbox", { name: "Search settings" })
      .fill("embedding");
    await nav(page)
      .getByRole("link", { name: "Models & Providers", exact: true })
      .click();
    await expect(page).toHaveURL((url) => url.pathname === "/settings/llm");
    await expect(page.locator("[data-settings-page]")).toHaveCount(1);
    await page.goBack();
    await expect(page).toHaveURL((url) => url.pathname === "/settings/general");
    await page.goto("/settings#about", { waitUntil: "domcontentloaded" });
    await expect(page).toHaveURL((url) => url.pathname === "/settings/about");
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
  });

  test("mobile navigation and Chinese settings do not overflow", async ({
    page,
  }) => {
    await mockSettings(page, { language: "zh" });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/settings/general", { waitUntil: "domcontentloaded" });
    await expect(
      page.getByRole("heading", { name: "常规与外观", exact: true }),
    ).toBeVisible();
    await page.screenshot({ path: "test-results/settings-general-mobile.png" });
    await page.getByRole("button", { name: "设置分区" }).click();
    await page
      .getByRole("dialog")
      .getByRole("link", { name: "模型与服务商", exact: true })
      .click();
    await expect(page).toHaveURL(/\/settings\/llm(?:\?|$)/);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.getByRole("button", { name: /My existing provider/ }).click();
    await expect(page.getByLabel("API Key", { exact: true })).toBeVisible();
    await expect(
      page
        .getByTestId("provider-models-panel")
        .getByText("existing-model", { exact: true })
        .first(),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({ path: "test-results/settings-models-mobile.png" });
  });

  test("restricted users cannot mount protected sections via direct URLs or search", async ({
    page,
  }) => {
    const state = await mockSettings(page, { restricted: true });
    const protectedRequests: string[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/api/settings/chat-attachments"))
        protectedRequests.push(request.url());
    });
    await page.goto("/settings/attachments", { waitUntil: "domcontentloaded" });
    await expect(
      page.getByRole("heading", { name: "This settings page is unavailable." }),
    ).toBeVisible();
    expect(protectedRequests).toEqual([]);
    await nav(page)
      .getByRole("textbox", { name: "Search settings" })
      .fill("attachments");
    await expect(
      nav(page).getByRole("link", { name: "Attachments" }),
    ).toHaveCount(0);
    expect(state.writes).toEqual([]);
  });

  test("desktop general layout has one sidebar and no catalog writes", async ({
    page,
  }) => {
    const state = await mockSettings(page, { language: "zh" });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("/settings/general", { waitUntil: "domcontentloaded" });
    await expect(
      page.getByRole("heading", { name: "常规与外观", exact: true }),
    ).toBeVisible();
    await expect(page.locator("aside")).toHaveCount(1);
    await page.screenshot({
      path: "test-results/settings-general-desktop.png",
    });
    expect(state.writes).toEqual([]);
  });
});

test("diagnostics target the provider being edited without changing the active choice", async ({
  page,
}) => {
  const state = await mockSettings(page);
  let diagnosticCatalog: any;
  await page.route("**/api/settings/tests/llm/start*", async (route) => {
    diagnosticCatalog = route.request().postDataJSON().catalog;
    // No real provider call: capture just the request contract.
    await route.fulfill({
      status: 400,
      json: { detail: "Test transport intentionally disabled" },
    });
  });
  await page.goto("/settings/llm?provider=llm%3Aother", {
    waitUntil: "domcontentloaded",
  });
  await expect(
    page.getByRole("heading", { name: "Other provider", exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByTestId("provider-models-panel")
      .getByText("other-model", { exact: true })
      .first(),
  ).toBeVisible();
  await page
    .getByTestId("provider-models-panel")
    .getByRole("button", { name: "Test", exact: true })
    .first()
    .click();
  await page.getByRole("button", { name: "Test model", exact: true }).click();
  await expect
    .poll(() => diagnosticCatalog?.services.llm.active_profile_id)
    .toBe("other");
  expect(diagnosticCatalog.services.llm.active_model_id).toBe("other-model");
  expect(state.catalog()).toEqual(state.original);
  await expect(
    page.getByRole("button", { name: "Apply changes", exact: true }),
  ).toHaveCount(0);
});

test("a failed section save never clears the pending edits", async ({
  page,
}) => {
  const state = await mockSettings(page);
  await page.route("**/api/settings/chat-response-timeout*", (route) =>
    route.fulfill({ status: 500, json: { detail: "Save failed" } }),
  );
  await page.goto("/settings/starters", { waitUntil: "domcontentloaded" });
  const timeout = page.getByRole("spinbutton", { name: "Timeout (seconds)" });
  await expect(timeout).toHaveValue("321");
  await timeout.fill("888");
  await page
    .getByRole("button", { name: "Apply changes", exact: true })
    .click();
  await expect(page.getByText(/Could not apply:/)).toBeVisible();
  await nav(page)
    .getByRole("link", { name: "Appearance", exact: true })
    .click();
  await nav(page)
    .getByRole("link", { name: "Conversation", exact: true })
    .click();
  await expect(timeout).toHaveValue("888");
  expect(state.draft().extensions["chat-timeout"]).toEqual({
    chat_response_timeout: 888,
  });
  expect(state.catalog()).toEqual(state.original);
});

test("setup links lead to unified AI model center and runtime status", async ({ page }) => {
  await mockSettings(page);
  await page.goto("/settings/general", { waitUntil: "domcontentloaded" });
  await page.getByTestId("general-model-status-card").getByRole("link").click();
  await expect(page).toHaveURL((url) => url.pathname === "/settings/llm");
  await expect(page.locator("[data-settings-page]")).toHaveCount(1);
  await page.getByRole("tab", { name: "Model routing", exact: true }).click();
  await expect(page).toHaveURL((url) => url.pathname === "/settings/routing");
  await page.getByRole("tab", { name: "Usage", exact: true }).click();
  await expect(page).toHaveURL((url) => url.pathname === "/settings/usage");
  await nav(page)
    .getByTestId("settings-advanced-drawer")
    .locator("summary")
    .click();
  await nav(page).getByRole("link", { name: "Runtime status", exact: true }).click();
  await expect(page).toHaveURL((url) => url.pathname === "/settings/status");
});

test("provider discovery stays staged and model choices preserve existing models", async ({ page }) => {
  const state = await mockSettings(page);
  const probes: any[] = [];
  await page.route("**/api/settings/test-provider*", async route => {
    probes.push(route.request().postDataJSON());
    await route.fulfill({ json: { status: "connected", models: [{ id: "new-provider-model" }, { id: "existing-model" }] } });
  });
  await page.goto("/settings/connections?provider=llm:legacy", { waitUntil: "domcontentloaded" });
  await expect(page).toHaveURL(/\/settings\/llm/);
  await page.getByLabel("API key", { exact: true }).fill("new-unsaved-key");
  await page.getByTestId("provider-test-connection-btn").click();
  await expect(page.getByTestId("provider-test-connection-status")).toBeVisible();
  expect(probes[0]).toMatchObject({ api_key: "new-unsaved-key", profile_id: "legacy", service: "llm", extra_headers: { "X-Custom-Header": "preserve-me" } });
  expect(probes[0]).not.toHaveProperty("model");
  expect(state.writes).toEqual([]);
  await page
    .getByTestId("provider-models-panel")
    .getByRole("button", { name: "Get model list", exact: true })
    .click();
  await page.getByLabel("new-provider-model", { exact: true }).check();
  await page.getByRole("button", { name: "Add selected models", exact: true }).click();
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  expect(state.catalog()).toEqual(state.original);
  await page.getByRole("button", { name: "Apply changes", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Apply changes", exact: true }),
  ).toHaveCount(0);
  const updated = state.catalog().services.llm;
  expect(updated.active_profile_id).toBe("legacy");
  expect(updated.active_model_id).toBe("legacy-model");
  expect(updated.profiles[1].models).toHaveLength(2);
  expect(updated.profiles[1].models[0]).toEqual(
    state.original.services.llm.profiles[1].models[0],
  );
  expect(updated.profiles[1].models[1].model).toBe("new-provider-model");
  expect(updated.profiles[0]).toEqual(state.original.services.llm.profiles[0]);
});

test("provider errors and unsupported discovery keep manual entry available", async ({ page }) => {
  await mockSettings(page);
  let status = "auth_error";
  await page.route("**/api/settings/test-provider*", route => route.fulfill({ json: { status, models: [] } }));
  await page.goto("/settings/llm?provider=llm%3Alegacy", { waitUntil: "domcontentloaded" });
  await page
    .getByTestId("provider-models-panel")
    .getByRole("button", { name: "Add model", exact: true })
    .click();
  await page.getByLabel("Model ID", { exact: true }).fill("manual-custom-id");
  await expect(page.getByLabel("Model ID", { exact: true })).toHaveValue("manual-custom-id");
  status = "connected";
  await page.getByTestId("provider-test-connection-btn").click();
  await expect(page.getByTestId("provider-test-connection-status")).toBeVisible();
  await expect(page.getByLabel("Model ID", { exact: true })).toHaveValue("manual-custom-id");
});

test("a delayed probe cannot attach results to changed credentials or another provider", async ({ page }) => {
  const state = await mockSettings(page);
  let finish: (() => void) | undefined;
  await page.route("**/api/settings/test-provider*", async route => {
    await new Promise<void>(resolve => { finish = resolve; });
    await route.fulfill({ json: { status: "connected", models: [{ id: "stale-model" }] } }).catch(() => {});
  });
  await page.goto("/settings/llm?provider=llm:legacy", { waitUntil: "domcontentloaded" });
  await page.getByTestId("provider-test-connection-btn").click();
  await expect.poll(() => Boolean(finish)).toBe(true);
  await page.getByLabel("API key", { exact: true }).fill("changed-key");
  await page.getByRole("button", { name: /Other provider.*models/ }).click();
  await expect(page.getByRole("heading", { name: "Other provider", exact: true })).toBeVisible();
  finish!();
  await expect(page.getByTestId("provider-test-connection-btn")).toBeEnabled();
  await expect(page.getByTestId("provider-test-connection-status")).toHaveCount(0);
  await page.getByRole("button", { name: "Apply changes", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Apply changes", exact: true }),
  ).toHaveCount(0);
  expect(
    state.catalog().services.llm.profiles.every((profile: any) => !profile.discovery),
  ).toBe(true);
});

test("dark tablet settings keep provider hierarchy and keyboard access", async ({ page }) => {
  await mockSettings(page, { theme: "dark", language: "zh" });
  await page.addInitScript(() => localStorage.setItem("deeptutor-theme", "dark"));
  await page.setViewportSize({ width: 900, height: 1100 });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/settings/llm", { waitUntil: "domcontentloaded" });
  await expect(page.locator("html")).toHaveClass(/dark/);
  const other = page.getByRole("button", { name: /Other provider.*模型/ });
  await other.focus();
  await page.keyboard.press("Enter");
  await expect(other).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "Other provider", exact: true })).toBeVisible();
  const provider = page.getByRole("button", { name: /My existing provider.*模型/ });
  await provider.focus();
  await page.keyboard.press("Enter");
  await expect(provider).toHaveAttribute("aria-pressed", "true");
  await expect(other).toHaveAttribute("aria-pressed", "false");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

test("a new provider can be tested with only a key and supplies discovered model choices", async ({ page }) => {
  const state = await mockSettings(page);
  const probes: any[] = [];
  await page.route("**/api/settings/test-provider*", route => {
    probes.push(route.request().postDataJSON());
    return route.fulfill({ json: { status: "connected", models: [{ id: "chosen-model" }] } });
  });
  await page.goto("/settings/llm", { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: "Add provider", exact: true }).click();
  const providerType = page.getByRole("radiogroup", { name: "Provider type", exact: true })
    .getByRole("radio", { name: "OpenAI", exact: true });
  await providerType.focus();
  await page.keyboard.press("Space");
  await expect(providerType).toBeChecked();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByLabel("API key", { exact: true }).fill("new-key");
  await page.getByTestId("provider-test-connection-btn").click();
  await expect(page.getByTestId("provider-test-connection-status")).toBeVisible();
  expect(probes[0]).toMatchObject({ api_key: "new-key", base_url: "https://api.openai.com/v1" });
  await page
    .getByTestId("provider-models-panel")
    .getByRole("button", { name: "Get model list", exact: true })
    .click();
  await page.getByLabel("chosen-model", { exact: true }).check();
  await page.getByRole("button", { name: "Add selected models", exact: true }).click();
  await page.getByRole("button", { name: "Apply changes", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Apply changes", exact: true }),
  ).toHaveCount(0);
  const llm = state.catalog().services.llm;
  expect(llm.active_profile_id).toBe("legacy");
  expect(llm.active_model_id).toBe("legacy-model");
  expect(llm.profiles.slice(0, 2)).toEqual(state.original.services.llm.profiles);
  expect(llm.profiles[2].models).toHaveLength(1);
  expect(llm.profiles[2].models[0].model).toBe("chosen-model");
});
