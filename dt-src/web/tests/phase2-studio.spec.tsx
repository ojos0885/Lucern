import React, { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";
import { ChatConversationPane } from "@/features/chat/components/ChatConversationPane";
import { ReadingWorkspaceActions } from "@/components/reading/workspace/ReadingWorkspaceActions";
import { AnnotationLayer } from "@/components/reading/AnnotationLayer";

vi.mock("@/components/chat/home/ContinueLearning", () => ({
  default: () => <div data-testid="continue-learning-stub" />,
}));

vi.mock("@/components/chat/home/TurnNavigator", () => ({
  TurnNavigator: () => null,
}));

vi.mock("@/features/chat/components/SelectionActions", () => ({
  default: () => null,
}));

vi.mock("@/components/reading/workspace/ReadAloudButton", () => ({
  PageToolButtons: () => null,
  ReadAloudButton: () => null,
  useMobilePageToolMenu: () => [],
}));

vi.mock("@/components/reading/workspace/WorkspaceMenu", () => ({
  WorkspaceMenu: () => null,
}));

initI18n("en");

afterEach(() => {
  cleanup();
});

describe("Phase 2 Studio Components", () => {
  it("keeps ChatWelcomeStage focused on ContinueLearning without redundant launchpad banner", () => {
    const { container } = render(<ChatWelcomeStage />);

    expect(screen.getByTestId("continue-learning-stub")).toBeInTheDocument();
    expect(container.querySelector("[data-chat-launchpad='true']")).toBeNull();
  });

  it("renders ChatConversationPane follow-latest pill during streaming when scrolled away (F2-3)", () => {
    const onJumpToBottom = vi.fn();
    const containerRef = createRef<HTMLDivElement>();
    const endRef = createRef<HTMLDivElement>();

    render(
      <ChatConversationPane
        messagesContainerRef={containerRef}
        messagesEndRef={endRef}
        hasMessages
        isStreaming
        isScrolledAway
        returnToQuestionId={null}
        onScroll={vi.fn()}
        onClick={vi.fn()}
        onCopy={vi.fn()}
        onMouseUp={vi.fn()}
        onKeyUp={vi.fn()}
        selectedPassage={null}
        agents={[]}
        onAddPassageToChat={vi.fn()}
        onAskPassage={vi.fn()}
        onDismissPassage={vi.fn()}
        chatOutline={[]}
        onJumpToTurn={vi.fn()}
        onJumpToBottom={onJumpToBottom}
      >
        <div data-testid="chat-messages-stub" />
      </ChatConversationPane>,
    );

    const pill = screen.getByRole("button", { name: /Jump to latest/ });
    expect(pill).toHaveAttribute("data-follow-pill", "true");
    fireEvent.click(pill);
    expect(onJumpToBottom).toHaveBeenCalledTimes(1);
  });

  it("renders 3-state Reading preset segmented strip preserving callback dispatch (F2-4)", () => {
    const onApplyLayoutPreset = vi.fn();
    render(
      <ReadingWorkspaceActions
        notice=""
        materialReady
        streaming={false}
        onQuiz={vi.fn()}
        learning={false}
        onToggleLearning={vi.fn()}
        menuSections={{ material: [], collection: [], view: [] } as never}
        collectionMenu={[]}
        onNewConversation={vi.fn()}
        canStartConversation
        companionOpen
        onToggleCompanion={vi.fn()}
        isDesktopWide
        showLayoutStrip
        companionFocus={false}
        onToggleCompanionFocus={vi.fn()}
        activePreset="discussion"
        onApplyLayoutPreset={onApplyLayoutPreset}
      />,
    );

    expect(screen.getByRole("radio", { name: "Reading and discussion" })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByRole("radio", { name: "Focus on document" }));
    expect(onApplyLayoutPreset).toHaveBeenCalledWith("focus");
  });

  it("switches annotation blend mode to mix-blend-screen in night theme and applies resonance (F2-5, F2-6)", () => {
    const { container } = render(
      <AnnotationLayer
        annotations={[
          {
            annotation_id: "a1",
            locator: 3,
            material_revision: 1,
            kind: "highlight",
            color: "yellow",
            quote: "Eigenvalue",
            note: "",
            rects: [[0.1, 0.2, 0.4, 0.25]],
            source_anchor: "",
            selectors: [],
            author: "user",
            created_at: 1,
            updated_at: 1,
          },
        ]}
        flashRects={[[0.2, 0.3, 0.6, 0.35]]}
        readerTheme="night"
        resonant
      />,
    );

    const highlightSpan = container.querySelector("span.mix-blend-screen");
    expect(highlightSpan).toBeInTheDocument();
    const resonantFlash = container.querySelector("[data-dt-resonance='true']");
    expect(resonantFlash).toHaveClass("dt-reader-flash");
    expect(resonantFlash).not.toHaveClass("dt-citation-resonance");
  });
});
