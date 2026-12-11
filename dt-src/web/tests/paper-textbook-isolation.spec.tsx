import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { AppShellProvider } from "@/context/AppShellContext";

initI18n("en");

const legacyPaperMaterial = {
  material_id: "paper-iso-1",
  title: "Attention Is All You Need",
  filename: "attention.pdf",
  unit: "page",
  unit_count: 15,
  render_mode: "pdf",
  content_format: "pdf",
  source_type: "pdf",
  has_raw_view: true,
  material_kind: "paper" as const,
  revision: 1,
  unit_refs: [],
  outline: [],
};

const textbookMaterial = {
  material_id: "textbook-iso-424",
  title: "概率论与数理统计(浙大四版)",
  filename: "概率论与数理统计(浙大四版).pdf",
  unit: "page",
  unit_count: 424,
  render_mode: "pdf",
  content_format: "pdf",
  source_type: "pdf",
  has_raw_view: true,
  material_kind: "general" as const,
  revision: 1,
  unit_refs: [],
  outline: [],
};

const readingState = {
  material: textbookMaterial as typeof textbookMaterial | typeof legacyPaperMaterial,
  annotations: [] as never[],
  loading: false,
  error: "",
  openMaterial: vi.fn(async () => undefined),
  closeMaterial: vi.fn(),
  saveMark: vi.fn(),
  removeMark: vi.fn(),
  mergeMark: vi.fn(),
  dismissError: vi.fn(),
  setError: vi.fn(),
  reportViewport: vi.fn(),
};

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => readingState,
}));

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    effectiveUiPreset: "exam_prep",
  }),
}));

vi.mock("@/components/reading/PdfDocumentView", () => ({
  PdfDocumentView: () => <div data-testid="mock-pdf-view" />,
}));

vi.mock("@/components/help/FeatureSpotlight", () => ({
  FeatureSpotlight: () => null,
}));

vi.mock("@/components/reading/ReadingExtensionBar", () => ({
  ReadingExtensionBar: () => null,
}));

vi.mock("@/components/reading/workspace/ReadAloudButton", () => ({
  PageToolButtons: () => null,
  ReadAloudButton: () => null,
  useMobilePageToolMenu: () => [],
}));

vi.mock("@/lib/reading-api", () => ({
  fetchExport: vi.fn(),
  getMaterial: vi.fn(),
  getReadingPosition: vi.fn(async () => ({ locator: 1 })),
  saveReadingPosition: vi.fn(async () => undefined),
}));

const { ReaderPane } = await import("@/components/reading/ReaderPane");

function IsolationHarness() {
  const [, setTick] = useState(0);
  return (
    <>
      <button
        type="button"
        data-testid="switch-to-legacy-paper"
        onClick={() => {
          readingState.material = legacyPaperMaterial;
          setTick((n) => n + 1);
        }}
      />
      <button
        type="button"
        data-testid="switch-to-textbook"
        onClick={() => {
          readingState.material = textbookMaterial;
          setTick((n) => n + 1);
        }}
      />
      <ReaderPane onClose={vi.fn()} />
    </>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  readingState.material = textbookMaterial;
});

afterEach(() => {
  cleanup();
});

describe("General Reader Purification & Bilingual UI Removal", () => {
  it("never mounts PaperWorkbenchDrawer, paper track toggles, or bilingual translation toggle even on legacy material_kind='paper'", async () => {
    render(
      <AppShellProvider>
        <IsolationHarness />
      </AppShellProvider>,
    );

    expect(screen.queryByTestId("reader-paper-workbench-btn")).toBeNull();
    expect(screen.queryByTestId("reader-bilingual-toggle")).toBeNull();

    fireEvent.click(screen.getByTestId("switch-to-legacy-paper"));
    expect(screen.queryByTestId("reader-paper-workbench-btn")).toBeNull();
    expect(screen.queryByTestId("reader-bilingual-toggle")).toBeNull();

    // More menu does not expose retired paper track switch
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.queryByText(/Switch to Research Paper/i)).toBeNull();
  });
});
