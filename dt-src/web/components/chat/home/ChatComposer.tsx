"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import {
  BEFORE_FAMILY_CHANGE,
  recoveryPrincipalVersion,
  subscribeRecoveryPrincipal,
} from "@/lib/recovery-principal";
import { activeWorkspaceId } from "@/lib/workspace-scope";

import {
  memo,
  startTransition,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
  type RefObject,
} from "react";
import type { ComposerDraftSignal } from "@/lib/composer-draft-signal";
import {
  currentWorkspaceDraftLocation,
  saveWorkspaceDraft as saveDraft,
  readWorkspaceDraft as readDraft,
  type WorkspaceDraft,
  type WorkspaceDraftLocation,
} from "@/lib/workspace-drafts";
import {
  ArrowUp,
  BookMarked,
  BookOpen,
  Bot,
  Brain,
  ClipboardList,
  Database,
  FolderHeart,
  Loader2,
  MessageSquare,
  Mic,
  Paperclip,
  PencilRuler,
  Plug,
  Plus,
  Ellipsis,
  SlidersHorizontal,
  Square,
  UserRound,
  Wand2,
  X,
} from "lucide-react";
import {
  CHAT_ATTACHMENT_ACCEPT,
  isEpubFile,
} from "@/features/chat/controllers/pending-attachments";
import type { CognitiveLensId, PedagogyTurnClientConfig } from "@/features/pedagogy/model/types";
import { useTranslation } from "react-i18next";

const CoursePill = dynamic(
  () => import("@/components/chat/home/CoursePill").then((m) => m.CoursePill),
  { ssr: false },
);
const WorkspacePill = dynamic(
  () => import("@/components/workspaces/WorkspacePill").then((m) => m.WorkspacePill),
  { ssr: false },
);
import type { StudyCourse } from "@/lib/courses-api";
import type { ChatWorkspaceRegistration } from "@/lib/workspaces-api";
import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import type { SelectedRecord } from "@/lib/notebook-selection-types";
import type { LLMSelection } from "@/features/chat/model/protocol";
import type { LLMOption } from "@/lib/llm-options";
import type { SpaceMemoryFile } from "@/lib/space-items";

const ChatSpaceMenu = dynamic(
  () => import("@/components/chat/space/ChatSpaceMenu"),
  { ssr: false },
);
import type { SelectedBookReference } from "@/lib/book-references";
import type { SelectedReadingReference } from "@/lib/reading-references";
import type { ContextBudget } from "./ContextBudgetChip";
const ContextBudgetChip = dynamic(() => import("./ContextBudgetChip"), { ssr: false });
import { RailSlot } from "@/components/chat/home/ComposerRail";
import { registerChatDraftSender } from "@/lib/chat-retry-bridge";
import ComposerResources, {
  type ComposerResourceItem,
} from "./ComposerResources";
const KnowledgeSelector = dynamic(() => import("./KnowledgeSelector"), { ssr: false });
const BareDropActionChips = dynamic(
  () => import("./BareDropActionChips").then((m) => m.BareDropActionChips),
  { ssr: false },
);
// Both are visible on the first desktop turn. Loading their code after
// mount queues the picker behind background requests on the loopback port.
import ModelSelector from "./ModelSelector";
import ReasoningSelector from "./ReasoningSelector";
const PedagogyModeSwitch = dynamic(
  () => import("./PedagogyModeSwitch").then((m) => m.PedagogyModeSwitch),
  { ssr: false },
);
import { usePedagogyMode } from "@/lib/closed-loop-events";
import styles from "./ChatComposer.module.css";
import type { TrayCreate, TrayMode } from "./ComposerTray";
const ComposerTray = dynamic(
  () => import("./ComposerTray").then((m) => m.ComposerTray),
  { ssr: false },
);
import type { AnswerModeProps } from "./AnswerModeMenu";
import type { LeadToken } from "./ComposerLead";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";
import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import { CREATE_KINDS, isCreationKind } from "@/lib/creations";

const TaskLinkSelector = dynamic(
  () => import("@/components/tasks/TaskLinkSelector"),
  { ssr: false },
);
import { useTaskBoard } from "@/lib/task-board-store";
import { sessionTaskLinks } from "@/lib/task-board-api";
import type { MathFormulaEditTarget } from "@/components/common/math/MathSymbolPalette";
import type { MathInsertMode, MathSymbolItem } from "@/lib/math-input";

type SpaceSelectionCounts = {
  attachments: number;
  knowledge: number;
  chatHistory: number;
  books: number;
  reading: number;
  notebooks: number;
  questionBank: number;
  persona: number;
  memory: number;
};
import type { ContextTreeItem } from "./ContextReferenceTree";
const SelectedResources = dynamic(() => import("./SelectedResources"), { ssr: false });
import TextbookEntry from "./TextbookEntry";
const ComposerPet = dynamic(() => import("./ComposerPet"), { ssr: false });
import type { ComposerPetActivityPhase } from "@/lib/composer-pet";
import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import { listKnowledgeBases } from "@/features/knowledge/api/catalog";
import { ComposerInput, type ComposerInputHandle } from "./ComposerInput";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import type { CapabilityDef } from "@/features/capabilities/presentation";
const AttachmentProcessingStatus = dynamic(
  () => import("./AttachmentProcessingStatus"),
  { ssr: false },
);
const QuotedPassage = dynamic(
  () => import("./QuotedPassage").then((m) => m.QuotedPassage),
  { ssr: false },
);
import { isQuoteAttachment, quoteText } from "@/lib/quote-attachments";
import type { AttachmentProcessingItem } from "@/features/chat/selectors/attachment-processing";
import Tooltip from "@/shared/ui/Tooltip";
import { usePageCustomization } from "@/context/PageCustomizationContext";

const LazyMathSymbolPalette = dynamic(
  () => import("@/components/common/math/MathSymbolPalette"),
  { ssr: false },
);

const VoiceStructurePopover = dynamic(
  () => import("@/features/pedagogy/components/VoiceStructurePopover"),
  { ssr: false },
);

import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";

function hasVoiceStructureLength(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed || trimmed.includes("我已知") || /\bKnown:/i.test(trimmed)) {
    return false;
  }
  const zhCount = (trimmed.match(/[\u4e00-\u9fff]/g) ?? []).length;
  if (zhCount >= 18) return true;
  const enWords = trimmed
    .replace(/[\u4e00-\u9fff]/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean).length;
  return enWords >= 12;
}

function formatRecordingDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

interface PendingAttachment {
  type: string;
  filename: string;
  base64?: string;
  previewUrl?: string;
  size?: number;
  mimeType?: string;
  text?: string;
  quoteMeta?: {
    sourceMessageId?: string;
    sourceRole?: "assistant" | "user";
  };
}

interface KnowledgeBase {
  name: string;
}

/**
 * The composer's primary action is a single control that spans the whole
 * turn — send, working, stop — rather than two buttons that swap places at
 * the moment of the click. These are its four states; only the skin changes.
 */
type SendState = "idle" | "blocked" | "ready" | "streaming";

/**
 * `idle` keeps a legible glyph on a hairline ring instead of fading the whole
 * button down: a translucent arrow on an equally translucent fill left the
 * arrow invisible in every theme. Readiness is carried by colour (neutral →
 * primary), not by opacity.
 *
 * Translucency goes through `color-mix` rather than Tailwind's `/NN` opacity
 * modifier. Tailwind 3 can only apply that modifier to colours it can split
 * into channels, so `bg-primary/90` — where the variable holds a hex
 * literal — compiles to nothing at all. `hover:ring-[5px]` and the lift carry
 * the hover state here; the fill deliberately doesn't shift, which also keeps
 * it from having to mix in a direction that reads right on all four themes.
 */
const SEND_STATE_CLASS: Record<SendState, string> = {
  idle: "cursor-default text-[var(--muted-foreground)] ring-1 ring-inset ring-[var(--border)]",
  // The glyph goes to `--foreground`, not `--primary-foreground`: this fill is
  // a wash of `--muted-foreground` and therefore sits near the background, so
  // only the foreground colour is guaranteed to read against it on all four
  // themes. (Inherited as `--primary-foreground`, which was white on pale grey
  // — invisible — but never showed because the old `/30` compiled to nothing.)
  blocked:
    "bg-[color-mix(in_srgb,var(--muted-foreground)_30%,transparent)] text-[var(--foreground)] hover:bg-[color-mix(in_srgb,var(--muted-foreground)_45%,transparent)]",
  ready:
    "bg-[var(--primary)] text-[var(--primary-foreground)] ring-[3px] ring-[color-mix(in_srgb,var(--primary)_18%,transparent)] hover:ring-[5px]",
  streaming: "bg-[var(--primary)] text-[var(--primary-foreground)]",
};

function ChatComposer({
  taskSessionId,
  draftTaskIds = [],
  onDraftTaskIdsChange,
  onTasksLinked,
  composerRef,
  spaceMenuRef,
  spaceBtnRef,
  dragCounter,
  dragging,
  courses = [],
  courseId = "",
  onSelectCourse,
  workspaces = [],
  workspaceId = "",
  onSelectWorkspace,
  workspacePending = false,
  workspaceError,
  spaceMenuOpen,
  hasMessages,
  attachments,
  attachmentError,
  attachmentProcessing = [],
  activeCap,
  knowledgeBases,
  knowledgeBasesLoading,
  knowledgeBasesError,
  onRefreshKnowledgeBases,
  connectedAgents = [],
  selectedPartner = null,
  onSelectPartner,
  selectedPartnerGroup = null,
  onSelectPartnerGroup,
  answerBy = null,
  onAnswerByChange,
  selectedAgent = null,
  onSelectAgent,
  subagentBudget = null,
  onSubagentBudgetChange,
  llmOptions,
  activeLLMDefault,
  llmSelection,
  llmOptionsLoading,
  llmOptionsError,
  onRefreshLLMOptions,
  contextBudget = null,
  selectedNotebookRecords,
  selectedBookReferences,
  selectedReadingReferences = [],
  selectedHistorySessions,
  selectedAgentSessions,
  selectedQuestionEntries,
  notebookReferenceGroups,
  selectedPersona,
  selectedMemoryFiles,
  selectedKnowledgeBases,
  inheritedBook = null,
  defaultBook = null,
  isStreaming,
  awaitingUserReply = false,
  isVisualizeMode,
  capabilityNeedsConfig,
  capabilityConfigConfirmed,
  onRequestConfigConfirm,
  customizable = false,
  onSetSpaceMenuOpen,
  onToggleKB,
  onSelectLLM,
  onSelectNotebookPicker,
  onSelectBookPicker,
  onSelectReadingPicker,
  onSelectHistoryPicker,
  onSelectQuestionBankPicker,
  onSelectPersonaPicker,
  onSelectMemoryPicker,
  onClearPersona,
  personaSelection,
  onPersonaSelectionChange,
  personaSelectorOpen,
  onPersonaSelectorOpenChange,
  replyLanguageOverride,
  replyLanguageOptions,
  replyLanguageDefaultLabel,
  replyLanguageDisabled,
  onReplyLanguageChange,
  resourceCatalog,
  resourceSelection,
  onResourceSelectionChange,
  createTarget = null,
  onCreateTargetChange,
  onToggleMemoryFile,
  onSend,
  onOpenSideQuest,
  onRemoveAttachment,
  onPreviewAttachment,
  onRemoveHistory,
  onRemoveAgent,
  onRemoveBookReference,
  onRemoveReadingReference,
  onRemoveNotebook,
  onRemoveQuestion,
  onDragEnter,
  onDragLeave,
  onDragOver,
  onDrop,
  onPaste,
  onAddFiles,
  onSelectCapability,
  onCancelStreaming,
  prefillInputRef,
  insertMathItemRef,
  openMathPaletteRef,
  focusInputRef,
  openTextbookRef,
  onReady,
  queueWhileStreaming = false,
  inputDisabled = false,
  inputFooter,
  inputPlaceholder,
  inputPlaceholderCompletion,
  inputHeader,
  scopeSelector,
  compact = false,
  hideTextbookEntry = false,
  docked = false,
  trayEnd,
  pet = false,
  petActivityPhase,
  draftSignal,
  onHasContentChange,
}: {
  onOpenCommands?: () => void;
  taskSessionId?: string | null;
  draftTaskIds?: string[];
  onDraftTaskIdsChange?: (ids: string[]) => void;
  onTasksLinked?: () => void;
  composerRef: RefObject<HTMLDivElement | null>;
  capMenuRef: RefObject<HTMLDivElement | null>;
  capBtnRef: RefObject<HTMLButtonElement | null>;
  spaceMenuRef: RefObject<HTMLDivElement | null>;
  spaceBtnRef: RefObject<HTMLButtonElement | null>;
  dragCounter: RefObject<number>;
  dragging: boolean;
  capMenuOpen: boolean;
  /* Course binding. Absent on the standalone composers (Mastery Path,
     Immersive Reading), which are already inside one subject's surface and
     have no course to choose. */
  courses?: StudyCourse[];
  courseId?: string;
  onSelectCourse?: (courseId: string) => void;
  /* Workspace binding. Same shape as the course binding above, and absent for
     the same reason on composers that live inside one surface already. */
  workspaces?: ChatWorkspaceRegistration[];
  /* The conversation's workspace, for task links. Choosing it is the
     shell's job (the sidebar and the location chip), not the composer's. */
  workspaceId?: string;
  onSelectWorkspace?: (workspaceId: string) => void;
  workspacePending?: boolean;
  workspaceError?: string | null;
  spaceMenuOpen: boolean;
  hasMessages: boolean;
  attachments: PendingAttachment[];
  attachmentError: string | null;
  attachmentProcessing?: AttachmentProcessingItem[];
  activeCap: CapabilityDef;
  knowledgeBases: KnowledgeBase[];
  knowledgeBasesLoading?: boolean;
  knowledgeBasesError?: boolean;
  onRefreshKnowledgeBases?: () => void;
  /** Connected local subagents (Claude Code / Codex) selectable for this turn. */
  connectedAgents?: { name: string; kind?: string }[];
  /** The connected agent selected for this turn, if any (single-select). */
  selectedPartner?: string | null;
  onSelectPartner?: (id: string | null) => void;
  selectedPartnerGroup?: string | null;
  onSelectPartnerGroup?: (id: string | null) => void;
  /** Who answers instead of DeepTutor: `partner:<id>`, `subagent:<name>`, or null. */
  answerBy?: string | null;
  onAnswerByChange?: (value: string | null) => void;
  selectedAgent?: string | null;
  onSelectAgent?: (name: string | null) => void;
  /** Max times DeepTutor may consult the selected agent this turn. */
  subagentBudget?: number | null;
  onSubagentBudgetChange?: (budget: number) => void;
  llmOptions: LLMOption[];
  activeLLMDefault: LLMSelection | null;
  llmSelection: LLMSelection | null;
  llmOptionsLoading: boolean;
  llmOptionsError: boolean;
  onRefreshLLMOptions?: () => void;
  /**
   * Context-window breakdown measured on the last turn that reported one.
   * Omitted by surfaces that don't track it (quiz follow-up) and null until
   * the first turn completes — the chip is skipped entirely in both cases.
   */
  contextBudget?: ContextBudget | null;
  selectedNotebookRecords: SelectedRecord[];
  selectedBookReferences: SelectedBookReference[];
  selectedReadingReferences?: SelectedReadingReference[];
  selectedHistorySessions: SelectedHistorySession[];
  selectedAgentSessions: SelectedHistorySession[];
  selectedQuestionEntries: SelectedQuestionEntry[];
  notebookReferenceGroups: Array<{
    notebookId: string;
    notebookName: string;
    count: number;
  }>;
  selectedPersona: string | null;
  selectedMemoryFiles: SpaceMemoryFile[];
  selectedKnowledgeBases: string[];
  /** Knowledge base inherited from the open reading material (L1). */
  inheritedBook?: { name: string; onDismiss: () => void } | null;
  /** Workspace default textbook inherited for this turn (L2). */
  defaultBook?: { name: string; onDismiss: () => void } | null;
  isStreaming: boolean;
  /** The live turn is paused on an ask_user card and needs an answer. */
  awaitingUserReply?: boolean;
  isVisualizeMode: boolean;
  /**
   * True when the active capability (e.g. Quiz / Visualize / Research)
   * requires explicit configuration before sending. When true, `canSend`
   * is gated on `capabilityConfigConfirmed`.
   */
  capabilityNeedsConfig: boolean;
  capabilityConfigConfirmed: boolean;
  /**
   * Called when the user clicks the send button while config is required
   * but not yet confirmed. The page uses this to surface the config card
   * (open the Activity panel, scroll to it, etc.).
   */
  onRequestConfigConfirm: () => void;
  capabilities: CapabilityDef[];
  customizable?: boolean;
  onSetCapMenuOpen: (open: boolean | ((prev: boolean) => boolean)) => void;
  onSetSpaceMenuOpen: (open: boolean | ((prev: boolean) => boolean)) => void;
  onToggleKB: (name: string) => void;
  onSelectLLM: (selection: LLMSelection | null) => void;
  onSelectNotebookPicker: () => void;
  onSelectBookPicker: () => void;
  onSelectReadingPicker?: () => void;
  onSelectHistoryPicker: () => void;
  onSelectQuestionBankPicker: () => void;
  onSelectPersonaPicker: () => void;
  onSelectMemoryPicker: () => void;
  onClearPersona: () => void;
  /**
   * Session-persona wiring (main chat only). When `onPersonaSelectionChange`
   * is provided, the tray's answer list offers response styles and the
   * composer accepts `/persona`, which opens that list. The quiz follow-up
   * surface omits these and keeps its per-turn persona picker flow.
   */
  personaSelection?: string;
  onPersonaSelectionChange?: (persona: string) => void;
  personaSelectorOpen?: boolean;
  onPersonaSelectorOpenChange?: (open: boolean) => void;
  /** Main chat's session-level reply language, selected via /language. */
  replyLanguageOverride?: string | null;
  replyLanguageOptions?: readonly { value: string; label: string }[];
  replyLanguageDefaultLabel?: string;
  replyLanguageDisabled?: boolean;
  onReplyLanguageChange?: (value: string) => void;
  /**
   * Skill / MCP narrowing for this conversation. Supplied together: the
   * catalog is what may be picked (already clipped to what the workspace
   * allows) and the selection is what was picked, where empty means the
   * conversation inherits everything. Surfaces without a rail omit all three
   * and keep inheriting, exactly as before the pickers existed.
   */
  resourceCatalog?: ComposerResourceCatalog;
  resourceSelection?: ResourceSelection;
  onResourceSelectionChange?: (selection: ResourceSelection) => void;
  /** Create mode: the artifact kind this conversation is authoring, or null.
   *  Rendered (and its tray entry shown) only when a parent supplies both. */
  createTarget?: string | null;
  onCreateTargetChange?: (value: string | null) => void;
  onToggleMemoryFile: (file: SpaceMemoryFile) => void;
  /** Return false to reject a synchronous duplicate without losing its draft. */
  onSend: (
    content: string,
    options?: { pedagogyTurn?: PedagogyTurnClientConfig | null },
  ) => void | boolean | Promise<unknown>;
  onOpenSideQuest?: () => void;
  onRemoveAttachment: (index: number) => void;
  onPreviewAttachment?: (index: number) => void;
  onRemoveHistory: (sessionId: string) => void;
  onRemoveAgent: (sessionId: string) => void;
  onRemoveBookReference: (bookId: string) => void;
  onRemoveReadingReference?: (materialId: string) => void;
  onRemoveNotebook: (notebookId: string) => void;
  onRemoveQuestion: (entryId: number) => void;
  onDragEnter: (event: React.DragEvent) => void;
  onDragLeave: (event: React.DragEvent) => void;
  onDragOver: (event: React.DragEvent) => void;
  onDrop: (event: React.DragEvent) => void;
  onPaste: (event: React.ClipboardEvent) => void;
  onAddFiles: (files: File[]) => void;
  onSelectCapability: (value: string) => void;
  onCancelStreaming: () => void;
  /**
   * Optional ref the composer writes its ``prefillInput`` function into
   * once mounted, so the message-list side (specifically
   * ``AskUserOptions`` chips) can drop a string into the textarea
   * without owning the composer's imperative handle directly.
   */
  prefillInputRef?: React.MutableRefObject<((text: string) => void) | null>;
  /** Receives a function that inserts a math/STEM symbol at the current caret. */
  insertMathItemRef?: React.MutableRefObject<
    | ((
        item: MathSymbolItem,
        options?: { mode?: MathInsertMode; forceBlock?: boolean },
      ) => void)
    | null
  >;
  /** Receives a function that opens the composer's math symbol palette. */
  openMathPaletteRef?: React.MutableRefObject<(() => void) | null>;
  /** Receives a function that puts the caret in the textarea. */
  focusInputRef?: React.MutableRefObject<(() => void) | null>;
  /** Receives a function that opens the textbook selector directly. */
  openTextbookRef?: React.MutableRefObject<(() => void) | null>;
  /** Notifies the host once the imperative refs are registered. */
  onReady?: () => void;
  /** Let a message be sent while a turn runs; the surface queues it. */
  queueWhileStreaming?: boolean;
  /** Block admission while the target session is loading or failed to load. */
  inputDisabled?: boolean;
  /** Shown just above the input, under any attachments (the queue). */
  inputFooter?: ReactNode;
  /** Override the composer placeholder (e.g. quiz follow-up). */
  inputPlaceholder?: string;
  /** A line Tab accepts while the composer is empty. See ComposerInput. */
  inputPlaceholderCompletion?: string;
  /**
   * Surface-owned context shown inside the box, above the text — the reading
   * companion's quoted passage. Inside rather than above, so it reads as part
   * of the message being written instead of a card floating over it.
   */
  inputHeader?: ReactNode;
  /**
   * What this question is allowed to search, as a surface-owned control.
   *
   * A node rather than props: "this section" needs a page range that only the
   * surface knows (the reader's viewport, the mounted material's outline), and
   * threading that through the composer would put reading-page knowledge in
   * every caller that has no reader at all.
   */
  scopeSelector?: ReactNode;
  /**
   * Hide the capability chip. A surface that only ever runs one capability
   * — and names it in its own chrome — gains nothing from a picker that
   * cannot pick anything.
   */
  showCapabilityChip?: boolean;
  /** Compact learning-stage mode collapses the 2-line textbook helper. */
  compact?: boolean;
  /** Hide the empty-state textbook selector card when the host already owns the document. */
  hideTextbookEntry?: boolean;
  /**
   * The composer sits at the foot of a narrow pane (a side chat) rather than
   * in the middle of an empty page: it stays one line tall from the start and
   * its lists always open upward, into the pane, never off its bottom edge.
   */
  docked?: boolean;
  /** A surface's own control at the far end of the tray (who answers). */
  trayEnd?: ReactNode;
  /** Perch the pixel study owl on the composer's top edge (main chat only). */
  pet?: boolean;
  /** Semantic live stage mirrored by the study owl's lantern and mood. */
  petActivityPhase?: ComposerPetActivityPhase;
  /** External draft-presence signal isolated from parent React state (avoids message list re-renders). */
  draftSignal?: ComposerDraftSignal;
  /** Fires only when the composer flips between empty and non-empty draft. */
  onHasContentChange?: (hasContent: boolean) => void;
}) {
  const { t, i18n } = useTranslation();
  // Empty-state shortcut: opens the *existing* knowledge picker (the same panel
  // the resources menu shows) so a first-time learner does not have to discover
  // 资源 → 知识库. Purely a shortcut — it selects a textbook, nothing else.
  const textbookTrigger = useRef<HTMLButtonElement>(null);
  const [attachTextbookOpen, setAttachTextbookOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);
  const [tuningOpen, setTuningOpen] = useState(false);
  const tuningRef = useRef<HTMLDivElement | null>(null);
  const [pedagogyMode, setPedagogyMode] = usePedagogyMode();
  const [pendingLens, setPendingLens] = useState<CognitiveLensId | null>(null);
  const cognitiveProfile = useCognitiveProfile(workspaceId);
  const [selfKbs, setSelfKbs] = useState<KnowledgeBase[]>([]);
  const [selfKbLoading, setSelfKbLoading] = useState(false);
  const [selfKbError, setSelfKbError] = useState(false);
  const kbProbeAliveRef = useRef(true);
  const kbProbingRef = useRef(false);
  const kbProbedWorkspaceRef = useRef<string | null>(null);

  useEffect(() => {
    kbProbeAliveRef.current = true;
    return () => {
      kbProbeAliveRef.current = false;
    };
  }, []);

  const runKbProbe = useCallback(
    async (force = false) => {
      if (kbProbingRef.current && !force) return;
      kbProbingRef.current = true;
      setSelfKbLoading(true);
      if (force) setSelfKbError(false);
      try {
        const kbQuery = workspaceId ? { workspaceId } : undefined;
        const list = await listKnowledgeBases(
          force ? { ...(kbQuery ?? {}), force: true } : kbQuery,
        );
        if (!kbProbeAliveRef.current) return;
        setSelfKbs(Array.isArray(list) ? list : []);
        setSelfKbError(false);
      } catch {
        if (!kbProbeAliveRef.current) return;
        setSelfKbError(true);
      } finally {
        kbProbingRef.current = false;
        if (kbProbeAliveRef.current) setSelfKbLoading(false);
      }
    },
    [workspaceId],
  );

  const effectiveKnowledgeBases =
    knowledgeBases.length > 0 ? knowledgeBases : selfKbs;
  const effectiveKbLoading =
    knowledgeBasesLoading !== undefined
      ? knowledgeBasesLoading
      : selfKbLoading;
  const effectiveKbError =
    knowledgeBasesError !== undefined ? knowledgeBasesError : selfKbError;

  const handleKnowledgeSelectorOpen = useCallback(() => {
    if (
      knowledgeBasesLoading === undefined &&
      knowledgeBases.length === 0 &&
      selfKbs.length === 0 &&
      (kbProbedWorkspaceRef.current !== (workspaceId ?? "") || selfKbError)
    ) {
      kbProbedWorkspaceRef.current = workspaceId ?? "";
      void runKbProbe(false);
    }
  }, [
    knowledgeBases.length,
    knowledgeBasesLoading,
    runKbProbe,
    selfKbError,
    selfKbs.length,
    workspaceId,
  ]);

  const handleRetryKnowledgeBases = useCallback(() => {
    if (onRefreshKnowledgeBases) {
      onRefreshKnowledgeBases();
      return;
    }
    void runKbProbe(true);
  }, [onRefreshKnowledgeBases, runKbProbe]);
  const [voiceRawTranscript, setVoiceRawTranscript] = useState<string | null>(null);
  const [voiceStructureDismissed, setVoiceStructureDismissed] = useState(false);
  const [mathPaletteOpen, setMathPaletteOpen] = useState(false);
  const [mathEditTarget, setMathEditTarget] = useState<MathFormulaEditTarget | null>(null);
  const mathPaletteRef = useRef<HTMLDivElement | null>(null);
  const { value: pageCustomization } = usePageCustomization();
  const controls = customizable ? pageCustomization.chat.controls : undefined;
  const [hasContent, setHasContent] = useState(false);
  useEffect(() => {
    onHasContentChange?.(hasContent);
  }, [hasContent, onHasContentChange]);
  useEffect(() => {
    draftSignal?.set(Boolean(draftTextRef.current.trim()));
  }, [draftSignal]);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const restoreFocusOnReturnRef = useRef(false);
  const inputHandleRef = useRef<ComposerInputHandle>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const draftAttachmentsRef = useRef(attachments);
  const addDraftFilesRef = useRef(onAddFiles);
  useEffect(() => {
    draftAttachmentsRef.current = attachments;
  }, [attachments]);
  useEffect(() => {
    addDraftFilesRef.current = onAddFiles;
  }, [onAddFiles]);
  const restoredDraftRef = useRef(false);
  const restoreFailedRef = useRef(false);
  const draftSaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const draftDirtyRef = useRef(false);
  const draftRevisionRef = useRef(0);
  const draftLocationRef = useRef<WorkspaceDraftLocation | null>(null);
  const draftTextRef = useRef("");
  const interactedBeforeRestoreRef = useRef(false);
  const restoreBaseRef = useRef<WorkspaceDraft | undefined | null>(null);
  const suppressDraftSaveRef = useRef(false);

  // Capture before debounce and queueing. A later mount can have the same
  // owner and location but must never accept a callback from this mount.
  const [draftVersion] = useState(recoveryPrincipalVersion);
  const readWorkspaceDraft = useCallback((workspace: string, path: string) =>
    draftVersion === recoveryPrincipalVersion() ? readDraft(workspace, path) : Promise.resolve(undefined),
  [draftVersion]);
  const saveWorkspaceDraft = useCallback((draft: WorkspaceDraft, workspace: string, path: string) =>
    draftVersion === recoveryPrincipalVersion() ? saveDraft(draft, workspace, path) : Promise.resolve(),
  [draftVersion]);
  const draftWritesRef = useRef<Promise<void>>(Promise.resolve());
  const enqueueDraftWrite = useCallback((write: () => Promise<void>) => {
    const pending = draftWritesRef.current.catch(() => {}).then(write);
    draftWritesRef.current = pending;
    return pending;
  }, []);

  const collectDraft = useCallback(
    (): WorkspaceDraft => ({
      // Keep the last value in a ref: the imperative handle may already be
      // detached when the unmount cleanup runs.
      text: draftTextRef.current,
      attachments: draftAttachmentsRef.current.map(
        ({ filename, base64, mimeType }) => ({ filename, base64, mimeType }),
      ),
    }),
    [],
  );

  const cancelDraftSave = useCallback(() => {
    if (draftSaveTimerRef.current) {
      clearTimeout(draftSaveTimerRef.current);
      draftSaveTimerRef.current = null;
    }
    draftDirtyRef.current = false;
  }, []);

  const saveDraftInBackground = useCallback(async () => {
    if (!draftDirtyRef.current) return;
    const location = draftLocationRef.current;
    if (!location) return;
    const draft = collectDraft();
    draftDirtyRef.current = false;
    try {
      await enqueueDraftWrite(async () => {
      if (restoreFailedRef.current) {
        // The stored draft never reached the composer; merge instead of
        // overwriting it with only what was typed after the failure.
        if (restoreBaseRef.current === null) {
          restoreBaseRef.current = await readWorkspaceDraft(
            location.workspaceId,
            location.pathname,
          );
        }
        const base = restoreBaseRef.current;
        await saveWorkspaceDraft(
          {
            text: [base?.text, draft.text].filter(Boolean).join("\n"),
            attachments: [...(base?.attachments ?? []), ...draft.attachments],
          },
          location.workspaceId,
          location.pathname,
        );
      } else {
        await saveWorkspaceDraft(draft, location.workspaceId, location.pathname);
      }
      });
    } catch (error) {
      draftDirtyRef.current = true;
      console.warn("[ChatComposer] workspace draft autosave failed", error);
    }
  }, [collectDraft, enqueueDraftWrite, readWorkspaceDraft, saveWorkspaceDraft]);

  const scheduleDraftSave = useCallback(() => {
    if (!restoredDraftRef.current && !restoreFailedRef.current) return;
    draftDirtyRef.current = true;
    if (draftSaveTimerRef.current) clearTimeout(draftSaveTimerRef.current);
    draftSaveTimerRef.current = setTimeout(() => {
      draftSaveTimerRef.current = null;
      void saveDraftInBackground();
    }, 500);
  }, [saveDraftInBackground]);
  useEffect(() => {
    let alive = true;
    const location = currentWorkspaceDraftLocation();
    draftLocationRef.current = location;
    const restore = readWorkspaceDraft(location.workspaceId, location.pathname);
    if (!restoredDraftRef.current) {
      void restore
        .then((draft) => {
          if (!alive || draftVersion !== recoveryPrincipalVersion() || restoredDraftRef.current) return;
          restoredDraftRef.current = true;
          if (!draft) {
            if (interactedBeforeRestoreRef.current) scheduleDraftSave();
            return;
          }
          const current = inputHandleRef.current?.getValue() || "";
          const restoredText = current ? `${draft.text}\n${current}` : draft.text;
          draftTextRef.current = restoredText;
          // Restoring is not user input; don't queue a save that would write
          // the draft straight back to storage.
          suppressDraftSaveRef.current = true;
          inputHandleRef.current?.setValue(restoredText);
          queueMicrotask(() => {
            suppressDraftSaveRef.current = false;
          });
          if (interactedBeforeRestoreRef.current) scheduleDraftSave();
          const files = draft.attachments
            .filter((item) => item.base64)
            .map((item) => {
              const bytes = Uint8Array.from(atob(item.base64!), (char) =>
                char.charCodeAt(0),
              );
              return new File([bytes], item.filename, {
                type: item.mimeType || "application/octet-stream",
              });
            });
          if (files.length) addDraftFilesRef.current(files);
        })
        .catch((error) => {
          if (!alive) return;
          restoreFailedRef.current = true;
          console.warn(
            "[ChatComposer] workspace draft restore failed; keeping the stored draft untouched",
            error,
          );
        });
    }
    // The stored draft never made it into the composer, so saving the composer
    // as-is could clobber it. Skip when nothing new was typed; otherwise merge
    // the new input on top of the stored draft. If even the re-read fails,
    // reject the switch (as on main) instead of losing the new input.
    const saveAfterFailedRestore = () => {
      restoreFailedRef.current = true;
      const draft = collectDraft();
      if (!draft.text && !draft.attachments.length) return Promise.resolve();
      const merge = (stored?: WorkspaceDraft) =>
        saveWorkspaceDraft({
          text: [stored?.text, draft.text].filter(Boolean).join("\n"),
          attachments: [...(stored?.attachments ?? []), ...draft.attachments],
        }, location.workspaceId, location.pathname);
      // Re-read only once per mount so a retried switch merges the original
      // stored draft instead of re-appending the composer to itself. Autosave
      // shares the same cache: it may already have written base + typed text.
      if (restoreBaseRef.current !== null) return merge(restoreBaseRef.current);
      return readWorkspaceDraft(location.workspaceId, location.pathname).then((stored) => {
        restoreBaseRef.current = stored ?? { text: "", attachments: [] };
        return merge(restoreBaseRef.current);
      });
    };
    const save = (event: Event) => {
      (event as CustomEvent<Promise<void>[]>).detail.push(
        enqueueDraftWrite(async () => {
          // The switch (and any draft transfer before navigation) must wait
          // for older autosaves, including their asynchronous identity reads.
          await restore.catch(() => { restoreFailedRef.current = true; });
          const revision = draftRevisionRef.current;
          if (restoreFailedRef.current) {
            await saveAfterFailedRestore();
          } else {
            await saveWorkspaceDraft(collectDraft(), location.workspaceId, location.pathname);
          }
          // A successful switch already persisted this revision. Do not let
          // unmount restore a source draft that beforeNavigate just moved.
          // If the user typed while the save ran, keep that newer input dirty.
          if (draftRevisionRef.current === revision) cancelDraftSave();
        }),
      );
    };
    window.addEventListener("deeptutor:before-workspace-switch", save);
    window.addEventListener(BEFORE_FAMILY_CHANGE, save);
    return () => {
      alive = false;
      window.removeEventListener("deeptutor:before-workspace-switch", save);
      window.removeEventListener(BEFORE_FAMILY_CHANGE, save);
      if (draftSaveTimerRef.current) {
        clearTimeout(draftSaveTimerRef.current);
        draftSaveTimerRef.current = null;
      }
      if (!draftDirtyRef.current) return;
      if (restoredDraftRef.current || restoreFailedRef.current) {
        void saveDraftInBackground();
        return;
      }
      // The composer unmounted before the stored draft arrived. Merge it with
      // whatever was typed so neither side is lost.
      void enqueueDraftWrite(async () => {
        let draft: WorkspaceDraft | undefined;
        try {
          draft = await restore;
        } catch {
          if (draftDirtyRef.current) await saveAfterFailedRestore();
          return;
        }
        if (!draftDirtyRef.current) return;
        const current = collectDraft();
        await saveWorkspaceDraft({
          text: [draft?.text, current.text].filter(Boolean).join("\n"),
          attachments: [...(draft?.attachments ?? []), ...current.attachments],
        }, location.workspaceId, location.pathname);
      }).catch((error) => {
        console.warn("[ChatComposer] could not preserve draft after unmount", error);
      });
    };
  }, [cancelDraftSave, collectDraft, draftVersion, enqueueDraftWrite, readWorkspaceDraft,
    saveDraftInBackground, saveWorkspaceDraft, scheduleDraftSave]);

  // Attachments are part of the same draft. Their signature is a cheap way to
  // react to add/remove without re-saving on every parent render.
  const attachmentSignature = attachments
    .map((item) => `${item.filename}:${item.base64?.length ?? 0}:${item.mimeType ?? ""}`)
    .join("|");
  const attachmentsInitializedRef = useRef(false);
  useEffect(() => {
    if (!attachmentsInitializedRef.current) {
      attachmentsInitializedRef.current = true;
      return;
    }
    if (suppressDraftSaveRef.current) return;
    draftRevisionRef.current += 1;
    if (!restoredDraftRef.current && !restoreFailedRef.current) {
      interactedBeforeRestoreRef.current = true;
      draftDirtyRef.current = true;
      return;
    }
    draftLocationRef.current = currentWorkspaceDraftLocation();
    scheduleDraftSave();
  }, [attachmentSignature, scheduleDraftSave]);

  // Flush through the same serial queue as autosave and sent-draft cleanup.
  useEffect(() => {
    const flush = () => { void saveDraftInBackground(); };
    const hide = () => { if (document.visibilityState === "hidden") flush(); };
    window.addEventListener("pagehide", flush);
    document.addEventListener("visibilitychange", hide);
    return () => {
      window.removeEventListener("pagehide", flush);
      document.removeEventListener("visibilitychange", hide);
    };
  }, [saveDraftInBackground]);

  useEffect(() => {
    if (!prefillInputRef) return;
    prefillInputRef.current = (text: string) => {
      inputHandleRef.current?.setValue(text);
    };
    return () => {
      if (prefillInputRef) prefillInputRef.current = null;
    };
  }, [prefillInputRef]);

  useEffect(() => {
    if (!insertMathItemRef) return;
    insertMathItemRef.current = (item, options) => {
      inputHandleRef.current?.insertMathItem?.(item, options);
    };
    return () => {
      if (insertMathItemRef) insertMathItemRef.current = null;
    };
  }, [insertMathItemRef]);

  useEffect(() => {
    if (!openMathPaletteRef) return;
    openMathPaletteRef.current = () => {
      setToolsOpen(false);
      setMathEditTarget(null);
      setMathPaletteOpen(true);
    };
    return () => {
      if (openMathPaletteRef) openMathPaletteRef.current = null;
    };
  }, [openMathPaletteRef]);

  // Microphone → speech-to-text. Appends the transcript to whatever is already
  // in the composer so a dictated phrase can be combined with typed text.
  const handleTranscript = useCallback((text: string) => {
    const current = inputHandleRef.current?.getValue() || "";
    const next = current.trim() ? `${current.trimEnd()} ${text}` : text;
    inputHandleRef.current?.setValue(next);
    draftTextRef.current = next;
    const nextHasContent = Boolean(next.trim());
    draftSignal?.set(nextHasContent);
    setHasContent(nextHasContent);
    if (hasVoiceStructureLength(next)) {
      setVoiceRawTranscript(next);
      setVoiceStructureDismissed(false);
    }
  }, [draftSignal]);
  const recorder = useVoiceRecorder(handleTranscript, {
    enableAltV: true,
    disabled: isStreaming,
  });

  const handlePickFiles = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const handleFileInputChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const picked = Array.from(event.target.files ?? []);
      if (picked.length) onAddFiles(picked);
      // Reset so picking the same file twice still triggers `change`.
      event.target.value = "";
    },
    [onAddFiles],
  );

  const focusTextarea = useCallback(() => {
    requestAnimationFrame(() => textareaRef.current?.focus());
  }, []);

  useEffect(() => {
    if (!focusInputRef) return;
    focusInputRef.current = focusTextarea;
    return () => {
      focusInputRef.current = null;
    };
  }, [focusInputRef, focusTextarea]);

  useEffect(() => {
    if (!openTextbookRef) return;
    openTextbookRef.current = () => {
      onSetSpaceMenuOpen(true);
      setAttachTextbookOpen(true);
    };
    return () => {
      openTextbookRef.current = null;
    };
  }, [onSetSpaceMenuOpen, openTextbookRef]);

  useEffect(() => {
    onReady?.();
  }, [onReady]);

  useEffect(() => {
    const rememberFocus = () => {
      restoreFocusOnReturnRef.current =
        document.activeElement === textareaRef.current;
    };
    const restoreFocus = () => {
      if (
        restoreFocusOnReturnRef.current &&
        document.visibilityState === "visible"
      ) {
        focusTextarea();
      }
    };

    window.addEventListener("blur", rememberFocus);
    window.addEventListener("focus", restoreFocus);
    document.addEventListener("visibilitychange", restoreFocus);
    return () => {
      window.removeEventListener("blur", rememberFocus);
      window.removeEventListener("focus", restoreFocus);
      document.removeEventListener("visibilitychange", restoreFocus);
    };
  }, [focusTextarea]);

    // The textbook/resume actions lead the start screen. Explicit composer
    // commands still focus the editor; opening Home should not scroll to it
    // or raise the phone keyboard before the learner has chosen a task.

  const handleSelectCapability = useCallback(
    (value: string) => {
      onSelectCapability(value);
    },
    [onSelectCapability],
  );

  // Functional-update form keeps `handleInputChange` identity stable across
  // every keystroke (no `hasContent` in deps), so the memoized ComposerInput
  // doesn't get re-rendered just because we observed a content-empty toggle.
  const handleInputChange = useCallback((val: string) => {
    draftTextRef.current = val;
    const next = !!val.trim();
    draftSignal?.set(next);
    startTransition(() => {
      setHasContent((prev) => (prev === next ? prev : next));
      if (!next) {
        setVoiceRawTranscript(null);
        setVoiceStructureDismissed(false);
      }
    });
    if (suppressDraftSaveRef.current) return;
    draftRevisionRef.current += 1;
    if (!restoredDraftRef.current && !restoreFailedRef.current) {
      interactedBeforeRestoreRef.current = true;
      draftDirtyRef.current = true;
      return;
    }
    draftLocationRef.current = currentWorkspaceDraftLocation();
    scheduleDraftSave();
  }, [draftSignal, scheduleDraftSave]);

  const handleToggleMathPalette = useCallback(() => {
    setMathEditTarget(null);
    setMathPaletteOpen((prev) => !prev);
  }, []);

  const handleEditMathFormula = useCallback(
    (target: MathFormulaEditTarget) => {
      setToolsOpen(false);
      setMathEditTarget(target);
      setMathPaletteOpen(true);
    },
    [],
  );

  const doSend = useCallback(
    (content: string) => {
      // Keyboard and button submissions share the same admission checks.
      // A refused submission must leave the draft in the input.
      if (inputDisabled) return false;
      // A surface that queues accepts a message mid-turn.
      if (isStreaming && !awaitingUserReply && !queueWhileStreaming) return false;
      if (capabilityNeedsConfig && !capabilityConfigConfirmed) {
        onRequestConfigConfirm();
        return false;
      }
      const location = draftLocationRef.current ?? currentWorkspaceDraftLocation();
      const activeLens = pendingLens;
      const sendResult = activeLens
        ? onSend(content, { pedagogyTurn: { cognitive_lens: activeLens } })
        : onSend(content);
      if (sendResult === false) return false;
      const clearPersistedDraft = () => {
        if (restoredDraftRef.current && !restoreFailedRef.current) {
          void enqueueDraftWrite(() => saveWorkspaceDraft(
            { text: "", attachments: [] }, location.workspaceId, location.pathname,
          )).catch(() => {});
        }
      };
      const restoreFailedDraft = () => {
        if (!content) return;
        const currentText = inputHandleRef.current?.getValue() ?? "";
        if (!currentText) {
          inputHandleRef.current?.setValue(content);
          draftTextRef.current = content;
          setHasContent(Boolean(content.trim()));
          draftSignal?.set(Boolean(content.trim()));
          if (activeLens) setPendingLens(activeLens);
        }
      };
      const isAsyncSend = Boolean(
        sendResult &&
          typeof (sendResult as Promise<unknown>).then === "function",
      );
      if (isAsyncSend) {
        void (sendResult as Promise<unknown>).then(
          (resolved) => {
            if (resolved === false) {
              restoreFailedDraft();
            } else {
              clearPersistedDraft();
            }
          },
          () => {
            restoreFailedDraft();
          },
        );
      } else {
        // The turn runtime owns rejected/failed submissions. Clear only the
        // hydrated composer draft, after any older autosave finishes.
        clearPersistedDraft();
      }
      if (activeLens) setPendingLens(null);
      draftSignal?.set(false);
      setHasContent(false);
      setVoiceRawTranscript(null);
      setVoiceStructureDismissed(false);
      // Suppress the draft save that the clear below would otherwise queue:
      // the message is sent, so there is nothing left to restore.
      suppressDraftSaveRef.current = true;
      inputHandleRef.current?.clear();
      draftTextRef.current = "";
      queueMicrotask(() => {
        suppressDraftSaveRef.current = false;
      });
      cancelDraftSave();
      // Sending can move focus to the button or rerender the empty-state
      // composer into the conversation layout. Restore it after that update
      // so the user can keep typing, including after switching back to the tab.
      focusTextarea();
      return true;
    },
    [awaitingUserReply, capabilityConfigConfirmed, capabilityNeedsConfig,
      cancelDraftSave, draftSignal, enqueueDraftWrite, focusTextarea, inputDisabled, isStreaming,
      onRequestConfigConfirm, onSend, pendingLens, queueWhileStreaming, saveWorkspaceDraft],
  );

  // The post-login toast offers "Resend" for a message that was typed while the
  // session had expired. That message never reached the workspace as a failed
  // submission, so the retry has to come from here — this is the component that
  // can read the box and submit it exactly the way Enter does.
  useEffect(() => {
    return registerChatDraftSender(
      () => Boolean(doSend(inputHandleRef.current?.getValue() ?? "")),
      () => Boolean((inputHandleRef.current?.getValue() ?? "").trim()),
    );
  }, [doSend]);

  const { board: taskBoard } = useTaskBoard();
  const linkedTaskIds = taskSessionId
    ? sessionTaskLinks(taskBoard, taskSessionId, workspaceId ?? "")?.task_ids ?? []
    : draftTaskIds;
  const taskPanelPending = useRef(false);
  useEffect(() => {
    // Let users finish selecting tasks before the viewer changes the layout.
    if (taskPanelPending.current && !spaceMenuOpen && !personaSelectorOpen) {
      taskPanelPending.current = false;
      onTasksLinked?.();
    }
  }, [spaceMenuOpen, personaSelectorOpen, onTasksLinked]);

  const hasReferences =
    !!linkedTaskIds.length ||
    !!attachments.length ||
    !!selectedBookReferences.length ||
    !!selectedReadingReferences.length ||
    !!selectedNotebookRecords.length ||
    !!selectedHistorySessions.length ||
    !!selectedAgentSessions.length ||
    !!selectedQuestionEntries.length ||
    !!selectedPersona ||
    !!selectedMemoryFiles.length;

  // `capabilityNeedsConfig && !capabilityConfigConfirmed` blocks send so the
  // user has to click *Confirm* in the right-side Activity panel first.
  // Clicking the send button while in this state surfaces the config card
  // (via `onRequestConfigConfirm`) instead of silently doing nothing.
  const isConfigBlocked = capabilityNeedsConfig && !capabilityConfigConfirmed;
  const hasIntent = hasContent || hasReferences;
  const showPet = pet && !docked;
  const readingDock = Boolean(docked && scopeSelector);
  const [expandedTools, setExpandedTools] = useState(false);
  // A turn paused on a question is technically still streaming, but the only
  // thing that can move it forward is the user's answer. Locking the composer
  // there made the interactive card the ONLY way to answer — and left the
  // learner with no way out at all if the card failed to render.
  // Where the surface can hold messages for a running turn, a message typed
  // mid-turn is sent (queued) and Stop moves to a button of its own.
  const queuing = Boolean(queueWhileStreaming) && isStreaming && !awaitingUserReply;
  const streamingBlocksSend = isStreaming && !awaitingUserReply && !(queuing && hasIntent);
  const canSend =
    hasIntent && !streamingBlocksSend && !isConfigBlocked && !inputDisabled;

  // `blocked` only exists once there is intent: without it the button stays
  // `idle` so an empty composer doesn't present a live send affordance. That
  // makes intent — not `canSend` — the thing that decides interactivity, so
  // the `blocked` state can stay clickable and surface the config card.
  const sendState: SendState = streamingBlocksSend
    ? "streaming"
    : !hasIntent || inputDisabled
      ? "idle"
      : isConfigBlocked
        ? "blocked"
        : "ready";

  const spaceSelectionCounts = useMemo<SpaceSelectionCounts>(
    () => ({
      attachments: attachments.length,
      knowledge: selectedKnowledgeBases.length,
      chatHistory: selectedHistorySessions.length,
      books: selectedBookReferences.reduce(
        (total, ref) => total + ref.pages.length,
        0,
      ),
      reading: selectedReadingReferences.reduce(
        (total, reference) => total + reference.units.length,
        0,
      ),
      notebooks: selectedNotebookRecords.length,
      questionBank: selectedQuestionEntries.length,
      persona: selectedPersona ? 1 : 0,
      memory: selectedMemoryFiles.length,
    }),
    [
      attachments.length,
      selectedKnowledgeBases.length,
      selectedHistorySessions.length,
      selectedBookReferences,
      selectedReadingReferences,
      selectedNotebookRecords.length,
      selectedQuestionEntries.length,
      selectedPersona,
      selectedMemoryFiles.length,
    ],
  );
  // One selection summary for files, references, and conversation resources.
  const contextTreeItems = useMemo<ContextTreeItem[]>(
    () => [
      // L1: the book the reader has open, shown *as* the book rather than as a
      // library pick. Its × dismisses the inheritance; the turn then runs
      // ungrounded and the no-textbook guard takes over.
      ...(inheritedBook
        ? [
            {
              key: `kb-inherited-${inheritedBook.name}`,
              icon: BookOpen,
              kind: t("This book (auto)"),
              label: inheritedBook.name,
              showKind: true,
              onRemove: inheritedBook.onDismiss,
            },
          ]
        : []),
      // L2: the workspace default textbook. Shown only while the learner has not
      // picked a knowledge base themselves — an explicit pick always outranks the
      // default, and its × (below) turns the default off for this conversation.
      ...(defaultBook && selectedKnowledgeBases.length === 0
        ? [
            {
              key: `kb-default-${defaultBook.name}`,
              icon: BookOpen,
              kind: t("Default"),
              label: defaultBook.name,
              showKind: true,
              onRemove: defaultBook.onDismiss,
            },
          ]
        : []),
      // Quotes are drawn as passages above the input, not listed as files.
      ...attachments.flatMap((file, index): ContextTreeItem[] => {
        if (isQuoteAttachment(file)) return [];
        const epub = isEpubFile({ name: file.filename, type: file.mimeType });
        return [
          {
            key: `file-${index}`,
            icon: epub ? BookOpen : Paperclip,
            kind: epub ? t("wave2Docs.epubBadge") : t("Attach files"),
            label: file.filename,
            showKind: epub || undefined,
            thumbnailUrl:
              file.type === "image" ? file.previewUrl : undefined,
            onClick: () => onPreviewAttachment?.(index),
            onRemove: () => onRemoveAttachment(index),
          },
        ];
      }),
      ...selectedKnowledgeBases.map((id): ContextTreeItem => ({
        key: `kb-${id}`,
        icon: Database,
        kind: t("Knowledge"),
        label:
          effectiveKnowledgeBases.find((kb) => knowledgeBaseRef(kb) === id)
            ?.name || id,
        onRemove: () => onToggleKB(id),
      })),
      ...selectedBookReferences.map((book): ContextTreeItem => ({
        key: `book-${book.bookId}`,
        icon: BookOpen,
        kind: t("Book"),
        label: `${book.bookTitle} (${book.pages.length})`,
        onRemove: () => onRemoveBookReference(book.bookId),
      })),
      ...selectedReadingReferences.map((material): ContextTreeItem => ({
        key: `reading-${material.materialId}-r${material.revision}`,
        icon: BookMarked,
        kind: t("Reading"),
        label: `${material.materialTitle} (${material.units.length})`,
        onRemove: onRemoveReadingReference
          ? () => onRemoveReadingReference(material.materialId)
          : undefined,
      })),
      ...notebookReferenceGroups.map((group): ContextTreeItem => ({
        key: `nb-${group.notebookId}`,
        icon: BookOpen,
        kind: t("Notebook"),
        label: `${group.notebookName} (${group.count})`,
        onRemove: () => onRemoveNotebook(group.notebookId),
      })),
      ...selectedHistorySessions.map((session): ContextTreeItem => ({
        key: `hist-${session.sessionId}`,
        icon: MessageSquare,
        kind: t("Chat History"),
        label: session.title,
        onRemove: () => onRemoveHistory(session.sessionId),
      })),
      ...selectedAgentSessions.map((session): ContextTreeItem => ({
        key: `agent-${session.sessionId}`,
        icon: Bot,
        kind: t("My Agents"),
        label: session.title,
        onRemove: () => onRemoveAgent(session.sessionId),
      })),
      ...selectedQuestionEntries.map((entry): ContextTreeItem => ({
        key: `q-${entry.id}`,
        icon: ClipboardList,
        kind: t("Question Bank"),
        label: entry.question,
        onRemove: () => onRemoveQuestion(entry.id),
      })),
      ...(selectedPersona
        ? [
            {
              key: "persona",
              icon: UserRound,
              kind: t("Persona"),
              label: selectedPersona,
              onRemove: onClearPersona,
            } satisfies ContextTreeItem,
          ]
        : []),
      ...selectedMemoryFiles.map((file): ContextTreeItem => ({
        key: `mem-${file}`,
        icon: Brain,
        kind: t("Memory"),
        label: file === "summary" ? t("Summary") : t("Profile"),
        onRemove: () => onToggleMemoryFile(file),
      })),
    ],
    [
      attachments,
      defaultBook,
      effectiveKnowledgeBases,
      inheritedBook,
      notebookReferenceGroups,
      onClearPersona,
      onPreviewAttachment,
      onRemoveAgent,
      onRemoveAttachment,
      onRemoveBookReference,
      onRemoveHistory,
      onRemoveNotebook,
      onRemoveQuestion,
      onRemoveReadingReference,
      onToggleKB,
      onToggleMemoryFile,
      selectedAgentSessions,
      selectedBookReferences,
      selectedHistorySessions,
      selectedKnowledgeBases,
      selectedMemoryFiles,
      selectedPersona,
      selectedQuestionEntries,
      selectedReadingReferences,
      t,
    ],
  );

  // Chat defaults strictly to plain conversation mode (mode switcher UI removed).
  const trayMode: TrayMode | undefined = undefined;
  // Create mode's own chip reads "Create Skill" / "Create Persona" and comes
  // before even the mode token: picking a kind already forced the mode back
  // to plain chat (see `trayCreate.onChange`), so the two never coexist, but
  // this keeps the ordering right the instant a mode is chosen afterwards —
  // which itself clears create mode (`onSelectCapability` in the parent).
  const createKindDef = isCreationKind(createTarget) ? CREATE_KINDS[createTarget] : null;
  const createToken: LeadToken[] =
    onCreateTargetChange && createKindDef
      ? [
          {
            key: `create:${createKindDef.kind}`,
            icon: PencilRuler,
            kind: t("Create"),
            prefix: t("Create"),
            label: t(createKindDef.labelKey),
            onRemove: () => onCreateTargetChange(null),
          },
        ]
      : [];
  const trayCreate: TrayCreate | undefined = onCreateTargetChange
    ? {
        value: createTarget,
        onChange: (kind) => {
          onCreateTargetChange(kind);
          // Create mode only makes sense on the plain chat loop.
          if (kind) handleSelectCapability("");
        },
      }
    : undefined;
  const leadTokens: LeadToken[] = [
    ...createToken,
    ...(resourceSelection && onResourceSelectionChange
      ? [
          ...resourceSelection.skills.map((id): LeadToken => ({
            key: `skill:${id}`,
            icon: Wand2,
            kind: t("Skills"),
            label: resourceCatalog?.skills.find((option) => option.id === id)?.name || id,
            onRemove: () =>
              onResourceSelectionChange({
                ...resourceSelection,
                skills: resourceSelection.skills.filter((value) => value !== id),
              }),
          })),
          ...resourceSelection.mcp.map((id): LeadToken => ({
            key: `mcp:${id}`,
            icon: Plug,
            kind: t("composer.tray.connectors"),
            label: resourceCatalog?.mcp.find((option) => option.id === id)?.name || id,
            onRemove: () =>
              onResourceSelectionChange({
                ...resourceSelection,
                mcp: resourceSelection.mcp.filter((value) => value !== id),
              }),
          })),
        ]
      : []),
  ];
  const answerMode: AnswerModeProps | undefined =
    onPersonaSelectionChange
      ? {
          persona: onPersonaSelectionChange
            ? { value: personaSelection ?? "", onChange: onPersonaSelectionChange }
            : undefined,
          // `/persona` opens this list; only when the parent can hear it close.
          open: onPersonaSelectorOpenChange ? Boolean(personaSelectorOpen) : undefined,
          onOpenChange: onPersonaSelectorOpenChange ? (open) => {
            if (open) { onSetSpaceMenuOpen(false); setAttachTextbookOpen(false); }
            onPersonaSelectorOpenChange(open);
          } : undefined,
        }
      : undefined;
  const handleManualSend = useCallback(() => {
    if (inputDisabled) return;
    if (isConfigBlocked) {
      // Don't silently fail — surface the config card so the user knows
      // they need to confirm settings first.
      onRequestConfigConfirm();
      return;
    }
    if (!canSend) return;
    const content = inputHandleRef.current?.getValue() || "";
    doSend(content);
  }, [canSend, doSend, inputDisabled, isConfigBlocked, onRequestConfigConfirm]);

  // One button, so one handler: mid-turn the same control cancels — except
  // while the turn is waiting on the user, where sending IS how it continues.
  const handleSendButtonClick = useCallback(() => {
    if (streamingBlocksSend) {
      onCancelStreaming();
      return;
    }
    handleManualSend();
  }, [handleManualSend, streamingBlocksSend, onCancelStreaming]);

  const sendLabel =
    sendState === "streaming"
      ? t("Stop generating")
      : awaitingUserReply
        ? t("Send answer")
        : queuing
          ? t("Queue message")
          : t("Send");
  const sendTitle =
    sendState === "blocked"
      ? t("Confirm settings on the right to send.")
      : sendLabel;

  // The panel holds materials only; skills, connectors and how to answer live
  // in the tray under the box. Omitted catalogs stay hidden.
  const resourceItems: ComposerResourceItem[] = [];
  if (taskSessionId || onDraftTaskIdsChange) {
    resourceItems.push({
      key: "tasks",
      group: "Reference materials",
      label: t("tasks.linked"),
      icon: ClipboardList,
      count: linkedTaskIds.length,
      summary: linkedTaskIds.length ? `${linkedTaskIds.length} ${t("selected")}` : undefined,
      node: (
        <TaskLinkSelector
          sessionId={taskSessionId}
          workspaceId={workspaceId ?? ""}
          draftTaskIds={draftTaskIds}
          onDraftChange={onDraftTaskIdsChange}
          onLinked={() => {
            taskPanelPending.current = true;
          }}
        />
      ),
    });
  }
  if (onToggleKB) {
    resourceItems.push({
      key: "knowledge",
      group: "Reference materials",
      summary: selectedKnowledgeBases.length
        ? `${selectedKnowledgeBases.length} ${t("selected")}`
        : effectiveKnowledgeBases.length > 0
          ? t("Default")
          : knowledgeBasesLoading
            ? t("Loading")
            : t("No KB"),
      onClear: selectedKnowledgeBases.length
        ? () => [...selectedKnowledgeBases].forEach(onToggleKB)
        : undefined,
      label: t("Knowledge"),
      icon: Database,
      count: selectedKnowledgeBases.length,
      node: (
        <KnowledgeSelector
          knowledgeBases={effectiveKnowledgeBases}
          selected={selectedKnowledgeBases}
          loading={effectiveKbLoading}
          error={effectiveKbError}
          onRetry={handleRetryKnowledgeBases}
          onOpen={handleKnowledgeSelectorOpen}
          onToggle={onToggleKB}
          onAfterSelect={() => {
            onSetSpaceMenuOpen(false);
            setAttachTextbookOpen(false);
          }}
          embedded
        />
      ),
    });
  }

  // The "+" disclosure: Esc and an outside click both put the rail away, and
  // focus returns to the button so Tab order does not restart at the top.
  useEffect(() => {
    if (!toolsOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        setToolsOpen(false);
        toolsRef.current?.querySelector<HTMLButtonElement>("button[data-tools-trigger]")?.focus();
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      if (!toolsRef.current?.contains(event.target as Node)) setToolsOpen(false);
    };
    window.addEventListener("keydown", onKeyDown, true);
    window.addEventListener("pointerdown", onPointerDown, true);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("pointerdown", onPointerDown, true);
    };
  }, [toolsOpen]);

  useEffect(() => {
    if (!tuningOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        setTuningOpen(false);
        tuningRef.current?.querySelector("button")?.focus({ preventScroll: true });
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      if (!tuningRef.current?.contains(event.target as Node)) setTuningOpen(false);
    };
    window.addEventListener("keydown", onKeyDown, true);
    window.addEventListener("pointerdown", onPointerDown, true);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("pointerdown", onPointerDown, true);
    };
  }, [tuningOpen]);

  useEffect(() => {
    if (!mathPaletteOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      const path = event.composedPath?.() ?? [];
      if (
        path.some(
          (n) =>
            n instanceof HTMLElement &&
            (n.getAttribute("data-math-symbol-palette") === "true" ||
              n.getAttribute("data-math-chip") === "true" ||
              n.getAttribute("data-testid") === "inline-math-rich-editor"),
        )
      ) {
        return;
      }
      if (mathPaletteRef.current && (path.includes(mathPaletteRef.current) || (target && mathPaletteRef.current.contains(target)))) return;
      if (textareaRef.current && target && textareaRef.current.contains(target)) return;
      setMathPaletteOpen(false);
      setMathEditTarget(null);
    };
    window.addEventListener("pointerdown", onPointerDown, true);
    return () => window.removeEventListener("pointerdown", onPointerDown, true);
  }, [mathPaletteOpen]);

  // The reader's inherited book is already the active scope. Keep its
  // dismiss action in that row, even when the full attachment tray is empty.
  const scopeBook = readingDock && contextTreeItems.length === 1 ? inheritedBook : null;
  const resourcesButton = (
                  <ComposerResources
                    selectedCount={contextTreeItems.length}
                    items={resourceItems}
                    open={spaceMenuOpen}
                    onOpenChange={(open) => {
                      onSetSpaceMenuOpen(open);
                      if (open) onPersonaSelectorOpenChange?.(false);
                      if (!open) setAttachTextbookOpen(false);
                    }}
                    requestedKey={attachTextbookOpen ? "knowledge" : undefined}
                    onBack={() => {
                      setAttachTextbookOpen(false);
                    }}
                    triggerRef={spaceBtnRef}
                    directTriggerRef={attachTextbookOpen ? textbookTrigger : undefined}
                    panelRef={spaceMenuRef}
                    materials={(query) => (
                      <ChatSpaceMenu
                        variant="resources"
                        query={query}
                        selectedCounts={spaceSelectionCounts}
                        knowledgeAvailable={false}
                        personaAvailable={!onPersonaSelectionChange}
                        readingAvailable={Boolean(onSelectReadingPicker)}
                        onSelectItem={(key) => {
                          onSetSpaceMenuOpen(false);
                          onPersonaSelectorOpenChange?.(false);
                          if (key === "attach") handlePickFiles();
                          else if (key === "chat_history")
                            onSelectHistoryPicker();
                          else if (key === "books") onSelectBookPicker();
                          else if (key === "reading") onSelectReadingPicker?.();
                          else if (key === "notebooks") onSelectNotebookPicker();
                          else if (key === "question_bank")
                            onSelectQuestionBankPicker();
                          else if (key === "persona") onSelectPersonaPicker();
                          else if (key === "memory") onSelectMemoryPicker();
                        }}
                      />
                    )}
                  />
  );

  return (
    <div
      ref={composerRef}
      data-reader-input={readingDock || undefined}
      data-composer-pet-host={showPet ? "" : undefined}
      data-composer-pet-clearance={showPet && !docked && !hasMessages ? "true" : undefined}
      style={{ contain: "style" }}
      className={`relative ${spaceMenuOpen || personaSelectorOpen ? "z-drawer-actions" : "z-20"} mx-auto w-full shrink-0 ${
        // Docked in a pane: the pane is the frame, so the composer keeps a
        // narrow margin instead of the page's wide gutter.
        docked
          ? `px-3 pb-3 pt-1 ${readingDock ? styles.readerDock : ""}`
          : compact
            ? `px-4 pb-3 max-w-[780px] ${showPet && !hasMessages ? "pt-1 lg:pt-[72px]" : "pt-1"}`
            : `px-6 pb-5 max-w-[960px] ${
                hasMessages
                  ? "pt-1"
                  : showPet
                    ? "pt-[var(--dt-space-sm)] lg:pt-[72px]"
                    : "pt-[var(--dt-space-sm)]"
              }`
      }`}

    >
      {hasMessages && !docked && (
        <div className="pointer-events-none absolute inset-x-0 top-0 h-6 bg-gradient-to-b from-transparent to-background/72" />
      )}

      <div className="relative">
        {showPet ? (
          <div className="absolute right-0 top-0 hidden w-48 lg:block">
            <ComposerPet
              busy={isStreaming && !awaitingUserReply}
              typing={hasContent}
              activityPhase={petActivityPhase}
            />
          </div>
        ) : null}
        <div
          className={`${styles.surface} dt-composer-surface relative rounded-2xl border bg-[var(--card)] transition-colors ${
            dragging
              ? "border-[var(--primary)] bg-primary/[0.03]"
              : "border-border/55"
          }`}
          onDragEnter={onDragEnter}
          onDragLeave={onDragLeave}
          onDragOver={onDragOver}
          onDrop={onDrop}
          data-drag-counter={dragCounter.current}
        >
          {dragging && (
            <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center rounded-2xl border-2 border-dashed border-primary/50 bg-primary/[0.04]">
              <div className="flex flex-col items-center gap-1 text-[var(--primary)]">
                <Paperclip size={22} strokeWidth={1.6} />
                <span className="text-[13px] font-medium">
                  {t("Drop files here")}
                </span>
                <span className="text-xs text-primary/70">
                  {t("Images, Office docs, code & text")}
                </span>
              </div>
            </div>
          )}

          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={CHAT_ATTACHMENT_ACCEPT}
            onChange={handleFileInputChange}
            className="hidden"
            aria-hidden="true"
            tabIndex={-1}
          />

          {readingDock && (
            <div className={styles.readerScope}>
              {scopeSelector}
              {scopeBook && (
                <Tooltip label={`${t("This book (auto)")} · ${scopeBook.name}`} side="top" className={styles.readerBookWrap}>
                  <button type="button" className={`${styles.readerBook} text-xs`} onClick={scopeBook.onDismiss}
                    aria-label={`${t("Remove")} ${scopeBook.name}`}>
                    <span className="min-w-0 truncate">{scopeBook.name}</span>
                    <X size={14} className="shrink-0" aria-hidden="true" />
                  </button>
                </Tooltip>
              )}
              {resourcesButton}
              {trayEnd}
            </div>
          )}
          {inputHeader}
          {!hasMessages && !hideTextbookEntry ? <TextbookEntry
            triggerRef={textbookTrigger}
            open={spaceMenuOpen && attachTextbookOpen}
            compact={compact}
            name={inheritedBook?.name || selectedKnowledgeBases.map(id=>effectiveKnowledgeBases.find(kb=>knowledgeBaseRef(kb)===id)?.name||id).join('、') || defaultBook?.name || ''}
            onChoose={()=>{onSetSpaceMenuOpen(true);setAttachTextbookOpen(true)}}
          /> : null}
          {attachments.map((file, index) =>
            isQuoteAttachment(file) ? (
              <QuotedPassage
                key={`quote-${index}`}
                quote={quoteText(file)}
                sourceLabel={
                  file.quoteMeta || file.filename.startsWith("quote-reply-")
                    ? t("chatQuote.replyingTo")
                    : undefined
                }
                onRemove={() => onRemoveAttachment(index)}
              />
            ) : null,
          )}
          {!scopeBook && contextTreeItems.length > 0 ? <SelectedResources items={contextTreeItems} /> : null}
          {attachmentProcessing.length > 0 ? <AttachmentProcessingStatus items={attachmentProcessing} /> : null}
          {attachments.some((a) => !isQuoteAttachment(a)) ? (
            <BareDropActionChips
              hasDraft={hasContent}
              attachments={attachments.filter((a) => !isQuoteAttachment(a))}
              disabled={streamingBlocksSend || inputDisabled}
              onTriggerPrompt={(prompt) => {
                const draft = inputHandleRef.current?.getValue().trim();
                doSend(draft ? `${draft}\n\n${prompt}` : prompt);
              }}
            />
          ) : null}
          {inputFooter}
          <ComposerInput
            ref={inputHandleRef}
            textareaRef={textareaRef}
            disabled={inputDisabled}
            isVisualizeMode={isVisualizeMode}
            isStreaming={isStreaming && !awaitingUserReply && !queueWhileStreaming}
            canSendEmpty={hasReferences}
            onSend={doSend}
            onInputChange={handleInputChange}
            onPaste={onPaste}
            connectedAgents={connectedAgents}
            selectedAgent={selectedAgent}
            onSelectAgent={onSelectAgent}
            selectedCounts={spaceSelectionCounts}
            knowledgeAvailable={false}
            personaAvailable={!onPersonaSelectionChange}
            onSelectAttach={handlePickFiles}
            onSelectNotebookPicker={onSelectNotebookPicker}
            onSelectBookPicker={onSelectBookPicker}
            onSelectReadingPicker={onSelectReadingPicker}
            onSelectHistoryPicker={onSelectHistoryPicker}
            onSelectQuestionBankPicker={onSelectQuestionBankPicker}
            onSelectPersonaPicker={onSelectPersonaPicker}
            onSelectMemoryPicker={onSelectMemoryPicker}
            onOpenPersonaSelector={
              onPersonaSelectionChange && onPersonaSelectorOpenChange
                ? () => onPersonaSelectorOpenChange(true)
                : undefined
            }
            replyLanguageOverride={replyLanguageOverride}
            replyLanguageOptions={replyLanguageOptions}
            replyLanguageDefaultLabel={replyLanguageDefaultLabel}
            replyLanguageDisabled={replyLanguageDisabled}
            onReplyLanguageChange={onReplyLanguageChange}
            languagePickerBelow={!hasMessages && !docked}
            placeholder={inputPlaceholder ?? (createKindDef ? t(createKindDef.placeholderKey) : undefined)}
            placeholderCompletion={inputPlaceholderCompletion}
            minHeight={hasMessages || docked || compact ? 28 : 64}
            lead={leadTokens}
            onToggleMathPalette={handleToggleMathPalette}
            onEditMathFormula={handleEditMathFormula}
            pendingLens={pendingLens}
            onSelectLens={setPendingLens}
            onTriggerSideQuest={onOpenSideQuest}
          />

          {recorder.state === "recording" && recorder.interimTranscript && (
            <div
              data-testid="voice-interim-preview"
              className="px-4 pb-1 text-xs italic text-[var(--muted-foreground)]"
            >
              {recorder.interimTranscript}
            </div>
          )}

          {!voiceStructureDismissed &&
            voiceRawTranscript !== null &&
            hasVoiceStructureLength(voiceRawTranscript) && (
              <VoiceStructurePopover
                transcript={voiceRawTranscript}
                language={
                  i18n.language?.toLowerCase().startsWith("en") ? "en" : "zh"
                }
                onApplyText={(nextText) => {
                  inputHandleRef.current?.setValue(nextText);
                  draftTextRef.current = nextText;
                  const nextHasContent = Boolean(nextText.trim());
                  draftSignal?.set(nextHasContent);
                  setHasContent(nextHasContent);
                }}
                onDismiss={() => {
                  setVoiceStructureDismissed(true);
                  setVoiceRawTranscript(null);
                }}
              />
            )}

          {attachmentError && (
            <div className="px-4 pb-2 text-xs text-[var(--danger-text)]">
              {attachmentError}
            </div>
          )}

          {recorder.error && (
            <div
              role="alert"
              data-testid="voice-recorder-error"
              className="mx-3 mb-2 flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3 py-1.5 text-xs text-[var(--danger-text)]"
            >
              <span className="min-w-0 flex-1">{recorder.error}</span>
              <div className="flex shrink-0 items-center gap-2">
                {(recorder.errorCode === "stt_not_configured" ||
                  recorder.errorCode === "stt_network" ||
                  recorder.errorCode === "stt_quota") && (
                  <Link
                    href="/settings/voice"
                    className="font-medium text-[var(--primary)] underline-offset-2 hover:underline"
                  >
                    {t("voice.error.openSettingsLink")}
                  </Link>
                )}
                <button
                  type="button"
                  onClick={recorder.clearError}
                  aria-label={t("voice.error.dismiss")}
                  className="inline-flex min-h-6 min-w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--card)] hover:text-[var(--foreground)]"
                >
                  <X size={12} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          {/* Claude-style chrome-free toolbar: no divider against the input
              area, no pill borders — quiet text/icon buttons that surface
              on hover. */}
          <div className={readingDock ? "px-3 pb-2 pt-1" : "px-3 pb-2 pt-0.5"}>
            <div className={styles.toolbar} data-reader-tools={readingDock || undefined}>
              <div className={styles.context}>
                <div ref={toolsRef} className="relative shrink-0">
                  <Tooltip
                    label={t("Add files or study context")}
                    suppressed={toolsOpen}
                    side="top"
                  >
                    <button
                      type="button"
                      data-tools-trigger="true"
                      data-liquid-control="icon"
                      aria-haspopup="menu"
                      aria-expanded={toolsOpen}
                      aria-label={t("More input actions")}
                      onClick={() => setToolsOpen((value) => !value)}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition-[background-color,transform] duration-150 ${
                        toolsOpen
                          ? "bg-primary/10 text-[var(--primary)]"
                          : "text-[var(--foreground)] hover:bg-muted/55"
                      }`}
                    >
                      <Plus size={16} strokeWidth={1.8} aria-hidden="true" />
                    </button>
                  </Tooltip>
                  {toolsOpen ? (
                    <div
                      role="menu"
                      aria-label={t("More input actions")}
                      className="dt-popup-up absolute bottom-full left-0 z-50 mb-1.5 max-h-[min(320px,calc(100dvh-96px))] w-[244px] overflow-y-auto overscroll-contain rounded-xl border border-[var(--border)] bg-[var(--popover)] py-1 shadow-lg"
                    >
                      <button
                        type="button"
                        role="menuitem"
                        data-liquid-control="menu-item"
                        onClick={() => {
                          setToolsOpen(false);
                          handlePickFiles();
                        }}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--foreground)] hover:bg-muted/55"
                      >
                        <Paperclip size={14} strokeWidth={1.8} aria-hidden="true" />
                        {t("Add attachment")}
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        data-liquid-control="menu-item"
                        onClick={() => {
                          setToolsOpen(false);
                          setMathPaletteOpen(true);
                        }}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--foreground)] hover:bg-muted/55"
                      >
                        <span
                          aria-hidden="true"
                          className="inline-flex w-[14px] items-center justify-center font-serif text-[13.5px] font-semibold text-[var(--primary)]"
                        >
                          {"Σ"}
                        </span>
                        {t("Formulas & STEM Symbols")}
                      </button>
                      <div className="my-1 border-t border-border/70" role="separator" />
                      <div className="px-3 pb-1 pt-0.5 text-xs font-medium text-[var(--muted-foreground)]">
                        {t("Attach study context")}
                      </div>
                      {onSelectReadingPicker ? (
                        <button
                          type="button"
                          role="menuitem"
                          data-liquid-control="menu-item"
                          onClick={() => {
                            setToolsOpen(false);
                            onSelectReadingPicker();
                          }}
                          className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--foreground)] hover:bg-muted/55"
                        >
                          <BookMarked size={14} strokeWidth={1.8} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                          <span className="truncate">{t("Reading & textbooks")}</span>
                        </button>
                      ) : null}
                      <button
                        type="button"
                        role="menuitem"
                        data-liquid-control="menu-item"
                        onClick={() => {
                          setToolsOpen(false);
                          onSelectBookPicker();
                        }}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--foreground)] hover:bg-muted/55"
                      >
                        <BookOpen size={14} strokeWidth={1.8} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                        <span className="truncate">{t("Books")}</span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        data-liquid-control="menu-item"
                        onClick={() => {
                          setToolsOpen(false);
                          onSelectQuestionBankPicker();
                        }}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--foreground)] hover:bg-muted/55"
                      >
                        <ClipboardList size={14} strokeWidth={1.8} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                        <span className="truncate">{t("Question bank & mistakes")}</span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        data-liquid-control="menu-item"
                        onClick={() => {
                          setToolsOpen(false);
                          onSelectNotebookPicker();
                        }}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--foreground)] hover:bg-muted/55"
                      >
                        <FolderHeart size={14} strokeWidth={1.8} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                        <span className="truncate">{t("Saved notes")}</span>
                      </button>
                      <div className="mt-1 border-t border-border/60 px-3 py-1.5 text-xs text-[var(--muted-foreground)]">
                        {t("Tip: type @ in the box to cite")}
                      </div>
                    </div>
                  ) : null}
                </div>
                <div ref={mathPaletteRef} className="relative shrink-0">
                  <Tooltip
                    label={t("Insert formula or symbol (Ctrl+M)")}
                    suppressed={mathPaletteOpen}
                    side="top"
                  >
                    <button
                      type="button"
                      data-composer-math-trigger="true"
                      data-liquid-control="icon"
                      aria-haspopup="dialog"
                      aria-expanded={mathPaletteOpen}
                      aria-label={t("Insert formula or symbol")}
                      onClick={() => {
                        setToolsOpen(false);
                        setMathEditTarget(null);
                        setMathPaletteOpen((prev) => !prev);
                      }}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg font-serif text-[15px] font-semibold transition-[background-color,color,transform] duration-150 ${
                        mathPaletteOpen
                          ? "bg-primary/10 text-[var(--primary)]"
                          : "text-[var(--foreground)] hover:bg-muted/55"
                      }`}
                    >
                      {"Σ"}
                    </button>
                  </Tooltip>
                  {mathPaletteOpen ? (
                    <LazyMathSymbolPalette
                      placement="above"
                      anchorRef={mathPaletteRef}
                      editTarget={mathEditTarget}
                      onInsert={(item, options) => {
                        inputHandleRef.current?.insertMathItem?.(item, options);
                      }}
                      onInsertRawLatex={(latex, options) => {
                        inputHandleRef.current?.insertRawLatex?.(latex, options);
                        setMathEditTarget(null);
                        setMathPaletteOpen(false);
                      }}
                      onClose={() => {
                        setMathPaletteOpen(false);
                        setMathEditTarget(null);
                        if (inputHandleRef.current?.focusComposer) {
                          inputHandleRef.current.focusComposer();
                        } else {
                          textareaRef.current?.focus();
                        }
                      }}
                    />
                  ) : null}
                </div>
                {!readingDock && scopeSelector}

                {pedagogyMode !== "auto" && (
                  <span
                    data-testid="composer-active-pedagogy-pill"
                    className="inline-flex h-7 items-center gap-1 rounded-full border border-primary/30 bg-primary/10 px-2.5 text-xs font-medium text-[var(--primary)]"
                  >
                    <span>
                      {pedagogyMode === "coach"
                        ? t("closedLoop.pedagogyCoach")
                        : t("closedLoop.pedagogyDirect")}
                    </span>
                    <button
                      type="button"
                      aria-label={t("Reset pedagogy mode")}
                      onClick={() => void setPedagogyMode("auto")}
                      className="rounded-full p-0.5 hover:bg-primary/15"
                    >
                      <X size={11} aria-hidden="true" />
                    </button>
                  </span>
                )}

                {onSelectWorkspace && workspaces.length > 1 ? (
                  <WorkspacePill
                    collapsible
                    workspaces={workspaces}
                    workspaceId={workspaceId}
                    onSelect={onSelectWorkspace}
                    disabled={isStreaming || workspacePending}
                    readOnly={hasMessages}
                    error={workspaceError ?? undefined}
                  />
                ) : null}

                {onSelectCourse && (Boolean(courseId) || activeCap.value === "course_study") ? (
                  <RailSlot
                    onClear={courseId ? () => onSelectCourse("") : undefined}
                    clearLabel={t("Clear course")}
                  >
                    <CoursePill
                      courses={courses}
                      courseId={courseId}
                      onSelect={onSelectCourse}
                      needsCourse={activeCap.value === "course_study"}
                    />
                  </RailSlot>
                ) : null}

                {
                  !readingDock && resourcesButton
                }

              </div>

              <div className={styles.actions}>
                {readingDock && (
                  <button type="button" className={styles.readerMore}
                    aria-label={t("More")} aria-expanded={expandedTools}
                    onClick={() => setExpandedTools(open => !open)}>
                    <Ellipsis size={17} aria-hidden />
                  </button>
                )}
                {(!readingDock || expandedTools) && (
                <div className={readingDock ? styles.readerOptions : "contents"}>
                <div ref={tuningRef} data-composer-popup-anchor className={`${styles.tuningAnchor} relative shrink-0`}>
                  <Tooltip
                    label={t("Study & mode options")}
                    suppressed={tuningOpen}
                    side="top"
                  >
                    <button
                      type="button"
                      data-testid="composer-tuning-trigger"
                      aria-haspopup="dialog"
                      aria-expanded={tuningOpen}
                      aria-label={t("Study & mode options")}
                      onClick={() => {
                        setToolsOpen(false);
                        onSetSpaceMenuOpen(false);
                        onPersonaSelectorOpenChange?.(false);
                        setTuningOpen((v) => !v);
                      }}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition-colors ${
                        tuningOpen || pedagogyMode !== "auto" || Boolean(activeCap.value) || Boolean(courseId)
                          ? "bg-primary/10 text-[var(--primary)]"
                          : "text-[var(--muted-foreground)] hover:bg-muted/55 hover:text-[var(--foreground)]"
                      }`}
                    >
                      <SlidersHorizontal size={15} strokeWidth={1.8} aria-hidden="true" />
                    </button>
                  </Tooltip>
                  {tuningOpen && (
                    <div
                      role="dialog"
                      aria-label={t("Study & mode options")}
                      data-testid="composer-tuning-popover"
                      data-side="top"
                      data-align="end"
                      className="dt-popup-up absolute bottom-full right-0 z-popover mb-1.5 w-[332px] max-w-[calc(100vw-2rem)] space-y-3 rounded-xl border border-[var(--border)] bg-[var(--popover)] p-3 text-xs shadow-lg"
                    >
                      <div className="space-y-1.5">
                        <div className="text-xs font-medium text-[var(--muted-foreground)]">
                          {t("Teaching style")}
                        </div>
                        <PedagogyModeSwitch compact />
                        {pedagogyMode !== "direct" && (() => {
                          const effectiveRhythm = cognitiveProfile.data?.effective?.pedagogy_rhythm;
                          const feynmanOn = (effectiveRhythm?.feynman_first ?? "gentle") !== "off";
                          const oneBiteOn = (effectiveRhythm?.one_bite ?? "auto") !== "off";
                          const saveRhythm = (next: {
                            feynman_first: "off" | "gentle" | "strict";
                            one_bite: "off" | "auto" | "always";
                          }) => {
                            if (cognitiveProfile.data?.effective?.has_workspace_override) {
                              void cognitiveProfile.updateWorkspace({ pedagogy_rhythm: next });
                            } else {
                              void cognitiveProfile.updateAccount({ pedagogy_rhythm: next });
                            }
                          };
                          return (
                            <div
                              className="flex flex-wrap items-center gap-1.5 pt-1"
                              data-testid="composer-rhythm-toggles"
                            >
                              <button
                                type="button"
                                data-testid="composer-toggle-feynman"
                                aria-pressed={feynmanOn}
                                disabled={cognitiveProfile.saving}
                                onClick={() =>
                                  saveRhythm({
                                    feynman_first: feynmanOn ? "off" : "gentle",
                                    one_bite: effectiveRhythm?.one_bite ?? "auto",
                                  })
                                }
                                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none ${
                                  feynmanOn
                                    ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                                    : "border-[var(--border)] bg-[var(--secondary)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                                }`}
                              >
                                <span>{t("cognitive.rhythm.feynmanShort")}</span>
                              </button>
                              <button
                                type="button"
                                data-testid="composer-toggle-one-bite"
                                aria-pressed={oneBiteOn}
                                disabled={cognitiveProfile.saving}
                                onClick={() =>
                                  saveRhythm({
                                    feynman_first: effectiveRhythm?.feynman_first ?? "gentle",
                                    one_bite: oneBiteOn ? "off" : "auto",
                                  })
                                }
                                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none ${
                                  oneBiteOn
                                    ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                                    : "border-[var(--border)] bg-[var(--secondary)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                                }`}
                              >
                                <span>{t("cognitive.rhythm.oneBiteShort")}</span>
                              </button>
                            </div>
                          );
                        })()}
                      </div>
                      {onSelectCourse && courses.length > 0 && (
                        <div className="space-y-1.5 border-t border-border/60 pt-2">
                          <div className="text-xs font-medium text-[var(--muted-foreground)]">
                            {t("Course")}
                          </div>
                          <CoursePill
                            courses={courses}
                            courseId={courseId}
                            onSelect={(id) => {
                              onSelectCourse(id);
                              setTuningOpen(false);
                            }}
                            needsCourse={activeCap.value === "course_study"}
                          />
                        </div>
                      )}
                    </div>
                  )}
                </div>
                <ModelSelector
                  options={llmOptions}
                  activeDefault={activeLLMDefault}
                  value={llmSelection}
                  loading={llmOptionsLoading}
                  error={llmOptionsError}
                  onChange={onSelectLLM}
                  onRefresh={onRefreshLLMOptions}
                />

                <ReasoningSelector options={llmOptions} activeDefault={activeLLMDefault} value={llmSelection}
                  onOpen={() => { onSetSpaceMenuOpen(false); onPersonaSelectorOpenChange?.(false); }}
                  onChange={onSelectLLM} disabled={llmOptionsLoading || llmOptionsError} />

                {contextBudget ? <ContextBudgetChip budget={contextBudget} /> : null}
                </div>
                )}

                {(controls?.voice !== false || recorder.state !== "idle") && <Tooltip
                  label={recorder.state === "recording" ? t("Stop recording") : t("Record voice")}
                  description={recorder.error || undefined}
                  side="top"
                >
                  <button
                    type="button"
                    onPointerEnter={recorder.prewarm}
                    onPointerDown={recorder.handlePointerDown}
                    onPointerUp={recorder.handlePointerUp}
                    onPointerCancel={recorder.handlePointerCancel}
                    onClick={recorder.handleClick}
                    data-liquid-control="icon"
                    aria-pressed={recorder.state === "recording"}
                    disabled={recorder.state === "transcribing" || isStreaming}
                    className={`group relative inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-[10px] px-2 transition-[background-color,color,transform] duration-150 motion-reduce:transition-none disabled:opacity-40 ${
                      recorder.state === "recording"
                        ? "bg-[var(--secondary)] text-[var(--danger-text)] ring-1 ring-inset ring-[var(--border)]"
                        : "w-8 px-0 text-[var(--muted-foreground)] hover:bg-muted/55 hover:text-[var(--foreground)]"
                    }`}
                    aria-label={recorder.state === "recording" ? t("Stop recording") : t("Record voice")}
                  >
                    {recorder.state === "recording" && (
                      <span
                        aria-hidden="true"
                        className="h-2 w-2 shrink-0 rounded-full bg-[var(--danger-text)]"
                      />
                    )}
                    {recorder.state === "transcribing" ? (
                      <Loader2
                        size={16}
                        strokeWidth={1.9}
                        className="animate-spin motion-reduce:animate-none"
                      />
                    ) : (
                      <Mic size={16} strokeWidth={1.9} />
                    )}
                    {recorder.state === "recording" && (
                      <span
                        aria-live="off"
                        className="text-xs font-medium tabular-nums text-[var(--danger-text)]"
                      >
                        {formatRecordingDuration(recorder.elapsedSeconds)}
                      </span>
                    )}
                  </button>
                </Tooltip>}

                {/* The thing you press is the thing that's working is the
                    thing you press to stop — one element for the whole turn,
                    so the button never swaps out from under the cursor at the
                    moment of the click. The glyph crossfades arrow→square in
                    place (both stacked in the same grid cell) and the progress
                    ring moves to the perimeter, where it can spin without
                    fighting the square for the same space. */}
                {queuing && hasIntent ? (
                  <Tooltip label={t("Stop generating")} side="top">
                    <button
                      type="button"
                      onClick={onCancelStreaming}
                      aria-label={t("Stop generating")}
                      className="relative ml-1 inline-grid h-8 w-8 shrink-0 place-items-center rounded-full text-[var(--muted-foreground)] ring-1 ring-inset ring-[var(--border)] transition-colors hover:text-[var(--foreground)] active:scale-95"
                    >
                      <span className="pointer-events-none absolute -inset-[3px] rounded-full border-2 border-[color-mix(in_srgb,var(--primary)_15%,transparent)] border-t-[var(--primary)] animate-spin" />
                      <Square size={10} strokeWidth={2.6} className="fill-current" />
                    </button>
                  </Tooltip>
                ) : null}
                <Tooltip label={sendTitle} side="top">
                  <button
                    type="button"
                    onClick={handleSendButtonClick}
                    disabled={sendState === "idle"}
                    data-composer-send
                    data-liquid-control="primary"
                    className={`group relative ml-1 inline-grid h-8 w-8 shrink-0 place-items-center rounded-full transition-[background-color,box-shadow] duration-200 ${SEND_STATE_CLASS[sendState]}`}
                    aria-label={sendLabel}
                  >
                    {sendState === "streaming" && (
                      // Outside the fill, so "still working" reads at a glance
                      // and dims on hover to hand the control back as "stop".
                      <span className="pointer-events-none absolute -inset-[3px] rounded-full border-2 border-[color-mix(in_srgb,var(--primary)_15%,transparent)] border-t-[var(--primary)] animate-spin transition-opacity group-hover:opacity-30" />
                    )}
                    <ArrowUp
                      size={16}
                      strokeWidth={2.5}
                      className={`col-start-1 row-start-1 transition-[opacity,transform] duration-200 ${
                        sendState === "streaming"
                          ? "scale-50 opacity-0"
                          : "scale-100 opacity-100"
                      }`}
                    />
                    <Square
                      size={10}
                      strokeWidth={2.6}
                      className={`col-start-1 row-start-1 fill-current transition-[opacity,transform] duration-200 ${
                        sendState === "streaming"
                          ? "scale-100 opacity-100"
                          : "scale-50 opacity-0"
                      }`}
                    />
                  </button>
                </Tooltip>
              </div>
            </div>
          </div>
        </div>
        {(!readingDock || expandedTools) && (trayMode || (resourceCatalog && resourceSelection && onResourceSelectionChange) || trayCreate || answerMode || (!readingDock && trayEnd)) ? (
          <ComposerTray
            controls={controls}
            placement={hasMessages || docked ? "up" : "down"}
            mode={trayMode}
            resources={
              resourceCatalog && resourceSelection && onResourceSelectionChange
                ? { catalog: resourceCatalog, selection: resourceSelection, onChange: onResourceSelectionChange }
                : undefined
            }
            create={trayCreate}
            answer={answerMode}
            end={readingDock ? undefined : trayEnd}
          />
        ) : null}
      </div>
    </div>
  );
}

// A delayed restore and the in-memory input belong to a single identity epoch.
export default memo(function ScopedChatComposer(props: Parameters<typeof ChatComposer>[0]) {
  const { attachments, onRemoveAttachment } = props;
  const version = useSyncExternalStore(subscribeRecoveryPrincipal, recoveryPrincipalVersion, () => 0);
  const previous = useRef(version);
  useLayoutEffect(() => {
    if (previous.current !== version && previous.current > 0) {
      for (let i = attachments.length - 1; i >= 0; i--) onRemoveAttachment(i);
    }
    previous.current = version;
  }, [version, attachments, onRemoveAttachment]);
  return <ChatComposer key={version} {...props} />;
});
