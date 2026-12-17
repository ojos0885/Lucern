import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import zhApp from "@/locales/zh/app.json";
import enApp from "@/locales/en/app.json";
import { PracticeExportModal } from "@/components/learning/practice/PracticeExportModal";

const mocks = vi.hoisted(() => ({
  fetchPracticeExportFilters: vi.fn(),
  fetchPracticeWorksheet: vi.fn(),
  downloadPracticeExport: vi.fn(),
  pushPracticeToAnkiConnect: vi.fn(),
  listObsidianVaults: vi.fn(),
  syncToObsidianVault: vi.fn(),
  importFromObsidianVault: vi.fn(),
  downloadBlankSelfTestSheet: vi.fn(),
  gradeWorksheetReturn: vi.fn(),
  parseWorksheetPhoto: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const catalog = zhApp as Record<string, string>;
      let value = catalog[key] ?? (typeof opts?.defaultValue === "string" ? opts.defaultValue : key);
      if (opts) {
        for (const [k, v] of Object.entries(opts)) {
          if (k === "defaultValue") continue;
          value = value.replaceAll(`{{${k}}}`, String(v));
        }
      }
      return value;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/shared/ui/Dialog", () => ({
  Dialog: ({
    open,
    title,
    children,
  }: {
    open: boolean;
    title?: string;
    children: React.ReactNode;
  }) =>
    open ? (
      <div role="dialog" aria-label={title || "dialog"}>
        {children}
      </div>
    ) : null,
}));

vi.mock("@/shared/ui/SemanticCallout", () => ({
  SemanticCallout: ({
    children,
    "data-testid": testId,
  }: {
    children: React.ReactNode;
    "data-testid"?: string;
  }) => (
    <div data-testid={testId || "semantic-callout"} data-banner="callout">
      {children}
    </div>
  ),
}));

vi.mock("@/shared/ui/WarmSelect", () => ({
  WarmSelect: ({
    testId,
    value,
    onChange,
    options,
    ariaLabel,
  }: {
    testId?: string;
    value: string;
    onChange: (next: string) => void;
    options: Array<{ value: string; label: string }>;
    ariaLabel?: string;
  }) => (
    <select
      data-testid={testId}
      aria-label={ariaLabel}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {options.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  ),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/components/learning/practice/export/WorksheetPreview", () => ({
  WorksheetPreview: ({
    deckName,
    worksheetRows,
  }: {
    deckName: string;
    worksheetRows: Array<{ id: number; question: string }>;
  }) => (
    <div data-testid="worksheet-print-preview">
      <span>{deckName}</span>
      <span data-testid="worksheet-row-count">{worksheetRows.length}</span>
    </div>
  ),
}));

vi.mock("@/lib/desktop-picker", () => ({
  hasDesktopDirectoryPicker: () => false,
  pickDesktopDirectory: vi.fn(),
}));

vi.mock("@/lib/practice-export-api", () => ({
  fetchPracticeExportFilters: (...args: unknown[]) => mocks.fetchPracticeExportFilters(...args),
  fetchPracticeWorksheet: (...args: unknown[]) => mocks.fetchPracticeWorksheet(...args),
  downloadPracticeExport: (...args: unknown[]) => mocks.downloadPracticeExport(...args),
  pushPracticeToAnkiConnect: (...args: unknown[]) => mocks.pushPracticeToAnkiConnect(...args),
  listObsidianVaults: (...args: unknown[]) => mocks.listObsidianVaults(...args),
  syncToObsidianVault: (...args: unknown[]) => mocks.syncToObsidianVault(...args),
  importFromObsidianVault: (...args: unknown[]) => mocks.importFromObsidianVault(...args),
}));

vi.mock("@/lib/r83-batch4-api", () => ({
  downloadBlankSelfTestSheet: (...args: unknown[]) => mocks.downloadBlankSelfTestSheet(...args),
  gradeWorksheetReturn: (...args: unknown[]) => mocks.gradeWorksheetReturn(...args),
  parseWorksheetPhoto: (...args: unknown[]) => mocks.parseWorksheetPhoto(...args),
}));

function countViewportBanners(container: HTMLElement): number {
  return container.querySelectorAll('[data-banner="callout"], [role="status"], [role="alert"]').length;
}

describe("v1.3.2 Boost #5C PracticeExportModal Top-20 Frequent Mistakes A4 preset", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listObsidianVaults.mockResolvedValue({ vaults: [] });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
  });

  it("maintains 100% zh/en parity under practiceExport.* namespace", () => {
    const zhKeys = Object.keys(zhApp).filter((k) => k.startsWith("practiceExport.")).sort();
    const enKeys = Object.keys(enApp).filter((k) => k.startsWith("practiceExport.")).sort();
    expect(zhKeys.length).toBeGreaterThanOrEqual(6);
    expect(zhKeys).toEqual(enKeys);
  });

  it("disables Top-20 frequent preset upfront on empty mistake bank and keeps <= 1 banner in viewport", async () => {
    mocks.fetchPracticeExportFilters.mockResolvedValue({
      materials: [],
      kcs: [],
      mistake_count: 0,
      total_count: 0,
    });

    const { container } = render(
      <PracticeExportModal
        open={true}
        onClose={() => {}}
        subjectId="u_calc"
        moduleId="u01"
      />,
    );

    const top20Btn = screen.getByTestId("export-top20-frequent-btn") as HTMLButtonElement;
    await waitFor(() => {
      expect(top20Btn.disabled).toBe(true);
    });

    // Empty bank notice replaces scoped filter notice so total banners stays <= 1
    expect(screen.getByTestId("export-empty-bank-notice")).toBeTruthy();
    expect(countViewportBanners(container)).toBeLessThanOrEqual(1);

    fireEvent.click(top20Btn);
    expect(mocks.fetchPracticeWorksheet).not.toHaveBeenCalled();
  });

  it("disables Top-20 preset immediately when totalAvailableCount is 0", () => {
    mocks.fetchPracticeExportFilters.mockReturnValue(new Promise(() => {}));

    const { container } = render(
      <PracticeExportModal
        open={true}
        onClose={() => {}}
        totalAvailableCount={0}
      />,
    );

    const top20Btn = screen.getByTestId("export-top20-frequent-btn") as HTMLButtonElement;
    expect(top20Btn.disabled).toBe(true);
    expect(countViewportBanners(container)).toBeLessThanOrEqual(1);
  });

  it("triggers top20_frequent worksheet fetch, renders preview, prefills worksheet_id, and enforces <= 1 banner", async () => {
    mocks.fetchPracticeExportFilters.mockResolvedValue({
      materials: [{ id: "mat_calc", title: "Calculus Vol.1", count: 12 }],
      kcs: [{ tag: "u_calc.chain_rule", count: 8 }],
      mistake_count: 12,
      total_count: 15,
    });
    mocks.fetchPracticeWorksheet.mockResolvedValue({
      total: 12,
      actual_count: 12,
      requested_limit: 20,
      preset: "top20_frequent",
      worksheet_id: "lws_abcdef1234",
      items: Array.from({ length: 12 }, (_, idx) => ({
        id: idx + 101,
        question: `High-frequency mistake #${idx + 1}`,
        question_type: "short_answer",
        options: {},
        correct_answer: "42",
        explanation: "Step explanation",
        user_answer: "",
        kc_tag: "u_calc.chain_rule",
        citation: "Calculus Vol.1 · p.10",
        lapses: 5,
        is_mistake: true,
      })),
    });

    const { container } = render(
      <PracticeExportModal
        open={true}
        onClose={() => {}}
        workspaceId="ws_math"
        subjectId="u_calc"
      />,
    );

    const top20Btn = screen.getByTestId("export-top20-frequent-btn") as HTMLButtonElement;
    await waitFor(() => {
      expect(top20Btn.disabled).toBe(false);
    });
    expect(countViewportBanners(container)).toBeLessThanOrEqual(1);

    fireEvent.click(top20Btn);

    await waitFor(() => {
      expect(mocks.fetchPracticeWorksheet).toHaveBeenCalledTimes(1);
    });
    const [payload, wsId] = mocks.fetchPracticeWorksheet.mock.calls[0];
    expect(wsId).toBe("ws_math");
    expect(payload).toMatchObject({
      scope: "mistakes",
      preset: "top20_frequent",
      limit: 20,
      subject_id: "u_calc",
    });

    await waitFor(() => {
      expect(screen.getByTestId("worksheet-row-count").textContent).toBe("12");
    });

    // Status banner shows actual count & worksheet_id, and total banners stays <= 1 (replaces scope notice)
    expect(screen.getByRole("status").textContent).toContain("12");
    expect(screen.getByRole("status").textContent).toContain("lws_abcdef1234");
    expect(countViewportBanners(container)).toBeLessThanOrEqual(1);

    // Download A4 Blank Self-Test button adapts to Top-12 preset and passes preset + include_qr
    mocks.downloadBlankSelfTestSheet.mockResolvedValue({
      blob: new Blob(["<html></html>"], { type: "text/html" }),
      filename: "lucern_blank_self_test.html",
    });
    const createObjUrl = vi.fn(() => "blob:top20");
    const revokeObjUrl = vi.fn();
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: createObjUrl,
      revokeObjectURL: revokeObjUrl,
    });
    let downloadedName = "";
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        downloadedName = this.download;
      });

    const blankBtn = screen.getByTestId("export-blank-self-test-btn");
    expect(blankBtn.textContent).toContain("12");
    fireEvent.click(blankBtn);

    await waitFor(() => {
      expect(mocks.downloadBlankSelfTestSheet).toHaveBeenCalledTimes(1);
    });
    expect(mocks.downloadBlankSelfTestSheet.mock.calls[0][0]).toMatchObject({
      preset: "top20_frequent",
      scope: "mistakes",
      limit: 20,
      include_qr: true,
    });
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(downloadedName).toBe("lucern_top20_frequent_mistakes.html");

    // Changing textbook filter resets activePreset cleanly back to "default"
    fireEvent.change(screen.getByTestId("export-material-select"), {
      target: { value: "mat_calc" },
    });
    mocks.downloadBlankSelfTestSheet.mockClear();
    fireEvent.click(screen.getByTestId("export-blank-self-test-btn"));
    await waitFor(() => {
      expect(mocks.downloadBlankSelfTestSheet).toHaveBeenCalledTimes(1);
    });
    expect(mocks.downloadBlankSelfTestSheet.mock.calls[0][0]).toMatchObject({
      preset: "default",
      material_id: "mat_calc",
      include_qr: false,
    });
  });

  it("disables Top-20 preset when totalAvailableCount is positive but mistake_count resolves to 0", async () => {
    mocks.fetchPracticeExportFilters.mockResolvedValue({
      materials: [{ id: "mat_calc", title: "Calculus Vol.1", count: 10 }],
      kcs: [],
      mistake_count: 0,
      total_count: 10,
    });

    const { container } = render(
      <PracticeExportModal
        open={true}
        onClose={() => {}}
        totalAvailableCount={10}
      />,
    );

    const top20Btn = screen.getByTestId("export-top20-frequent-btn") as HTMLButtonElement;
    await waitFor(() => {
      expect(top20Btn.disabled).toBe(true);
    });
    expect(screen.getByTestId("export-empty-bank-notice")).toBeTruthy();
    expect(countViewportBanners(container)).toBeLessThanOrEqual(1);
  });
});
