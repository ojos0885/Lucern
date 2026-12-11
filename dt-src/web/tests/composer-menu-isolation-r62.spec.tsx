import { useRef, useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Database, MessageSquare } from "lucide-react";

import ChatComposer from "@/components/chat/home/ChatComposer";
import type { CapabilityDef } from "@/features/capabilities/presentation";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: {language:"en"} }),
}));

vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/chat" }),
  readWorkspaceDraft: vi.fn().mockResolvedValue(null),
  saveWorkspaceDraft: vi.fn().mockResolvedValue(undefined),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const activeCap: CapabilityDef = {
  value: "",
  label: "Chat",
  description: "Flexible conversation with any tool",
  icon: MessageSquare,
  allowedTools: [],
};

function Harness({
  knowledgeBases = [],
  selectedKnowledgeBases = [],
  onSelectReadingPicker,
  onSelectBookPicker = () => {},
  onSelectQuestionBankPicker = () => {},
  onSelectNotebookPicker = () => {},
}: {
  knowledgeBases?: { name: string }[];
  selectedKnowledgeBases?: string[];
  onSelectReadingPicker?: () => void;
  onSelectBookPicker?: () => void;
  onSelectQuestionBankPicker?: () => void;
  onSelectNotebookPicker?: () => void;
}) {
  const [spaceOpen, setSpaceOpen] = useState(false);
  const [personaOpen, setPersonaOpen] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);
  const capMenuRef = useRef<HTMLDivElement>(null);
  const capBtnRef = useRef<HTMLButtonElement>(null);
  const spaceMenuRef = useRef<HTMLDivElement>(null);
  const spaceBtnRef = useRef<HTMLButtonElement>(null);
  const dragCounter = useRef(0);

  return (
    <ChatComposer
      composerRef={composerRef}
      capMenuRef={capMenuRef}
      capBtnRef={capBtnRef}
      spaceMenuRef={spaceMenuRef}
      spaceBtnRef={spaceBtnRef}
      dragCounter={dragCounter}
      dragging={false}
      capMenuOpen={false}
      spaceMenuOpen={spaceOpen}
      personaSelectorOpen={personaOpen}
      onPersonaSelectorOpenChange={setPersonaOpen}
      personaSelection=""
      onPersonaSelectionChange={()=>{}}
      hasMessages={false}
      attachments={[]}
      attachmentError={null}
      activeCap={activeCap}
      knowledgeBases={knowledgeBases}
      llmOptions={[]}
      activeLLMDefault={null}
      llmSelection={null}
      llmOptionsLoading={false}
      llmOptionsError={false}
      selectedNotebookRecords={[]}
      selectedBookReferences={[]}
      selectedHistorySessions={[]}
      selectedAgentSessions={[]}
      selectedQuestionEntries={[]}
      notebookReferenceGroups={[]}
      selectedPersona={null}
      selectedMemoryFiles={[]}
      selectedKnowledgeBases={selectedKnowledgeBases}
      isStreaming={false}
      isVisualizeMode={false}
      capabilityNeedsConfig={false}
      capabilityConfigConfirmed={false}
      onRequestConfigConfirm={() => {}}
      capabilities={[activeCap]}
      onSetCapMenuOpen={() => {}}
      onSetSpaceMenuOpen={setSpaceOpen}
      onToggleKB={() => {}}
      onSelectLLM={() => {}}
      onSelectNotebookPicker={onSelectNotebookPicker}
      onSelectBookPicker={onSelectBookPicker}
      onSelectReadingPicker={onSelectReadingPicker}
      onSelectHistoryPicker={() => {}}
      onSelectQuestionBankPicker={onSelectQuestionBankPicker}
      onSelectPersonaPicker={() => {}}
      onSelectMemoryPicker={() => {}}
      onClearPersona={() => {}}
      onToggleMemoryFile={() => {}}
      onSend={() => {}}
      onRemoveAttachment={() => {}}
      onRemoveHistory={() => {}}
      onRemoveAgent={() => {}}
      onRemoveBookReference={() => {}}
      onRemoveNotebook={() => {}}
      onRemoveQuestion={() => {}}
      onDragEnter={() => {}}
      onDragLeave={() => {}}
      onDragOver={() => {}}
      onDrop={() => {}}
      onPaste={() => {}}
      onAddFiles={() => {}}
      onSelectCapability={() => {}}
      onCancelStreaming={() => {}}
    />
  );
}

it('opens preferences without resources and closes it when resources opens',()=>{
  render(<Harness/>);
  fireEvent.click(screen.getByRole('button',{name:/Preferences/}));
  expect(screen.getByRole('dialog',{name:'Preferences'})).toBeInTheDocument();
  expect(screen.queryByRole('dialog',{name:'Resources'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Resources'}));
  expect(screen.getByRole('dialog',{name:'Resources'})).toBeInTheDocument();
  expect(screen.queryByRole('dialog',{name:'Preferences'})).toBeNull();
});

it('exposes persistent study-context pickers inside the composer + menu', () => {
  const onSelectReadingPicker = vi.fn();
  const onSelectBookPicker = vi.fn();
  const onSelectQuestionBankPicker = vi.fn();
  const onSelectNotebookPicker = vi.fn();

  render(
    <Harness
      onSelectReadingPicker={onSelectReadingPicker}
      onSelectBookPicker={onSelectBookPicker}
      onSelectQuestionBankPicker={onSelectQuestionBankPicker}
      onSelectNotebookPicker={onSelectNotebookPicker}
    />,
  );

  fireEvent.click(screen.getByRole('button', { name: 'More input actions' }));
  fireEvent.click(screen.getByRole('menuitem', { name: 'Reading & textbooks' }));
  expect(onSelectReadingPicker).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole('menu', { name: 'More input actions' })).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'More input actions' }));
  fireEvent.click(screen.getByRole('menuitem', { name: 'Books' }));
  expect(onSelectBookPicker).toHaveBeenCalledTimes(1);

  fireEvent.click(screen.getByRole('button', { name: 'More input actions' }));
  fireEvent.click(screen.getByRole('menuitem', { name: 'Question bank & mistakes' }));
  expect(onSelectQuestionBankPicker).toHaveBeenCalledTimes(1);

  fireEvent.click(screen.getByRole('button', { name: 'More input actions' }));
  fireEvent.click(screen.getByRole('menuitem', { name: 'Saved notes' }));
  expect(onSelectNotebookPicker).toHaveBeenCalledTimes(1);
});
