import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { QuickPdfDropEntry } from "@/components/chat/home/onboarding/QuickPdfDropEntry";
import ContinueLearning from "@/components/chat/home/ContinueLearning";
import { MediaReadingStage } from "@/components/reading/workspace/MediaReadingStage";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";

initI18n("zh");

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(async () => ({ ok: true, json: async () => ({ resume: null, session: null }) })),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/reading-api", () => ({
  getReadingPosition: vi.fn(async () => ({ locator: 1, source_anchor: "#t=0" })),
  saveReadingPosition: vi.fn(async () => undefined),
  rawMaterialUrl: (id: string) => `/materials/${id}/raw`,
  uploadMaterial: vi.fn(),
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    annotations: [],
    saveMark: vi.fn(),
    removeMark: vi.fn(),
  }),
}));

vi.mock("@/components/reading/workspace/VideoCourseTools", () => ({ VideoCourseTools: () => null }));
vi.mock("@/components/reading/workspace/VideoStudyResults", () => ({ VideoStudyResults: () => null }));
vi.mock("@/components/reading/workspace/VideoLearningTools", () => ({ VideoLearningTools: () => null }));
vi.mock("@/components/reading/workspace/YouTubeReadingPlayer", () => ({
  YouTubeReadingPlayer: () => <div data-testid="yt-player-stub" className="h-full w-full" />,
}));

beforeEach(() => {
  localStorage.clear();
});

afterEach(async () => {
  await act(async () => {});
  cleanup();
});

describe("Live polish round 4 regressions (ASCII math, home PDF button, unclipped zoomable video)", () => {
  it("renders bare ASCII polynomial and derivative expressions via KaTeX in InlineMathText", () => {
    const { container } = render(
      <InlineMathText
        text="【24h 无提示闭卷验收】已知 f(x) = x^3 - 3x^2 + 2，请不看提示直接计算 f'(2) 的值。"
        inlineDisplayMath
      />,
    );

    const katexHtmlNodes = container.querySelectorAll(".katex-html");
    expect(katexHtmlNodes.length).toBe(2);
    const renderedHtmlText = Array.from(katexHtmlNodes)
      .map((node) => node.textContent || "")
      .join(" | ");
    expect(renderedHtmlText).not.toContain("^");
    expect(renderedHtmlText).toContain("f(x)");
    expect(renderedHtmlText).toContain("f′(2)");
  });

  it("renders QuickPdfDropEntry button variant cleanly inside ContinueLearning actionSlot without dashed strip", () => {
    const { container } = render(
      <ContinueLearning actionSlot={<QuickPdfDropEntry surface="chat" variant="button" />} />,
    );

    const action = screen.getByTestId("quick-pdf-upload-action");
    expect(action).toBeInTheDocument();
    expect(action.className).not.toContain("border-dashed");
    expect(container.querySelector(".border-dashed")).toBeNull();
  });

  it("keeps the YouTube player container unclipped (no max-h-[min(40vh,380px)]) and supports zoom/resize controls", async () => {
    const material: ReadingLibraryMaterial = {
      material_id: "yt-1806",
      content_id: "c-1806",
      filename: "1806.mp4",
      title: "MIT 18.06 Linear Algebra",
      source_kind: "youtube",
      source_url: "https://youtu.be/Nx0IRBaXbz4?t=828",
      mime: "video/youtube",
      render_mode: "video",
      cover_url: "",
      duration_seconds: 2400,
      status: "ready",
      progress: 1,
      error_code: "",
      error_detail: "",
      created_at: 1,
      updated_at: 1,
      last_opened_at: 1,
    };

    render(
      <MediaReadingStage
        revision={1}
        onRefresh={async () => undefined}
        material={material}
        title={material.title}
        refs={[{ locator: 1, title: "0:00", source_href: "#t=0" }]}
        transcript={[{ locator: 1, title: "0:00", text: "That's the A-transpose", sourceHref: "#t=0" }]}
        transcriptUnavailable={false}
        chaptersOnly={false}
        activeLocator={1}
        onLocatorChange={vi.fn()}
      />,
    );
    await act(async () => {});

    const frame = screen.getByTestId("media-video-frame");
    expect(frame.className).toContain("aspect-video");
    expect(frame.className).not.toContain("max-h-[min(40vh,380px)]");
    expect(frame.style.maxWidth).toBe("747px");

    fireEvent.click(screen.getByTestId("media-player-zoom-in"));
    expect(frame.style.maxWidth).toBe("853px");
    expect(localStorage.getItem("dt.media.playerHeight")).toBe("480");

    fireEvent.click(screen.getByTestId("media-player-zoom-out"));
    expect(frame.style.maxWidth).toBe("747px");

    fireEvent.click(screen.getByTestId("media-player-zoom-out"));
    expect(frame.style.maxWidth).toBe("640px");

    fireEvent.click(screen.getByTestId("media-player-zoom-reset"));
    expect(frame.style.maxWidth).toBe("747px");

    const handle = screen.getByTestId("media-player-resize-handle");
    fireEvent.keyDown(handle, { key: "ArrowDown" });
    expect(frame.style.maxWidth).toBe("853px");
    await act(async () => {});
  });
});
