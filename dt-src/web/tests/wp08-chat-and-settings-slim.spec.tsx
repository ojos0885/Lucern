import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";
import SettingsNav from "@/components/settings/SettingsNav";
import { SettingsAccessProvider } from "@/features/settings/navigation/SettingsAccessProvider";
import LabsSettingsSection from "@/features/settings/sections/LabsSettingsSection";
import SyncSettingsSection from "@/features/settings/sections/SyncSettingsSection";
import { resolveSettingsKey } from "@/features/settings/navigation/settings-nav";
import {
  SETTINGS_PAGE_GROUPS,
  visibleSettingsPages,
} from "@/features/settings/navigation/settings-pages";
import { getLabsExtensionsEnabled, setLabsExtensionsEnabled } from "@/lib/study-style";

initI18n("en");

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/general",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/components/chat/home/FirstRunModelWizard", () => ({
  default: ({ onDismiss }: { onDismiss?: () => void }) => (
    <div data-testid="first-run-launchpad-stub">
      <button type="button" onClick={onDismiss}>
        Dismiss wizard
      </button>
    </div>
  ),
}));

vi.mock("@/components/chat/home/ContinueLearning", () => ({
  default: () => <div data-testid="continue-learning-stub" />,
}));

vi.mock("@/components/learning/QuickstartSamplePackCard", () => ({
  QuickstartSamplePackCard: () => <div data-testid="quickstart-sample-pack-stub" />,
}));

vi.mock("@/features/settings/sections/MobileSyncAndRemindersSection", () => ({
  MobileSyncAndRemindersSection: () => (
    <div data-testid="mobile-sync-and-reminders-stub" />
  ),
}));

beforeEach(() => {
  localStorage.clear();
  setLabsExtensionsEnabled(false);
});

afterEach(() => {
  cleanup();
});

function walkTsx(dir: string, out: string[] = []): string[] {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkTsx(full, out);
    } else if (entry.isFile() && entry.name.endsWith(".tsx")) {
      out.push(full);
    }
  }
  return out;
}

describe("WP-08 /chat Purification & 6-Core Settings Consolidation", () => {
  it("does not load a new learner's history while deciding whether to show setup", async () => {
    const { rerender } = render(
      <ChatWelcomeStage minimalHome showReadingHistory llmOptionsReady={false} />,
    );
    expect(screen.queryByTestId("continue-learning-stub")).toBeNull();
    rerender(<ChatWelcomeStage needsModelSetup showReadingHistory />);
    expect(await screen.findByTestId("first-run-launchpad-stub")).toBeInTheDocument();
    expect(screen.queryByTestId("continue-learning-stub")).toBeNull();
    rerender(<ChatWelcomeStage minimalHome showReadingHistory llmOptionsReady />);
    expect(await screen.findByTestId("continue-learning-stub")).toBeInTheDocument();
    rerender(<ChatWelcomeStage minimalHome showReadingHistory returningStudent llmOptionsReady={false} />);
    expect(screen.getByTestId("continue-learning-stub")).toBeInTheDocument();
  });

  it("keeps ChatWelcomeStage single-focus when needsModelSetup is true and clean 2-layer when ready", async () => {
    const { rerender } = render(<ChatWelcomeStage needsModelSetup />);

    // Cold setup shows ONLY FirstRunModelWizard (no stacked ContinueLearning or SamplePack).
    expect(await screen.findByTestId("first-run-launchpad-stub")).toBeInTheDocument();
    expect(screen.queryByTestId("continue-learning-stub")).toBeNull();
    expect(screen.queryByTestId("quickstart-sample-pack-stub")).toBeNull();

    // Dismissing the wizard reveals the single fallback strip + ContinueLearning (no extra SamplePack clutter).
    fireEvent.click(screen.getByRole("button", { name: "Dismiss wizard" }));
    expect(screen.getByTestId("dismissed-model-setup-strip")).toBeInTheDocument();
    expect(screen.getByTestId("continue-learning-stub")).toBeInTheDocument();
    expect(screen.queryByTestId("quickstart-sample-pack-stub")).toBeNull();

    // Once models are configured, ready state shows ONLY ContinueLearning (no extra SamplePack).
    rerender(<ChatWelcomeStage needsModelSetup={false} />);
    expect(screen.getByTestId("continue-learning-stub")).toBeInTheDocument();
    expect(screen.queryByTestId("quickstart-sample-pack-stub")).toBeNull();
    expect(screen.queryByTestId("first-run-launchpad-stub")).toBeNull();

    // Verify ChatWorkspace no longer stacks a duplicate <details>Today's review</details> under ChatComposer.
    const workspaceSrc = fs.readFileSync(
      path.join(process.cwd(), "features", "chat", "components", "ChatWorkspace.tsx"),
      "utf8",
    );
    expect(workspaceSrc).not.toContain("<TodayReviewCard />");
  });

  it("consolidates primary Settings navigation strictly into 6 core entries with collapsed Advanced drawer", () => {
    expect(SETTINGS_PAGE_GROUPS).toHaveLength(6);

    render(
      <SettingsAccessProvider>
        <SettingsNav />
      </SettingsAccessProvider>,
    );

    const coreNav = screen.getByTestId("settings-core-nav");
    const coreLinks = within(coreNav).getAllByRole("link");
    expect(coreLinks.map((a) => a.getAttribute("href"))).toEqual([
      "/settings/general",
      "/settings/llm",
      "/settings/voice",
      "/settings/starters",
      "/settings/workspace",
      "/settings/network",
      "/settings/data-migration",
      "/settings/about",
    ]);
    expect(coreLinks.length).toBeLessThanOrEqual(8);

    const advancedDrawer = screen.getByTestId("settings-advanced-drawer");
    expect(advancedDrawer).not.toHaveAttribute("open");
    expect(
      within(advancedDrawer).getByRole("link", { name: /Document Parsing Engines/i }),
    ).toHaveAttribute("href", "/settings/knowledge");
    const coreTexts = coreLinks.map((a) => a.textContent?.trim()).filter(Boolean);
    const advancedGroupHeaders = Array.from(advancedDrawer.querySelectorAll("p")).map((p) =>
      p.textContent?.trim(),
    );
    for (const title of coreTexts) {
      expect(advancedGroupHeaders).not.toContain(title);
    }

    // Search discovers promoted Sync & Labs pages by WebDAV keywords, without Clipper or Pocket entries.
    const search = screen.getByLabelText("Search settings");
    fireEvent.change(search, { target: { value: "webdav" } });
    expect(screen.getByRole("link", { name: /Multi-Device Sync/i })).toBeInTheDocument();

    fireEvent.change(search, { target: { value: "clipper" } });
    expect(screen.queryByRole("link", { name: /Multi-Device Sync/i })).toBeNull();

    fireEvent.change(search, { target: { value: "pocket" } });
    expect(screen.queryByRole("link", { name: /Multi-Device Sync/i })).toBeNull();

    fireEvent.change(search, { target: { value: "labs" } });
    expect(screen.getByRole("link", { name: /Labs & Diagnostics/i })).toBeInTheDocument();
  });

  it("hosts Labs master switch in /settings/labs (not Appearance) and keeps Sync free of Pocket links", () => {
    const appearanceSrc = fs.readFileSync(
      path.join(
        process.cwd(),
        "features",
        "settings",
        "sections",
        "AppearanceSettingsSection.tsx",
      ),
      "utf8",
    );
    expect(appearanceSrc).not.toContain("labs_extensions_title");

    const { unmount } = render(<LabsSettingsSection />);
    expect(screen.getByTestId("settings-labs-page")).toBeInTheDocument();
    expect(getLabsExtensionsEnabled()).toBe(false);
    const toggle = screen.getByRole("switch");
    fireEvent.click(toggle);
    expect(getLabsExtensionsEnabled()).toBe(true);
    expect(screen.getByRole("link", { name: /Built-in Chat Tools/i })).toHaveAttribute(
      "href",
      "/settings/tools",
    );
    unmount();

    render(<SyncSettingsSection />);
    expect(screen.getByTestId("settings-sync-page")).toBeInTheDocument();
    expect(screen.getByTestId("mobile-sync-and-reminders-stub")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Open Pocket/i })).toBeNull();
    expect(screen.queryByTestId("settings-open-pocket-link")).toBeNull();
  });

  it("ensures every internal /settings/<section> link across components and features resolves to a live Settings page", () => {
    const validKeys = new Set(
      visibleSettingsPages({
        resolved: true,
        hideAdminOnly: false,
        showLearnerOnly: true,
        showGuardianOnly: true,
        hideGeekExtensions: false,
      }).map((p) => p.key),
    );

    const files = [
      ...walkTsx(path.join(process.cwd(), "components")),
      ...walkTsx(path.join(process.cwd(), "features")),
    ];
    const broken: string[] = [];
    const linkPattern = /["']\/settings\/([a-z0-9-]+)(?:[?#][^"']*)?["']/g;

    for (const file of files) {
      const content = fs.readFileSync(file, "utf8");
      for (const match of content.matchAll(linkPattern)) {
        const rawSection = match[1];
        // /settings/progress is a dedicated Next.js utility route outside [section].
        if (rawSection === "progress") continue;
        const resolved = resolveSettingsKey(rawSection);
        if (!validKeys.has(resolved)) {
          broken.push(`${path.relative(process.cwd(), file)} -> /settings/${rawSection}`);
        }
      }
    }

    expect(broken).toEqual([]);
  });
});

it("keeps the course resume link visible offline and reopens setup on request", async () => {
  const reopen = vi.fn();
  const { rerender } = render(
    <ChatWelcomeStage needsModelSetup returningStudent wizardDismissed showReadingHistory onReopenWizard={reopen} />,
  );
  expect(await screen.findByTestId("continue-learning-stub")).toBeInTheDocument();
  expect(screen.queryByTestId("first-run-launchpad-stub")).toBeNull();
  expect(screen.queryByTestId("quickstart-sample-pack-stub")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /connect a model to ask questions/i }));
  expect(reopen).toHaveBeenCalledOnce();
  rerender(<ChatWelcomeStage needsModelSetup returningStudent wizardDismissed={false} />);
  expect(await screen.findByTestId("first-run-launchpad-stub")).toBeInTheDocument();
  expect(screen.queryByTestId("continue-learning-stub")).toBeNull();
});
