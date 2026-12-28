import { requestedReadingUnit } from "@/lib/learning-routes";
import { toCitations } from "@/lib/citation-sources";
import fs from "node:fs";
import path from "node:path";
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CitationPeekDrawer, {
  buildSourcePageUrl,
} from "@/components/chat/home/CitationPeekDrawer";
import { PracticeExportModal } from "@/components/learning/practice/PracticeExportModal";
import { ReadingConceptMapModal } from "@/components/reading/ReadingConceptMapModal";
import { initI18n } from "@/i18n/init";

initI18n("zh");

const mockGetConceptMap = vi.fn();
const mockGenerateAudioBrief = vi.fn();
const mockGradeWorksheetReturn = vi.fn();
const mockConvertAnnotationToCard = vi.fn();

vi.mock("@/lib/reading-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/reading-api")>();
  return {
    ...actual,
    getMaterialConceptMap: (...args: unknown[]) => mockGetConceptMap(...args),
  };
});

vi.mock("@/lib/r83-batch4-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/r83-batch4-api")>();
  return {
    ...actual,
    generateAudioBrief: (...args: unknown[]) => mockGenerateAudioBrief(...args),
    gradeWorksheetReturn: (...args: unknown[]) => mockGradeWorksheetReturn(...args),
  };
});

vi.mock("@/lib/practice-export-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/practice-export-api")>();
  return {
    ...actual,
    fetchPracticeExportFilters: vi.fn().mockResolvedValue({ materials: [], kcs: [] }),
    listObsidianVaults: vi.fn().mockResolvedValue({ vaults: [] }),
  };
});

vi.mock("@/lib/closed-loop-api", async (orig) => {
  const actual = await orig<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    convertAnnotationToCard: (...args: unknown[]) => mockConvertAnnotationToCard(...args),
  };
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Phase 2A Synergies & R4 Brand Purity (SYN-01, SYN-03, R4-MED-02)", () => {
  it("R4-MED-02: StudyPackPanel uses the current product name", () => {
    const webRoot = process.cwd();
    for (const rel of [
      "components/space/StudyPackPanel.tsx",
    ]) {
      const src = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(src).not.toMatch(/\bTARN\b/);
    }
  });

  it("SYN-01: ReadingConceptMapModal supports Exam-Day Risk Lens projection and launches cram-only 3-Min Audio", async () => {
    mockGetConceptMap
      .mockResolvedValueOnce({
        material_id: "mat_calc",
        title: "Calculus",
        unit: "page",
        unit_count: 10,
        mode: "outline",
        has_ai_cache: false,
        exam_date: null,
        exam_days_left: null,
        exam_risk_summary: null,
        heatmap_summary: {
          critical_nodes: 0,
          warning_nodes: 0,
          mastered_nodes: 1,
          unreviewed_nodes: 0,
          occlusion_alert_nodes: 0,
        },
        nodes: [
          {
            id: "n_1",
            label: "Chain Rule",
            locator: 1,
            level: 1,
            parent_id: "root",
            annotation_count: 1,
            mistake_count: 1,
            avg_retrievability: 0.94,
            exam_retrievability: null,
            heat_tier: "mastered",
            summary: "",
            kc_tags: ["Chain Rule"],
          },
        ],
        edges: [],
        generated_at: Date.now(),
      })
      .mockResolvedValueOnce({
        material_id: "mat_calc",
        title: "Calculus",
        unit: "page",
        unit_count: 10,
        mode: "outline",
        has_ai_cache: false,
        exam_date: "2026-12-20",
        exam_days_left: 26,
        exam_risk_summary: {
          threshold: 0.78,
          high_risk_nodes: 1,
          warning_nodes: 0,
          safe_nodes: 0,
          at_risk_entry_count: 1,
          at_risk_entry_ids: [101],
        },
        heatmap_summary: {
          critical_nodes: 1,
          warning_nodes: 0,
          mastered_nodes: 0,
          unreviewed_nodes: 0,
          occlusion_alert_nodes: 0,
        },
        nodes: [
          {
            id: "n_1",
            label: "Chain Rule",
            locator: 1,
            level: 1,
            parent_id: "root",
            annotation_count: 1,
            mistake_count: 1,
            avg_retrievability: 0.94,
            exam_retrievability: 0.61,
            at_risk_entry_ids: [101],
            heat_tier: "critical",
            summary: "",
            kc_tags: ["Chain Rule"],
          },
        ],
        edges: [],
        generated_at: Date.now(),
      });

    mockGenerateAudioBrief.mockResolvedValueOnce({
      brief_id: "0123456789abcdef01234567",
      title: "考前 3 分钟高危冲刺音频（2026-12-20）",
      mode: "daily_mistakes",
      language: "zh",
      item_count: 1,
      cram_only: true,
      exam_date: "2026-12-20",
      segments: [
        { id: "q_1", kind: "prompt", entry_id: 101, text: "第 1 题：链式法则", pause_seconds: 3.5 },
        { id: "a_1", kind: "reveal", entry_id: 101, text: "答案：f'(g(x))g'(x)", pause_seconds: 1.2 },
      ],
      estimated_seconds: 40,
      audio_available: false,
      audio_url: "",
      voice_tier: "browser_web_speech",
      cached: false,
      fallback_reason: "",
    });

    render(
      <ReadingConceptMapModal
        open
        materialId="mat_calc"
        materialTitle="Calculus"
        currentLocator={1}
        onJumpToLocator={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("concept-node-n_1")).toHaveAttribute("data-heat-tier", "mastered");
    });

    fireEvent.change(screen.getByTestId("concept-map-exam-date-input"), {
      target: { value: "2026-12-20" },
    });

    await waitFor(() => {
      expect(screen.getByTestId("concept-node-n_1")).toHaveAttribute("data-heat-tier", "critical");
      expect(screen.getByTestId("concept-map-exam-summary")).toBeInTheDocument();
      expect(screen.getByTestId("concept-node-exam-ret-n_1")).toHaveTextContent("61%");
    });

    fireEvent.click(screen.getByTestId("concept-map-cram-audio-btn"));

    await waitFor(() => {
      expect(mockGenerateAudioBrief).toHaveBeenCalledWith(
        expect.objectContaining({
          mode: "daily_mistakes",
          material_id: "mat_calc",
          entry_ids: [101],
          exam_date: "2026-12-20",
          cram_only: true,
        }),
      );
      expect(screen.getByTestId("active-pause-audio-modal")).toBeInTheDocument();
    });
    // Cram-only mode must NOT expose FSRS mutation buttons
    expect(screen.queryByTestId("audio-fsrs-rate-good-101")).not.toBeInTheDocument();
  });

  it("SYN-03: CitationPeekDrawer resolves Reading materialId page-image URL and stages FSRS cards in 1 click", async () => {
    const readingCite = {
      key: "chat-cite:mat_strang:34",
      materialId: "mat_strang",
      page: 34,
      readerPage: 34,
      printedPage: null,
      hasPrintedPage: false,
      title: "Strang Calculus",
      excerpt: "The derivative of sin(x) is cos(x).",
      quote: "The derivative of sin(x) is cos(x).",
      locatorOnly: false,
      kbName: "",
      documentKey: "",
      digest: "",
    };
    expect(buildSourcePageUrl(readingCite, 34)).toBe(
      "/api/reading/materials/mat_strang/page-image/34",
    );

    mockConvertAnnotationToCard.mockResolvedValueOnce({ ok: true });

    render(
      <CitationPeekDrawer
        request={{
          citation: readingCite,
          openInReader: vi.fn().mockResolvedValue(undefined),
        }}
        onClose={vi.fn()}
      />,
    );

    const stageBtn = screen.getByTestId("citation-peek-stage-card");
    fireEvent.click(stageBtn);

    await waitFor(() => {
      expect(mockConvertAnnotationToCard).toHaveBeenCalledWith(
        expect.objectContaining({
          material_id: "mat_strang",
          material_title: "Strang Calculus",
          locator: 34,
          source_kind: "reading",
        }),
      );
      expect(screen.getByTestId("citation-peek-staged-badge")).toBeInTheDocument();
    });
  });

  it("R5-MED-01 & R5-LOW-02: Chat citation jump targets canonical Reading workspace ?unit= and ExportModal submits A4 return grading", async () => {
    const webRoot = process.cwd();
    const chatSrc = fs.readFileSync(
      path.join(webRoot, "features/chat/components/ChatWorkspace.tsx"),
      "utf8",
    );
    expect(chatSrc).toContain("readingCollectionRoute");
    expect(chatSrc).toContain("writeReaderTarget");
    expect(chatSrc).not.toContain("`/reading?material=");

    const readerSrc = fs.readFileSync(
      path.join(webRoot, "components/reading/workspace/ReadingWorkspace.tsx"),
      "utf8",
    );
    expect(readerSrc).toMatch(/requestedReadingUnit\(sp\)/);
    expect(requestedReadingUnit(new URLSearchParams("unit=17&page=3"))).toBe("17");
    expect(requestedReadingUnit(new URLSearchParams("page=3"))).toBe("3");
    expect(requestedReadingUnit(new URLSearchParams("locator=340"))).toBe("340");

    mockGradeWorksheetReturn.mockResolvedValueOnce({
      worksheet_id: "lws_demo01",
      total: 1,
      graded_count: 1,
      replayed_count: 0,
      correct_count: 1,
      items: [{ entry_id: 42, request_id: "lws:lws_demo01:42", status: "graded", correct: true, idempotent_replay: false }],
    });

    render(<PracticeExportModal open onClose={vi.fn()} />);

    fireEvent.click(screen.getByTestId("worksheet-return-toggle-btn"));
    fireEvent.change(screen.getByTestId("worksheet-return-id-input"), {
      target: { value: "lws_demo01" },
    });
    fireEvent.change(screen.getByTestId("worksheet-return-answers-input"), {
      target: { value: "[#Q1] 42: 3*cos(3*x)" },
    });
    fireEvent.click(screen.getByTestId("worksheet-return-submit-btn"));

    await waitFor(() => {
      expect(mockGradeWorksheetReturn).toHaveBeenCalledWith(
        expect.objectContaining({
          worksheet_id: "lws_demo01",
          items: [{ entry_id: 42, transcribed_answer: "3*cos(3*x)" }],
        }),
      );
      expect(screen.getByTestId("worksheet-return-result")).toBeInTheDocument();
    });
  });
});

it("B-04 renders section evidence without image, page controls or reader navigation", async () => {
  const fetchSpy = vi.spyOn(globalThis, "fetch");
  try {
    const [citation] = toCitations([{ type: "sources", metadata: { sources: [{
      kb_name: "course", document_key: "p90.pdf", revision: 2, locator: 8,
      locator_kind: "section", page_label: "20", physical_page: null,
      evidence_text: "This paragraph is not a physical page.",
    }] } }]);
    expect(buildSourcePageUrl(citation, 8)).toBeNull();
    render(<CitationPeekDrawer request={{ citation, openInReader: vi.fn() }} onClose={vi.fn()} />);
    expect(await screen.findByTestId("citation-section-evidence")).toHaveTextContent(citation.quote);
    expect(screen.getByTestId("citation-peek-page-label")).toHaveTextContent("8");
    expect(screen.queryByTestId("citation-peek-next")).toBeNull();
    expect(screen.queryByTestId("citation-peek-open-reader")).toBeNull();
    expect(fetchSpy).not.toHaveBeenCalled();
  } finally { fetchSpy.mockRestore(); }
});
