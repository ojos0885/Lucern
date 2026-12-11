import { createRef, useRef, useState, type ComponentProps } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MessageSquare } from "lucide-react";

import ChatComposer from "@/components/chat/home/ChatComposer";
import { MathTextareaBar } from "@/components/common/math/MathTextareaAssist";
import { browserStorage } from "@/shared/storage";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/chat" }),
  readWorkspaceDraft: async () => null,
  saveWorkspaceDraft: async () => undefined,
}));

function renderChatComposer(
  overrides: Partial<ComponentProps<typeof ChatComposer>> = {},
) {
  const onSend = vi.fn();
  const noop = () => undefined;
  const props: ComponentProps<typeof ChatComposer> = {
    composerRef: createRef(),
    capMenuRef: createRef(),
    capBtnRef: createRef(),
    spaceMenuRef: createRef(),
    spaceBtnRef: createRef(),
    dragCounter: { current: 0 },
    dragging: false,
    capMenuOpen: false,
    spaceMenuOpen: false,
    hasMessages: true,
    attachments: [],
    attachmentError: null,
    activeCap: {
      value: "",
      label: "Chat",
      description: "Chat",
      icon: MessageSquare,
      allowedTools: [],
    },
    knowledgeBases: [],
    llmOptions: [],
    activeLLMDefault: null,
    llmSelection: null,
    llmOptionsLoading: false,
    llmOptionsError: false,
    selectedNotebookRecords: [],
    selectedBookReferences: [],
    selectedHistorySessions: [],
    selectedAgentSessions: [],
    selectedQuestionEntries: [],
    notebookReferenceGroups: [],
    selectedPersona: null,
    selectedMemoryFiles: [],
    selectedKnowledgeBases: [],
    isStreaming: false,
    isVisualizeMode: false,
    capabilityNeedsConfig: false,
    capabilityConfigConfirmed: false,
    onRequestConfigConfirm: noop,
    capabilities: [],
    onSetCapMenuOpen: noop,
    onSetSpaceMenuOpen: noop,
    onToggleKB: noop,
    onSelectLLM: noop,
    onSelectNotebookPicker: noop,
    onSelectBookPicker: noop,
    onSelectHistoryPicker: noop,
    onSelectQuestionBankPicker: noop,
    onSelectPersonaPicker: noop,
    onSelectMemoryPicker: noop,
    onClearPersona: noop,
    onToggleMemoryFile: noop,
    onSend,
    onRemoveAttachment: noop,
    onRemoveHistory: noop,
    onRemoveAgent: noop,
    onRemoveBookReference: noop,
    onRemoveNotebook: noop,
    onRemoveQuestion: noop,
    onDragEnter: noop,
    onDragLeave: noop,
    onDragOver: noop,
    onDrop: noop,
    onPaste: noop,
    onAddFiles: noop,
    onSelectCapability: noop,
    onCancelStreaming: noop,
    ...overrides,
  };
  return render(<ChatComposer {...props} />);
}

function PracticeAnswerHarness() {
  const ref = useRef<HTMLTextAreaElement | null>(null);
  const [val, setVal] = useState("");
  return (
    <div>
      <textarea
        ref={ref}
        aria-label="Practice answer"
        value={val}
        onChange={(e) => setVal(e.target.value)}
      />
      <MathTextareaBar textareaRef={ref} value={val} onChange={setVal} />
    </div>
  );
}

describe("STEM formula & symbol input suite", () => {
  it("does not consume a formula suggestion after the chat caret moves away", () => {
    const onSend = vi.fn();
    renderChatComposer({ onSend });
    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(textarea, {
      target: { value: "\\fr", selectionStart: 3, selectionEnd: 3 },
    });
    expect(screen.getByRole("listbox")).toBeInTheDocument();

    fireEvent.keyDown(textarea, { key: "Home" });
    // jsdom does not implement the browser's default caret navigation.
    textarea.setSelectionRange(0, 0);
    fireEvent.keyUp(textarea, { key: "Home" });
    fireEvent.keyDown(textarea, { key: "Enter" });

    expect(onSend).toHaveBeenCalledWith("\\fr");
    expect(textarea.value).not.toContain("\\frac");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("does not intercept practice IME Enter reported as keyCode 229", () => {
    render(<PracticeAnswerHarness />);
    const textarea = screen.getByLabelText("Practice answer") as HTMLTextAreaElement;
    fireEvent.input(textarea, { target: { value: "\\fr", selectionStart: 3, selectionEnd: 3 } });
    expect(screen.getByRole("listbox")).toBeInTheDocument();

    expect(fireEvent.keyDown(textarea, {
      key: "Enter", keyCode: 229, which: 229, isComposing: false,
    })).toBe(true);
    expect(textarea.value).toBe("\\fr");
    expect(screen.getByRole("listbox")).toBeInTheDocument();
  });

  it("dismisses practice autocomplete without intercepting the next Enter", () => {
    render(<PracticeAnswerHarness />);
    const textarea = screen.getByLabelText("Practice answer") as HTMLTextAreaElement;
    fireEvent.input(textarea, { target: { value: "\\fr", selectionStart: 3, selectionEnd: 3 } });
    expect(screen.getByRole("listbox")).toBeInTheDocument();
    fireEvent.keyDown(textarea, { key: "Escape" });
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(fireEvent.keyDown(textarea, { key: "Enter" })).toBe(true);
    expect(textarea.value).toBe("\\fr");
    fireEvent.input(textarea, { target: { value: "\\fra", selectionStart: 4, selectionEnd: 4 } });
    expect(screen.getByRole("listbox")).toBeInTheDocument();
  });

  it("does not accumulate cursor listeners while navigating formula suggestions", () => {
    render(<PracticeAnswerHarness />);
    const textarea = screen.getByLabelText("Practice answer") as HTMLTextAreaElement;
    fireEvent.input(textarea, { target: { value: "\\a", selectionStart: 2, selectionEnd: 2 } });
    for (let index = 0; index < 8; index++) fireEvent.keyDown(textarea, { key: "ArrowDown" });
    const read = vi.spyOn(browserStorage, "readRaw");
    try {
      fireEvent.keyUp(textarea, { key: "ArrowLeft" });
      expect(read).toHaveBeenCalledTimes(1);
    } finally { read.mockRestore(); }
  });

  it("opens the Σ visual formula studio in ChatComposer, composes/inserts formulas, edits clicked formula pills visually, and supports 1-click Unicode symbols", async () => {
    renderChatComposer();
    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;

    const trigger = screen.getByRole("button", {
      name: "Insert formula or symbol",
    });
    fireEvent.click(trigger);

    const dialog = await screen.findByRole("dialog", {
      name: "STEM formula and symbol palette",
    });
    expect(dialog).toBeInTheDocument();

    // Pick n-th root template into visual editor, fill value, and commit via Insert formula button
    const rootBtn = screen.getByRole("button", {
      name: /n-th root/i,
    });
    fireEvent.click(rootBtn);

    const visualInput = screen.getByLabelText("Visual formula editor") as HTMLInputElement;
    expect(visualInput.value).toContain("\\sqrt");
    fireEvent.change(visualInput, { target: { value: "\\sqrt[3]{x+1}" } });
    fireEvent.click(screen.getByRole("button", { name: "Insert formula" }));

    expect(textarea.value).toBe("$\\sqrt[3]{x+1}$");

    // Completed formulas now render inside the editable composer.
    const editor = await screen.findByTestId("inline-math-rich-editor");
    expect(editor.querySelector(".katex")).not.toBeNull();
    const inlineChip = editor.querySelector('[data-math-chip="true"]') as HTMLElement | null;
    expect(inlineChip?.className).toContain("bg-transparent");
    expect(inlineChip?.className).not.toContain("bg-primary/[0.06]");

    // Click the rendered formula pill -> reopens visual editor in-place for editing
    const pill = screen.getByRole("button", { name: "\\sqrt[3]{x+1}" });
    fireEvent.mouseDown(pill);
    await screen.findByText("Edit formula visually");
    const editInput = screen.getByLabelText("Visual formula editor") as HTMLInputElement;
    expect(editInput.value).toBe("\\sqrt[3]{x+1}");
    fireEvent.change(editInput, { target: { value: "\\sqrt[4]{x^2+1}" } });
    fireEvent.click(screen.getByRole("button", { name: "Update formula" }));
    expect(editor.querySelector('[data-math-chip="true"]')?.getAttribute("data-raw"))
      .toBe("$\\sqrt[4]{x^2+1}$");

    // Reopen palette, switch to Chemistry tab and insert Reversible reaction in 1-click Unicode Symbol mode
    fireEvent.click(trigger);
    await screen.findByRole("dialog", { name: "STEM formula and symbol palette" });
    fireEvent.click(screen.getByRole("button", { name: "Symbol" }));
    fireEvent.click(
      screen.getByRole("tab", { name: /Chemistry & Engineering/ }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: /Reversible reaction \(\\rightleftharpoons\)/,
      }),
    );
    expect(editor.textContent).toContain("⇌");
  });

  it("completes inline \\macro commands with Tab and jumps across {} formula slots", async () => {
    renderChatComposer();
    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;

    fireEvent.change(textarea, {
      target: { value: "Solve \\fr", selectionStart: 9, selectionEnd: 9 },
    });

    const listbox = await screen.findByRole("listbox", {
      name: "LaTeX formula commands",
    });
    expect(listbox).toBeInTheDocument();

    fireEvent.keyDown(textarea, { key: "Tab" });
    expect(textarea.value).toBe("Solve $\\frac{}{}$");

    // Put caret inside first `{}` (index 13) and press Tab -> jumps to second `{}` (index 15)
    textarea.setSelectionRange(13, 13);
    fireEvent.keyDown(textarea, { key: "Tab" });
    expect(textarea.selectionStart).toBe(15);

    // Press Tab again from second `{}` -> exits right past closing `$` (index 17)
    fireEvent.keyDown(textarea, { key: "Tab" });
    expect(textarea.selectionStart).toBe(17);
  });

  it("enhances quiz/practice/mastery answer textareas via MathTextareaBar", async () => {
    render(<PracticeAnswerHarness />);
    const textarea = screen.getByLabelText(
      "Practice answer",
    ) as HTMLTextAreaElement;

    fireEvent.click(
      screen.getByRole("button", { name: "Insert formula or symbol" }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "STEM formula and symbol palette",
    });
    expect(dialog).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("tab", { name: /Discrete & Logic/ }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: /For all \(universal\) \(\\forall\)/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Insert formula" }));
    expect(textarea.value).toBe("$\\forall$");
  });
});
