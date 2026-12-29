import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { initI18n } from "@/i18n/init";
import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";

initI18n("en");

const captured = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  props: null as {
    hideTextbookEntry?: boolean;
    openTextbookRef?: { current: (() => void) | null };
    onSubmit?: (submission: { content: string; config?: Record<string, unknown> }) => void;
    resourceCatalog?: ComposerResourceCatalog;
    resourceSelection?: ResourceSelection;
    onResourceSelectionChange?: (selection: ResourceSelection) => void;
  } | null,
  setResourceSelection: vi.fn(),
  catalog: {
    skills: [{ id: "skill-1", name: "Tutor" }],
    mcp: [{ id: "mcp-1", name: "Search" }],
  },
  selection: { skills: ["skill-1"], mcp: [] as string[] },
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      knowledgeBases: [],
      llmSelection: null,
      personaSelection: "",
      resourceSelection: captured.selection,
      workspaceId: "ws-1",
      isStreaming: false,
    },
    sendMessage: captured.sendMessage,
    submitUserReply: vi.fn(),
    cancelStreamingTurn: () => undefined,
    setKBs: () => undefined,
    setLLMSelection: () => undefined,
    setPersonaSelection: () => undefined,
    setResourceSelection: captured.setResourceSelection,
  }),
}));

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => ({
    capabilities: [],
    activeCapabilityValue: "",
    selectCapability: () => undefined,
  }),
}));

vi.mock("@/hooks/useContextBudget", () => ({
  useContextBudget: () => null,
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: () => captured.catalog,
}));

vi.mock("@/components/chat/home/StandaloneComposer", () => ({
  default: (props: {
    resourceCatalog?: ComposerResourceCatalog;
    resourceSelection?: ResourceSelection;
    onResourceSelectionChange?: (selection: ResourceSelection) => void;
  }) => {
    captured.props = props;
    return <div>composer</div>;
  },
}));

const { MasteryComposer } = await import(
  "@/components/space/learning/MasteryComposer"
);

describe("MasteryComposer resource wiring", () => {
  beforeEach(() => {
    captured.props = null;
    captured.sendMessage.mockClear();
    captured.setResourceSelection.mockClear();
  });

  it("hides the introductory textbook row but keeps the explicit picker available", () => {
    const picker = { current: null };
    render(<MasteryComposer placeholder="Ask" compact openTextbookRef={picker} />);
    expect(captured.props?.hideTextbookEntry).toBe(true);
    expect(captured.props?.openTextbookRef).toBe(picker);
    expect(captured.props?.resourceCatalog).toBe(captured.catalog);
  });

  it("attaches step evidence without changing the visible message or the next free turn", () => {
    const stepQuestion = {
      question_type: "step_scaffold",
      question: "Differentiate the numerator",
      question_id: "variant", step_id: "derivative", atlas_kc_id: "u_calc.u03.t05.s2",
    };
    const first = render(<MasteryComposer placeholder="Ask" stepQuestion={stepQuestion} />);
    captured.props?.onSubmit?.({ content: "Why?", config: { retained: 1 } });
    expect(captured.sendMessage.mock.calls[0]?.[0]).toBe("Why?");
    expect(captured.sendMessage.mock.calls[0]?.[2]).toEqual({
      retained: 1, followup_question_context: stepQuestion,
    });
    first.rerender(<MasteryComposer placeholder="Ask" />);
    captured.props?.onSubmit?.({ content: "Next" });
    expect(captured.sendMessage.mock.calls[1]?.[2]).toBeUndefined();
  });

  it("sends only the current point identifier when no exercise is active", () => {
    const view = render(<MasteryComposer placeholder="Ask" activePointId="der" />);
    captured.props?.onSubmit?.({ content: "Why?" });
    view.rerender(<MasteryComposer placeholder="Ask" activePointId="int" />);
    captured.props?.onSubmit?.({ content: "Why?" });
    expect(captured.sendMessage.mock.calls.map((args) => args[2])).toEqual([
      { mastery_view_kc_id: "der" }, { mastery_view_kc_id: "int" },
    ]);
  });

  it("passes catalog, selection, and the session setter through to the composer", () => {
    render(<MasteryComposer placeholder="Ask" />);
    expect(captured.props?.resourceCatalog).toEqual(captured.catalog);
    expect(captured.props?.resourceSelection).toEqual(captured.selection);
    expect(captured.props?.onResourceSelectionChange).toBe(
      captured.setResourceSelection,
    );

    const next = { skills: ["skill-1", "skill-2"], mcp: ["mcp-1"] };
    captured.props?.onResourceSelectionChange?.(next);
    expect(captured.setResourceSelection).toHaveBeenCalledWith(next);
  });
});
