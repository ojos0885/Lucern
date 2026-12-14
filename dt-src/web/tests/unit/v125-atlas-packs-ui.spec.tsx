import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { AtlasPackManagerDrawer } from "@/features/pedagogy/components/AtlasPackManagerDrawer";
import { CognitiveBandOnboardingStrip } from "@/features/pedagogy/components/CognitiveBandOnboardingStrip";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import type {
  AtlasPackCatalogResponse,
  AtlasPackTask,
} from "@/features/pedagogy/transport/atlas-packs-api";
import type { KnowledgeMapResponse } from "@/features/pedagogy/transport/knowledge-map-api";

const mocks = vi.hoisted(() => ({
  fetchAtlasPackCatalog: vi.fn(),
  installAtlasPack: vi.fn(),
  fetchAtlasPackTask: vi.fn(),
  cancelAtlasPackTask: vi.fn(),
  uninstallAtlasPack: vi.fn(),
  saveLearningProfile: vi.fn(),
  fetchBridgeEnrichment: vi.fn(),
  fetchUnitEnrichment: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/features/pedagogy/transport/atlas-packs-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/pedagogy/transport/atlas-packs-api")
  >();
  return {
    ...actual,
    fetchAtlasPackCatalog: (...args: unknown[]) =>
      mocks.fetchAtlasPackCatalog(...args),
    installAtlasPack: (...args: unknown[]) => mocks.installAtlasPack(...args),
    fetchAtlasPackTask: (...args: unknown[]) =>
      mocks.fetchAtlasPackTask(...args),
    cancelAtlasPackTask: (...args: unknown[]) =>
      mocks.cancelAtlasPackTask(...args),
    uninstallAtlasPack: (...args: unknown[]) =>
      mocks.uninstallAtlasPack(...args),
  };
});

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    data: null,
    saving: false,
    error: null,
    initialized: false,
    effectiveBand: "undergrad_exam",
    effectiveSubBand: "default",
    hydrateFromSummary: vi.fn(),
    updateAccount: (...args: unknown[]) => mocks.saveLearningProfile(...args),
  }),
}));

vi.mock("@/features/whiteboard/transport/enrichment-api", () => ({
  fetchBridgeEnrichment: (...args: unknown[]) =>
    mocks.fetchBridgeEnrichment(...args),
  fetchUnitEnrichment: (...args: unknown[]) =>
    mocks.fetchUnitEnrichment(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

function makeCatalog(overrides?: Partial<AtlasPackCatalogResponse>): AtlasPackCatalogResponse {
  return {
    schema_version: "lucern.atlas_catalog.v1",
    catalog_source: "bundled",
    app_version: "1.2.5",
    installed_count: 1,
    total_count: 2,
    update_available_count: 1,
    total_installed_bytes: 2 * 1024 * 1024,
    packs: [
      {
        subject_id: "u_calc",
        pack_id: "lucern-pack-u_calc",
        name_zh: "大学高数",
        name_en: "University Calculus",
        grade_band: "university",
        discipline_family: "math",
        version: "1.2.5",
        min_app_version: "1.2.1",
        compatible: true,
        size_bytes: 2_200_000,
        uncompressed_bytes: 10_000_000,
        sha256: "abc",
        r2_url: "https://example.r2.dev/u_calc.tar.zst",
        github_url: "",
        kc_count: 469,
        unit_count: 12,
        edition_count: 4,
        installed: true,
        installed_source: "pack",
        installed_version: "1.2.4",
        update_available: true,
        local_size_bytes: 2_097_152,
        active_task: null,
      },
      {
        subject_id: "h_math",
        pack_id: "lucern-pack-h_math",
        name_zh: "高中数学",
        name_en: "Senior High Mathematics",
        grade_band: "high_school",
        discipline_family: "math",
        version: "1.2.5",
        min_app_version: "1.2.1",
        compatible: true,
        size_bytes: 1_900_000,
        uncompressed_bytes: 9_000_000,
        sha256: "def",
        r2_url: "https://example.r2.dev/h_math.tar.zst",
        github_url: "",
        kc_count: 454,
        unit_count: 14,
        edition_count: 3,
        installed: false,
        installed_source: "none",
        installed_version: null,
        update_available: false,
        local_size_bytes: 0,
        active_task: null,
      },
    ],
    ...overrides,
  };
}

describe("v1.2.5 On-Demand Atlas Packs UI", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    await initI18n("zh");
    mocks.saveLearningProfile.mockResolvedValue({ ok: true });
    mocks.fetchUnitEnrichment.mockResolvedValue(null);
  });

  afterEach(() => {
    cleanup();
  });

  it("AtlasPackManagerDrawer renders install/update/progress and two-step non-destructive uninstall", async () => {
    const onInstall = vi.fn(async () => undefined);
    const onCancel = vi.fn(async () => undefined);
    const onRefresh = vi.fn(async () => undefined);
    const onUninstalled = vi.fn();
    mocks.uninstallAtlasPack.mockResolvedValue({
      subject_id: "u_calc",
      uninstalled: true,
      freed_bytes: 2_097_152,
      learning_progress_preserved: true,
    });

    const downloadingTask: AtlasPackTask = {
      task_id: "t-hmath",
      subject_id: "h_math",
      target_version: "1.2.5",
      status: "downloading",
      stage_message: "Downloading",
      downloaded_bytes: 950_000,
      total_bytes: 1_900_000,
      progress_pct: 50,
      source_used: "r2",
      error_code: null,
      error_message: null,
      started_at: 1,
      updated_at: 2,
    };

    render(
      <AtlasPackManagerDrawer
        open={true}
        catalog={makeCatalog()}
        tasksBySubject={{ h_math: downloadingTask }}
        onClose={vi.fn()}
        onRefresh={onRefresh}
        onInstall={onInstall}
        onCancel={onCancel}
        onUninstalled={onUninstalled}
      />,
    );

    expect(screen.getByTestId("atlas-pack-manager-drawer")).toBeInTheDocument();
    expect(screen.getByTestId("atlas-pack-progress-h_math")).toBeInTheDocument();
    expect(screen.getByTestId("atlas-pack-cancel-h_math")).toBeInTheDocument();

    // Cancel in-flight download
    fireEvent.click(screen.getByTestId("atlas-pack-cancel-h_math"));
    expect(onCancel).toHaveBeenCalledWith("h_math");

    // Trigger update for u_calc
    fireEvent.click(screen.getByTestId("atlas-pack-install-u_calc"));
    expect(onInstall).toHaveBeenCalledWith("u_calc");

    // Two-step non-destructive uninstall
    fireEvent.click(screen.getByTestId("atlas-pack-uninstall-u_calc"));
    expect(screen.getByTestId("atlas-pack-confirm-u_calc")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("atlas-pack-confirm-uninstall-u_calc"));

    await waitFor(() =>
      expect(mocks.uninstallAtlasPack).toHaveBeenCalledWith("u_calc"),
    );
    await waitFor(() =>
      expect(onUninstalled).toHaveBeenCalledWith("u_calc", 2_097_152),
    );
    expect(screen.getByTestId("atlas-pack-drawer-feedback")).toBeInTheDocument();
  });

  it("Step 1 onboarding band selection concurrently prefetches uninstalled stage packs with inline progress", async () => {
    const base = makeCatalog();
    const templatePack = base.packs![0];
    mocks.fetchAtlasPackCatalog.mockResolvedValue({
      ...base,
      installed_count: 0,
      packs: [
        { ...templatePack, subject_id: "u_calc", installed: false },
        { ...templatePack, subject_id: "u_linalg", installed: false },
        { ...templatePack, subject_id: "u_prob", installed: true },
      ],
    });
    mocks.installAtlasPack.mockImplementation(async (sid: string) => ({
      task_id: `task-${sid}`,
      subject_id: sid,
      target_version: "1.2.5",
      status: "completed",
      stage_message: "Ready",
      downloaded_bytes: 1000,
      total_bytes: 1000,
      progress_pct: 100,
      source_used: "r2",
      error_code: null,
      error_message: null,
      started_at: 1,
      updated_at: 2,
    }));

    render(<CognitiveBandOnboardingStrip hideSkip lightweight />);

    fireEvent.click(screen.getByTestId("cognitive-band-card-undergrad_exam"));

    await waitFor(() => {
      expect(mocks.installAtlasPack).toHaveBeenCalledWith("u_calc", false);
      expect(mocks.installAtlasPack).toHaveBeenCalledWith("u_linalg", false);
    });
    // Already installed u_prob is skipped!
    expect(mocks.installAtlasPack).not.toHaveBeenCalledWith("u_prob", false);
    await waitFor(() =>
      expect(
        screen.getByTestId("onboarding-pack-prefetch-bar"),
      ).toBeInTheDocument(),
    );
  });

  it("ThreeColPrerequisiteTree shows inline download prompt for uninstalled prerequisite bridge and unlocks on completion", async () => {
    mocks.fetchBridgeEnrichment.mockResolvedValue({
      edge_id: "edge_u_h",
      local_subject_id: "u_calc",
      local_sub_kc_id: "u_calc.u01.t01.s1",
      local_name_zh: "函数极限",
      target_subject_id: "h_math",
      target_sub_kc_ids: ["h_math.u01.t01.s1"],
      target_names_zh: ["函数概念"],
      relation: "prereq",
      bridge_hook_zh: "极限依赖高中函数定义域与值域概念",
      common_transfer_trap_zh: "忽略定义域断点",
      target_pack_installed: false,
      target_pack_size_bytes: 1_900_000,
      download_hint_zh: "下载高中数学课程包解锁完整前置精讲",
    });
    mocks.installAtlasPack.mockResolvedValue({
      task_id: "task-hmath-bridge",
      subject_id: "h_math",
      target_version: "1.2.5",
      status: "completed",
      stage_message: "Ready",
      downloaded_bytes: 1_900_000,
      total_bytes: 1_900_000,
      progress_pct: 100,
      source_used: "r2",
      error_code: null,
      error_message: null,
      started_at: 1,
      updated_at: 2,
    });

    const mapData: KnowledgeMapResponse = {
      path_id: "p_ucalc",
      source_kind: "stem_atlas_v2",
      subject_id: "u_calc",
      title_zh: "大学高数",
      overall_mastery_pct: 10,
      state_summary: { verified: 1, learning: 1, review_due: 0, unseen: 8 },
      current_focus: {
        unit_id: "u01",
        topic_id: "t01",
        sub_kc_id: "u_calc.u01.t01.s1",
        reason_zh: "起点",
      },
      star_map_edges: [],
      cross_subject_bridges: [],
      units: [
        {
          unit_id: "u01",
          order: 1,
          layer: 1,
          column_hint: 1,
          name_zh: "函数与极限",
          core_literacy_goals_zh: [],
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          segment_counts: { verified: 1, learning: 1, review_due: 0, unseen: 8 },
          topics: [
            {
              topic_id: "t01",
              unit_id: "u01",
              title_zh: "极限概念",
              textbook_section: "1.1",
              est_minutes: 15,
              prereq_topic_ids: [],
              prereq_badge: "current_focus",
              sub_kcs: [
                {
                  sub_kc_id: "u_calc.u01.t01.s1",
                  name_zh: "函数极限",
                  kp_type: "concept",
                  tier: "A",
                  est_minutes: 10,
                  raw_state: "unseen",
                  ui_state: "unseen",
                  familiar_progress: 0,
                  prerequisite_ids: [],
                  priority_consolidate: false,
                  fire_implicitly_refreshed: false,
                  whiteboard_ready: true,
                  cross_subject_bridges: [
                    {
                      bridge_id: "b_ucalc_hmath",
                      source_kc_id: "u_calc.u01.t01.s1",
                      target_subject_id: "h_math",
                      target_subject_name_zh: "高中数学",
                      target_kc_id: "h_math.u01.t01.s1",
                      target_kc_name_zh: "函数概念",
                      relation_zh: "依赖高中函数定义",
                      target_pack_installed: false,
                      target_pack_size_bytes: 1_900_000,
                    },
                  ],
                },
              ],
            },
          ],
        },
      ],
    };

    render(<ThreeColPrerequisiteTree data={mapData} pathId="p_ucalc" />);

    fireEvent.click(screen.getByTestId("tree-badge-bridge-u_calc.u01.t01.s1"));

    await waitFor(() =>
      expect(
        screen.getByTestId("tree-bridge-pack-missing-h_math"),
      ).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByTestId("tree-bridge-download-pack-h_math"));

    await waitFor(() =>
      expect(mocks.installAtlasPack).toHaveBeenCalledWith("h_math", false),
    );
    await waitFor(() =>
      expect(
        screen.getByTestId("tree-bridge-pack-ready-h_math"),
      ).toBeInTheDocument(),
    );
  });

  it("CognitiveBandOnboardingStrip settles cleanly (not stuck spinning) when one concurrent install fails", async () => {
    const base = makeCatalog();
    const templatePack = base.packs![0];
    mocks.fetchAtlasPackCatalog.mockResolvedValue({
      ...base,
      installed_count: 0,
      packs: [
        { ...templatePack, subject_id: "u_calc", installed: false },
        { ...templatePack, subject_id: "u_linalg", installed: false },
      ],
    });
    mocks.installAtlasPack.mockImplementation(async (sid: string) => {
      if (sid === "u_linalg") {
        throw new Error("Simulated 500");
      }
      return {
        task_id: `task-${sid}`,
        subject_id: sid,
        target_version: "1.2.5",
        status: "completed",
        stage_message: "Ready",
        downloaded_bytes: 1000,
        total_bytes: 1000,
        progress_pct: 100,
        source_used: "r2",
        error_code: null,
        error_message: null,
        started_at: 1,
        updated_at: 2,
      };
    });

    render(<CognitiveBandOnboardingStrip hideSkip lightweight />);
    fireEvent.click(screen.getByTestId("cognitive-band-card-undergrad_exam"));

    await waitFor(() => {
      const bar = screen.getByTestId("onboarding-pack-prefetch-bar");
      expect(bar.textContent).toContain("1/2");
    });
  });

  it("useAtlasPackInstaller bounds consecutive poll errors instead of polling forever", async () => {
    const { renderHook, act } = await import("@testing-library/react");
    const { useAtlasPackInstaller } = await import(
      "@/features/pedagogy/hooks/useAtlasPackInstaller"
    );
    const onTerminal = vi.fn();

    mocks.installAtlasPack.mockResolvedValue({
      task_id: "task-stuck",
      subject_id: "u_calc",
      target_version: "1.2.5",
      status: "downloading",
      stage_message: "Downloading",
      downloaded_bytes: 100,
      total_bytes: 1000,
      progress_pct: 10,
      source_used: "r2",
      error_code: null,
      error_message: null,
      started_at: 1,
      updated_at: 2,
    });
    mocks.fetchAtlasPackTask.mockRejectedValue(new Error("404 Task Lost"));

    const { result } = renderHook(() =>
      useAtlasPackInstaller({ pollIntervalMs: 10, onTaskTerminal: onTerminal }),
    );

    await act(async () => {
      await result.current.startInstall("u_calc");
    });

    await waitFor(
      () => {
        expect(onTerminal).toHaveBeenCalledTimes(1);
        expect(result.current.tasksBySubject.u_calc?.status).toBe("failed");
        expect(result.current.tasksBySubject.u_calc?.error_code).toBe(
          "poll_failed",
        );
      },
      { timeout: 3000 },
    );
    expect(mocks.fetchAtlasPackTask).toHaveBeenCalledTimes(5);
  });
});
