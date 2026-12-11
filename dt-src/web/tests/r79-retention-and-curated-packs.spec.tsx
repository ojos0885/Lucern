import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CuratedPacksAndRetentionStrip } from "@/components/learning/practice/CuratedPacksAndRetentionStrip";

const mocks = vi.hoisted(() => ({
  getRetentionContract: vi.fn(),
  smoothOverdueBacklog: vi.fn(),
  listCuratedPacks: vi.fn(),
  installCuratedPack: vi.fn(),
  removeCuratedPack: vi.fn(),
}));

vi.mock("@/lib/practice-export-api", () => ({
  getRetentionContract: (...args: unknown[]) => mocks.getRetentionContract(...args),
  smoothOverdueBacklog: (...args: unknown[]) => mocks.smoothOverdueBacklog(...args),
  listCuratedPacks: (...args: unknown[]) => mocks.listCuratedPacks(...args),
  installCuratedPack: (...args: unknown[]) => mocks.installCuratedPack(...args),
  removeCuratedPack: (...args: unknown[]) => mocks.removeCuratedPack(...args),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "zh" },
  }),
}));

const BASE_PACKS = [
  {
    pack_id: "calculus_core",
    category: "stem",
    title: "高数核心公式与易错点",
    summary: "6 张核心高频错题卡",
    card_count: 6,
    source: "builtin",
    installed: false,
    installed_count: 0,
  },
  {
    pack_id: "linear_algebra_eigen",
    category: "stem",
    title: "线性代数特征值与矩阵分解",
    summary: "特征值、相似对角化与奇异值核心概念",
    card_count: 6,
    source: "builtin",
    installed: false,
    installed_count: 0,
  },
];

describe("R79 — CuratedPacksAndRetentionStrip (5-min contract, backlog smoothing, curated packs)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders 5-min streak contract, launches quick sprint, and smooths overdue backlog over 3 days", async () => {
    let smoothed = false;
    mocks.getRetentionContract.mockImplementation(async () => ({
      min_cards: 5,
      reviewed_today: 2,
      remaining: 3,
      completed: false,
      progress_pct: 40,
      due_today_count: smoothed ? 15 : 42,
      overdue_count: smoothed ? 15 : 42,
      total_cards: 60,
      backlog_threshold: 30,
      backlog_alert: !smoothed,
      fsrs_version: 6,
    }));
    mocks.listCuratedPacks.mockResolvedValue({
      language: "zh",
      count: BASE_PACKS.length,
      packs: BASE_PACKS,
    });
    mocks.smoothOverdueBacklog.mockImplementation(async () => {
      smoothed = true;
      return {
        ok: true,
        rescheduled_count: 27,
        kept_today: 15,
        spread_days: 3,
        total_overdue_before: 42,
        preserved_fsrs_stability: true,
        day_distribution: { "+1d": 9, "+2d": 9, "+3d": 9 },
      };
    });

    const onStartQuickContract = vi.fn();
    const onOpenAnkiImport = vi.fn();
    const onChanged = vi.fn();

    render(
      <CuratedPacksAndRetentionStrip
        workspaceId="ws-demo"
        totalCards={60}
        dueCount={42}
        onStartQuickContract={onStartQuickContract}
        onOpenAnkiImport={onOpenAnkiImport}
        onChanged={onChanged}
      />,
    );

    expect(await screen.findByTestId("r79-backlog-rescue-card")).toBeVisible();
    expect(screen.queryByTestId("r79-min-contract-card")).toBeNull();
    expect(screen.queryByText("r79.fsrs6Badge")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("r79-smooth-3d-btn"));
    await waitFor(() =>
      expect(mocks.smoothOverdueBacklog).toHaveBeenCalledWith(
        expect.objectContaining({ spread_days: 3, keep_today: 15 }),
        "ws-demo",
      ),
    );
    expect(await screen.findByTestId("r79-retention-status")).toHaveTextContent(
      /r79\.backlogSmoothedNotice/,
    );
    expect(onChanged).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByTestId("r79-backlog-rescue-card")).not.toBeInTheDocument(),
    );
  });

  it("installs & removes a curated starter pack and triggers 1-click Anki migration", async () => {
    let installed = false;
    mocks.getRetentionContract.mockResolvedValue({
      min_cards: 5,
      reviewed_today: 0,
      remaining: 5,
      completed: false,
      progress_pct: 0,
      due_today_count: 0,
      overdue_count: 0,
      total_cards: 0,
      backlog_threshold: 30,
      backlog_alert: false,
      fsrs_version: 6,
    });
    mocks.listCuratedPacks.mockImplementation(async () => ({
      language: "zh",
      count: BASE_PACKS.length,
      packs: BASE_PACKS.map((p) =>
        p.pack_id === "calculus_core"
          ? { ...p, installed, installed_count: installed ? 6 : 0 }
          : p,
      ),
    }));
    mocks.installCuratedPack.mockImplementation(async () => {
      installed = true;
      return {
        ok: true,
        pack_id: "calculus_core",
        title: "高数核心公式与易错点",
        installed_count: 6,
        skipped_count: 0,
      };
    });
    mocks.removeCuratedPack.mockImplementation(async () => {
      installed = false;
      return {
        ok: true,
        pack_id: "calculus_core",
        removed_count: 6,
      };
    });

    const onOpenAnkiImport = vi.fn();
    const onChanged = vi.fn();

    render(
      <CuratedPacksAndRetentionStrip
        totalCards={0}
        dueCount={0}
        onStartQuickContract={vi.fn()}
        onOpenAnkiImport={onOpenAnkiImport}
        onChanged={onChanged}
      />,
    );

    expect(await screen.findByTestId("curated-pack-card-calculus_core")).toBeVisible();

    fireEvent.click(screen.getByTestId("r79-anki-migrate-btn"));
    expect(onOpenAnkiImport).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("curated-install-calculus_core"));
    await waitFor(() =>
      expect(mocks.installCuratedPack).toHaveBeenCalledWith("calculus_core", "zh", "", undefined),
    );
    expect(await screen.findByTestId("curated-remove-calculus_core")).toBeVisible();

    fireEvent.click(screen.getByTestId("curated-remove-calculus_core"));
    await waitFor(() =>
      expect(mocks.removeCuratedPack).toHaveBeenCalledWith("calculus_core", undefined),
    );
    expect(await screen.findByTestId("curated-install-calculus_core")).toBeVisible();
    expect(onChanged).toHaveBeenCalledTimes(2);
  });
});
