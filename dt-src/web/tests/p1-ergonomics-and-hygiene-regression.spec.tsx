import React, { useRef, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import {
  shouldAutoCollapseSidebarForReading,
  shouldEnforceTwoColumnReading,
  useReadingViewportCoordinator,
} from "@/components/reading/workspace/useReadingPanelLayout";
import { MathTextareaBar } from "@/components/common/math/MathTextareaAssist";
import ContextFeatureGuide from "@/components/help/ContextFeatureGuide";
import VisualizationViewer from "@/components/visualize/VisualizationViewer";
import { PageChromeProvider } from "@/components/layout/PageChrome";

initI18n("en");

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

function CoordinatorHarness({
  workspaceId = "ws-1",
  onCollapseSidebar,
}: {
  workspaceId?: string;
  onCollapseSidebar: () => void;
}) {
  const [nav, setNav] = useState(true);
  const [comp, setComp] = useState(true);

  const coord = useReadingViewportCoordinator({
    workspaceId,
    collapseSidebar: onCollapseSidebar,
    exitFocus: vi.fn(),
    setNavigatorOpen: setNav,
    setCompanionOpen: setComp,
  });

  return (
    <div>
      <output data-testid="state">{`${nav}/${comp}/${coord.closeExclusivePanelsNonce}`}</output>
      <button type="button" onClick={() => coord.handleExclusiveReaderPanelOpen("mindmap")}>
        open-mindmap
      </button>
      <button type="button" onClick={() => coord.toggleCompanion(true)}>
        open-companion
      </button>
      <button type="button" onClick={() => coord.toggleNavigator(true)}>
        open-nav
      </button>
    </div>
  );
}

function MathKeyHarness() {
  const ref = useRef<HTMLTextAreaElement | null>(null);
  const [val, setVal] = useState("");
  return (
    <div>
      <textarea
        ref={ref}
        aria-label="Math input"
        value={val}
        onChange={(e) => setVal(e.target.value)}
      />
      <MathTextareaBar textareaRef={ref} value={val} onChange={setVal} />
    </div>
  );
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("P1 Reading Viewport Protection, Shortcuts, Electron Launch & Hygiene", () => {
  it("auto-collapses global sidebar once per desktop workspace, enforces 3-way right-rail exclusion at 1512px, and keeps 2-column <= 1440px", () => {
    expect(shouldAutoCollapseSidebarForReading(767)).toBe(false);
    expect(shouldAutoCollapseSidebarForReading(768)).toBe(true);
    expect(shouldAutoCollapseSidebarForReading(1280)).toBe(true);
    expect(shouldAutoCollapseSidebarForReading(1440)).toBe(true);
    expect(shouldAutoCollapseSidebarForReading(1512)).toBe(true);
    expect(shouldAutoCollapseSidebarForReading(1600)).toBe(true);
    expect(shouldAutoCollapseSidebarForReading(1920)).toBe(true);
    expect(shouldEnforceTwoColumnReading(1440)).toBe(true);
    expect(shouldEnforceTwoColumnReading(1512)).toBe(false);

    // 1512px MacBook Pro 14": auto-collapses global sidebar and keeps Mindmap + Companion mutually exclusive
    mockViewportWidth(1512);
    const collapseSidebar = vi.fn();
    render(<CoordinatorHarness onCollapseSidebar={collapseSidebar} />);
    expect(collapseSidebar).toHaveBeenCalledTimes(1);

    // Opening mindmap closes Navigator and Companion at 1512px
    fireEvent.click(screen.getByText("open-mindmap"));
    expect(screen.getByTestId("state")).toHaveTextContent("false/false/0");

    // Opening Companion increments closeExclusivePanelsNonce
    fireEvent.click(screen.getByText("open-companion"));
    expect(screen.getByTestId("state")).toHaveTextContent("false/true/1");
    cleanup();

    // 1440px laptop: opening Navigator closes Companion for 2-column budget
    mockViewportWidth(1440);
    render(<CoordinatorHarness onCollapseSidebar={vi.fn()} />);
    fireEvent.click(screen.getByText("open-nav"));
    expect(screen.getByTestId("state")).toHaveTextContent("true/false/1");
    fireEvent.click(screen.getByText("open-companion"));
    expect(screen.getByTestId("state")).toHaveTextContent("false/true/2");
    cleanup();

    // The P25 desktop rail also applies on wide screens, once per workspace.
    mockViewportWidth(1920);
    const wideCollapse = vi.fn();
    const { rerender } = render(<CoordinatorHarness onCollapseSidebar={wideCollapse} />);
    expect(wideCollapse).toHaveBeenCalledTimes(1);
    rerender(<CoordinatorHarness onCollapseSidebar={() => wideCollapse()} />);
    expect(wideCollapse).toHaveBeenCalledTimes(1);
    rerender(<CoordinatorHarness workspaceId="ws-2" onCollapseSidebar={wideCollapse} />);
    expect(wideCollapse).toHaveBeenCalledTimes(2);
    cleanup();

    mockViewportWidth(767);
    const narrowCollapse = vi.fn();
    render(<CoordinatorHarness onCollapseSidebar={narrowCollapse} />);
    expect(narrowCollapse).not.toHaveBeenCalled();
  });

  it("preserves macOS Cmd+M Minimize Window while opening Math palette via Ctrl+M and Cmd+Shift+M", () => {
    render(<MathKeyHarness />);
    const textarea = screen.getByLabelText("Math input");

    // Raw Cmd+M must NOT open the palette
    fireEvent.keyDown(textarea, { key: "m", metaKey: true, shiftKey: false, ctrlKey: false });
    expect(screen.queryByRole("dialog", { name: "STEM formula and symbol palette" })).toBeNull();

    // Ctrl+M opens the palette
    fireEvent.keyDown(textarea, { key: "m", ctrlKey: true, metaKey: false, shiftKey: false });
    expect(screen.getByRole("dialog", { name: "STEM formula and symbol palette" })).toBeInTheDocument();

    // Cmd+Shift+M toggles it back closed
    fireEvent.keyDown(textarea, { key: "m", metaKey: true, shiftKey: true, ctrlKey: false });
    expect(screen.queryByRole("dialog", { name: "STEM formula and symbol palette" })).toBeNull();
  });

  it("omits dead /kanban Add-to-board button in ContextFeatureGuide and hides git branch jargon in VisualizationViewer", () => {
    render(
      <PageChromeProvider>
        <ContextFeatureGuide path="/learning/practice" />
      </PageChromeProvider>,
    );
    expect(screen.queryByText(/Add to board|加入看板/i)).toBeNull();
    expect(screen.getByRole("button", { name: "How to use this page" })).toBeInTheDocument();
    cleanup();

    render(
      <VisualizationViewer
        result={
          {
            render_type: "manim_video",
            manim: {},
          } as never
        }
      />,
    );
    expect(screen.queryByText(/side\/media-generators/i)).toBeNull();
    expect(screen.getByText(/Video animation playback is not enabled/i)).toBeInTheDocument();
  });
});
