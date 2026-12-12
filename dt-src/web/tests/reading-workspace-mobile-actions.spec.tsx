import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReadingActionsContext, type ReadingActionEntry, type ReadingActionsValue } from "@/components/reading/reading-actions-context";
import { ReadingWorkspaceActions, type ReadingWorkspaceActionsProps } from "@/components/reading/workspace/ReadingWorkspaceActions";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
const readAloud = { key: "read_aloud:read", label: "Read aloud", needsSelection: false } as ReadingActionEntry;
let shared: ReadingActionsValue;
let props: ReadingWorkspaceActionsProps;

beforeEach(() => {
  shared = { ageMode: "default", actions: [readAloud], cards: [], speaking: false, busyKey: "", run: vi.fn(async () => undefined), stopSpeaking: vi.fn(), dismiss: vi.fn() };
  props = { notice: "", materialReady: true, streaming: false, onQuiz: vi.fn(), learning: false, onToggleLearning: vi.fn(), menuSections: {}, collectionMenu: [], onNewConversation: vi.fn(), canStartConversation: true, companionOpen: false, onToggleCompanion: vi.fn(), isDesktopWide: false, companionFocus: false, onToggleCompanionFocus: vi.fn() };
});

function view() {
  return <ReadingActionsContext.Provider value={shared}><ReadingWorkspaceActions {...props} /></ReadingActionsContext.Provider>;
}

function openMenu() {
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  return within(screen.getByRole("menu", { name: "More" }));
}

describe("reading workspace page actions below md", () => {
  it("P1-09 uses the same keyboard presets once on a docked desktop", () => {
    props.showLayoutStrip = true;
    props.onApplyLayoutPreset = vi.fn();
    render(view());
    const reading = screen.getByRole("radio", { name: "Reading layout" });
    fireEvent.keyDown(reading, { key: "ArrowRight" });
    expect(screen.getByRole("radio", { name: "Reading and discussion" })).toHaveFocus();
    expect(props.onApplyLayoutPreset).toHaveBeenCalledWith("discussion");
    expect(openMenu().queryByRole("button", { name: "Reading layout" })).toBeNull();
  });

  it.each([
    ["Reading layout", "reading"],
    ["Reading and discussion", "discussion"],
    ["Focus on document", "focus"],
  ])("exposes the %s preset without adding more mobile header buttons", (label, preset) => {
    props.onApplyLayoutPreset = vi.fn();
    render(view());
    expect(screen.queryByRole("button", { name: label })).not.toBeInTheDocument();
    fireEvent.click(openMenu().getByRole("button", { name: label }));
    expect(props.onApplyLayoutPreset).toHaveBeenCalledWith(preset);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("offers runnable read-aloud and quiz actions in the menu when header controls are hidden", () => {
    const { container } = render(view());
    const headerRead = screen.getByRole("button", { name: "Read this page aloud" });
    expect(headerRead.closest('[data-desktop-page-tools]')).toHaveClass("hidden", "md:contents");
    const menu = openMenu();
    const mobileRead = menu.getByRole("button", { name: "Read this page aloud" });
    expect(mobileRead).toHaveClass("md:hidden");
    fireEvent.click(mobileRead);
    expect(shared.run).toHaveBeenCalledWith(readAloud);
    fireEvent.click(openMenu().getByRole("button", { name: "Quiz me on this page" }));
    expect(props.onQuiz).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[data-desktop-page-tools]')).toBeInTheDocument();
  });

  it("keeps stop-reading available while loading but disables a new quiz", () => {
    shared.speaking = true;
    shared.busyKey = "read_aloud:read";
    props.materialReady = false;
    render(view());
    const menu = openMenu();
    const stop = menu.getByRole("button", { name: "Stop reading aloud" });
    expect(stop).toBeEnabled();
    expect(menu.getByRole("button", { name: "Quiz me on this page" })).toBeDisabled();
    fireEvent.click(stop);
    expect(shared.stopSpeaking).toHaveBeenCalledTimes(1);
    expect(shared.run).not.toHaveBeenCalled();
  });

  it("does not duplicate the younger learner toolbar in the mobile menu", () => {
    shared.ageMode = "early";
    render(view());
    const menu = openMenu();
    expect(menu.queryByRole("button", { name: "Read this page aloud" })).not.toBeInTheDocument();
    expect(menu.queryByRole("button", { name: "Quiz me on this page" })).not.toBeInTheDocument();
  });
});
