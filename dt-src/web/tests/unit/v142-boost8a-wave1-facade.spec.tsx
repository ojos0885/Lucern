// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { KnowledgeMapResponse } from "@/features/pedagogy/transport/knowledge-map-api";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  installSamplePack: vi.fn(),
  listReadingLibraryMaterials: vi.fn(),
  apiFetch: vi.fn(),
  apiRequest: vi.fn(),
  fetchFreeTierReadiness: vi.fn(),
  fetchRoutingPolicy: vi.fn(),
  fetchSilentLocalDiscovery: vi.fn(),
  fetchUnitEnrichment: vi.fn(),
  fetchExamHeatOverlay: vi.fn(),
  fetchContinueLearning: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/chat",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { defaultValue?: string; [k: string]: unknown }) => {
      if (key === "b2b.hero.subjectMeta") {
        return `${opts?.modules ?? ""} 章 · ${opts?.kcs ?? ""} 考点`;
      }
      if (opts?.defaultValue) return opts.defaultValue;
      return key;
    },
    i18n: { language: "zh", resolvedLanguage: "zh" },
  }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
  apiUrl: (path: string) => path,
  isAbortError: () => false,
}));

vi.mock("@/lib/practice-export-api", () => ({
  installSamplePack: (...args: unknown[]) => mocks.installSamplePack(...args),
  getSamplePacksStatus: vi.fn().mockResolvedValue({ installed: [] }),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  listReadingLibraryMaterials: (...args: unknown[]) =>
    mocks.listReadingLibraryMaterials(...args),
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "single-user", admin: true }),
}));

vi.mock("@/features/reading/transport/reading-api", () => ({
  listReadingLibraryMaterials: (...args: unknown[]) =>
    mocks.listReadingLibraryMaterials(...args),
}));

vi.mock("@/features/free-tier-hub/transport/free-tier-client", () => ({
  fetchFreeTierReadiness: (...args: unknown[]) =>
    mocks.fetchFreeTierReadiness(...args),
  fetchRoutingPolicy: (...args: unknown[]) => mocks.fetchRoutingPolicy(...args),
  fetchSilentLocalDiscovery: (...args: unknown[]) =>
    mocks.fetchSilentLocalDiscovery(...args),
  activateLocalDiscoveryRuntime: vi.fn(),
  completeOpenRouterOAuth: vi.fn(),
  getOpenRouterOAuthStatus: vi.fn(),
  setFreeFailoverEnabled: vi.fn(),
  startOpenRouterOAuth: vi.fn(),
}));

vi.mock("@/features/pedagogy/transport/knowledge-map-api", () => ({
  fetchUnitEnrichment: (...args: unknown[]) => mocks.fetchUnitEnrichment(...args),
}));

vi.mock("@/features/exam-heatmap/transport/exam-heatmap-api", () => ({
  fetchExamHeatOverlay: (...args: unknown[]) => mocks.fetchExamHeatOverlay(...args),
  listExamSets: vi.fn().mockResolvedValue({ sets: [] }),
}));

vi.mock("@/lib/continue-learning", () => ({
  clearContinueDismissed: vi.fn(),
  continueActionLabelKey: () => "Continue",
  continueCacheKey: () => "continue:test",
  continueProgressLabel: () => "50%",
  continueResumeHref: () => "/learning/reading/ws?material=m1",
  fetchContinueLearning: (...args: unknown[]) =>
    mocks.fetchContinueLearning(...args),
  isContinueDismissed: () => false,
}));

import { OnboardingLaunchpad } from "@/components/chat/home/onboarding/OnboardingLaunchpad";
import { CloudFreeKeyStep } from "@/components/chat/home/onboarding/CloudFreeKeyStep";
import { LocalModelAdvisorStep } from "@/components/chat/home/onboarding/LocalModelAdvisorStep";
import { HomeWarmHero } from "@/components/learning/HomeWarmHero";
import { LearningShell } from "@/components/learning/LearningShell";
import { PRIMARY_NAV } from "@/components/sidebar/nav-entries";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import { FreeTierHubPanel } from "@/features/free-tier-hub/components/FreeTierHubPanel";
import ContinueLearning from "@/components/chat/home/ContinueLearning";

const SHARED_DISCLAIMER =
  "体验额度按厂商现行政策向符合条件的账号发放。请在控制台确认可用余额、到期时间与后续计费。";

const SAMPLE_TREE: KnowledgeMapResponse = {
  path_id: "path_h_math",
  source_kind: "stem_atlas_v2",
  subject_id: "h_math",
  title_zh: "高中数学",
  overall_mastery_pct: 40,
  state_summary: { verified: 2, learning: 1, review_due: 0, unseen: 2 },
  current_focus: {
    unit_id: "u1",
    topic_id: "t1",
    sub_kc_id: "h_math.u1.t1.s1",
    reason_zh: "先巩固导数定义",
  },
  units: [
    {
      unit_id: "u1",
      order: 1,
      layer: 0,
      column_hint: 0,
      name_zh: "第一章 集合与函数",
      core_literacy_goals_zh: [],
      mandatory_experiments: [],
      prereq_units: [],
      successor_units: [],
      segment_counts: { verified: 2, learning: 1, review_due: 0, unseen: 2 },
      topics: [
        {
          topic_id: "t1",
          unit_id: "u1",
          title_zh: "函数的单调性",
          textbook_section: "1.1",
          est_minutes: 15,
          prereq_topic_ids: [],
          prereq_badge: "current_focus",
          sub_kcs: [
            {
              sub_kc_id: "h_math.u1.t1.s1",
              name_zh: "单调性的判定",
              kp_type: "concept",
              tier: "A",
              est_minutes: 10,
              raw_state: "practicing",
              ui_state: "learning",
              familiar_progress: 0.4,
              prerequisite_ids: [],
              priority_consolidate: false,
              fire_implicitly_refreshed: false,
              whiteboard_ready: true,
              cross_subject_bridges: [],
            },
          ],
        },
      ],
    },
  ],
  star_map_edges: [],
  cross_subject_bridges: [],
};

beforeEach(() => {
  vi.clearAllMocks();
  mocks.listReadingLibraryMaterials.mockResolvedValue({ materials: [] });
  mocks.apiFetch.mockImplementation((url: unknown) => {
    const path = String(url ?? "");
    if (path.includes("zero-key-readiness") || path.includes("readiness")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            beginner_cloud_providers: [
              {
                id: "siliconflow",
                region: "domestic",
                binding: "siliconflow",
                base_url: "https://api.siliconflow.cn/v1",
                portal_url: "https://cloud.siliconflow.cn/account/ak",
                recommended_model: "deepseek-ai/DeepSeek-V4.1-Flash",
                cost_hint_zh: `新账号免费额度。${SHARED_DISCLAIMER}`,
                cost_hint_en: "Free starter credits.",
              },
              {
                id: "deepseek",
                region: "domestic",
                binding: "deepseek",
                base_url: "https://api.deepseek.com",
                portal_url: "https://platform.deepseek.com",
                recommended_model: "deepseek-chat",
                cost_hint_zh: `赠送体验金。${SHARED_DISCLAIMER}`,
                cost_hint_en: "Trial credits.",
              },
            ],
          }),
          { status: 200 },
        ),
      );
    }
    return Promise.resolve(
      new Response(
        JSON.stringify({
          detected_any: false,
          runtimes: [],
          llama_server: {
            available: true,
            hardware_tier: 2,
            hardware: { ram_gb: 16, vram_gb: 8 },
            supervisor: { state: "idle", port: 11435, active_ctx: 8192 },
          },
        }),
        { status: 200 },
      ),
    );
  });
  mocks.apiRequest.mockResolvedValue({
    detected_any: false,
    runtimes: [],
  });
  mocks.fetchFreeTierReadiness.mockResolvedValue({
    has_configured_provider: false,
    beginner_cloud_providers: [
      {
        id: "deepseek",
        region: "domestic",
        free_tier: true,
        name_zh: "DeepSeek",
        name_en: "DeepSeek",
        badge_zh: "免费额度",
        badge_en: "Free quota",
        cost_hint_zh: `新账号赠送体验金。${SHARED_DISCLAIMER}`,
        cost_hint_en: "Free trial credits.",
        portal_url: "https://platform.deepseek.com/api_keys",
        recommended_model: "deepseek-chat",
        base_url: "https://api.deepseek.com/v1",
      },
      {
        id: "siliconflow",
        region: "domestic",
        free_tier: true,
        name_zh: "硅基流动",
        name_en: "SiliconFlow",
        badge_zh: "免费额度",
        badge_en: "Free quota",
        cost_hint_zh: `开源模型免费额度。${SHARED_DISCLAIMER}`,
        cost_hint_en: "Free open model credits.",
        portal_url: "https://cloud.siliconflow.cn/account/ak",
        recommended_model: "Qwen/Qwen2.5-7B-Instruct",
        base_url: "https://api.siliconflow.cn/v1",
      },
    ],
    free_failover_enabled: false,
  });
  mocks.fetchRoutingPolicy.mockResolvedValue({
    free_failover_enabled: false,
    active_provider: "",
  });
  mocks.fetchSilentLocalDiscovery.mockResolvedValue({
    detected_any: false,
    runtimes: [],
  });
  mocks.fetchUnitEnrichment.mockResolvedValue({
    boss_problems: [],
    textbook_slices: [],
  });
  mocks.fetchExamHeatOverlay.mockResolvedValue({ items: {} });
  mocks.fetchContinueLearning.mockResolvedValue({
    status: "empty",
    items: [],
  });
});

afterEach(() => {
  cleanup();
});

describe("Lucern v1.4.2 Boost 8A Wave 1 — Core Facade Reshape & Navigation Unification", () => {
  it("1) OnboardingLaunchpad renders Minimal Desk without fake wireframes, self-referential pills, or first-screen profile form, and offers progressive profile prompt after sample install", async () => {
    mocks.installSamplePack.mockResolvedValueOnce({
      pack_id: "stem_math",
      title: "概率直觉与贝叶斯推断",
      material_id: "mat_1",
      workspace_id: "ws_1",
      question_count: 3,
      read_href: "/learning/reading/ws_1?material=mat_1",
      practice_href: "/learning/practice",
    });

    render(<OnboardingLaunchpad onReady={vi.fn()} />);

    expect(screen.getByTestId("onboarding-minimal-desk")).toBeVisible();
    expect(screen.getByTestId("quick-pdf-card-dropzone")).toBeVisible();
    expect(screen.queryByTestId("onboarding-preview-pdf")).toBeNull();
    expect(screen.queryByTestId("onboarding-preview-sample")).toBeNull();
    expect(screen.queryByTestId("cognitive-band-onboarding-strip")).toBeNull();
    // No self-referential back-to-step-1 pill while already on Step 1
    expect(screen.queryByTestId("wizard-tab-sample")).toBeNull();

    // Enter full-screen interactive sample stage
    fireEvent.click(screen.getByTestId("onboarding-try-sample-btn"));
    expect(screen.getByTestId("onboarding-intent-sample")).toBeVisible();
    expect(screen.queryByTestId("sample-progressive-profile-prompt")).toBeNull();

    fireEvent.click(screen.getByTestId("wizard-sample-install-stem"));
    expect(await screen.findByTestId("wizard-sample-open-reader")).toBeVisible();
    expect(screen.getByTestId("sample-progressive-profile-prompt")).toBeVisible();
  });

  it("2) Unifies global navigation to 6 primary entries including Lab and removes LearningShell duplicate subbar", () => {
    expect(PRIMARY_NAV.map((e) => e.href)).toEqual([
      "/chat",
      "/learning/mastery",
      "/learning/practice",
      "/learning/reading/materials",
      "/learning/lab",
      "/notebooks",
    ]);

    render(
      <LearningShell title="Courses" subtitle={null}>
        <div data-testid="shell-body">Body</div>
      </LearningShell>,
    );
    expect(screen.queryByTestId("learning-workspace-subbar")).toBeNull();
    expect(screen.getByTestId("shell-body")).toBeInTheDocument();
  });

  it("3) HomeWarmHero displays localized Chinese chapter/topic units and ContinueLearning suppresses duplicate picker buttons when requested", async () => {
    render(<HomeWarmHero />);
    const subjectLinks = screen.getAllByTestId(/^home-hero-subject-/);
    expect(subjectLinks.length).toBeGreaterThan(0);
    expect(subjectLinks[0].textContent).toMatch(/\d+\s*章\s*·\s*\d+\s*考点/);
    cleanup();

    render(<ContinueLearning hideDuplicatePicker />);
    expect(screen.getByTestId("continue-learning-review-link")).toBeInTheDocument();
    expect(screen.queryByText("Upload PDF")).toBeNull();
    expect(screen.queryByText("Choose a textbook")).toBeNull();
  });

  it("4) ThreeColPrerequisiteTree flattens column borders and hides competing header banners when embeddedInDetailHeader is set", () => {
    render(
      <ThreeColPrerequisiteTree
        data={SAMPLE_TREE}
        pathId="path_h_math"
        embeddedInDetailHeader
      />,
    );

    expect(screen.queryByTestId("tree-focus-reason-banner")).toBeNull();
    const unitsCol = screen.getByTestId("tree-col-units");
    const topicsCol = screen.getByTestId("tree-col-topics");
    const subkcsCol = screen.getByTestId("tree-col-subkcs");
    for (const col of [unitsCol, topicsCol, subkcsCol]) {
      expect(col.className).not.toContain("border border-[var(--border)]");
      expect(col.className).not.toContain("rounded-xl");
    }
  });

  it("5) Deduplicates repeated 45-char vendor disclaimers in CloudFreeKeyStep & FreeTierHubPanel and folds hardware/manual settings into collapsed details in LocalModelAdvisorStep", async () => {
    render(
      <CloudFreeKeyStep
        onReady={vi.fn()}
        onSelectLocal={vi.fn()}
        onSelectSample={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("wizard-claim-grid-footnote")).toHaveTextContent(
        SHARED_DISCLAIMER,
      );
    });
    const gridSection = screen.getByTestId("wizard-claim-grid-section");
    const occurrences = (gridSection.textContent || "").split(SHARED_DISCLAIMER).length - 1;
    expect(occurrences).toBe(1);
    cleanup();

    render(<FreeTierHubPanel />);
    const hubFootnote = await screen.findByTestId("free-hub-quota-footnote");
    expect(hubFootnote).toHaveTextContent(SHARED_DISCLAIMER);
    const hubMatches = (document.body.textContent || "").split(SHARED_DISCLAIMER).length - 1;
    expect(hubMatches).toBe(1);
    cleanup();

    render(
      <LocalModelAdvisorStep
        probe={{
          detected_any: false,
          runtimes: [],
          recommended: { chat_model: "", embedding_model: "", vision_model: "" },
          llama_server: {
            available: true,
            hardware_tier: 2,
            hardware: { ram_gb: 16, vram_gb: 8 },
            supervisor: { state: "idle", port: 11435, active_ctx: 8192 },
          },
        } as unknown as Parameters<typeof LocalModelAdvisorStep>[0]["probe"]}
        refresh={vi.fn().mockResolvedValue(undefined)}
        onReady={vi.fn()}
      />,
    );
    const advancedDetails = await screen.findByTestId("wizard-local-advanced-details");
    expect(advancedDetails.tagName).toBe("DETAILS");
    expect(advancedDetails).not.toHaveAttribute("open");
  });
});
