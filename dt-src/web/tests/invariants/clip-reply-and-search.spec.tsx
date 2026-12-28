import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { ChatMessageList } from "@/features/chat/messages/ChatMessageList";
import { CommandPalette } from "@/components/sidebar/CommandPalette";
import SearchPage from "@/app/(utility)/search/page";
import { initI18n } from "@/i18n/init";
import { buildConversationNotebookSave } from "@/lib/conversation-notebook-save";
import { subscribePaletteCommand } from "@/lib/studio-chrome";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }), usePathname: () => "/search", useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({ useCapabilityFilter: () => null }));
vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => ({ sources: { books: [], mastery: [], reading: [], watching: [], practice: [] } }),
}));

beforeAll(async () => { await initI18n("en"); });
afterEach(cleanup);

it("clips only the clicked completed reply and retains its session and message id", () => {
  const clip = vi.fn((text: string, id: number) => buildConversationNotebookSave(
    [{ role: "assistant", content: text }],
    { source: "chat", sessionId: "s-3", sourceMessageId: id, activeCapability: null, language: "zh", fallbackTitle: "Limit" },
  ));
  render(<ChatMessageList messages={[
    { id: 1, role: "user", content: "private prompt" },
    { id: 2, parentMessageId: 1, role: "assistant", content: "Let $x$ tend to zero." },
    { id: 3, parentMessageId: 2, role: "user", content: "next prompt" },
    { id: 4, parentMessageId: 3, role: "assistant", content: "still streaming" },
  ]} isStreaming onRegenerateMessage={vi.fn()} onCopyAssistantMessage={vi.fn()}
    onSaveReply={(text, id) => clip(text, id!)} />);
  fireEvent.click(screen.getByTestId("clip-reply-btn"));
  expect(clip).toHaveBeenCalledWith("Let $x$ tend to zero.", 2);
  const saved = clip.mock.results[0].value;
  expect(saved.modalMessages).toEqual([{ role: "assistant", content: "Let $x$ tend to zero." }]);
  expect(saved.payload.metadata).toMatchObject({ session_id: "s-3", source_message_id: 2, total_message_count: 1 });
  expect(JSON.stringify(saved)).not.toContain("prompt");
});

it("marks the saved reply only while its visible text still matches", () => {
  const row = (content: string) => (
    <ChatMessageList messages={[
      { id: 1, role: "user", content: "Limit" },
      { id: 2, parentMessageId: 1, role: "assistant", content },
    ]} isStreaming={false} onRegenerateMessage={vi.fn()} onCopyAssistantMessage={vi.fn()}
      savedReplies={new Map([["m2", "Saved draft"]])} onSaveReply={vi.fn()} />
  );
  const view = render(row("Saved draft"));
  expect(screen.getByTestId("clip-reply-btn")).toHaveAccessibleName("Reply saved. Save again");
  view.rerender(row("Revised solution"));
  expect(screen.getByTestId("clip-reply-btn")).toHaveAccessibleName("Save reply to notebook");
});

it("keeps the direct search route usable after Escape and reopens with its query", () => {
  const open = vi.fn();
  const detach = subscribePaletteCommand(open);
  try {
    render(<SearchPage />);
    fireEvent.click(screen.getByRole("button"));
    expect(open).toHaveBeenCalledWith("open");
    const props = { sessions: [], allowedSurfaces: null, onNewChat: vi.fn(), onClose: vi.fn(), initialQuery: "极限" };
    const view = render(<CommandPalette open {...props} />);
    expect(screen.getByRole("combobox")).toHaveValue("极限");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "导数" } });
    view.rerender(<CommandPalette open={false} {...props} />);
    view.rerender(<CommandPalette open {...props} />);
    expect(screen.getByRole("combobox")).toHaveValue("极限");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  } finally {
    detach();
  }
});
