import fs from "node:fs";
import path from "node:path";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { CommandPalette } from "@/components/sidebar/CommandPalette";
import { pageSections } from "@/components/sidebar/page-sections";
import { visibleStudioDomains } from "@/lib/studio-domains";
import { buildStudioActions } from "@/lib/studio-commands";
import { setLabsExtensionsEnabled, setStudyStyleMode } from "@/lib/study-style";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/chat",
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null, enabled: false }),
}));

vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityFilter: () => () => true,
}));

vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => ({
    sources: {
      mastery: [],
      books: [],
      reading: [],
      watching: [],
      sessions: [],
      loaded: true,
    },
  }),
}));


vi.mock("@/lib/workspaces-api", () => ({
  listWorkspaces: vi.fn().mockResolvedValue([]),
}));

beforeEach(async () => {
  localStorage.clear();
  setLabsExtensionsEnabled(false);
  setStudyStyleMode("pure");
  await initI18n("zh");
});

afterEach(() => {
  cleanup();
});

describe("WP-06 Unified 3-Core IA, Friends Renaming & Dead Shell Pruning", () => {
  it("keeps Sidebar, Breadcrumbs (pageSections), and CommandPalette (⌘K) strictly aligned with Labs=OFF", () => {
    const domains = visibleStudioDomains({
      allowedSurfaces: null,
      studyStyle: "pure",
      labsExtensions: false,
      hideGeekExtensions: true,
    });
    expect(domains.map((d) => d.id)).toEqual(["reading", "practice", "knowledge"]);
    // Converged 5-entry main trunk: Chat, Materials, Courses (/learning/mastery), Practice, Notebooks
    const defaultHrefs = domains.flatMap((d) => d.visibleEntries.map((e) => e.href));
    expect(defaultHrefs).toEqual([
      "/chat",
      "/learning/reading/materials",
      "/learning/mastery",
      "/learning/practice",
      "/notebooks",
    ]);
    expect(defaultHrefs).not.toContain("/partners");
    expect(defaultHrefs).not.toContain("/learning/lab");
    expect(defaultHrefs).not.toContain("/co-writer");
    expect(defaultHrefs).not.toContain("/learning/outcomes");
    expect(defaultHrefs).not.toContain("/space");
    expect(defaultHrefs).not.toContain("/memory");
    expect(defaultHrefs).not.toContain("/personalization");

    const sections = pageSections({
      t: (k) => k,
      zh: true,
      allowedSurfaces: null,
      isAvailable: () => true,
      labsExtensions: false,
      studyStyle: "pure",
      hideGeekExtensions: true,
    });
    const sectionHrefs = sections.flatMap((s) => s.pages.map((p) => p.href));
    for (const hidden of [
      "/learning/gongkao",
      "/learning/kaoyan",
      "/learning/sprint",
      "/calendar",
      "/kanban",
      "/agents",
      "/space",
      "/learning/growth",
      "/learning/lab",
      "/learning/outcomes",
      "/personalization",
    ]) {
      expect(sectionHrefs).not.toContain(hidden);
    }

    const actions = buildStudioActions({
      t: ((k: string) => k) as never,
      navigate: vi.fn(),
      allowedSurfaces: null,
      labsExtensions: false,
      studyStyle: "pure",
    });
    const actionIds = actions.map((a) => a.id);
    expect(actionIds).not.toContain("studio-open-gongkao");
    expect(actionIds).not.toContain("studio-open-sprint");
    expect(actionIds).not.toContain("studio-open-growth");

    render(
      <CommandPalette
        open
        onClose={vi.fn()}
        allowedSurfaces={null}
        sessions={[]}
        onNewChat={vi.fn()}
      />,
    );
    expect(screen.getAllByText(/Read & Ask|研读室/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Write & Cite|笔记与写作/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Civil service exam practice|公考刷题/)).toBeNull();
    expect(screen.queryByText(/Task Board|任务看板/)).toBeNull();
  });

  it("renames awkward 活体学习伙伴 / 学习伙伴 / 学伴 labels cleanly to 好友 across zh locales", () => {
    const localesDir = path.resolve(__dirname, "../locales/zh");
    const files = [
      "app.json",
      "guide.json",
      "role-editor.json",
      "studio-settings.json",
    ];
    expect(fs.existsSync(path.join(localesDir, "partner-memory.json"))).toBe(false);
    expect(fs.existsSync(path.join(localesDir, "partner-setup.json"))).toBe(false);
    for (const fname of files) {
      const data = JSON.parse(fs.readFileSync(path.join(localesDir, fname), "utf8")) as Record<
        string,
        string
      >;
      for (const [k, v] of Object.entries(data)) {
        if (typeof v !== "string") continue;
        expect(v, `${fname}["${k}"] still contains awkward companion term`).not.toMatch(
          /活体学习伙伴|学习伙伴|学伴|伙伴组/,
        );
      }
    }
    const zhApp = JSON.parse(fs.readFileSync(path.join(localesDir, "app.json"), "utf8")) as Record<
      string,
      string
    >;
    expect(zhApp["Partners"]).toBe("好友");
    expect(zhApp["studio.domain.reading"]).toBe("研读室");
    expect(zhApp["studio.domain.practice"]).toBe("记忆与精练");
    expect(zhApp["studio.domain.knowledge"]).toBe("笔记与写作");
  });

  it("physically removes retired legacy sidebar components, ReadingBar, and empty redirect route shells", () => {
    const webRoot = path.resolve(__dirname, "..");
    const mustBeDeleted = [
      "components/sidebar/SidebarNav.tsx",
      "components/sidebar/ResourcesNavigation.tsx",
      "components/sidebar/SidebarShell.tsx",
      "components/sidebar/CategoryNavigation.tsx",
      "components/sidebar/LearningNavigation.tsx",
      "components/sidebar/PageBar.tsx",
      "components/reading/workspace/ReadingBar.tsx",
      "app/(utility)/memory/graph/page.tsx",
      "app/(utility)/memory/l1/page.tsx",
      "app/(workspace)/learning/books/page.tsx",
    ];
    for (const rel of mustBeDeleted) {
      expect(fs.existsSync(path.join(webRoot, rel)), `${rel} should be deleted`).toBe(false);
    }

    // Verify StudioAccountMenu no longer duplicates Settings link
    const accountMenuSrc = fs.readFileSync(
      path.join(webRoot, "components/sidebar/StudioAccountMenu.tsx"),
      "utf8",
    );
    expect(accountMenuSrc).not.toContain('href="/settings"');
  });
});
