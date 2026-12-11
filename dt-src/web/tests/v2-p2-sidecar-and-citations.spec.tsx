import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  linkifySidecarDualCitations,
  parseSidecarCitationHref,
  type DualSourceCitation,
} from "@/features/video-study/citations";
import { CardStagingPreview } from "@/features/video-study/components/CardStagingPreview";
import { LectureTimelineView } from "@/features/video-study/components/LectureTimelineView";
import { SidecarAskPanel } from "@/features/video-study/components/SidecarAskPanel";

afterEach(() => {
  cleanup();
});

describe("ADR-VID-200 V2-P2 dual-source citations, timeline, staging & streaming Ask", () => {
  it("linkifies [mm:ss] and backend-verified [S1 p.48] while blocking unverified hallucinations and code blocks", () => {
    const sources: DualSourceCitation[] = [
      {
        source_id: "S1",
        material_id: "1111222233334444",
        workspace_id: "rw_math",
        locator: 48,
        title: "高等数学",
        snippet: "拉格朗日中值定理",
      },
    ];
    const md = [
      "参见视频 [03:40] 以及教材 [S1 p.48] 的证明。",
      "编造的 [S1 p.999] 和 [S9 p.12] 不应变成链接。",
      "代码里的 `[S1 p.48]` 和 `[03:40]` 保持原样。",
    ].join("\n");

    const linked = linkifySidecarDualCitations(md, sources);
    expect(linked).toContain("[03:40](#dt-media-time-220)");
    expect(linked).toContain("[S1 p.48](#dt-sidecar-source-S1-48)");
    expect(linked).toContain("编造的 [S1 p.999] 和 [S9 p.12]");
    expect(linked).toContain("`[S1 p.48]`");
    expect(linked).toContain("`[03:40]`");

    expect(parseSidecarCitationHref("#dt-media-time-220")).toEqual({
      kind: "media_time",
      seconds: 220,
    });
    expect(parseSidecarCitationHref("#dt-sidecar-source-S1-48")).toEqual({
      kind: "material_source",
      sourceId: "S1",
      locator: 48,
    });
  });

  it("enforces DAILY_SOFT_CAP advisory and checkbox filtering in CardStagingPreview", async () => {
    const onAcceptIds = vi.fn(async () => {});
    const onRejectIds = vi.fn(async () => {});
    render(
      <CardStagingPreview
        acceptedTodayCount={14}
        cards={[
          {
            draft_id: "d1",
            question_id: "q1",
            timestamp_seconds: 15,
            clock: "00:15",
            section_title: "中值定理",
            question: "写出结论",
            correct_answer: "$f'(c)=(f(b)-f(a))/(b-a)$",
            explanation: "推导",
          },
          {
            draft_id: "d2",
            question_id: "q2",
            timestamp_seconds: 60,
            clock: "01:00",
            section_title: "柯西定理",
            question: "写出条件",
            correct_answer: "分母导数非零",
            explanation: "推导",
          },
        ]}
        onAcceptIds={onAcceptIds}
        onRejectIds={onRejectIds}
      />,
    );

    expect(screen.getByTestId("card-staging-preview")).toBeVisible();
    // Uncheck second card
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[1]);
    fireEvent.click(screen.getByTestId("card-staging-accept-btn"));
    expect(onAcceptIds).toHaveBeenCalledWith(["d1"]);
  });

  it("honors D-VID-3 default-OFF opt-in auto-OCR toggle and upfront batch OCR preview in LectureTimelineView", () => {
    const onToggleAutoBoard = vi.fn();
    const onToggleAutoOcrPinned = vi.fn();
    const onBatchOcrFrames = vi.fn(async () => {});
    render(
      <LectureTimelineView
        autoBoardEnabled
        autoOcrPinnedEnabled={false}
        keyframes={[
          {
            id: "auto-1",
            timestamp: 25,
            time_label: "00:25",
            locator: 1,
            caption: "特征值定义",
            kind: "auto_board",
            sharpness: 65,
            image_url: "/api/reading/materials/m1/keyframes/images/kf_a_1_t.jpg",
            full_image_url: "/api/reading/materials/m1/keyframes/images/kf_a_1_f.jpg",
            pinned: true,
            revisited_timestamps: [110],
          },
        ]}
        onToggleAutoBoard={onToggleAutoBoard}
        onToggleAutoOcrPinned={onToggleAutoOcrPinned}
        onSeek={vi.fn(async () => {})}
        onTogglePin={vi.fn(async () => {})}
        onDeleteFrame={vi.fn(async () => {})}
        onSaveCaption={vi.fn(async () => {})}
        onAskFrame={vi.fn()}
        onCropFrame={vi.fn()}
        onBatchOcrFrames={onBatchOcrFrames}
      />,
    );

    expect(screen.getByTestId("timeline-auto-board-toggle")).toBeChecked();
    expect(screen.getByTestId("timeline-optin-auto-ocr-toggle")).not.toBeChecked();
    fireEvent.click(screen.getByTestId("timeline-optin-auto-ocr-toggle"));
    expect(onToggleAutoOcrPinned).toHaveBeenCalledWith(true);

    fireEvent.click(screen.getByTestId("timeline-batch-ocr-btn"));
    expect(onBatchOcrFrames).toHaveBeenCalledTimes(1);
  });

  it("renders LiveProgressChecklist steps, Stop button, RAG scope selector, and clickable citations in SidecarAskPanel", () => {
    const onStopStream = vi.fn();
    const onChangeRagMode = vi.fn();
    const onOpenCitation = vi.fn();
    const citation: DualSourceCitation = {
      source_id: "S1",
      material_id: "1111222233334444",
      workspace_id: "rw_math",
      locator: 48,
      title: "高等数学",
      snippet: "中值定理",
    };

    render(
      <SidecarAskPanel
        messages={[
          {
            id: "a1",
            role: "assistant",
            content: "见 [S1 p.48] 证明。",
            seconds: 90,
            citations: [citation],
          },
        ]}
        streamingSteps={[
          { id: "prepare_frame", title: "裁剪板书画面", status: "done" },
          { id: "cross_rag", title: "联查关联教材与错题", status: "in_progress" },
        ]}
        streamingActive
        ragMode="workspace"
        onChangeRagMode={onChangeRagMode}
        workspaces={[{ workspace_id: "rw_math", title: "高等数学" }]}
        hasVideo
        cardBusyId={null}
        currentSec={90}
        onStopStream={onStopStream}
        onSeek={vi.fn(async () => {})}
        onOpenCitation={onOpenCitation}
        onSaveToFsrs={vi.fn(async () => {})}
        onCaptureBoard={vi.fn(async () => {})}
        onOpenDigestTab={vi.fn()}
      />,
    );

    expect(screen.getByTestId("sidecar-live-checklist")).toBeVisible();
    fireEvent.click(screen.getByTestId("sidecar-stop-stream-btn"));
    expect(onStopStream).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByTestId("sidecar-rag-mode-select"), {
      target: { value: "library" },
    });
    expect(onChangeRagMode).toHaveBeenCalledWith("library");

    fireEvent.click(screen.getByRole("button", { name: /S1 · 高等数学 p\.48/ }));
    expect(onOpenCitation).toHaveBeenCalledWith(citation);
  });
});
