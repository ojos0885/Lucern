import { act, render } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import type { ReactElement } from "react";
import type { SearchScopeKind } from "@/lib/search-scope";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { browserStorage } from "@/shared/storage";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";
import { initI18n } from "@/i18n/init";

initI18n("en");

const captured = vi.hoisted(() => ({
  props: null as {
    docked?: boolean;
    scopeSelector?: ReactElement<{ value: SearchScopeKind; onChange: (kind: SearchScopeKind) => void }>;
    inheritedBook?: { name: string; onDismiss: () => void } | null;
    resourceCatalog?: ComposerResourceCatalog;
    resourceSelection?: ResourceSelection;
    onResourceSelectionChange?: (selection: ResourceSelection) => void;
  } | null,
  catalogWorkspaceId: "" as string | null,
  setResourceSelection: vi.fn(),
  catalog: { skills: [{ id: "skill-1", name: "Tutor" }], mcp: [] },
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
      workspaceId: "reading-workspace",
      isStreaming: false,
    },
    sendMessage: vi.fn(),
    submitUserReply: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    setKBs: vi.fn(),
    setLLMSelection: vi.fn(),
    setPersonaSelection: vi.fn(),
    setResourceSelection: captured.setResourceSelection,
  }),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: (workspaceId: string | null) => {
    captured.catalogWorkspaceId = workspaceId;
    return captured.catalog;
  },
}));

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => ({
    capabilities: [],
    activeCapabilityValue: "",
    selectCapability: vi.fn(),
  }),
}));

vi.mock("@/components/chat/home/StandaloneComposer", () => ({
  default: (props: typeof captured.props) => {
    captured.props = props;
    return <div>composer</div>;
  },
}));

const { ReadingComposer } = await import(
  "@/components/reading/workspace/ReadingComposer"
);

describe("ReadingComposer resources", () => {
  beforeEach(() => {
    captured.props = null;
    captured.catalogWorkspaceId = "";
    captured.setResourceSelection.mockClear();
  });

  it("offers workspace permitted skills and persists the manual selection", () => {
    render(
      <ReadingComposer
        placeholder="Ask about this text"
        selection={null}
        onSent={vi.fn()}
        onRemoveSelection={vi.fn()}
        linkedSessionIds={[]}
      />,
    );

    expect(captured.catalogWorkspaceId).toBe("reading-workspace");
    expect(captured.props?.resourceCatalog).toEqual(captured.catalog);
    expect(captured.props?.resourceSelection).toEqual(captured.selection);
    captured.props?.onResourceSelectionChange?.({ skills: [], mcp: [] });
    expect(captured.setResourceSelection).toHaveBeenCalledWith({
      skills: [], mcp: [],
    });
  });
});

function readingBook(id: string): ReadingLibraryMaterial {
  return { material_id: id, knowledge_base: `Book ${id}` } as ReadingLibraryMaterial;
}
function composerWithBook(id: string) {
  return <ReadingComposer placeholder="Ask" selection={null} onSent={vi.fn()}
    onRemoveSelection={vi.fn()} linkedSessionIds={[]} material={readingBook(id)} />;
}

it("P1-07 docks the reading input and keeps its scope and book actions", () => {
  render(composerWithBook("docked"));
  expect(captured.props?.docked).toBe(true);
  expect(captured.props?.scopeSelector).toBeTruthy();
  expect(captured.props?.inheritedBook?.onDismiss).toBeTypeOf("function");
});

it("uses server snapshots before hydrating the stored scope and inherited-book dismissal", () => {
  browserStorage.writeRaw("local", "dt:search-scope", "web");
  browserStorage.writeRaw("session", "dt:reading-kb-dismissed:a:Book a", "1");
  renderToString(composerWithBook("a"));
  expect(captured.props?.scopeSelector?.props.value).toBe("book");
  expect(captured.props?.inheritedBook?.name).toBe("Book a");
  render(composerWithBook("a"));
  expect(captured.props?.scopeSelector?.props.value).toBe("web");
  expect(captured.props?.inheritedBook).toBeNull();
});

it("keeps dismissals scoped to their material and follows external scope changes", () => {
  const { rerender } = render(composerWithBook("a"));
  act(() => captured.props?.inheritedBook?.onDismiss());
  expect(captured.props?.inheritedBook).toBeNull();
  rerender(composerWithBook("b"));
  expect(captured.props?.inheritedBook?.name).toBe("Book b");
  act(() => {
    browserStorage.writeRaw("local", "dt:search-scope", "section");
    window.dispatchEvent(new Event("storage"));
  });
  expect(captured.props?.scopeSelector?.props.value).toBe("book");
  expect(browserStorage.readRaw("local", "dt:search-scope")).toBe("book");
  act(() => captured.props?.scopeSelector?.props.onChange("web"));
  expect(captured.props?.scopeSelector?.props.value).toBe("web");
  expect(browserStorage.readRaw("local", "dt:search-scope")).toBe("web");
  rerender(composerWithBook("a"));
  expect(captured.props?.inheritedBook).toBeNull();
});

it("keeps immediate controls usable when browser storage rejects a write", () => {
  vi.spyOn(browserStorage, "writeRaw").mockReturnValue(false);
  render(composerWithBook("a"));
  act(() => captured.props?.scopeSelector?.props.onChange("web"));
  expect(captured.props?.scopeSelector?.props.value).toBe("web");
  act(() => captured.props?.inheritedBook?.onDismiss());
  expect(captured.props?.inheritedBook).toBeNull();
});
