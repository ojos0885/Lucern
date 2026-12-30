import type { MutableRefObject, Dispatch } from "react";
import type { createChatTimers } from "../model/chat-timers";
import type {
  ClientCommand,
  PedagogyTurnClientConfig,
  TrustPostureMeta,
  TurnPedagogyMeta,
} from "@/contracts/generated/turn-protocol";
import type { BookReferencePayload } from "@/lib/book-references";
import type { FailedSubmissionRecord } from "@/lib/failed-submissions";
import type { ReadingReferencePayload } from "@/lib/reading-references";
import type { readingTurnFields } from "@/lib/reading-turn-state";
import type { DeleteMessageResult, OrphanedFailedTurn } from "@/lib/session-api";
import type { CancellationState, TurnCancellation } from "@/lib/turn-cancellation";
import type { WorkspaceMode } from "@/lib/workspace-mode";
import type { ChatMessage, LLMSelection, StreamEvent } from "@/features/chat/model/protocol";
import type { MessageTraceMetadata, TraceCache } from "@/features/chat/trace/memory";
import type { RuntimeConnectionState } from "@/features/chat/transport/TurnRuntimeClient";
import type { UnifiedTurnClient } from "@/features/chat/transport/UnifiedTurnClient";

export type SessionRuntimeStatus =
  "idle" | "running" | "completed" | "failed" | "cancelled" | "rejected";

export interface OutgoingAttachment {
  type: string;
  url?: string;
  base64?: string;
  filename?: string;
  mime_type?: string;
}

export interface NotebookReferencePayload {
  notebook_id: string;
  record_ids: string[];
}

export type HistoryReferencePayload = string[];

export type QuestionNotebookReferencePayload = number[];

export type MemoryReferencePayload = Array<"summary" | "profile">;

export interface SendMessageOptions {
  displayUserMessage?: boolean;
  persistUserMessage?: boolean;
  requestSnapshotOverride?: MessageRequestSnapshot;
  /** Internal resend identity: reuse the original server correlation token. */
  retrySubmissionId?: string;
  replacesSubmissionId?: string;
  replacementRootSubmissionId?: string;
  replacedMessageId?: number;
  bookReferences?: BookReferencePayload[];
  readingReferences?: ReadingReferencePayload[];
  /** Edit-branching: when set, the new user message is inserted as a
   *  sibling under this parent rather than appended to the session tail.
   *  ``null`` means "explicitly attach to the session root". */
  parentMessageId?: number | null;
  /** Which mastery question this message is answering. Set when the message
   *  came from a question card, so the backend can commit the answer to the
   *  engine before the tutor's first token instead of pairing a bare "C"
   *  with a question from scrollback. */
  masteryAnswer?: { question_id: string; text: string } | null;
  /** Which mastery question this message drops. Set when the learner used the
   *  card's skip control, so the engine is clear of it before the tutor's
   *  first ``mastery_status`` — otherwise the next ``mastery_quiz`` simply
   *  re-presents the question they just declined. */
  masterySkip?: { question_id: string } | null;
  /** Run this one turn in another mode (a reading "Quiz me" asks the quiz
   *  engine) without switching the conversation's own mode. Recorded in the
   *  turn's snapshot, so a regenerate runs in it again. */
  capability?: string;
  /** The note page's learning block this turn fills in (note companion). */
  noteGeneration?: { block_id: string; kind?: string } | null;
  /** Per-turn pedagogy, Feynman/One-Bite, cognitive lens, and pace control options. */
  pedagogyTurn?: PedagogyTurnClientConfig | null;
  /** Resolved optional tools override when /api/tools hydrates just before Turn 1 send. */
  enabledTools?: string[];
  /** Lock an asynchronous send to the session captured when the user clicked Send. */
  targetKey?: string;
}

/** Per-conversation narrowing of the workspace's skill and MCP selections.
 *  Both lists are intersected with what the workspace allows, never added to
 *  it, so a conversation can only ever reach less than its workspace. */
export interface ResourceSelection {
  skills: string[];
  mcp: string[];
}

export function emptyResourceSelection(): ResourceSelection {
  return { skills: [], mcp: [] };
}

/**
 * A message sent while a turn was still running.
 *
 * Text-only messages are offered to the running turn (``user_input``), whose
 * agent loop reads them at its next step boundary — after the tool call or
 * model output in flight — and steers by them. Whatever the turn never reads
 * (it ended first, its mode has no steps, or the message carries attachments
 * or references) is sent as the next turn, in order, once the turn ends.
 */
export interface QueuedMessage {
  /** Also the command id it is offered to the running turn under. */
  id: string;
  content: string;
  /** The send it becomes as a turn of its own. */
  send: Parameters<ChatContextValue["sendMessage"]>;
  /** Text only, so the running turn can take it. */
  steerable: boolean;
  /** The turn it was offered to; null until offered. */
  offeredTo: string | null;
}

export interface ChatState {
  /** Local identity, available before the backend assigns a session ID. */
  sessionKey: string;
  /** The draft key this entry had before the server bound it to a session.
   *  Lets per-conversation UI state (the viewer's tabs) follow the draft
   *  across the re-key instead of mistaking it for leaving the draft. */
  boundFromKey?: string | null;
  sessionId: string | null;
  sessionTitle: string;
  enabledTools: string[];
  activeCapability: string | null;
  /** Stable product surface; per-turn capability selection is orthogonal. */
  workspaceMode: WorkspaceMode | null;
  knowledgeBases: string[];
  llmSelection: LLMSelection | null;
  /** Persistent mastery state associated with this conversation. */
  masteryPathId: string | null;
  /** Owning Immersive Reading workspace & material when held in the reader. */
  readingWorkspaceId?: string | null;
  readingMaterialId?: string | null;
  /** Note page this conversation is held beside (the notebook's companion);
   *  sent with every turn so the notes tools read and propose against it. */
  noteDocumentId: string | null;
  /** Create mode: the artifact kind ("skill" | "persona") this conversation
   *  is authoring, or null outside create mode. Sent on every turn (never
   *  reset after send — only an explicit removal or mode change clears it)
   *  and persisted on the session like `noteDocumentId`. */
  createTarget: string | null;
  /** What this mastery conversation is for — "outline" | "study" | "review".
   *  Durable like the path id and decided when the conversation is opened: it
   *  picks the tutor's prompt block and narrows its tool surface, so a session
   *  that changed it mid-way would hand itself tools its kind withholds. */
  masterySessionMode: string | null;
  /** Study course this conversation belongs to; "" = unclassified.
   *  Read by the composer's course pill and sent with every turn, so Course
   *  Study senses the same course the learner can see it is bound to. */
  workspaceId: string | null;
  courseId: string;
  /** Session-level persona preference; "" = Default (no persona). Applies
   *  to every following message until changed (persisted on the session). */
  personaSelection: string;
  /** Who answers this conversation instead of DeepTutor — `partner:<id>` or
   *  `subagent:<name>`; null when DeepTutor does. Sent with every turn and
   *  kept on the session, so it holds until the learner hands it back. */
  answerBy: string | null;
  /** Skills and MCP servers this conversation narrowed itself to. Empty means
   *  inherit — everything the workspace allows — which is what a conversation
   *  that never opened the pickers keeps sending. */
  resourceSelection: ResourceSelection;
  messages: MessageItem[];
  isStreaming: boolean;
  currentStage: string;
  cancellationState?: CancellationState;
  connectionState?: RuntimeConnectionState;
  language: string;
  /** Explicit conversation choice; null follows the account reply language. */
  replyLanguageOverride: string | null;
  /** Edit-branching: keyed by stringified parent_message_id (or "null"
   *  for the root). Empty means "default to latest sibling everywhere". */
  selectedBranches: Record<string, number>;
  /** True when the last turn ended in a failure (not a user cancel) and
   *  the session is no longer streaming. Drives the Resend affordance. */
  lastTurnFailed: boolean;
  /** True when the tail of the transcript is a user row the server never
   *  accepted (#1594). Drives the composer-adjacent error banner; the
   *  error must not render as an assistant reply. */
  submissionFailed: boolean;
  /** The text was recovered without its attachments or other request context. */
  submissionNeedsReview: boolean;
  /** No browser storage accepted even the text. Copy before leaving this tab. */
  submissionNotSaved: boolean;
  /** Messages sent while a turn ran, oldest first. */
  queuedMessages: QueuedMessage[];
}

export interface SessionConfiguration {
  llmSelection?: LLMSelection | null;
  capability?: string | null;
  workspaceMode?: WorkspaceMode | null;
  knowledgeBases?: string[];
  masteryPathId?: string | null;
  masterySessionMode?: string | null;
  noteDocumentId?: string | null;
  createTarget?: string | null;
  workspaceId?: string | null;
  courseId?: string;
  enabledTools?: string[];
}

export interface SessionStatusSnapshot {
  sessionId: string;
  status: SessionRuntimeStatus;
  activeTurnId: string | null;
  updatedAt: number;
  boundFromKey?: string | null;
  workspaceMode?: WorkspaceMode | null;
  workspaceId?: string | null;
  masteryPathId?: string | null;
  readingWorkspaceId?: string | null;
  readingMaterialId?: string | null;
  title?: string;
}

export interface MessageAttachment {
  type: string;
  filename?: string;
  base64?: string;
  url?: string;
  mime_type?: string;
  /** Stable per-attachment id; matches the URL segment served by /files/attachments. */
  id?: string;
  /** Plain-text rendering of office docs, populated by the backend extractor.
   *  Used by the preview drawer to show "what the LLM saw" for binary docs. */
  extracted_text?: string;
  /** Set on files the assistant produced this turn (exec
   *  artifacts) rather than files the user uploaded. Rendered as openable
   *  cards under the assistant message. */
  generated?: boolean;
  /** Byte size of the generated file, for the card's subtitle. */
  size_bytes?: number;
  /** Unified content-workspace presentation metadata. Physical paths are
   * deliberately never sent to the browser. */
  origin?: "workspace";
  workspace_id?: string;
  workspace_item_id?: string;
  relative_path?: string;
  sha256?: string;
  title?: string;
  caption?: string;
}

export interface MessageRequestSnapshot {
  /** Exact first-send command: retry identities must never acquire new inputs. */
  submissionRequest?: Record<string, unknown>;
  /** Durable edit intent; replay the exact reserved wire request after a lost acknowledgement. */
  replacesSubmissionId?: string;
  replacementRootSubmissionId?: string;
  replacementRequest?: Record<string, unknown>;
  resourceSelection?: ResourceSelection;
  content: string;
  capability?: string | null;
  workspaceMode?: WorkspaceMode | null;
  workspaceId?: string | null;
  courseId?: string | null;
  replyLanguageOverride?: string | null;
  enabledTools: string[];
  knowledgeBases: string[];
  language: string;
  attachments?: MessageAttachment[];
  config?: Record<string, unknown>;
  notebookReferences?: NotebookReferencePayload[];
  historyReferences?: HistoryReferencePayload;
  questionNotebookReferences?: QuestionNotebookReferencePayload;
  bookReferences?: BookReferencePayload[];
  readingReferences?: ReadingReferencePayload[];
  masteryPathId?: string;
  masterySessionMode?: string;
  masteryAnswer?: { question_id: string; text: string };
  masterySkip?: { question_id: string };
  timedMediaId?: string;
  persona?: string;
  createTarget?: string | null;
  memoryReferences?: MemoryReferencePayload;
  llmSelection?: LLMSelection | null;
  /** Stable identity of the material open for this turn. */
  readingMaterialId?: string;
  /** Immutable content revision open when the turn was submitted. */
  readingMaterialRevision?: number;
  /** The passage the question was asked about, and the unit it came from. */
  readingSelection?: ReadingSelectionSnapshot;
  /** Complete wire context captured at first send for deterministic retry. */
  readingTurnFields?: ReturnType<typeof readingTurnFields>;
  watchingTurnFields?: { timed_media_id?: string; timed_media_viewport?: { time_seconds: number } };
  /** `capability` ran for this turn only (see SendMessageOptions.capability). */
  capabilityOnce?: boolean;
  /** The note page's learning block this turn filled in (note companion). */
  noteGeneration?: { block_id: string; kind?: string };
  /** Per-turn pedagogy, Feynman/One-Bite, cognitive lens, and pace control options. */
  pedagogyTurn?: PedagogyTurnClientConfig | null;
}

export interface ReadingSelectionSnapshot {
  quote: string;
  locator: number;
}

export interface MessageItem {
  id?: number;
  role: "user" | "assistant" | "system";
  content: string;
  /** Original model text accumulated during a live stream. Kept separate from
   * `content`, which may be Markdown-normalized for display. */
  rawContent?: string;
  capability?: string;
  events?: StreamEvent[];
  attachments?: MessageAttachment[];
  requestSnapshot?: MessageRequestSnapshot;
  trace?: MessageTraceMetadata;
  /** Edit-branching: id of the message this row continues. */
  parentMessageId?: number | null;
  /** This submission never reached the server (#1594). Rendered with an
   *  "unsent" marker; its requestSnapshot drives the retry. */
  failedSubmission?: boolean;
  failedSubmissionNeedsReview?: boolean;
  failedSubmissionNotSaved?: boolean;
  failedSubmissionId?: string;
  /** A backend failure with a saved user row and no assistant reply (#1570). */
  orphanedFailedTurn?: OrphanedFailedTurn;
  turnPedagogyMeta?: TurnPedagogyMeta;
  trustPostureMeta?: TrustPostureMeta;
}

export interface SessionEntry extends Omit<ChatState, "sessionKey"> {
  key: string;
  status: SessionRuntimeStatus;
  /** Runtime status underneath locally restored unsent messages. */
  submissionBaseStatus: SessionRuntimeStatus;
  activeTurnId: string | null;
  lastSeq: number;
  updatedAt: number;
  /** Edit-branching: maps a parent_message_id (stringified, or "null" for
   *  the session root) to the chosen child id at that branch point. */
  selectedBranches: Record<string, number>;
}

export interface ProviderState {
  selectedKey: string | null;
  sessions: Record<string, SessionEntry>;
  sidebarRefreshToken: number;
}

/** A session as the server describes it. ``LOAD_SESSION`` applies it and
 *  selects the session; ``REVALIDATE_SESSION`` applies it in the background
 *  to a session the user is already reading. */
export interface SessionSnapshot {
  courseId?: string;
  key: string;
  sessionId: string;
  title?: string;
  messages: MessageItem[];
  activeTurnId?: string | null;
  status?: SessionRuntimeStatus;
  serverStatus?: SessionRuntimeStatus;
  tools?: string[];
  capability?: string | null;
  workspaceMode?: WorkspaceMode | null;
  knowledgeBases?: string[];
  llmSelection?: LLMSelection | null;
  masteryPathId?: string | null;
  masterySessionMode?: string | null;
  noteDocumentId?: string | null;
  createTarget?: string | null;
  workspaceId?: string | null;
  personaSelection?: string;
  answerBy?: string | null;
  resourceSelection?: ResourceSelection;
  language?: string;
  replyLanguageOverride?: string | null;
  selectedBranches?: Record<string, number>;
}

export type Action =
  | { type: "RESET_ACCOUNT" }
  | { type: "SET_TOOLS"; tools: string[] }
  | { type: "SET_CAPABILITY"; cap: string | null }
  | { type: "SET_KB"; kbs: string[] }
  | { type: "SET_LLM_SELECTION"; selection: LLMSelection | null }
  // ``key`` targets a specific conversation — a backend push belongs to the
  // session that produced it, which may no longer be the selected one. The
  // composer omits it and means "the one on screen".
  | { type: "SET_MASTERY_PATH_ID"; masteryPathId: string | null; key?: string }
  | { type: "SET_MASTERY_SESSION_MODE"; mode: string | null; key?: string }
  | { type: "SET_COURSE_ID"; courseId: string }
  | { type: "SET_PERSONA_SELECTION"; persona: string }
  | { type: "SET_ANSWER_BY"; answerBy: string | null }
  | { type: "SET_RESOURCE_SELECTION"; selection: ResourceSelection }
  | { type: "SET_CREATE_TARGET"; createTarget: string | null }
  | { type: "SET_LANGUAGE"; lang: string }
  | { type: "SET_REPLY_LANGUAGE_OVERRIDE"; key: string; language: string | null }
  | {
      type: "ADD_USER_MSG";
      key: string;
      content: string;
      capability?: string | null;
      attachments?: MessageAttachment[];
      requestSnapshot?: MessageRequestSnapshot;
      parentMessageId?: number | null;
      failedSubmissionId?: string;
    }
  | { type: "SET_SUBMISSION_PERSISTENCE"; key: string; submissionId: string; saved: boolean }
  | { type: "POP_LAST_ASSISTANT"; key: string }
  | { type: "RESTORE_ASSISTANT"; key: string; message: MessageItem }
  | {
      type: "STREAM_START";
      key: string;
      startedAt: number;
      capability?: string | null;
      readingWorkspaceId?: string | null;
      readingMaterialId?: string | null;
    }
  | { type: "QUEUE_MESSAGE"; key: string; message: QueuedMessage }
  | { type: "OFFER_QUEUED"; key: string; ids: string[]; turnId: string }
  | { type: "DROP_QUEUED"; key: string; ids: string[] }
  | { type: "STREAM_TOUCH"; key: string }
  | { type: "CANCELLATION_STATE"; key: string; state: CancellationState }
  | { type: "CONNECTION_STATE"; key: string; state: RuntimeConnectionState }
  | { type: "STREAM_EVENT"; key: string; event: StreamEvent }
  | {
      type: "STREAM_END";
      key: string;
      status?: SessionRuntimeStatus;
      errorMessage?: string;
      turnId?: string | null;
      /** The turn never left this tab: the WebSocket could not connect, so
       *  the server never saw the user's message (#1594). */
      submissionFailed?: boolean;
    }
  | {
      type: "BIND_SERVER_SESSION";
      key: string;
      sessionId: string;
      turnId?: string | null;
    }
  | ({ type: "LOAD_SESSION" } & SessionSnapshot)
  | ({ type: "REVALIDATE_SESSION" } & SessionSnapshot)
  | { type: "SELECT_SESSION"; key: string }
  | { type: "SET_SESSION_TITLE"; key: string; title: string }
  | {
      type: "RECONCILE_TURN";
      key: string;
      turnId?: string | null;
      userMessageId?: number | null;
      assistantMessageId?: number | null;
    }
  | {
      type: "SET_MESSAGE_TRACE";
      key: string;
      messageId: number;
      events: StreamEvent[];
      trace: MessageTraceMetadata;
    }
  | {
      type: "SETTLE_MESSAGE_TRACE";
      key: string;
      messageId: number;
      turnId: string | null;
    }
  | { type: "DELETE_TURN"; key: string; deletedIds: DeleteMessageResult["deletedMessageIds"] }
  | { type: "DISCARD_FAILED_SUBMISSION"; key: string; messageId: number; submissionId: string }
  | {
      type: "NEW_SESSION";
      key: string;
      configuration?: SessionConfiguration;
    }
  | {
      type: "CONFIGURE_SESSION";
      key?: string;
      configuration: SessionConfiguration;
    }
  | { type: "ENSURE_DRAFT_SESSION"; key: string; failedRecords?: FailedSubmissionRecord[] }
  | {
      type: "SET_SELECTED_BRANCH";
      key: string;
      parentKey: string;
      childId: number;
    }
  | {
      type: "REPLACE_SELECTED_BRANCHES";
      key: string;
      selectedBranches: Record<string, number>;
    }
  | { type: "BUMP_SIDEBAR_REFRESH" };

export interface ChatContextValue {
  state: ChatState;
  setTools: (tools: string[]) => void;
  setCapability: (cap: string | null) => void;
  setKBs: (kbs: string[]) => void;
  setLLMSelection: (selection: LLMSelection | null) => void;
  setMasteryPathId: (masteryPathId: string | null) => void;
  /** What this mastery conversation is doing — see lib/mastery-mode. */
  setMasterySessionMode: (mode: string | null) => void;
  setCourseId: (courseId: string) => void;
  setPersonaSelection: (persona: string) => void;
  setAnswerBy: (answerBy: string | null) => void;
  setResourceSelection: (selection: ResourceSelection) => void;
  /** Create mode: the artifact kind this conversation authors towards, or
   *  null to leave it. */
  setCreateTarget: (createTarget: string | null) => void;
  setLanguage: (lang: string) => void;
  setReplyLanguageOverride: (language: string | null) => Promise<void>;
  sendMessage: (
    content: string,
    attachments?: OutgoingAttachment[],
    config?: Record<string, unknown>,
    notebookReferences?: NotebookReferencePayload[],
    historyReferences?: HistoryReferencePayload,
    options?: SendMessageOptions,
    questionNotebookReferences?: QuestionNotebookReferencePayload,
    persona?: string,
    memoryReferences?: MemoryReferencePayload,
  ) => void;
  /** Hold a message sent while a turn runs; ``send`` is the turn it becomes
   *  if the running turn never reads it (see ``QueuedMessage``). */
  queueMessage: (
    content: string,
    send: QueuedMessage["send"],
    steerable: boolean,
    targetKey?: string,
  ) => void;
  /** Take a queued message back, from the running turn too if not yet read. */
  withdrawQueuedMessage: (id: string) => void;
  cancelStreamingTurn: () => void;
  /** Force-reconnect the active WebSocket transport (tears down half-open TCP). */
  reconnectStream: () => void;
  /** Reconcile server session state first; if still stuck, abandon and resend cleanly. */
  abandonAndResendStream: () => Promise<void>;
  /**
   * Deliver the user's reply for a turn that is paused on an
   * ``ask_user`` tool call. Sends the reply via the unified WS so the
   * backend can substitute it into the matching ``role=tool`` message
   * and resume the agentic loop on the **same** turn.
   *
   * Resolves with whether the reply actually reached a turn that was
   * waiting for it. A question card outlives the turn that asked it — a
   * backend restart drops the waiter while the card stays on screen, fully
   * interactive — so "did this land?" has to be answerable by whoever is
   * showing the card, or the learner is left watching a spinner that will
   * never resolve.
   *
   * Accepts a plain string (legacy single-question reply) or a
   * structured object with ``answers`` (v2 multi-question reply).
   */
  submitUserReply: (
    reply:
      | string
      | {
          text?: string;
          answers?: Array<{ questionId: string; text: string }>;
        },
    targetKey?: string,
  ) => Promise<boolean>;
  regenerateLastMessage: () => void;
  /** Re-send the last user message after a failed turn, preserving the
   *  original request context (attachments, capability, tools, KB, etc.)
   *  so the new turn runs with the same context as the failed one. A saved
   *  failed turn is regenerated with the model and reply language selected
   *  now; an unconfirmed submission is replayed with its own parameters so
   *  its idempotency key still matches. */
  resendLastMessage: () => void;
  deleteTurn: (messageId: number) => Promise<DeleteMessageResult>;
  /** Forget only this browser's unsent recovery copy; never mutate a server turn. */
  discardFailedSubmission: (messageId: number) => boolean;
  /** Re-send a user message under a new branch (sibling of the original).
   *  Uses the composer's current capability / refs — only the text is
   *  taken from ``newContent``. Re-runs the turn from the original's
   *  parent context. */
  editMessage: (messageId: number, newContent: string) => Promise<boolean>;
  retryFailedSubmission: (messageId: number) => Promise<boolean>;
  /** Switch which sibling is currently visible at a branch point. */
  switchBranch: (parentMessageId: number | null, childId: number) => void;
  renameSessionTitle: (title: string) => Promise<void>;
  newSession: (configuration?: SessionConfiguration) => string;
  /** Apply route-owned preferences to an explicit loaded session (or the
   * selected draft). Dispatching by key keeps this safe immediately after
   * LOAD_SESSION, before React has committed a new context render. */
  configureSession: (
    configuration: SessionConfiguration,
    sessionKey?: string,
  ) => void;
  /** Fetch a session and apply it. Pass ``revalidate`` when the session is
   *  already on screen (see ``showCachedSession``): the snapshot is then
   *  dropped rather than applied if a turn started meanwhile. */
  loadSession: (
    sessionId: string,
    options?: { signal?: AbortSignal; revalidate?: boolean },
  ) => Promise<MessageItem[] | undefined>;
  /** Select an already-loaded session without fetching. Returns false when
   *  it isn't in memory, i.e. the caller must load it. */
  showCachedSession: (sessionId: string) => boolean;
  /** Lazily fetch one persisted turn trace and retain its compact preview. */
  loadMessageTrace: (sessionId: string, messageId: number) => Promise<void>;
  /** Restore the compact preview when a full trace is collapsed. */
  releaseMessageTrace: (sessionId: string, messageId: number) => void;
  selectedSessionId: string | null;
  sessionStatuses: Record<string, SessionStatusSnapshot>;
  sidebarRefreshToken: number;
}

export interface RunnerRecord {
  key: string;
  client: UnifiedTurnClient;
  replyCommand?: { fingerprint: string; commandId: string };
  startDispatched?: boolean;
  workspace?: string;
  cancellation?: TurnCancellation;
}

export interface PendingSubmissionRecord {
  storageKey: string;
  sourceStorageKey?: string;
  submissionId: string;
  visibleSubmissionIds: string[];
}

export interface AdapterRuntimeRefs {
  stateRef: MutableRefObject<ProviderState>;
  runtimeGeneration: MutableRefObject<number>;
  runnersRef: MutableRefObject<Map<string, RunnerRecord>>;
  draftCounterRef: MutableRefObject<number>;
  runtimeTimers: ReturnType<typeof createChatTimers>;
  pendingRegenerateRef: MutableRefObject<Map<string, MessageItem>>;
  pendingResendRef: MutableRefObject<Map<string, MessageItem>>;
  pendingSubmissionIdsRef: MutableRefObject<Map<string, PendingSubmissionRecord>>;
  resolvingResendRef: MutableRefObject<Set<string>>;
  resumedParkedTurnsRef: MutableRefObject<Set<string>>;
  traceCacheRef: MutableRefObject<TraceCache>;
  traceRequestsRef: MutableRefObject<Map<string, AbortController>>;
  loadSessionRef: MutableRefObject<
    ((sessionId: string) => Promise<MessageItem[] | undefined>) | null
  >;
}

export type AdapterDispatch = Dispatch<Action>;

export type SendThroughRunnerFn = (
  key: string,
  msg: ChatMessage | ClientCommand,
  options?: { awaitAck?: boolean; attempt?: number },
) => Promise<boolean>;
