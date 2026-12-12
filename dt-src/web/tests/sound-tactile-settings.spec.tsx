import fs from "node:fs";
import path from "node:path";
import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SettingsOverview from "@/components/settings/SettingsOverview";
import SettingsNav from "@/components/settings/SettingsNav";
import { SettingsAccessProvider } from "@/features/settings/navigation/SettingsAccessProvider";
import { resolveSettingsKey } from "@/features/settings/navigation/settings-nav";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/general",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/settings/store", () => ({
  RESPONSE_LANGUAGE_OPTIONS: [{ value: "zh", label: "中文" }],
  useUiSettings: () => ({
    language: "zh",
    responseLanguage: "zh",
    theme: "light",
    proseFont: "sans",
    updateLanguage: vi.fn(),
    updateResponseLanguage: vi.fn(),
    updateTheme: vi.fn(),
    updateProseFont: vi.fn(),
  }),
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({
    catalogEditable: true,
    catalog: { services: { llm: { profiles: [] } } },
  }),
}));

vi.mock("@/hooks/useStudioSettingsCopy", () => ({
  useStudioSettingsCopy: () => (k: string) => k,
}));

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(async () => new Response(JSON.stringify({ ui: {} }), { status: 200 })),
  apiUrl: (pathStr: string) => pathStr,
}));

vi.mock("@/features/knowledge/api/catalog", () => ({
  listKnowledgeBases: vi.fn(async () => []),
}));

vi.mock("@/lib/learning-library", () => ({
  learningLibrary: vi.fn(async () => ({ items: [] })),
}));

vi.mock("@/lib/startup-view", () => ({
  useStartupViewMode: () => ["chat", vi.fn()],
}));

vi.mock("@/features/pedagogy/components/LearningProfileSettingsSection", () => ({
  LearningProfileSettingsSection: () => <div data-testid="learning-profile-stub" />,
}));

describe("Minimal answer/completion sound cues in General & /settings/sound redirect", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders minimal answer/completion sound toggle & volume in SettingsOverview without gamified packs", () => {
    render(<SettingsOverview />);
    expect(screen.getByTestId("general-sound-section")).toBeTruthy();
    const toggle = screen.getByTestId("general-sound-toggle");
    const slider = screen.getByTestId("general-sound-volume-slider") as HTMLInputElement;
    expect(toggle).toBeTruthy();
    expect(slider).toHaveClass("lk-slider");
    expect(screen.getByRole("radio", { name: "Warm Paper" })).toHaveAttribute("aria-checked", "true");
    expect(screen.queryByTestId("settings-sound-tactile-page")).toBeNull();
    expect(screen.queryByTestId("audition-sound-pack-porcelain")).toBeNull();

    fireEvent.change(slider, { target: { value: "55" } });
    expect(localStorage.getItem("dt_feedback_sfx_volume")).toBe("0.55");

    fireEvent.click(toggle);
    expect(localStorage.getItem("dt_feedback_sound")).toBe("false");
  });

  it("redirects /settings/sound to general, removes Appearance sound promo, and matches general in SettingsNav search", async () => {
    expect(resolveSettingsKey("sound")).toBe("general");
    expect(resolveSettingsKey("audio")).toBe("general");
    expect(resolveSettingsKey("ambient")).toBe("general");

    const appearanceSrc = fs.readFileSync(
      path.join(process.cwd(), "features", "settings", "sections", "AppearanceSettingsSection.tsx"),
      "utf8",
    );
    expect(appearanceSrc).not.toContain("/settings/sound");

    render(
      <SettingsAccessProvider>
        <SettingsNav />
      </SettingsAccessProvider>,
    );
    const searchInput = screen.getByLabelText("Search settings");
    fireEvent.change(searchInput, { target: { value: "提示音" } });
    expect(await screen.findByRole("link", { name: "常规与外观" })).toHaveAttribute("href", "/settings/general");
  });
});
