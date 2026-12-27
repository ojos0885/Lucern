import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fs from "node:fs";
import path from "node:path";

const mocks = vi.hoisted(() => ({
  router: { push: vi.fn(), replace: vi.fn() },
  learningLibrary: vi.fn(),
  apiFetch: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => mocks.router,
  usePathname: () => "/learning/reading/materials",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/learning-library", async (original) => {
  const actual = await original<typeof import("@/lib/learning-library")>();
  return {
    ...actual,
    learningLibrary: (...args: unknown[]) => mocks.learningLibrary(...args),
  };
});

vi.mock("@/lib/practice-export-api", () => ({
  listObsidianVaults: vi.fn().mockResolvedValue({ vaults: [] }),
  getSamplePacksStatus: vi.fn().mockResolvedValue({ installed: [] }),
}));

import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";
import { readingMaterialRoute } from "@/lib/learning-routes";

describe("Live UX Batch 2 Regressions (Practice CTA, Slide Preview, Pass 1/2/3, Material Deep-Link)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({ ui: { default_knowledge_base: "" } }),
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("ReviewHome hero CTA wrapper prevents right-edge clipping with min-w-0 flex-1 and shrink-0", () => {
    const shellSrc = fs.readFileSync(
      path.resolve(process.cwd(), "components/learning/practice/ReviewHome.tsx"),
      "utf-8",
    );
    expect(shellSrc).toContain("ReviewWorkbenchShell");
    const src = fs.readFileSync(
      path.resolve(process.cwd(), "features/review/components/TodayReviewTab.tsx"),
      "utf-8",
    );
    expect(src).toContain('className="min-w-0 flex-1"');
    expect(src).toContain('className="flex shrink-0 flex-wrap items-center gap-2.5"');
    expect(src).toContain("whitespace-nowrap");
  });

  it("MaterialLibrary opens the exact clicked material via ?material=<id> instead of the collection default book", async () => {
    expect(readingMaterialRoute("rw_exp_stem_v21", "7a1bb221fe4e968b", "")).toBe(
      "/learning/reading/rw_exp_stem_v21?material=7a1bb221fe4e968b",
    );
    expect(readingMaterialRoute("rw_exp_stem_v21", "7a1bb221fe4e968b", "ws_stem")).toBe(
      "/learning/reading/rw_exp_stem_v21?material=7a1bb221fe4e968b&dt_workspace=ws_stem",
    );

    mocks.learningLibrary.mockImplementation(async (kind: string) => {
      if (kind === "materials") {
        return {
          items: [
            {
              material_id: "e9bc46d0663bf591",
              title: "Calculus",
              filename: "A1_MIT_Calculus_Strang_Type1_706p.pdf",
              source_kind: "file",
              render_mode: "pdf",
              status: "ready",
              unit_count: 706,
              size_bytes: 20_000_000,
              created_at: 1795664000,
              collections: [{ workspace_id: "rw_exp_stem_v21", title: "微积分与算法全功能体验" }],
            },
            {
              material_id: "7a1bb221fe4e968b",
              title: "B2_Hello_Algo_Python_ZH_CN",
              filename: "B2_Hello_Algo_Python_ZH_CN.pdf",
              source_kind: "file",
              render_mode: "pdf",
              status: "ready",
              unit_count: 348,
              size_bytes: 15_400_000,
              created_at: 1795664207,
              collections: [{ workspace_id: "rw_exp_stem_v21", title: "微积分与算法全功能体验" }],
            },
          ],
        };
      }
      return {
        items: [
          {
            workspace_id: "rw_exp_stem_v21",
            title: "微积分与算法全功能体验",
            active_material_id: "e9bc46d0663bf591",
          },
        ],
      };
    });

    render(<MaterialLibraryPage />);

    const pythonBookBtn = await screen.findByText("B2_Hello_Algo_Python_ZH_CN");
    fireEvent.click(pythonBookBtn);
    expect(screen.getAllByTestId("material-breakdown")).toHaveLength(2);
    fireEvent.click(screen.getAllByTestId("material-breakdown")[1]);
    expect(mocks.router.push).toHaveBeenLastCalledWith(
      "/learning/reading/rw_exp_stem_v21?material=7a1bb221fe4e968b&breakdown=1",
    );

    expect(mocks.router.push).toHaveBeenCalledWith(
      "/learning/reading/rw_exp_stem_v21?material=7a1bb221fe4e968b",
    );
  });
});
