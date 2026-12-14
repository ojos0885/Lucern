import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ensureLanguage, initI18n } from "@/i18n/init";
import CitationSources from "@/components/chat/home/CitationSources";
import { takeReaderTarget } from "@/lib/reader-target";
import { AtlasPackManagerDrawer } from "@/features/pedagogy/components/AtlasPackManagerDrawer";
import { findStemAtlasSubject } from "@/features/pedagogy/data/stem-atlas-catalog";
import { useReadingViewportCoordinator } from "@/components/reading/workspace/useReadingPanelLayout";

const push = vi.fn();
const apiFetch = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  activateReadingMaterial: vi.fn(),
  createReadingWorkspace: vi.fn(),
  ensureReadingMaterial: vi.fn(),
}));

vi.mock("@/components/chat/preview/previewers/useBinarySource", () => ({
  useBinarySource: () => ({ status: "idle", url: null }),
}));

const DIGEST = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
const SAMPLE_EVENT = {
  type: "sources",
  metadata: {
    sources: [
      {
        source_digest: DIGEST,
        page_index: 54,
        page: "44",
        page_label: "44",
        title: "高等数学复习讲义",
        content: "定理 2.7 Fermat、Rolle 与 Lagrange",
      },
    ],
  },
};

function mockViewportWidth(width: number) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => {
      const maxMatch = query.match(/max-width:\s*(\d+)px/);
      const minMatch = query.match(/min-width:\s*(\d+)px/);
      let matches = false;
      if (maxMatch) matches = width <= Number(maxMatch[1]);
      else if (minMatch) matches = width >= Number(minMatch[1]);
      return {
        matches,
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      };
    }),
  );
}

function OverlayNavHarness() {
  const [nav, setNav] = useState(false);
  const [comp, setComp] = useState(true);
  const coord = useReadingViewportCoordinator({
    workspaceId: "ws-v126",
    exitFocus: vi.fn(),
    setNavigatorOpen: setNav,
    setCompanionOpen: setComp,
    preserveCompanionWithOverlayNav: true,
  });
  return (
    <div>
      <output data-testid="overlay-state">{`${nav}/${comp}`}</output>
      <button type="button" onClick={() => coord.toggleNavigator(true)}>
        open-toc
      </button>
    </div>
  );
}

describe("v1.2.6 Base Quality Regressions (P0-3, P1-6, P1-7a)", () => {
  beforeEach(async () => {
    initI18n("zh");
    await ensureLanguage("zh");
    push.mockReset();
    apiFetch.mockReset();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("P0-3: jumps in-place inside dual-pane reader without calling router.push or wiping chat", async () => {
    const onJumpToCitation = vi.fn().mockResolvedValue(true);
    render(
      <CitationSources
        events={[SAMPLE_EVENT]}
        answer="详见 PDF 物理页 55（印刷 p.44）。"
        sessionId="sess-dualpane"
        messageId={7}
        onJumpToCitation={onJumpToCitation}
      />,
    );

    const card = screen.getByRole("button", { name: /高等数学复习讲义/ });
    fireEvent.click(card);

    await waitFor(() => expect(onJumpToCitation).toHaveBeenCalledTimes(1));
    expect(onJumpToCitation.mock.calls[0][1]).toBe(55);
    expect(push).not.toHaveBeenCalled();
    expect(apiFetch).not.toHaveBeenCalled();
    expect(takeReaderTarget(Date.now(), "ws-dual")).toBeNull();
  });

  it("P1-6: shows connecting feedback at 0% download and unifies university subject naming", () => {
    expect(findStemAtlasSubject("u_calc")?.nameZh).toBe("大学微积分/高等数学");
    expect(findStemAtlasSubject("u_linalg")?.nameZh).toBe("大学线性代数");
    expect(findStemAtlasSubject("u_prob")?.nameZh).toBe("大学概率论与数理统计");

    render(
      <AtlasPackManagerDrawer
        open
        onClose={vi.fn()}
        onRefresh={vi.fn()}
        onInstall={vi.fn().mockResolvedValue(null)}
        onCancel={vi.fn().mockResolvedValue(null)}
        catalog={{
          schema_version: "lucern.atlas_catalog.v1",
          catalog_source: "r2",
          app_version: "1.2.6",
          installed_count: 0,
          total_count: 1,
          update_available_count: 0,
          total_installed_bytes: 0,
          missing_restored_subjects: [],
          packs: [
            {
              subject_id: "u_calc",
              pack_id: "lucern-pack-u_calc",
              name_zh: "大学微积分/高等数学",
              name_en: "University Calculus",
              grade_band: "university",
              discipline_family: "math",
              version: "1.2.5",
              min_app_version: "1.2.1",
              compatible: true,
              size_bytes: 3_000_000,
              uncompressed_bytes: 9_000_000,
              sha256: "abc",
              r2_url: "https://packs.lucern.cc/u_calc.tar.zst",
              github_url: "",
              kc_count: 469,
              unit_count: 12,
              edition_count: 3,
              installed: false,
              installed_source: "none",
              installed_version: null,
              update_available: false,
              local_size_bytes: 0,
              active_task: null,
            },
          ],
        }}
        tasksBySubject={{
          u_calc: {
            task_id: "t1",
            subject_id: "u_calc",
            target_version: "1.2.5",
            status: "downloading",
            stage_message: "Connecting to r2",
            downloaded_bytes: 0,
            total_bytes: 3_000_000,
            progress_pct: 0,
            source_used: "r2",
            error_code: null,
            error_message: null,
            started_at: 1,
            updated_at: 2,
          },
        }}
      />,
    );

    const progress = screen.getByTestId("atlas-pack-progress-u_calc");
    expect(progress).toHaveTextContent("正在连接下载镜像…");
    expect(progress).not.toHaveTextContent("下载中 0%");
  });

  it("P1-7a: opening left TOC at 1440px preserves right-hand companion when overlay mode is enabled", () => {
    mockViewportWidth(1440);
    render(<OverlayNavHarness />);
    expect(screen.getByTestId("overlay-state")).toHaveTextContent("false/true");
    fireEvent.click(screen.getByText("open-toc"));
    expect(screen.getByTestId("overlay-state")).toHaveTextContent("true/true");
  });
});
