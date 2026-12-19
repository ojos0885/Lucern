import fs from "node:fs";
import path from "node:path";
import React from "react";
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const mocks = vi.hoisted(() => ({
  pathname: "/chat",
  push: vi.fn(),
  replace: vi.fn(),
  listCourses: vi.fn(),
  listAllSessions: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
  useRouter: () => ({ push: mocks.push, replace: mocks.replace, prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.count === "number") return `${key}:${opts.count}`;
      if (opts && typeof opts.defaultValue === "string") return opts.defaultValue;
      return key;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({
    enabled: false,
    authenticated: true,
    loading: false,
    learningPolicy: null,
    familyProfiles: [],
    activeFamilyProfileId: null,
    userId: "local-admin",
    guardianPinSet: false,
  }),
}));

vi.mock("@/lib/auth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/auth")>();
  return {
    ...actual,
    fetchAuthStatus: vi.fn(async () => ({
      enabled: false,
      authenticated: true,
      user_id: "local-admin",
      username: "Default",
      role: "admin",
      is_admin: true,
      preset: "standard",
      learning_policy: null,
    })),
  };
});

vi.mock("@/hooks/useDevice", () => ({
  useDevice: () => ({ isMobile: false }),
}));

vi.mock("@/components/layout/AppShell", () => ({
  useSidebarDrawer: () => null,
}));

vi.mock("@/components/workspaces/useWorkspaceChoices", () => ({
  useWorkspaceChoices: () => ({
    active: "",
    currentName: "General workspace",
    choices: [{ workspace_id: "", display_name: "General workspace" }],
    choose: vi.fn(),
  }),
}));

vi.mock("@/lib/courses-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/courses-api")>()),
  listCourses: (...args: unknown[]) => mocks.listCourses(...args),
  createCourse: vi.fn(),
  updateCourse: vi.fn(),
}));

vi.mock("@/lib/session-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/session-api")>()),
  listAllSessions: (...args: unknown[]) => mocks.listAllSessions(...args),
}));

vi.mock("@/hooks/useActiveWorkspaceId", () => ({
  useActiveWorkspaceId: () => "",
}));

vi.mock("@/hooks/useRecoveryPrincipal", () => ({
  useRecoveryPrincipal: () => "local",
}));

vi.mock("@/features/course-study/pointer", () => ({
  recentCourse: () => null,
}));

vi.mock("@/components/learning/practice/CuratedPacksAndRetentionStrip", () => ({
  CuratedPacksAndRetentionStrip: ({ hideBacklogRescue }: { hideBacklogRescue?: boolean }) => (
    <div
      data-testid="curated-strip-stub"
      data-hide-backlog-rescue={String(Boolean(hideBacklogRescue))}
    />
  ),
}));

vi.mock("@/components/learning/practice/ExamTriageAndLeechPanel", () => ({
  ExamTriageAndLeechPanel: () => <div data-testid="exam-triage-stub" />,
}));

vi.mock("@/features/director/components/GuidedDailyDirectorCard", () => ({
  GuidedDailyDirectorCard: () => <div data-testid="guided-director-stub" />,
}));

vi.mock("@/features/review/components/VacationProtectionSheet", () => ({
  VacationProtectionSheet: () => null,
}));

vi.mock("@/hooks/useSubjectFocusScope", () => ({
  useSubjectFocusScope: () => ({ isScoped: false, subjectId: "" }),
}));

import { PRIMARY_NAV, SECONDARY_NAV } from "@/components/sidebar/nav-entries";
import { proxy, resolveProxyRedirect } from "../../proxy";
import { resolveSettingsKey } from "@/features/settings/navigation/settings-nav";
import {
  legacySettingsDestination,
  visibleSettingsPages,
} from "@/features/settings/navigation/settings-pages";
import SettingsNav from "@/components/settings/SettingsNav";
import { SettingsAccessProvider } from "@/features/settings/navigation/SettingsAccessProvider";
import { StudioWorkspaceHeader } from "@/components/layout/StudioWorkspaceHeader";
import { PageChromeProvider } from "@/components/layout/PageChrome";
import { ReviewFeedback } from "@/components/learning/practice/session/ReviewFeedback";
import { TodayReviewTab } from "@/features/review/components/TodayReviewTab";
import CoursesShelf from "@/components/courses/CoursesShelf";
import { browserRoute } from "@/lib/learning-browser";
import { prepareIframeHtml } from "@/lib/iframe-html";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";

const WEB_ROOT = path.resolve(__dirname, "../..");

function countAppPages(dir: string): number {
  let total = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) total += countAppPages(full);
    else if (entry.isFile() && entry.name === "page.tsx") total += 1;
  }
  return total;
}

describe("Lucern v1.3.1 Boost #4B — Full-Site UX Pruning & Island Consolidation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.pathname = "/chat";
    mocks.listCourses.mockResolvedValue([]);
    mocks.listAllSessions.mockResolvedValue([]);
  });

  afterEach(() => {
    cleanup();
  });

  it("enforces iron navigation locks (6 unified primary, 2 secondary) and strictly shrinks page.tsx count below 50", () => {
    expect(PRIMARY_NAV).toHaveLength(6);
    expect(SECONDARY_NAV).toHaveLength(2);

    const pageCount = countAppPages(path.join(WEB_ROOT, "app"));
    expect(pageCount).toBeLessThan(50);

    // Retired standalone island pages are physically deleted
    for (const removed of [
      "app/(utility)/settings/progress/page.tsx",
      "app/(utility)/space/journal/page.tsx",
      "app/(workspace)/learning/outcomes/page.tsx",
      "app/(workspace)/learning/video-browser/page.tsx",
      "app/(workspace)/learning/watching/page.tsx",
      "app/(workspace)/learning/reading/page.tsx",
      "app/(utility)/knowledge-bases/page.tsx",
      "app/(utility)/courses/page.tsx",
    ]) {
      expect(fs.existsSync(path.join(WEB_ROOT, removed)), removed).toBe(false);
    }
  });

  it("smoothly redirects every retired island route via proxy.ts while preserving query parameters", () => {
    const cases: Array<[string, string, Record<string, string>]> = [
      ["/space/journal?dt_workspace=ws1", "/notebooks", { tab: "journal", dt_workspace: "ws1" }],
      ["/learning/outcomes", "/notebooks", { tab: "cheatsheets" }],
      ["/learning/watching", "/learning/reading/materials", { view: "video" }],
      [
        "/learning/video-browser?url=https%3A%2F%2Fbilibili.com",
        "/learning/reading/materials",
        { view: "video", tab: "browser", url: "https://bilibili.com" },
      ],
      ["/learning/reading?course=c1", "/learning/reading/materials", { view: "collections", course: "c1" }],
      ["/knowledge-bases?create=textbook", "/learning/reading/materials", { view: "packs", create: "textbook" }],
      ["/courses?dt_workspace=ws2", "/learning/mastery", { view: "courses", dt_workspace: "ws2" }],
    ];

    for (const [incoming, expectedPath, expectedParams] of cases) {
      const response = proxy(new NextRequest(`http://localhost${incoming}`));
      expect(response.status, incoming).toBe(307);
      const location = response.headers.get("location");
      expect(location, incoming).toBeTruthy();
      const parsed = new URL(location!);
      expect(parsed.pathname, incoming).toBe(expectedPath);
      for (const [k, v] of Object.entries(expectedParams)) {
        expect(parsed.searchParams.get(k), `${incoming} param ${k}`).toBe(v);
      }
    }

    // Query-param collision on retired island routes: discriminator always wins while user filters survive
    const collisionResp = proxy(new NextRequest("http://localhost/space/journal?tab=invalid&q=calculus"));
    expect(collisionResp.status).toBe(307);
    const collisionUrl = new URL(collisionResp.headers.get("location")!);
    expect(collisionUrl.pathname).toBe("/notebooks");
    expect(collisionUrl.searchParams.get("tab")).toBe("journal");
    expect(collisionUrl.searchParams.get("q")).toBe("calculus");

    const coursesCollision = proxy(new NextRequest("http://localhost/courses?view=&filter=archived"));
    expect(coursesCollision.status).toBe(307);
    const coursesUrl = new URL(coursesCollision.headers.get("location")!);
    expect(coursesUrl.pathname).toBe("/learning/mastery");
    expect(coursesUrl.searchParams.get("view")).toBe("courses");
    expect(coursesUrl.searchParams.get("filter")).toBe("archived");

    // browserRoute targets unified /learning/reading/materials?view=video directly (no 307 bounce)
    const videoBrowserUrl = browserRoute("https://www.bilibili.com/video/BV1xx411c7mD", 45, true);
    expect(videoBrowserUrl).toContain("/learning/reading/materials?");
    expect(videoBrowserUrl).toContain("view=video");
    expect(videoBrowserUrl).toContain("tab=browser");
    expect(videoBrowserUrl).toContain("t=45");

    // Detail routes remain untouched (not redirected)
    for (const liveDetail of [
      "/courses/course-1",
      "/learning/reading/rw-1",
      "/learning/watching/vid-1",
      "/knowledge-bases/math-kb",
    ]) {
      expect(resolveProxyRedirect(liveDetail), liveDetail).toBeNull();
    }
  });

  it("slims Settings IA to <= 8 core groups, moves knowledge into collapsed Geek/Advanced fold, and keeps all legacy paths alive", async () => {
    mocks.pathname = "/settings/general";
    render(
      <SettingsAccessProvider>
        <SettingsNav />
      </SettingsAccessProvider>,
    );

    const coreNav = await screen.findByTestId("settings-core-nav");
    await waitFor(() => {
      expect(within(coreNav).getAllByRole("link").length).toBeGreaterThan(0);
    });
    const coreHrefs = within(coreNav)
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
    expect(coreHrefs.length).toBeLessThanOrEqual(8);
    expect(coreHrefs).not.toContain("/settings/knowledge");
    expect(coreHrefs).not.toContain("/settings/appearance");

    const advancedDrawer = screen.getByTestId("settings-advanced-drawer");
    expect(advancedDrawer).not.toHaveAttribute("open");
    const advancedHrefs = within(advancedDrawer)
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
    expect(advancedHrefs).toContain("/settings/knowledge");

    // All legacy /settings/<old> keys resolve cleanly to a live visible page
    const visibleKeys = new Set(
      visibleSettingsPages({
        resolved: true,
        hideAdminOnly: false,
        showLearnerOnly: true,
        showGuardianOnly: true,
        hideGeekExtensions: false,
      }).map((p) => p.key),
    );
    for (const oldKey of [
      "appearance",
      "theme",
      "progress",
      "knowledge",
      "document-parsing",
      "parsing",
      "mineru",
      "docling",
      "connections",
      "embedding",
      "models",
      "task-models",
      "billing",
      "tts",
      "stt",
      "image",
      "video",
      "sync",
      "backup",
      "privacy",
      "sound",
      "chat",
      "learning",
      "network",
      "memory",
      "archive",
      "about",
      "status",
    ]) {
      const resolved = resolveSettingsKey(oldKey);
      expect(visibleKeys.has(resolved), `legacy key ${oldKey} -> ${resolved}`).toBe(true);
      expect(legacySettingsDestination(`#${oldKey}`, "")).toBe(`/settings/${resolved}`);
    }

    // Legacy core aliases (e.g. /settings/appearance) must NOT mistakenly open the Geek/Advanced drawer
    cleanup();
    mocks.pathname = "/settings/appearance";
    render(
      <SettingsAccessProvider>
        <SettingsNav />
      </SettingsAccessProvider>,
    );
    const advForAlias = await screen.findByTestId("settings-advanced-drawer");
    expect(advForAlias).not.toHaveAttribute("open");
  });

  it("removes duplicate search and duplicate theme popover from StudioWorkspaceHeader while retaining direct feedback access", () => {
    mocks.pathname = "/chat";
    render(
      <PageChromeProvider>
        <StudioWorkspaceHeader />
      </PageChromeProvider>,
    );

    expect(screen.getByTestId("studio-feedback-trigger")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /navigation\.search/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Theme$/i })).toBeNull();

    const headerSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components/layout/StudioWorkspaceHeader.tsx"),
      "utf8",
    );
    expect(headerSrc).not.toContain("QuickAppearancePopover");
    expect(headerSrc).toContain("QuickFeedbackDialog");
    expect(headerSrc).toContain("studio-feedback-trigger");
  });

  it("hides Web AI relay misc button from ReviewFeedback", () => {
    const feedbackSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components/learning/practice/session/ReviewFeedback.tsx"),
      "utf8",
    );
    expect(feedbackSrc).not.toContain("review-open-web-ai-relay-btn");
    expect(feedbackSrc).not.toContain("WebAiRelayModal");

    render(
      <ReviewFeedback
        activeRemediation="none"
        answer="sin(x)"
        answerInputRef={{ current: null }}
        appealBusy={false}
        appealNote=""
        appealOpen={false}
        appealReason="other"
        appealSaved={null}
        busy={false}
        checkMisconception={null}
        checkModality={null}
        checkPrereqRootCause={null}
        confidence={null}
        correct={false}
        entry={{
          id: 1,
          question: "Differentiate cos(x)",
          answer: "-sin(x)",
          type: "short_answer",
        } as never}
        error=""
        handleSuspendLeech={vi.fn()}
        i18n={{ language: "zh" } as never}
        id={1}
        ladderCleared={false}
        language="zh"
        leechSuspending={false}
        multi={false}
        pyodideSandboxReport={null}
        question={{
          question_id: "q-1",
          question: "Differentiate cos(x)",
          answer: "-sin(x)",
          question_type: "short_answer",
        } as never}
        reference={{ correct_answer: "-sin(x)", explanation: "Derivative of cos(x) is -sin(x)." }}
        setActiveRemediation={vi.fn()}
        setAppealNote={vi.fn()}
        setAppealOpen={vi.fn()}
        setAppealReason={vi.fn()}
        setCorrect={vi.fn()}
        setLadderCleared={vi.fn()}
        setRevealed={vi.fn()}
        setTransferVerdict={vi.fn()}
        sourceMaterialHref=""
        submitAppeal={vi.fn()}
        t={((k: string) => k) as never}
        workspaceId=""
      />,
    );

    expect(screen.queryByTestId("review-open-web-ai-relay-btn")).toBeNull();
  });

  it("merges TodayReviewTab top banners to <= 1, prevents duplicate overdue rescue card, and displays FIRe saved-reviews feedback on hero front", async () => {
    const baseProps = {
      scope: "",
      workspaces: [],
      summary: {
        total: 120,
        due: 45,
        new_available: 10,
        unseen_bank_total: 25,
        new_cards_per_day: 15,
        daily_budget: 20,
        completed_today: 5,
        day_end: Date.now() / 1000 + 36000,
        streak_days: 4,
        mistakes: 8,
        vacation_active: true,
        vacation_daily_cap: 5,
        needs_post_vacation_ramp: true,
        desired_retention: 0.75,
        fire_saved_reviews_7d: 7,
      } as never,
      unifiedQueue: {
        total_due: 45,
        new_available: 10,
        unseen_bank_total: 25,
        breakdown: { mastery: 0, sprint: 0, review: 45 },
        kc_mastery_summary: [],
      } as never,
      stagedInbox: null,
      visibleStagedItems: [],
      visibleAutoEnqueuedItems: [],
      stagedBusy: null,
      reminderPrefs: null,
      reminderTimeDraft: "20:00",
      setReminderTimeDraft: vi.fn(),
      reminderOpen: false,
      setReminderOpen: vi.fn(),
      reminderBusy: false,
      onSaveReminder: vi.fn(),
      onSyncReminderCalendar: vi.fn(),
      targetOpen: false,
      onToggleTarget: vi.fn(),
      examDateDraft: "",
      setExamDateDraft: vi.fn(),
      budgetDraft: 20,
      setBudgetDraft: vi.fn(),
      newPerDayDraft: 15,
      setNewPerDayDraft: vi.fn(),
      savingTarget: false,
      boostingNew: false,
      onSaveStudyTarget: vi.fn(),
      onBoostExtraNew: vi.fn(),
      onDecideStaged: vi.fn(),
      onBatchStaged: vi.fn(),
      onUndoAutoEnqueued: vi.fn(),
      onChangeWorkspaceScope: vi.fn(),
      onStart: vi.fn(),
      onStartIds: vi.fn(),
      onOpenImport: vi.fn(),
      onOpenExport: vi.fn(),
      onRefresh: vi.fn(),
      onSetNotice: vi.fn(),
      starting: false,
      roundLimit: undefined,
      revision: 1,
      isFocusedStudySurface: false,
      isResearchStudioSurface: false,
      hasNarrowTaxonomyScope: false,
      practiceMode: "interleaved" as const,
      onChangePracticeMode: vi.fn(),
    };

    const { rerender } = render(<TodayReviewTab {...baseProps} />);

    // Strictly <= 1 top banner rendered inside today-top-banner-slot even when vacation + overdue + low-maintenance (DR<=0.78) are all active
    const slot = screen.getByTestId("today-top-banner-slot");
    expect(slot.children.length).toBeLessThanOrEqual(1);
    expect(screen.getByTestId("vacation-active-banner")).toBeInTheDocument();
    expect(screen.queryByTestId("today-overdue-rescue-card")).toBeNull();
    expect(screen.queryByTestId("low-maintenance-active-banner")).toBeNull();

    // FIRe saved-reviews pill is rendered on the front of the hero card with N = 7
    const firePill = screen.getByTestId("review-fire-saved-pill");
    expect(firePill).toHaveAttribute("data-fire-saved", "7");
    expect(firePill).toHaveTextContent("reviewWorkbench.hero.fireSavedPositive:7");

    // Open planning drawer -> CuratedPacksAndRetentionStrip receives hideBacklogRescue=true (no duplicate 2nd rescue card)
    const drawer = screen.getByTestId("review-planning-health-drawer") as HTMLDetailsElement;
    drawer.open = true;
    fireEvent(drawer, new Event("toggle"));
    expect(await screen.findByTestId("curated-strip-stub")).toHaveAttribute(
      "data-hide-backlog-rescue",
      "true",
    );

    // Zero-state FIRe pill & overdue priority when vacation is off (even with DR=0.75)
    rerender(
      <TodayReviewTab
        {...baseProps}
        summary={{
          ...(baseProps.summary as Record<string, unknown>),
          vacation_active: false,
          needs_post_vacation_ramp: false,
          desired_retention: 0.75,
          fire_saved_reviews_7d: 0,
        } as never}
      />,
    );
    expect(screen.getByTestId("today-top-banner-slot").children.length).toBe(1);
    expect(screen.getByTestId("today-overdue-rescue-card")).toBeInTheDocument();
    expect(screen.queryByTestId("low-maintenance-active-banner")).toBeNull();
    expect(screen.getByTestId("review-fire-saved-pill")).toHaveAttribute("data-fire-saved", "0");
    expect(screen.getByTestId("review-fire-saved-pill")).toHaveTextContent(
      "reviewWorkbench.hero.fireSavedZero",
    );

    // Low-maintenance banner renders cleanly as the single top banner when vacation is off and overdue < 30
    rerender(
      <TodayReviewTab
        {...baseProps}
        summary={{
          ...(baseProps.summary as Record<string, unknown>),
          due: 10,
          overdue: 5,
          vacation_active: false,
          needs_post_vacation_ramp: false,
          desired_retention: 0.75,
          fire_saved_reviews_7d: 3,
        } as never}
        unifiedQueue={{
          ...(baseProps.unifiedQueue as Record<string, unknown>),
          total_due: 10,
        } as never}
      />,
    );
    expect(screen.getByTestId("today-top-banner-slot").children.length).toBe(1);
    expect(screen.getByTestId("low-maintenance-active-banner")).toBeInTheDocument();
    expect(screen.queryByTestId("today-overdue-rescue-card")).toBeNull();
  });

  it("routes active courses in CoursesShelf directly into StudyWorkspace (/learning/study/<id>)", async () => {
    mocks.listCourses.mockResolvedValue([
      {
        id: "calc-101",
        name: "Calculus I",
        description: "Limits & Derivatives",
        color: "#C65D2E",
        status: "active",
        archived_at: 0,
        created_at: 1,
        updated_at: 1,
        instructions: "",
        agent_notes: "",
        default_capability: "",
        default_persona: "",
        resources: [],
        syllabus: [],
      },
    ]);

    render(<CoursesShelf />);
    const courseLink = await screen.findByRole("link", { name: "Calculus I" });
    expect(courseLink.getAttribute("href")).toContain("/learning/study/calc-101");
    const settingsLink = screen.getByRole("link", { name: "Course settings" });
    expect(settingsLink.getAttribute("href")).toContain("/courses/calc-101");
  });

  it("enforces zero silent clipboard sniffing in OnboardingLaunchpad and bottom clearance on InlineVisualCard & ChatConversationPane", () => {
    const onboardingSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components/chat/home/onboarding/OnboardingLaunchpad.tsx"),
      "utf8",
    );
    expect(onboardingSrc).not.toContain("readClipboardApiKeyCandidate");
    expect(onboardingSrc).not.toContain("clipboard.readText");
    expect(onboardingSrc).not.toContain("onDesktopWindowFocus");

    const visualCardSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components/visualize/InlineVisualCard.tsx"),
      "utf8",
    );
    expect(visualCardSrc).toContain("scroll-mb-32");
    expect(visualCardSrc).toContain("mb-6");

    const chatPaneSrc = fs.readFileSync(
      path.join(WEB_ROOT, "features/chat/components/ChatConversationPane.tsx"),
      "utf8",
    );
    expect(chatPaneSrc).toContain('"112px"');
    expect(chatPaneSrc).toContain("scrollPaddingBottom");

    // iframe-html bridge measures rootScroll and .kit-card bottom so bottom perspective bars are never truncated
    const prepared = prepareIframeHtml("<!doctype html><html><body><div class=\"kit-card\"></div></body></html>");
    expect(prepared).toContain(".kit-card");
    expect(prepared).toContain("Math.max(bodyScroll, rootScroll, cardBottom)");

    // StudyWorkspace distinguishes discard target between back-to-courses and course-settings
    const studySrc = fs.readFileSync(
      path.join(WEB_ROOT, "features/course-study/StudyWorkspace.tsx"),
      "utf8",
    );
    expect(studySrc).toContain('setDiscard("settings")');
    expect(studySrc).toContain('else if (nextTarget === "settings") router.push(courseSettingsUrl)');
  });

  it("resizes VisualizationViewer HTML iframe on lk:height and lucern-kit-height messages from 3D spatial cards", async () => {
    render(
      <VisualizationViewer
        result={{
          schema_version: "1.0",
          render_type: "html",
          renderer: { id: "html", target: "native", native_renderer: "html" },
          code: { language: "html", content: "<!doctype html><html><body><div class='kit-card'>3D</div></body></html>" },
          payload: { format: "html", data: "" },
          presentation: { title: "3D Geometry", description: "" },
          analysis: {},
          interaction: {},
          review: { changed: false },
        } as never}
      />,
    );

    const iframe = await screen.findByTitle("HTML visualization");
    // Simulate postMessage from the iframe's contentWindow with lk:height
    const fakeSource = {} as Window;
    Object.defineProperty(iframe, "contentWindow", { value: fakeSource, configurable: true });
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          source: fakeSource,
          origin: window.location.origin,
          data: { v: 2, type: "lk:height", height: 610 },
        }),
      );
    });

    await waitFor(() => {
      expect((iframe as HTMLIFrameElement).style.height).toBe("630px");
    });

    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          source: fakeSource,
          origin: window.location.origin,
          data: { type: "lucern-kit-height", height: 720 },
        }),
      );
    });
    await waitFor(() => {
      expect((iframe as HTMLIFrameElement).style.height).toBe("740px");
    });
  });
});
