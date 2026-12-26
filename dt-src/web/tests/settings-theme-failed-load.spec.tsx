import React, { useEffect } from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import {
  SettingsProvider,
  useSettings,
} from "@/features/settings/store/SettingsStore";
import { SettingsLoadStatusBanner } from "@/components/settings/SettingsLoadStatusBanner";
import { LANGUAGE_STORAGE_KEY, RESPONSE_LANGUAGE_STORAGE_KEY } from "@/lib/app-shell-storage";
import { THEME_STORAGE_KEY } from "@/lib/theme";

const mocks = vi.hoisted(() => ({ fetch: vi.fn() }));

vi.mock("@/lib/api", () => ({
  apiUrl: (s: string) => s,
  apiFetch: (...args: unknown[]) => mocks.fetch(...args),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
const t = (key: string) => key;
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t, i18n: { language: "en" } }),
}));
vi.mock("@/context/AppShellContext", () => ({
  useAppShell: () => ({
    codeBlockTheme: "github",
    codeBlockShowLineNumbers: false,
    codeBlockWrapLongLines: false,
  }),
}));
vi.mock("@/lib/llm-options", () => ({ invalidateLLMOptionsCache: vi.fn() }));

let settings: ReturnType<typeof useSettings>;

function reply(value: unknown, ok = true, status = ok ? 200 : 503) {
  return {
    ok,
    status,
    statusText: ok ? "OK" : "Service Unavailable",
    json: async () => value,
  };
}

function installFetch(settingsOk: boolean, theme: string) {
  mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (url === "/api/settings" && method === "GET") {
      if (!settingsOk) return reply({ detail: "down" }, false);
      return reply({
        ui: {
          theme,
          language: "en",
          response_language: "en",
          code_block_theme: "github",
          code_block_show_line_numbers: false,
          code_block_wrap_long_lines: false,
        },
      });
    }
    if (url === "/api/system/status") return reply({ detail: "down" }, false);
    return reply({ draft: null });
  });
}

function Capture() {
  const value = useSettings();
  useEffect(() => {
    settings = value;
  }, [value]);
  return null;
}

async function ready() {
  render(
    <SettingsProvider>
      <Capture />
      <SettingsLoadStatusBanner />
    </SettingsProvider>,
  );
  await waitFor(() => expect(settings.settingsLoading).toBe(false));
}

function uiPuts() {
  return mocks.fetch.mock.calls.filter(
    ([url, init]) =>
      url === "/api/settings/ui" &&
      (init as RequestInit | undefined)?.method === "PUT",
  );
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.className = "";
});

it("shows a stored palette after settings fail to load, instead of the system placeholder", async () => {
  localStorage.setItem(THEME_STORAGE_KEY, "light");
  installFetch(false, "system");

  await ready();

  expect(settings.settingsError).toBeTruthy();
  expect(settings.theme).toBe("light");
});

it("does not apply the placeholder system theme when a later UI change is saved", async () => {
  localStorage.setItem(THEME_STORAGE_KEY, "light");
  installFetch(false, "system");
  await ready();

  await act(async () => {
    await settings.updateLanguage("zh");
  });

  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  expect(document.documentElement.classList.contains("theme-snow")).toBe(false);
  expect(document.documentElement.classList.contains("dark")).toBe(false);
  const puts = uiPuts();
  expect(puts).toHaveLength(1);
  const body = JSON.parse(String((puts[0][1] as RequestInit).body));
  expect(body.language).toBe("zh");
  expect(body).not.toHaveProperty("theme");
});

it("does not persist system when nothing is stored and settings fail to load", async () => {
  installFetch(false, "system");
  await ready();

  await act(async () => {
    await settings.updateLanguage("zh");
  });

  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
  const body = JSON.parse(String((uiPuts()[0][1] as RequestInit).body));
  expect(body).not.toHaveProperty("theme");
});

it("sends minimal language delta without clobbering explicit local theme after settings load", async () => {
  localStorage.setItem(THEME_STORAGE_KEY, "light");
  installFetch(true, "dark");
  await ready();

  expect(settings.theme).toBe("light");
  await act(async () => {
    await settings.updateLanguage("zh");
  });

  const body = JSON.parse(String((uiPuts()[0][1] as RequestInit).body));
  expect(body).toEqual({ language: "zh" });
  expect(settings.theme).toBe("light");
});

it("sends minimal language delta without clobbering server theme after settings load", async () => {
  localStorage.removeItem(THEME_STORAGE_KEY);
  installFetch(true, "dark");
  await ready();

  expect(settings.theme).toBe("dark");
  await act(async () => {
    await settings.updateLanguage("zh");
  });

  const body = JSON.parse(String((uiPuts()[0][1] as RequestInit).body));
  expect(body).toEqual({ language: "zh" });
  expect(settings.theme).toBe("dark");
});

it("applies and persists theme immediately once settings reload succeeds", async () => {
  localStorage.setItem(THEME_STORAGE_KEY, "light");
  document.documentElement.classList.add("theme-glacier");
  installFetch(false, "system");
  await ready();

  await act(async () => {
    await settings.updateLanguage("zh");
  });

  installFetch(true, "gemini");
  await act(async () => {
    await settings.reloadSettings();
  });

  expect(settings.theme).toBe("light");
  await act(async () => {
    await settings.updateTheme("dark");
  });

  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  expect(document.documentElement.classList.contains("dark")).toBe(true);
  const lastBody = JSON.parse(String((uiPuts().at(-1)![1] as RequestInit).body));
  expect(lastBody).toEqual({ theme: "dark" });
});

it("keeps an explicit palette picked during a settings outage across reload", async () => {
  localStorage.setItem(THEME_STORAGE_KEY, "light");
  installFetch(false, "system");
  await ready();
  expect(settings.settingsError).toBeTruthy();

  await act(async () => {
    await settings.updateLanguage("zh");
    await settings.updateTheme("dark");
  });
  expect(uiPuts().map(([, init]) => JSON.parse(String((init as RequestInit).body)))).toEqual([
    { language: "zh" },
    { theme: "dark" },
  ]);
  expect(settings.theme).toBe("dark");
  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  expect(document.documentElement.classList.contains("dark")).toBe(true);

  installFetch(true, "light");
  await act(async () => {
    await settings.reloadSettings();
  });
  expect(settings.theme).toBe("dark");
  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  expect(uiPuts()).toHaveLength(2);
});

it("keeps both local language choices visible on settings failure without writing a fallback", async () => {
  localStorage.setItem(LANGUAGE_STORAGE_KEY, "zh");
  installFetch(false, "system");
  await ready();
  expect(settings.language).toBe("zh");
  expect(settings.responseLanguage).toBe("zh");
  expect(localStorage.getItem(RESPONSE_LANGUAGE_STORAGE_KEY)).toBeNull();
  expect(uiPuts()).toHaveLength(0);
});

it("honours a separate reply language while settings are unavailable and after retry", async () => {
  localStorage.setItem(LANGUAGE_STORAGE_KEY, "en");
  localStorage.setItem(RESPONSE_LANGUAGE_STORAGE_KEY, "zh");
  installFetch(false, "system");
  await ready();
  expect(settings.language).toBe("en");
  expect(settings.responseLanguage).toBe("zh");
  installFetch(true, "system");
  await act(async () => { await settings.reloadSettings(); });
  expect(settings.responseLanguage).toBe("zh");
  expect(settings.settingsError).toBeNull();
});

it("shows the settings HTTP status once and keeps implementation text out of the alert", async () => {
  installFetch(false, "system");
  await ready();
  const alert = screen.getByRole("alert");
  expect(alert.textContent?.match(/HTTP 503/g)).toHaveLength(1);
  expect(alert).not.toHaveTextContent("Settings fetch failed");
  expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
});

it("keeps arbitrary request failure details out of the settings banner", async () => {
  mocks.fetch.mockRejectedValue(new Error("private fixture detail"));
  await ready();
  expect(screen.getByRole("alert")).not.toHaveTextContent("private fixture detail");
  expect(settings.settingsError).not.toContain("private fixture detail");
});
