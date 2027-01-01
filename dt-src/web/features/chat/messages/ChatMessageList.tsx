"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { ContextMenu, type ContextMenuItem } from "@/components/common/ContextMenu";

const InlineStripSkeleton = () => (
  <div
    aria-hidden="true"
    className="my-1.5 h-[36px] w-full rounded-xl border border-[var(--border)] bg-[var(--secondary)]"
  />
);
const InlineCardSkeleton = () => (
  <div
    aria-hidden="true"
    className="my-2 h-[88px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]"
  />
);
const InlineViewerSkeleton = () => (
  <div
    aria-hidden="true"
    className="my-2 h-[140px] w-full rounded-2xl border border-[var(--border)] bg-[var(--card)]"
  />
);

const CitationSources = dynamic(
  () => import("@/components/chat/home/CitationSources"),
  { ssr: false, loading: InlineStripSkeleton },
);
const RagSourceFigures = dynamic(
  () => import("@/components/chat/home/RagSourceFigures"),
  { ssr: false, loading: InlineStripSkeleton },
);
import { hasCandidateRagFigures } from "@/lib/rag-source-figures";
import type { Citation } from "@/lib/citation-sources";
import type { TrustPostureMeta, TurnPedagogyMeta } from "@/contracts/generated/turn-protocol";
import { splitParagraphFold } from "@/features/pedagogy/model/paragraph-fold";
import { TrustPostureRibbon } from "@/features/pedagogy/components/TrustPostureRibbon";
import { shouldShowTurnPedagogyBar } from "./turn-pedagogy-utils";
import type { TurnPedagogyActionPayload } from "./TurnPostActionBar";

const UsageFooter = dynamic(
  () => import("./UsageFooter").then((m) => m.UsageFooter),
  { ssr: false, loading: InlineStripSkeleton },
);
import {
  subscribeLiveTurnGuards,
  type TurnGuardRecord,
} from "@/lib/closed-loop-events";

const TurnPostActionBar = dynamic(
  () => import("./TurnPostActionBar").then((m) => m.TurnPostActionBar),
  { ssr: false, loading: InlineStripSkeleton },
);
const RuntimeTurnGuardBanner = dynamic(
  () => import("./RuntimeTurnGuardBanner").then((m) => m.RuntimeTurnGuardBanner),
  { ssr: false, loading: InlineStripSkeleton },
);
import { cumulativeMessageUsage, messageUsage } from "./usage-summary";
import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  BookMarked,
  BookOpen,
  Bot,
  Brain,
  Check,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  BookmarkCheck,
  BookmarkPlus,
  Copy,
  AlertCircle,
  Database,
  Globe,
  KeyRound,
  Loader2,
  MessageSquare,
  Pencil,
  Presentation,
  Quote,
  RefreshCcw,
  RotateCcw,
  Sigma,
  Square,
  UserRound,
  UsersRound,
  X,
  Trash2,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import { ActivityFold, FoldCaret } from "@/components/activity";
import { LearningText } from "@/components/common/LearningText";
import AssistantResponse from "@/components/common/AssistantResponse";
import { isAutoReadingActionMessage, videoTaskKind, videoAnswerContent } from "./video-task";
import { getModeBadgeLabel } from "./mode-badge";
import {
  escapeCurrencyDollarsForMath,
  shouldRenderUserMath,
  useUserMathRenderPreference,
} from "./user-math-pref";

const ChatChoiceBar = dynamic(
  () => import("@/components/common/ChatChoiceBar"),
  { ssr: false, loading: InlineStripSkeleton },
);
const AudioOverviewPlayer = dynamic(
  () => import("@/components/voice/AudioOverviewPlayer").then((m) => m.AudioOverviewPlayer),
  { ssr: false, loading: InlineCardSkeleton },
);
const AudioClipPlayer = dynamic(
  () => import("@/components/voice/AudioOverviewPlayer").then((m) => m.AudioClipPlayer),
  { ssr: false, loading: InlineCardSkeleton },
);
import { pairAudioWithManifests } from "@/components/voice/audio-player-types";
import {
  InlineFileCardProvider,
  mergeGeneratedFiles,
  unlinkedGeneratedFiles,
} from "@/components/common/InlineFileCard";
import Tooltip from "@/shared/ui/Tooltip";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import type {
  MessageAttachment,
  MessageRequestSnapshot,
} from "@/features/chat/ChatStateAdapter";
import { apiFetch, apiUrl } from "@/lib/api";
import { notify } from "@/lib/notifications";
import { docIconFor } from "@/lib/doc-attachments";
import { isQuoteAttachment, quoteText } from "@/lib/quote-attachments";
import { QUOTE_RULE_CLASS } from "@/components/chat/home/QuotedPassage";

import {
  GeneratedOutputFileActions,
  supportsGeneratedOutputActions,
} from "@/components/chat/GeneratedOutputFileActions";
import { PlayAudioButton } from "@/components/voice/SpeechButton";
export { PlayAudioButton } from "@/components/voice/SpeechButton";
import { dispatchOpenCustomLecture, questionForChatLecture } from "@/features/whiteboard/model/custom-lecture-events";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { useVoicePlaybackRate } from "@/hooks/useVoicePlaybackRate";
import {
  CHAT_ROW_CONTENT_VISIBILITY_STYLE,
  computeMessageWindow,
} from "@/lib/use-stick-to-bottom";

const HISTORICAL_ROW_STYLE = {
  ...CHAT_ROW_CONTENT_VISIBILITY_STYLE,
  containIntrinsicSize: "auto 140px",
};
import { extractMathAnimatorResult } from "@/lib/math-animator-types";
import { extractVideoLessonResult } from "@/lib/video-lesson-types";
import {
  extractQuizQuestionsForMessage,
  extractQuizTurnId,
} from "@/lib/quiz-types";
import { extractVisualizeResult, isManimResult } from "@/lib/visualize-types";
import { requestOpenVisualArtifactTab } from "@/lib/visual-artifact-bridge";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { hasVisibleMarkdownContent } from "@/lib/markdown-display";
import type { SelectedBookReference } from "@/lib/book-references";
import type { SessionSummary } from "@/lib/session-api";
const MessageThreadMarker = dynamic(
  () => import("./MessageThreadMarker"),
  { ssr: false, loading: InlineStripSkeleton },
);
import { buildVisiblePath, type SiblingInfo } from "@/lib/message-branches";
import { turnAnchorKey } from "@/lib/chat-outline";
import {
  inferredReadingMaterialId,
  readingPassageHref,
} from "@/lib/reading-citations";
import { isImeComposing } from "@/lib/ime";
import { shouldSubmitOnEnter } from "@/lib/composer-keyboard";
import { useImeComposing } from "@/lib/use-ime-composing";
import type { SpaceMemoryFile } from "@/lib/space-items";
import {
  extractAskUserPayload,
  extractMessageSegments,
  leadingTraceEvents,
  type MessageSegment,
} from "@/components/chat/home/ask-user-parser";

const AskUserOptions = dynamic(
  () => import("@/components/chat/home/AskUserOptions").then((m) => m.AskUserOptions),
  { ssr: false, loading: InlineViewerSkeleton },
);
const LearningProposalCard = dynamic(
  () => import("@/components/chat/home/LearningProposalCard").then((m) => m.LearningProposalCard),
  { ssr: false, loading: InlineViewerSkeleton },
);
const InlineVisualCard = dynamic(
  () => import("@/components/visualize/InlineVisualCard").then((m) => m.InlineVisualCard),
  { ssr: false, loading: InlineViewerSkeleton },
);
import {
  collectMasteryAnswerRejections,
  collectMasteryGrades,
  collectMasterySkips,
  extractMasteryQuestion,
  type MasteryGradeResult,
  type MasteryAnswerRejection,
  type MasteryQuestion,
} from "@/lib/mastery-question";
import { extractSetupCredential } from "@/lib/setup-signals";
import { extractPartnerDraft } from "@/lib/partner-draft";
import {
  extractCourseHandoffs,
  stripLeakedHandoffJson,
} from "@/lib/course-handoff";
import { extractCreationDraft } from "@/lib/creation-draft";

const SetupCredentialCard = dynamic(
  () => import("@/components/chat/home/SetupCredentialCard").then((m) => m.SetupCredentialCard),
  { ssr: false, loading: InlineViewerSkeleton },
);
const PartnerDraftCard = dynamic(
  () => import("@/components/chat/home/PartnerDraftCard").then((m) => m.PartnerDraftCard),
  { ssr: false, loading: InlineViewerSkeleton },
);
const CreationDraftCard = dynamic(
  () => import("@/components/chat/home/CreationDraftCard").then((m) => m.CreationDraftCard),
  { ssr: false, loading: InlineViewerSkeleton },
);
import { extractMasteryHandoffs } from "@/lib/mastery-handoff";
import type { ContextTreeItem } from "@/components/chat/home/ContextReferenceTree";

const ContextReferenceTree = dynamic(
  () => import("@/components/chat/home/ContextReferenceTree"),
  { ssr: false, loading: InlineCardSkeleton },
);
const AssistantActivity = dynamic(
  () => import("@/features/chat/trace/TracePresentation").then((m) => m.AssistantActivity),
  { ssr: false, loading: InlineCardSkeleton },
);
const NestedTraceFlow = dynamic(
  () => import("@/features/chat/trace/TracePresentation").then((m) => m.NestedTraceFlow),
  { ssr: false, loading: InlineCardSkeleton },
);
const TraceFlow = dynamic(
  () => import("@/features/chat/trace/TracePresentation").then((m) => m.TraceFlow),
  { ssr: false, loading: InlineCardSkeleton },
);
import type { MessageTraceMetadata } from "@/features/chat/trace/memory";
import { supportsSubmissionReplacement, type OrphanedFailedTurn } from "@/lib/session-api";
import { useConsultationReference } from "@/hooks/useConsultationReference";
import { AnswererMark } from "@/features/chat/trace/AnswererMark";
import { answererOf, parseAnswerBy } from "@/features/chat/trace/answerer";
import {
  authoritativeResearchReport,
  isConfirmedResearchFollowup,
  researchFollowupStatus,
} from "@/lib/deep-research-report";

const MasteryQuestionCard = dynamic(
  () => import("@/components/chat/home/MasteryQuestionCard"),
  { ssr: false, loading: InlineViewerSkeleton },
);
const MasterySourcePresentation = dynamic(
  () => import("@/components/chat/home/MasterySourcePresentation").then(module => module.MasterySourcePresentation),
  { ssr: false, loading: InlineCardSkeleton },
);
const CourseHandoffCards = dynamic(
  () => import("@/components/chat/home/CourseHandoffCard").then(module => module.CourseHandoffCards),
  { ssr: false, loading: InlineCardSkeleton },
);

const MasterySourcePages = dynamic(
  () => import("@/components/chat/home/MasterySourcePresentation").then(module => module.MasterySourcePages),
  { ssr: false, loading: InlineCardSkeleton },
);
const MasteryHandoffCards = dynamic(
  () => import("@/components/chat/home/MasteryHandoffCard").then(module => module.MasteryHandoffCards),
  { ssr: false, loading: InlineCardSkeleton },
);
const QuizViewer = dynamic(() => import("@/components/quiz/QuizViewer"), {
  ssr: false,
  loading: InlineViewerSkeleton,
});

const VisualizationViewer = dynamic(
  () => import("@/components/visualize/VisualizationViewer"),
  { ssr: false, loading: InlineViewerSkeleton },
);

interface ChatMessageItem {
  id?: number;
  role: "user" | "assistant" | "system";
  content: string;
  capability?: string;
  events?: StreamEvent[];
  trace?: MessageTraceMetadata;
  attachments?: MessageAttachment[];
  requestSnapshot?: MessageRequestSnapshot;
  parentMessageId?: number | null;
  /** The server never accepted this submission (#1594) — rendered as an
   *  unsent message, not an ordinary sent one. */
  failedSubmission?: boolean;
  failedSubmissionNeedsReview?: boolean;
  orphanedFailedTurn?: OrphanedFailedTurn;
  turnPedagogyMeta?: TurnPedagogyMeta;
  trustPostureMeta?: TrustPostureMeta;
}

interface NotebookReferenceGroup {
  notebookId: string;
  notebookName: string;
  count: number;
}

/**
 * What a run of working-out actually contains, for the memo below.
 *
 * Prose is identified by its length rather than its text because a streamed
 * segment only ever grows; a run of steps by how many events it holds.
 *
 * ``settled`` says a turn has moved on to writing its answer, and then only
 * the shape matters. The region a turn is working in stays open in the event
 * stream and keeps absorbing everything that arrives, so a finished run of
 * steps went on counting the answer's own deltas — 3300 events for a trace
 * drawing two rows — and reported itself as changed on every one of them.
 * Nothing below the answer can alter the working-out above it: a new round
 * would take the answer back into the process, which moves the shape.
 */
/**
 * The width of an ActivityRow's mark column: the 15px dot cell, the 10px gap
 * after it, and the 2px the stack insets itself by. Pulling a row left by
 * this lands its text on the same edge as the prose around it.
 */
const ROW_GUTTER = 27;

function processContentKey(
  segments: MessageSegment[],
  settled: boolean,
): string {
  return segments
    .map((seg) =>
      seg.kind === "ask_user"
        ? `q${seg.key}:${JSON.stringify(seg.data)}`
        : settled
          ? seg.key
          : seg.kind === "text"
            ? `t${seg.key}:${seg.text.length}`
            : seg.kind === "trace"
              ? `r${seg.key}:${seg.events.length}`
              : seg.key,
    )
    .join("|");
}

/**
 * Prose and the steps it introduced, in the order they were written.
 *
 * Spacing is owned here rather than left to each piece. Markdown carries a
 * bottom margin and the trace rows carried only a top one, so a row sat 24px
 * below the sentence that introduced it and flush against the one that
 * followed — reading as a heading for the next paragraph instead of as the
 * step between them. Both margins are stripped and one gap governs the whole
 * column, so the rhythm is even whichever way you read it.
 *
 * Alignment is owned here too, for the same reason. A trace row carries its
 * own mark column, so its text started {@link ROW_GUTTER}px right of the
 * prose above it and the column had four left edges inside 42px — the rule,
 * the prose, the dots, the row text. Read down it, every other line stepped
 * sideways. The rows are pulled back by exactly that gutter instead, which
 * leaves two edges: one content edge that prose and steps share, and the
 * dots hanging in the margin beside it, which is what a bullet gutter is.
 *
 * Memoized on what it holds rather than on the props it is handed.
 * ``messageSegments`` is rebuilt from scratch on every streamed delta, so the
 * working-out — which stops changing the moment a turn starts writing its
 * answer — arrived as a brand-new element tree on every frame of that answer.
 * React cannot skip a subtree whose elements it has never seen, so the whole
 * trace re-rendered for the answer's full length: profiled over one 35s turn,
 * 2905 renders costing 10.3s, none of which changed a pixel.
 *
 * ``events`` is deliberately left out of the comparison. It is read only to
 * verify reading-material locators, and anything that could verify one is a
 * tool call — which lands in a run of steps and moves the key on its own.
 */
const ProcessBody = memo(
  function ProcessBody({
    segments,
    events,
    language,
    density,
    isStreaming,
    readingMaterialId,
    readingMaterialRevision,
  }: {
    segments: MessageSegment[];
    events: StreamEvent[];
    /** The turn has moved on to its answer, so this run is finished. */
    settled: boolean;
    language?: string;
    density?: "prose" | "compact";
    isStreaming?: boolean;
    readingMaterialId?: string;
    readingMaterialRevision?: number;
  }) {
    return (
      <div
        className="flex flex-col gap-3"
        // The padding is the content edge — where prose starts and where a
        // row's text is pulled back to. Wide enough to hold the dots.
        style={{ paddingLeft: ROW_GUTTER }}
      >
        {segments.map((seg) =>
          seg.kind === "text" ? (
            <div key={seg.key} className="[&_.md-renderer>*:last-child]:mb-0">
              <AssistantResponse
                density={density}
                content={seg.text}
                language={language}
                isStreaming={isStreaming}
                readingMaterialId={readingMaterialId}
                readingMaterialRevision={readingMaterialRevision}
                events={events}
              />
            </div>
          ) : seg.kind === "trace" ? (
            <div
              key={seg.key}
              className="[&>div]:mb-0"
              style={{ marginLeft: -ROW_GUTTER }}
            >
              <TraceFlow events={seg.events} isStreaming={isStreaming} />
            </div>
          ) : seg.kind === "ask_user" && seg.data.resolved ? (
            <AskUserOptions
              key={seg.key}
              data={seg.data}
              onSubmit={() => false}
            />
          ) : null,
        )}
      </div>
    );
  },
  (a, b) =>
    a.language === b.language &&
    a.density === b.density &&
    a.isStreaming === b.isStreaming &&
    a.settled === b.settled &&
    a.readingMaterialId === b.readingMaterialId &&
    a.readingMaterialRevision === b.readingMaterialRevision &&
    processContentKey(a.segments, a.settled) ===
      processContentKey(b.segments, b.settled),
);

/**
 * A run of working-out that folds itself away.
 *
 * Used for the runs that follow a card — the leading run rides in the
 * message's activity header instead, which is already a disclosure and
 * already pinned at the top, so the common turn shows one line of chrome
 * rather than two.
 */
function ProcessFold({
  segments,
  children,
}: {
  segments: MessageSegment[];
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const [hasOpened, setHasOpened] = useState(false);
  const open = userOpen ?? false;
  const toolCalls = countProcessToolCalls(segments);

  return (
    <div className="mb-3">
      {/* Same shape as the activity header this fold echoes: the label first,
          the caret after it. The header has an orb holding the left column,
          so a leading caret here would make the two controls read as two
          different kinds of thing. */}
      <button
        type="button"
        onClick={() => { setHasOpened(true); setUserOpen(!open); }}
        aria-expanded={open}
        className="group/act flex items-center gap-2 text-left text-[12px] font-medium text-muted-foreground/55 transition-colors hover:text-[var(--foreground)]"
      >
        {toolCalls > 0
          ? t("{{count}} tool calls", { count: toolCalls })
          : t("Working notes")}
        <FoldCaret open={open} />
      </button>
      <ActivityFold open={open}>
        {hasOpened && <div className="pt-1">{children}</div>}
      </ActivityFold>
    </div>
  );
}

/**
 * What the learner sent while this turn was working, where the turn read it.
 *
 * Drawn as the learner's own bubble, only smaller, so the reply reads as one
 * conversation: the work above was done before it arrived, and everything
 * below was written knowing it.
 */
function SentMidTurn({ messages }: { messages: string[] }) {
  const { t } = useTranslation();
  return (
    <div data-sent-mid-turn="true" className="my-3 flex flex-col items-end gap-1">
      <span className="pr-1 text-[11px] text-[var(--muted-foreground)]">
        {t("You, while it worked")}
      </span>
      {messages.map((text, index) => (
        <div
          key={index}
          dir="auto"
          className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-[var(--secondary)] px-3.5 py-2 text-[13.5px] leading-relaxed text-[var(--foreground)]"
        >
          <LearningText size={13.5}>
            <InlineMathText text={text} />
          </LearningText>
        </div>
      ))}
    </div>
  );
}

/**
 * One row of the assistant message: a run of working-out, a card, or answer
 * prose. Cards and the answer stand on their own; a process run is what the
 * turn did before either of them and folds away once the turn has settled.
 */
type MessageBlock =
  | { kind: "process"; key: string; segments: MessageSegment[] }
  | { kind: "card"; key: string; segment: MessageSegment }
  | { kind: "answer"; key: string; segment: MessageSegment };

/**
 * Split a message into its blocks.
 *
 * A mastery question ends its turn, so the prose introducing it is teaching,
 * not commentary awaiting a later answer. Keep learner-facing text since the
 * previous card outside the fold even when tool work separates its parts.
 * Reasoning and tool payloads are trace segments and still fold normally.
 * Answered clarifications belong to the same process as the
 * work before and after them; only pending cards stand outside the fold.
 */
function buildMessageBlocks(
  segments: MessageSegment[],
  answerStart: number,
  isMastery: boolean,
): MessageBlock[] {
  const teaching = new Set<number>();
  const preserveTeachingBefore = (index: number) => {
    let before = index - 1;
    while (before >= 0 && segments[before].kind === "trace") before -= 1;
    // Later tool work cannot demote an already-written lesson into working
    // notes in a Mastery turn. Ordinary chat preserves only the immediate
    // introduction to its question, keeping earlier exploration folded.
    while (before >= 0) {
      const preceding = segments[before];
      if (preceding.kind === "text") teaching.add(before);
      else if (!isMastery || preceding.kind !== "trace") break;
      before -= 1;
    }
  };
  segments.forEach((segment, index) => {
    if (segment.kind === "mastery_question" || segment.kind === "inline_visual") {
      preserveTeachingBefore(index);
    }
  });
  // Keep Mastery teaching/feedback visible before an assessment arrives and
  // when a turn ends with bookkeeping without posing an assessment at all.
  if (isMastery) preserveTeachingBefore(segments.length);
  const blocks: MessageBlock[] = [];
  let run: MessageSegment[] = [];
  const flush = () => {
    if (!run.length) return;
    blocks.push({ kind: "process", key: `p-${run[0].key}`, segments: run });
    run = [];
  };
  segments.slice(0, answerStart).forEach((segment, index) => {
    if (
      (segment.kind === "ask_user" && !segment.data.resolved) ||
      segment.kind === "mastery_question" ||
      segment.kind === "learning_proposal" ||
      segment.kind === "inline_visual" ||
      // A presented lesson page is part of the lesson, not working-out.
      segment.kind === "source_view" ||
      // The learner's own words are conversation, not working-out to fold.
      segment.kind === "user_input"
    ) {
      flush();
      blocks.push({ kind: "card", key: segment.key, segment });
      return;
    }
    if (teaching.has(index)) {
      flush();
      blocks.push({ kind: "answer", key: segment.key, segment });
      return;
    }
    run.push(segment);
  });
  flush();
  segments.slice(answerStart).forEach((segment) => {
    blocks.push({ kind: "answer", key: segment.key, segment });
  });
  return blocks;
}

/**
 * How many steps a run of working-out took, for the line that names it.
 *
 * Steps only. Counting the paragraphs of commentary alongside them read as a
 * measure of how much was said rather than how much was done, which is the
 * thing a reader is deciding whether to open.
 */
function countProcessToolCalls(segments: MessageSegment[]): number {
  let toolCalls = 0;
  for (const segment of segments) {
    if (segment.kind !== "trace") continue;
    for (const event of segment.events) {
      if (event.type === "tool_call") toolCalls += 1;
    }
  }
  return toolCalls;
}

function imageSrcForAttachment(attachment: MessageAttachment): string | null {
  if (attachment.url) {
    if (
      attachment.url.startsWith("http") ||
      attachment.url.startsWith("blob:") ||
      attachment.url.startsWith("data:")
    ) {
      return attachment.url;
    }
    return apiUrl(attachment.url);
  }

  const base64 = attachment.base64?.trim();
  if (!base64) return null;
  if (base64.startsWith("data:")) return base64;
  return `data:${attachment.mime_type || "image/png"};base64,${base64}`;
}

/** Format a byte count for a file card subtitle (e.g. "14 KB"). */
function formatFileSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${unit === 0 ? value : value.toFixed(1)} ${units[unit]}`;
}

/** "DeepTutor_Introduction.pdf" → "DeepTutor Introduction" — the card title
 * reads like a document name; the extension already shows in the subtitle. */
function humanizeFilename(filename: string): string {
  const stem = filename.replace(/\.[A-Za-z0-9]{1,8}$/, "");
  return (
    stem
      .replace(/[_-]+/g, " ")
      .replace(/\s{2,}/g, " ")
      .trim() || filename
  );
}

/**
 * Files the assistant produced this turn (exec/code/media artifacts),
 * rendered as openable cards under the message — click to open in the Viewer
 * side panel, same path as user uploads. Sources: persisted ``generated``
 * attachments on the message (durable) merged with artifacts from streamed
 * tool_result events (live, while the turn is still running), deduped by URL.
 *
 * An image the reply already embeds with ``![](...)`` is drawn there, so its
 * card is left out; showing both reads as the figure appearing twice.
 */
export function GeneratedFileCards({
  attachments,
  events,
  content,
  onOpen,
  onAskSegment,
  sessionId,
}: {
  attachments: MessageAttachment[];
  events?: StreamEvent[];
  /** The reply text, used to tell which images are already shown inline. */
  content?: string;
  onOpen?: (attachment: MessageAttachment) => void;
  onAskSegment?: (prompt: string) => void;
  sessionId?: string | null;
}) {
  const { t } = useTranslation();
  const files = useMemo(() => {
    const merged = mergeGeneratedFiles(attachments, events);
    if (!content) return merged;
    const unlinked = new Set(unlinkedGeneratedFiles(content, merged, { imagesOnly: true }));
    return merged.filter(
      (file) => !file.mime_type?.startsWith("image/") || unlinked.has(file),
    );
  }, [attachments, events, content]);
  const { manifestByAudioIndex, consumedManifestIndices } = useMemo(
    () => pairAudioWithManifests(files),
    [files],
  );
  if (!files.length) return null;
  return (
    <div className="mt-3 flex flex-col gap-2">
      {files.map((a, i) => {
        if (consumedManifestIndices.has(i)) return null;
        const filename = a.filename || t("File");
        const key = a.workspace_item_id || a.id || a.url || `gen-${i}`;
        const mime = a.mime_type || "";
        const mediaSrc = imageSrcForAttachment(a);
        const caption = a.caption?.trim() || "";
        const isAudio =
          mime.startsWith("audio/") || /\.(?:wav|mp3|m4a|ogg|opus)$/i.test(filename);

        if (isAudio && (mediaSrc || a.url)) {
          const audioHref = mediaSrc || a.url || "";
          const pairedManifest = manifestByAudioIndex.get(i);
          const manifestHref = pairedManifest
            ? imageSrcForAttachment(pairedManifest) || pairedManifest.url || ""
            : "";
          return (
            <div key={key} className="w-full max-w-[min(740px,100%)]">
              {manifestHref ? (
                <AudioOverviewPlayer
                  audioUrl={audioHref}
                  manifestUrl={manifestHref}
                  title={a.title || humanizeFilename(filename)}
                  filename={filename}
                  scopeKey={sessionId ? `chat:${sessionId}` : "chat:audio-overview"}
                  onAskSegment={onAskSegment ? (prompt) => onAskSegment(prompt) : undefined}
                />
              ) : (
                <AudioClipPlayer
                  audioUrl={audioHref}
                  title={a.title || humanizeFilename(filename)}
                  scopeKey={sessionId ? `chat:${sessionId}` : "chat:audio-clip"}
                />
              )}
              {supportsGeneratedOutputActions(a) ? (
                <GeneratedOutputFileActions url={a.url || ""} />
              ) : null}
            </div>
          );
        }

        // Generated media renders inline; other MIME types use a file card.
        if (mime.startsWith("image/") && mediaSrc) {
          return (
            <div key={key} className="w-full max-w-[min(520px,90%)]">
              <button
                type="button"
                onClick={onOpen ? () => onOpen(a) : undefined}
                className="group block w-full overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] text-left shadow-sm transition hover:border-[var(--border)]"
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={mediaSrc}
                  alt={filename}
                  loading="lazy"
                  className="block max-h-[360px] w-full bg-[var(--background)] object-contain"
                />
                <span className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="min-w-0">
                    <span className="block truncate text-[12.5px] font-medium text-[var(--foreground)]">
                      {a.title || humanizeFilename(filename)}
                    </span>
                    {caption ? (
                      <span className="block truncate text-[11px] text-[var(--muted-foreground)]">
                        {caption}
                      </span>
                    ) : null}
                  </span>
                  <span className="shrink-0 text-[11px] text-[var(--muted-foreground)] transition group-hover:text-[var(--foreground)]">
                    {t("Open")}
                  </span>
                </span>
              </button>
              {supportsGeneratedOutputActions(a) ? (
                <GeneratedOutputFileActions url={a.url || ""} />
              ) : null}
            </div>
          );
        }

        if (mime.startsWith("video/") && mediaSrc) {
          return (
            <div
              key={key}
              className="w-full max-w-[min(520px,90%)] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] shadow-sm"
            >
              <video
                src={mediaSrc}
                controls
                preload="metadata"
                className="block max-h-[360px] w-full bg-black"
              />
              <button
                type="button"
                onClick={onOpen ? () => onOpen(a) : undefined}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition hover:bg-muted/30"
              >
                <span className="min-w-0">
                  <span className="block truncate text-[12.5px] font-medium text-[var(--foreground)]">
                    {a.title || humanizeFilename(filename)}
                  </span>
                  {caption ? (
                    <span className="block truncate text-[11px] text-[var(--muted-foreground)]">
                      {caption}
                    </span>
                  ) : null}
                </span>
                <span className="shrink-0 text-[11px] text-[var(--muted-foreground)]">
                  {t("Open")}
                </span>
              </button>
              {supportsGeneratedOutputActions(a) ? (
                <GeneratedOutputFileActions url={a.url || ""} />
              ) : null}
            </div>
          );
        }

        const spec = docIconFor(filename);
        const Icon = spec.Icon;
        const size = formatFileSize(a.size_bytes);
        return (
          <div key={key} className="w-full max-w-[min(520px,90%)]">
            <button
              type="button"
              onClick={onOpen ? () => onOpen(a) : undefined}
              className="group flex w-full items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2.5 text-left shadow-sm transition hover:border-[var(--border)] hover:bg-muted/30"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--background)]">
                <Icon className={`h-[18px] w-[18px] ${spec.tint}`} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-[var(--foreground)]">
                  {a.title || humanizeFilename(filename)}
                </span>
                <span className="block text-[11px] text-[var(--muted-foreground)]">
                  {caption || spec.label}
                  {size ? ` · ${size}` : ""}
                </span>
              </span>
              <span className="shrink-0 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition group-hover:bg-muted/40">
                {t("Open")}
              </span>
            </button>
            {supportsGeneratedOutputActions(a) ? (
              <GeneratedOutputFileActions url={a.url || ""} />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

export const AssistantMessage = memo(function AssistantMessage({
  msg,
  isStreaming,
  outlineStatus,
  sessionId,
  language,
  density,
  onSubmitUserReply,
  onAnswerMasteryQuestion,
  onSkipMasteryQuestion,
  onChallengeMasteryQuestion,
  researchRequestSnapshot,
  fallbackReadingMaterialId,
  onTraceToggle,
  masteryGrades,
  masterySkips,
  masteryAnswerRejections,
  onPeekCitation,
  onJumpToCitation,
  onStrictRetry,
  turnPedagogyMeta,
  isLeakFolded = false,
}: {
  msg: {
    id?: number;
    content: string;
    capability?: string;
    events?: StreamEvent[];
    trace?: MessageTraceMetadata;
  };
  isStreaming?: boolean;
  turnPedagogyMeta?: TurnPedagogyMeta | null;
  isLeakFolded?: boolean;
  /**
   * Every mastery verdict in the conversation, by question id. Collected once
   * for the whole list because a question answered in the composer is graded a
   * turn later than it was posed, and its card should still show the answer.
   */
  masteryGrades?: Map<string, MasteryGradeResult>;
  /** Every question the learner dropped, by id — collected the same way and
   *  for the same reason: the skip lands on a later turn than the card. */
  masterySkips?: Set<string>;
  masteryAnswerRejections?: Map<string, MasteryAnswerRejection>;
  outlineStatus?: "editing" | "researching" | "done" | "failed";
  sessionId?: string | null;
  language?: string;
  density?: "prose" | "compact";
  researchRequestSnapshot?: MessageRequestSnapshot | null;
  fallbackReadingMaterialId?: string;
  /** Notified when a persisted trace is opened or collapsed. Takes the id so
   *  the list can hand one callback to every row — see ``handleTraceToggle``. */
  onTraceToggle?: (messageId: number, open: boolean) => void;
  onPeekCitation?: (
    citation: Citation,
    openFullReader: (targetPage?: number) => Promise<void>,
  ) => void;
  onJumpToCitation?: (
    citation: Citation,
    targetPage: number,
    options?: { compare?: boolean },
  ) => boolean | Promise<boolean>;
  onStrictRetry?: () => void;
  /**
   * Submit a reply for a turn that is paused on ``ask_user``. Wired
   * through from the page so the card's option-buttons / free-text
   * input can deliver the user's selection back to the backend over
   * the unified WebSocket. Triggers a same-turn resume (no new user
   * bubble). Accepts either a flat string (legacy single-question) or
   * a structured object with per-question ``answers`` (v2 path).
   */
  onSubmitUserReply?: (
    reply:
      | string
      | {
          text?: string;
          answers?: Array<{ questionId: string; text: string }>;
        },
  ) => void | boolean | Promise<void | boolean>;
  /**
   * Answer a mastery question card. Unlike ``onSubmitUserReply`` this does
   * NOT resume a paused turn — posing a mastery question ends its turn, so
   * the answer starts the next one, exactly as typing it would. That is what
   * keeps the learner free to answer, ask something else, or come back later.
   */
  onAnswerMasteryQuestion?: (answer: {
    questionId: string;
    text: string;
    answers?: Array<{ questionId: string; text: string }>;
  }) => void | boolean | Promise<void | boolean>;
  /** Drop a question the learner does not want to answer. Same turn-starting
   *  shape as answering it, because the engine holds one open question per
   *  path: without this the tutor's next question is this same one again. */
  onSkipMasteryQuestion?: (
    questionId: string,
  ) => void | boolean | Promise<void | boolean>;
  onChallengeMasteryQuestion?: (questionId: string) => void | boolean | Promise<void | boolean>;
}) {
  const { t } = useTranslation();
  const events = useMemo(() => msg.events ?? [], [msg.events]);
  const eventReadingMaterialId = useMemo(
    () =>
      researchRequestSnapshot?.readingMaterialId
        ? undefined
        : inferredReadingMaterialId(events),
    [events, researchRequestSnapshot?.readingMaterialId],
  );
  const readingMaterialId =
    researchRequestSnapshot?.readingMaterialId ||
    eventReadingMaterialId ||
    fallbackReadingMaterialId;
  const readingMaterialRevision =
    researchRequestSnapshot?.readingMaterialId
      ? researchRequestSnapshot?.readingMaterialRevision
      : undefined;
  const resultEvent = useMemo(
    () => msg.events?.find((event) => event.type === "result") ?? null,
    [msg.events],
  );

  const outlinePreview = useMemo(() => {
    if (msg.capability !== "deep_research" || !resultEvent) return null;
    const meta = resultEvent.metadata as Record<string, unknown> | undefined;
    if (!meta?.outline_preview) return null;
    return {
      sub_topics: (meta.sub_topics ?? []) as Array<{
        title: string;
        overview: string;
      }>,
      topic: String(meta.topic ?? ""),
      research_config: (meta.research_config ?? null) as Record<
        string,
        unknown
      > | null,
    };
  }, [msg.capability, resultEvent]);

  const quizQuestions = useMemo(() => {
    if (msg.capability !== "deep_question") return null;
    // A successful final result is authoritative. A failed generation may
    // still have usable cards emitted before the failing question.
    return extractQuizQuestionsForMessage(msg.events ?? [], resultEvent?.metadata);
  }, [msg.capability, msg.events, resultEvent]);

  // Turn identity for the quiz card. Derived from the streamed events, not
  // just the final result event — during generation the result hasn't landed
  // yet, and a null turn id would let the QuizViewer fall back to
  // session-wide notebook state from a previous quiz (issue #677).
  const quizTurnId = useMemo(() => {
    if (msg.capability !== "deep_question") return null;
    return extractQuizTurnId(msg.events);
  }, [msg.capability, msg.events]);

  const mathAnimatorResult = useMemo(() => {
    if (msg.capability !== "math_animator" || !resultEvent) return null;
    return extractMathAnimatorResult(resultEvent.metadata);
  }, [msg.capability, resultEvent]);

  const visualizeResult = useMemo(() => {
    if (msg.capability !== "visualize" || !resultEvent) return null;
    return extractVisualizeResult(resultEvent.metadata);
  }, [msg.capability, resultEvent]);

  const videoLessonResult = useMemo(() => {
    // A one-turn capability or a resumed turn may still have the composer's
    // chat label. The capability that emitted the result is authoritative.
    // Ignore earlier intermediate results that do not carry a playable page.
    for (let index = events.length - 1; index >= 0; index -= 1) {
      const event = events[index];
      if (event.type !== "result" ||
          (event.source !== "video_lesson" && msg.capability !== "video_lesson")) continue;
      const lesson = extractVideoLessonResult(event.metadata);
      if (lesson) return lesson;
    }
    return null;
  }, [msg.capability, events]);

  // Detect the ``ask_user`` terminator payload: when the assistant turn
  // ended via the ``ask_user`` tool, this is the question the user is
  // expected to answer next. Render option chips below the message.
  const askUserPayload = useMemo(
    () => extractAskUserPayload(msg.events, { streaming: isStreaming }),
    [msg.events, isStreaming],
  );
  // A graded mastery question travels on the same pause channel as a
  // clarifying one: the study card that renders it shows the objective, the
  // attempt and the verdict, none of which the generic card has anywhere to
  // put.
  //
  // Only the last one is read here, for the surfaces that pin a single card
  // below the body. The default surface renders a card per segment instead —
  // a turn resumes on this same message after every answer, so working one
  // objective leaves a run of questions, and each card must show the question
  // it actually asked.
  const latestMasteryQuestion = useMemo(
    () => extractMasteryQuestion(msg.events),
    [msg.events],
  );
  // ``false`` — never a silent no-op — so a card with nowhere to send its
  // answer reopens instead of spinning forever. See ``submitUserReply``.
  const submitReply = useCallback(
    (reply: {
      text?: string;
      answers?: Array<{ questionId: string; text: string }>;
    }) => (onSubmitUserReply ? onSubmitUserReply(reply) : false),
    [onSubmitUserReply],
  );
  // The card is answered by sending the next message, so "already answered"
  // cannot come from a resolved pause any more — the turn that posed it is
  // long over. The verdict is the durable signal, and it survives a reload.
  const renderMasteryCard = useCallback(
    (question: MasteryQuestion) => {
      const grade = masteryGrades?.get(question.questionId) ?? null;
      return (
        <MasteryQuestionCard
          question={question}
          grade={grade}
          answered={Boolean(grade) && grade?.complete !== false && grade?.final !== false}
          skipped={masterySkips?.has(question.questionId) ?? false}
          submittedAnswer={grade?.learnerAnswer ?? ""}
          rejectionKey={!grade || grade.complete === false || grade.final === false ? masteryAnswerRejections?.get(question.questionId)?.retryKey : undefined}
          onSubmit={({ text, answers }) =>
            onAnswerMasteryQuestion
              ? onAnswerMasteryQuestion({
                  questionId: question.questionId,
                  text: String(text ?? ""),
                  ...(question.questionType === "group" ? { answers } : {}),
                })
              : false
          }
          onSkip={onSkipMasteryQuestion}
          onChallenge={onChallengeMasteryQuestion}
        />
      );
    },
    [
      masteryGrades,
      masterySkips,
      masteryAnswerRejections,
      onAnswerMasteryQuestion,
      onSkipMasteryQuestion,
  onChallengeMasteryQuestion,
    ],
  );
  // Set by ``request_credential`` when a configuration step needs a secret the
  // assistant must not handle itself.
  const setupCredential = useMemo(
    () => extractSetupCredential(msg.events),
    [msg.events],
  );

  const partnerDraft = useMemo(
    () => extractPartnerDraft(msg.events),
    [msg.events],
  );

  const courseHandoffs = useMemo(
    () => extractCourseHandoffs(msg.events),
    [msg.events],
  );

  const creationDraft = useMemo(
    () => extractCreationDraft(msg.events),
    [msg.events],
  );

  // Set by the mastery navigation tools when the learner asked to be taken
  // back to something they are studying. The offer carries a
  // destination, a reason, an editable opening line — for the surface that
  // actually teaches it.
  const masteryHandoffs = useMemo(
    () => extractMasteryHandoffs(msg.events),
    [msg.events],
  );

  // Some models write the hand-off out as literal JSON *and* call the tool, so
  // the card's own contents appear above it as raw arguments. Only stripped
  // once the turn is finished — mid-stream the text is still arriving and a
  // partial object would not match anyway — and only from a message that really
  // produced a card.
  const body = useMemo(
    () =>
      courseHandoffs.length && !isStreaming
        ? stripLeakedHandoffJson(msg.content)
        : msg.content,
    [courseHandoffs.length, isStreaming, msg.content],
  );

  // Interleaved segments for the default chat surface: the message is laid
  // out in the order it was written — what DeepTutor said it was about to do,
  // the work it then did, what it found, and so on down to the closing answer.
  // Only walked when this message will actually render through the default
  // branch (the research / quiz / animator / visualize branches have their own
  // layout and pin their cards elsewhere).
  const useInlineSegments =
    !outlinePreview &&
    !mathAnimatorResult &&
    !visualizeResult &&
    !videoLessonResult &&
    !(quizQuestions && quizQuestions.length > 0);
  const messageSegments = useMemo(
    () =>
      useInlineSegments
        ? extractMessageSegments(msg.events, msg.content, {
            streaming: isStreaming,
          })
        : [],
    [useInlineSegments, msg.events, msg.content, isStreaming],
  );
  // Pages already drawn at the tool call that presented them; the fallback
  // below only stacks the ones this layout had no place for.
  const placedSourcePages = useMemo(() => {
    const urls = new Set<string>();
    if (!useInlineSegments) return urls;
    for (const seg of messageSegments) {
      if (seg.kind === "source_view") seg.pages.forEach(page => urls.add(page.preview_url));
    }
    return urls;
  }, [useInlineSegments, messageSegments]);
  // Either card kind: a clarifying ask_user, a posed mastery question, or a learning proposal.
  const hasInlineCards =
    useInlineSegments &&
    messageSegments.some(
      (seg) =>
        seg.kind === "ask_user" ||
        seg.kind === "mastery_question" ||
        seg.kind === "learning_proposal" ||
        seg.kind === "inline_visual",
    );
  // Lay the body out from the segments whenever there is more to place than
  // one run of prose. A message with nothing but text gets the plain body
  // branch below, which is the same thing with less machinery.
  const useSegmentLayout =
    useInlineSegments && messageSegments.some((seg) => seg.kind !== "text");
  // Every trace row now renders inline, where the work happened. The header
  // block keeps its status line and nothing else — leaving rows up there too
  // would show each step twice.
  const headerTraceEvents = useMemo(
    () =>
      useSegmentLayout ? leadingTraceEvents(events, messageSegments) : undefined,
    [useSegmentLayout, messageSegments, events],
  );

  // Where the working-out stops and the answer starts.
  //
  // Everything a turn writes is worth watching while it works, and almost
  // none of it is worth re-reading afterwards. So the two are separate
  // layers: the process stays open and streams live, then folds itself into
  // one line the moment the turn settles into its closing answer.
  //
  // The boundary is the trailing run of prose — the text after the last step —
  // and it is structural, not timed: whatever is being written right now is
  // always placed as the answer, from its first character.
  // Teaching before a mastery question is also answer prose; the block
  // builder preserves it separately because that card ends the turn.
  //
  // Waiting for the terminal round before promoting it is what an earlier cut
  // did, and it meant the closing answer streamed INSIDE the collapsible
  // process and jumped out of it once finished. That leaks a question the
  // reader should never have been asked to hold — "is this the answer yet?" —
  // and it is a question we cannot answer at that point anyway: a round only
  // reveals whether it called tools after its prose is complete.
  //
  // Placing it optimistically inverts which case pays. Commentary is demoted
  // into the process when its round turns out to have called a tool, and that
  // costs one 14px slide at the exact moment the tool row appears below it —
  // motion that reads as the two being grouped. The answer, which is the text
  // the reader actually came for, never moves at all.
  const answerStart = useMemo(() => {
    let idx = messageSegments.length;
    while (idx > 0 && messageSegments[idx - 1].kind === "text") idx -= 1;
    return idx;
  }, [messageSegments]);
  // A turn that has started writing its answer is no longer changing the
  // working-out above it, which is what lets that whole subtree stop
  // re-deriving itself on every delta. Structural, like the boundary: if a new
  // round starts, the answer goes back into the process and this goes false.
  const processSettled = answerStart < messageSegments.length;
  // Separately again: whether the working-out folds itself away. This is the
  // one thing that does need the terminal-round signal, since it is the claim
  // that there is no more work coming at all.
  // Pending questions stay outside the disclosure so they remain answerable.
  // Once answered, a clarification joins the surrounding process so resumed
  // work continues under the original activity header.
  const messageBlocks = useMemo(
    () => buildMessageBlocks(messageSegments, answerStart, msg.capability === "mastery_path"),
    [messageSegments, answerStart, msg.capability],
  );
  // The leading run rides in the activity header, which is already pinned at
  // the top and already is a disclosure — giving it the process keeps the
  // message to ONE line of chrome instead of a status line plus a fold.
  // Only the segment layout hands its process to the header; a message with
  // nothing but prose renders through the plain body branch below, which would
  // otherwise draw the same opening sentence a second time.
  const headerProcess =
    useSegmentLayout && messageBlocks[0]?.kind === "process"
      ? messageBlocks[0]
      : null;
  const bodyBlocks = headerProcess ? messageBlocks.slice(1) : messageBlocks;

  const renderSegments = useCallback(
    (segments: MessageSegment[]) => (
      <ProcessBody
        density={density}
        segments={segments}
        events={events}
        settled={processSettled}
        language={language}
        isStreaming={isStreaming}
        readingMaterialId={readingMaterialId}
        readingMaterialRevision={readingMaterialRevision}
      />
    ),
    [
      language,
      density,
      isStreaming,
      readingMaterialId,
      readingMaterialRevision,
      events,
      processSettled,
    ],
  );
  const headerProcessSummary = useMemo(() => {
    if (!headerProcess) return undefined;
    const toolCalls = countProcessToolCalls(headerProcess.segments);
    return toolCalls > 0
      ? t("{{count}} tool calls", { count: toolCalls })
      : undefined;
  }, [headerProcess, t]);

  // A turn handed to a partner or an agent is theirs: the header shows them.
  const answerer = useMemo(() => answererOf(events), [events]);

  const researchInProgress =
    outlineStatus === "researching" ||
    outlineStatus === "done" ||
    outlineStatus === "failed";
  const showResearchBody =
    Boolean(outlinePreview) && researchInProgress && Boolean(msg.content);

  const shouldGentleFold =
    !isStreaming &&
    !isLeakFolded &&
    (turnPedagogyMeta?.stage === "one_bite_step" ||
      Boolean(turnPedagogyMeta?.one_bite_overflow));

  const renderFoldableAnswerResponse = (
    answerText: string,
    key?: string,
  ) => {
    const fold = shouldGentleFold ? splitParagraphFold(answerText) : null;
    if (fold?.shouldFold) {
      return (
        <div key={key}>
          <AssistantResponse
            density={density}
            answerAnchor
            content={fold.preview}
            language={language}
            isStreaming={isStreaming}
            readingMaterialId={readingMaterialId}
            readingMaterialRevision={readingMaterialRevision}
            events={events}
          />
          <details
            data-testid="one-bite-paragraph-fold"
            className="mt-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-[13px] text-[var(--foreground)]"
          >
            <summary className="cursor-pointer select-none font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]">
              {t("cognitive.oneBiteFoldSummary")}
            </summary>
            <div className="mt-2 border-t border-[var(--border)] pt-2">
              <AssistantResponse
                density={density}
                content={fold.remainder}
                language={language}
                isStreaming={false}
                readingMaterialId={readingMaterialId}
                readingMaterialRevision={readingMaterialRevision}
                events={events}
              />
            </div>
          </details>
        </div>
      );
    }
    return (
      <AssistantResponse
        key={key}
        density={density}
        answerAnchor
        content={answerText}
        language={language}
        isStreaming={isStreaming}
        readingMaterialId={readingMaterialId}
        readingMaterialRevision={readingMaterialRevision}
        events={events}
      />
    );
  };

  return (
    <>
      {/* Activity block pinned to the TOP: the status header
          ("DeepTutor Exploring… · 8s" → "DeepTutor responded. · 10s") with
          the exploring trace nested beneath it — expanded while DeepTutor is
          still working, collapsed once it settles into the final answer. */}
      <AssistantActivity
        events={events}
        answerer={answerer}
        traceEvents={headerTraceEvents}
        isStreaming={isStreaming}
        content={msg.content}
        // ``events`` is a preview of a persisted turn — the events marking
        // where it began are not in it — so the header times the turn from
        // this span instead of from what survived the preview.
        traceBounds={msg.trace}
        // The settled preview drops ``thinking``, which for a round that
        // called no tools is the whole trace. Say that the server still holds
        // it, so the header stays openable and the click can fetch it.
        hasStoredTrace={Boolean(
          msg.trace?.turn_id &&
            (msg.trace?.truncated ||
              (msg.trace?.total ?? 0) > (msg.events?.length ?? 0)),
        )}
        className="mb-3"
        onTraceToggle={
          msg.id != null && msg.trace?.turn_id
            ? (open) => onTraceToggle?.(msg.id as number, open)
            : undefined
        }
        // The turn's working-out, folded behind this same header. One line of
        // chrome does both jobs: it says what is happening while the turn runs
        // and, once it settles, what it did on the way to the answer.
        processContent={
          headerProcess ? renderSegments(headerProcess.segments) : undefined
        }
        processSummary={headerProcessSummary}
      />
      {outlinePreview && outlinePreview.sub_topics.length > 0 ? (
        <>
          {/* Layout for the merged research bubble:
                1. trace rows (above, via TraceFlow)
                2. ask_user Q&A summary (collapsible once research starts)
                3. Outline editor (auto-collapses once locked)
                4. Final report body (only after research is underway)
              The Q&A intentionally sits ABOVE the outline so the user
              sees the path that produced the outline before the outline
              itself. */}
          {askUserPayload ? (
            <AskUserOptions
              data={askUserPayload}
              onSubmit={submitReply}
              collapsible={researchInProgress}
              defaultCollapsed={researchInProgress}
            />
          ) : null}
          {showResearchBody ? (
            <AssistantResponse
              density={density}
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
        </>
      ) : visualizeResult ? (
        <>
          {hasVisibleMarkdownContent(msg.content) && !/^\s*```[\s\S]*```\s*$/.test(msg.content) ? (
            <AssistantResponse
              density={density}
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
          <VisualizationViewer
            result={visualizeResult}
            visualId={`viz-${String(msg.id)}`}
            sessionKey={sessionId ?? null}
            onPinToCanvas={() =>
              requestOpenVisualArtifactTab({
                id: `viz-${String(msg.id)}`,
                title:
                  (!isManimResult(visualizeResult) &&
                    visualizeResult.presentation.title) ||
                  t("inlineVisual.visualCanvasTab"),
                result: visualizeResult,
              })
            }
          />
        </>
      ) : (mathAnimatorResult || videoLessonResult) ? (
        <>
          {msg.content ? (
            <AssistantResponse
              density={density}
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
        </>
      ) : quizQuestions && quizQuestions.length > 0 ? (
        <>
          {/* The quiz preface (the "I researched X, now let me quiz you on Y"
              sentence the user watched stream in) rides along ABOVE the quiz
              card. Without this, the streamed text
              vanishes from the bubble the moment the first card appears
              because the branch above is mutually exclusive with
              <AssistantResponse>. The body is already free of the
              per-question markdown — the pipeline trims that out of
              ``msg.content`` since the QuizViewer renders the cards
              themselves. */}
          {msg.content ? (
            <AssistantResponse
              density={density}
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
          <QuizViewer
            questions={quizQuestions}
            sessionId={sessionId}
            turnId={quizTurnId}
            language={language}
          />
        </>
      ) : useSegmentLayout ? (
        // Default chat surface. The working-out (prose interleaved with the
        // steps it introduced) is one layer, folded once the turn settles; the
        // closing answer is the other and always stands plain. Pending cards
        // stay outside the process until the user answers them.
        bodyBlocks.map((block, blockIndex) =>
          block.kind === "process" ? (
            <ProcessFold
              key={block.key}
              segments={block.segments}
            >
              {renderSegments(block.segments)}
            </ProcessFold>
          ) : block.kind === "card" ? (
            block.segment.kind === "mastery_question" ? (
              <div key={block.key}>
                {renderMasteryCard(block.segment.question)}
              </div>
            ) : block.segment.kind === "source_view" ? (
              <MasterySourcePages key={block.key} pages={block.segment.pages} />
            ) : block.segment.kind === "ask_user" ? (
              <AskUserOptions
                key={block.key}
                data={block.segment.data}
                onSubmit={submitReply}
              />
            ) : block.segment.kind === "learning_proposal" ? (
              <LearningProposalCard
                key={block.key}
                proposal={block.segment.proposal}
              />
            ) : block.segment.kind === "inline_visual" ? (
              <InlineVisualCard
                key={block.key}
                segmentKey={`${String(msg.id)}:${block.segment.toolCallId || block.key}`}
                data={block.segment.data}
                sessionKey={sessionId ?? null}
              />
            ) : block.segment.kind === "user_input" ? (
              <SentMidTurn key={block.key} messages={block.segment.messages} />
            ) : null
          ) : block.segment.kind === "text" ? (
            blockIndex === bodyBlocks.length - 1 ? (
              renderFoldableAnswerResponse(block.segment.text, block.key)
            ) : (
              <AssistantResponse
                density={density}
                answerAnchor
                key={block.key}
                content={block.segment.text}
                language={language}
                isStreaming={isStreaming}
                readingMaterialId={readingMaterialId}
                readingMaterialRevision={readingMaterialRevision}
                events={events}
              />
            )
          ) : null,
        )
      ) : (
        renderFoldableAnswerResponse(body)
      )}
      {events.some(event => event.type === "sources" &&
        Array.isArray(event.metadata.sources) && event.metadata.sources.some(source =>
          source && typeof source === "object" &&
          (source.presentation === "teaching" || source.presentation === "reveal"))) &&
        <MasterySourcePresentation events={events} placed={placedSourcePages} />}
      <CitationSources
        events={events}
        answer={msg.content}
        sessionId={sessionId}
        messageId={msg.id}
        isStreaming={isStreaming}
        onPeekCitation={onPeekCitation}
        onJumpToCitation={onJumpToCitation}
      />
      {hasCandidateRagFigures(events) ? (
        <RagSourceFigures events={events} />
      ) : null}
      {(() => {
        let correction: {
          severity?: string;
          summary?: string;
          can_strict_retry?: boolean;
          invalid_pages?: unknown;
          allowed_pages?: unknown;
          violations?: unknown;
        } | null = null;
        for (let idx = events.length - 1; idx >= 0; idx -= 1) {
          const ev = events[idx];
          if (
            ev.type === "observation" &&
            ev.metadata &&
            ev.metadata.trace_kind === "grounding_correction"
          ) {
            correction = ev.metadata as {
              severity?: string;
              summary?: string;
              can_strict_retry?: boolean;
              invalid_pages?: unknown;
              allowed_pages?: unknown;
              violations?: unknown;
            };
            break;
          }
        }
        if (!correction) return null;
        const isZh =
          typeof language === "string" && language.trim()
            ? language.toLowerCase().startsWith("zh")
            : /[\u4e00-\u9fff]/.test(t("groundingReview.calloutTitle"));
        const pageSep = isZh ? "、" : ", ";
        const parsePositivePages = (raw: unknown): number[] =>
          Array.isArray(raw)
            ? Array.from(
                new Set(
                  raw
                    .map((item) => Number(item))
                    .filter((num) => Number.isSafeInteger(num) && num > 0),
                ),
              )
            : [];
        const formatPageList = (pages: number[]): string => {
          const shown = pages
            .slice(0, 6)
            .map((page) => t("groundingReview.pageLabel", { page }))
            .join(pageSep);
          return pages.length > 6 ? `${shown}${isZh ? "等" : ", ..."}` : shown;
        };
        const rawSummary = String(correction.summary || "").trim();
        const allowedPages = parsePositivePages(correction.allowed_pages);
        const allowedSet = new Set(allowedPages);
        const violationCodes = Array.isArray(correction.violations)
          ? correction.violations
              .map((item) =>
                item && typeof item === "object"
                  ? String((item as { code?: unknown }).code || "").trim()
                  : "",
              )
              .filter(Boolean)
          : [];
        const hasInternalAuditorJargon =
          /应判为不通过|判为不通过|不通过|未获允许|未获授权|审核未通过|核验不通过|未通过核验|未通过审核|核验失败|审核失败|判为失败|非法页码|合法页码|严格核验重答|白名单|允许(?:页码)?列表|allowed_pages|invalid_pages|illegal_page_citation|hard\s+violation|should\s+fail|must\s+fail|unpermitted|disallowed|unallowed|failed\s+audit|audit\s+failed|fail\s+verification|verification\s+failed|not\s+in\s+allowed|out[- ]of[- ]bounds\s+page|tier[012]/i.test(
            rawSummary,
          );
        const pageBracketRe =
          /`?[\[【]pp?\.?\s*(\d+(?:\s*[-–—~～]\s*\d+)?(?:\s*[、,，;；]\s*(?:pp?\.?\s*)?\d+(?:\s*[-–—~～]\s*\d+)?)*)[\]】]`?/gi;
        const sourceOrdinalRe = /`?[\[【](S\d+(?:\s*[,，、;；]\s*S?\d+)*)[\]】]`?/gi;
        const invalidPages = parsePositivePages(correction.invalid_pages);
        const canInferInvalidFromText =
          invalidPages.length === 0 &&
          Boolean(rawSummary) &&
          hasInternalAuditorJargon &&
          (violationCodes.length === 0 || violationCodes.includes("illegal_page_citation"));
        if (canInferInvalidFromText) {
          for (const m of rawSummary.matchAll(pageBracketRe)) {
            const spec = m[1] || "";
            for (const part of spec.split(/[,，、;；]/)) {
              const trimmed = part.trim().replace(/^pp?\.?\s*/i, "").trim();
              const rangeMatch = /^(\d+)\s*[-–—~～]\s*(\d+)$/.exec(trimmed);
              if (rangeMatch) {
                const lo = Math.min(Number(rangeMatch[1]), Number(rangeMatch[2]));
                const hi = Math.min(Math.max(Number(rangeMatch[1]), Number(rangeMatch[2])), lo + 10);
                for (let p = lo; p <= hi; p += 1) {
                  if (p > 0 && !allowedSet.has(p) && !invalidPages.includes(p)) invalidPages.push(p);
                }
              } else {
                const n = Number(trimmed);
                if (Number.isSafeInteger(n) && n > 0 && !allowedSet.has(n) && !invalidPages.includes(n)) {
                  invalidPages.push(n);
                }
              }
            }
          }
        }
        const sanitizeSummary = (text: string): string =>
          text
            .replace(pageBracketRe, (_m, spec: string) =>
              spec
                .split(/[,，、;；]/)
                .map((part) =>
                  part
                    .trim()
                    .replace(/^pp?\.?\s*/i, "")
                    .replace(/\s+/g, "")
                    .replace(/[~～]/g, "-"),
                )
                .filter(Boolean)
                .map((part) => t("groundingReview.pageLabel", { page: part }))
                .join(pageSep),
            )
            .replace(sourceOrdinalRe, (_m, spec: string) => {
              const nums = spec.match(/\d+/g) || [];
              return nums
                .map((id) => t("groundingReview.sourceOrdinalLabel", { id }))
                .join(pageSep);
            })
            .replace(/\s{2,}/g, " ")
            .trim();
        let displaySummary = "";
        if (hasInternalAuditorJargon || !rawSummary) {
          if (invalidPages.length > 0 && allowedPages.length > 0) {
            displaySummary = t("groundingReview.unverifiedPagesWithAllowedSummary", {
              pages: formatPageList(invalidPages),
              allowed: formatPageList(allowedPages),
            });
          } else if (invalidPages.length > 0) {
            displaySummary = t("groundingReview.unverifiedPagesSummary", {
              pages: formatPageList(invalidPages),
            });
          } else {
            displaySummary = t("groundingReview.defaultSummary");
          }
        } else {
          displaySummary = sanitizeSummary(rawSummary) || t("groundingReview.defaultSummary");
        }
        return (
          <SemanticCallout
            className="mt-3"
            tone={correction.severity === "danger" ? "danger" : "warning"}
            title={t("groundingReview.calloutTitle")}
            action={
              onStrictRetry && correction.can_strict_retry !== false ? (
                <button
                  type="button"
                  onClick={onStrictRetry}
                  className="inline-flex items-center gap-1 rounded-[var(--dt-radius-md)] border border-current/25 px-2.5 py-1 text-[12px] font-medium transition-colors hover:bg-surface-2"
                >
                  {t("groundingReview.strictRetryButton")}
                </button>
              ) : undefined
            }
          >
            <p>{displaySummary}</p>
          </SemanticCallout>
        );
      })()}
      {/* Non-default branches (quiz, math animator, visualize) keep the
          card below the body. The default branch inlines it via
          ``messageSegments``; the research branch renders its own card
          above the outline editor — both skip this fallback. */}
      {!outlinePreview && !hasInlineCards && latestMasteryQuestion
        ? renderMasteryCard(latestMasteryQuestion)
        : null}
      {!outlinePreview &&
      !hasInlineCards &&
      !latestMasteryQuestion &&
      askUserPayload ? (
        <AskUserOptions data={askUserPayload} onSubmit={submitReply} />
      ) : null}
      {/* Credential hand-off sits below whichever body branch rendered: it
          supplements the answer ("here's where to paste the key") rather than
          replacing it, and applies to every branch. */}
      {setupCredential ? <SetupCredentialCard data={setupCredential} /> : null}
      {partnerDraft ? <PartnerDraftCard data={partnerDraft} /> : null}
      {/* Course Study's hand-offs sit last: they are what to do *after* reading
          the answer, so they belong below it rather than competing with it. */}
      {courseHandoffs.length > 0 && <CourseHandoffCards handoffs={courseHandoffs} />}
      {creationDraft ? <CreationDraftCard data={creationDraft} /> : null}
      {masteryHandoffs.length > 0 && <MasteryHandoffCards handoffs={masteryHandoffs} />}
    </>
  );
});

AssistantMessage.displayName = "AssistantMessage";

// Claude-style icon-only message action: a quiet 15px glyph with the label
// in an instant tooltip, brightening on hover.
export function RoughActionButton({
  icon: Icon,
  label,
  onClick,
  onMouseDown,
  disabled,
  testId,
  showLabel = false,
}: {
  icon: LucideIcon;
  showLabel?: boolean;
  label: string;
  onClick: (event: React.MouseEvent<HTMLButtonElement>) => void;
  onMouseDown?: (event: React.MouseEvent<HTMLButtonElement>) => void;
  disabled?: boolean;
  testId?: string;
}) {
  return (
    <Tooltip label={label} side="top">
      <button
        type="button"
        data-testid={testId}
        onMouseDown={onMouseDown}
        onClick={onClick}
        disabled={disabled}
        aria-label={label}
        className="inline-flex items-center justify-center rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-muted/50 hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-35"
      >
        <Icon size={15} strokeWidth={1.5} aria-hidden="true" />
        {showLabel && <span className="ml-1 text-xs font-medium">{label}</span>}
      </button>
    </Tooltip>
  );
}

/**
 * ``Promise<void>`` and not ``void | Promise<void>``: this button reports
 * success to the user, so it needs a handler that can tell it about failure.
 * A synchronously-void handler has no way to, which is how a swallowed
 * clipboard error came to be rendered as 已复制.
 */
type CopyHandler = (content: string) => Promise<void>;

export function CopyActionButton({
  content,
  onCopy,
}: {
  content: string;
  onCopy: CopyHandler;
}) {
  const { t } = useTranslation();
  const [outcome, setOutcome] = useState<"idle" | "copied" | "failed">("idle");
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const handleClick = useCallback(() => {
    const settle = (next: "copied" | "failed") => {
      setOutcome(next);
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => setOutcome("idle"), 1600);
    };
    // `Promise.resolve().then(() => onCopy(...))` rather than
    // `Promise.resolve(onCopy(...))`: the latter runs the handler outside the
    // chain, so a *synchronous* throw — which is exactly what reading
    // `navigator.clipboard.writeText` on an insecure origin does — escapes it.
    void Promise.resolve()
      .then(() => onCopy(content))
      .then(
        () => settle("copied"),
        () => settle("failed"),
      );
  }, [content, onCopy]);

  const label =
    outcome === "copied"
      ? t("Copied")
      : outcome === "failed"
        ? t("Could not copy")
        : t("Copy");

  return (
    <Tooltip label={label} side="top">
      <button
        type="button"
        onClick={handleClick}
        aria-live="polite"
        aria-label={label}
        className={`inline-flex items-center justify-center rounded-md p-1 transition-colors ${
          outcome === "copied"
            ? "text-[var(--primary)]"
            : outcome === "failed"
              ? "text-[var(--destructive)]"
              : "text-[var(--muted-foreground)] hover:bg-muted/50 hover:text-[var(--foreground)]"
        }`}
      >
        {outcome === "copied" ? (
          <Check size={15} strokeWidth={2} />
        ) : outcome === "failed" ? (
          <X size={15} strokeWidth={2} />
        ) : (
          <Copy size={15} strokeWidth={1.5} />
        )}
      </button>
    </Tooltip>
  );
}


function BranchNavigator({
  info,
  onSwitch,
}: {
  info: SiblingInfo;
  onSwitch: (childId: number) => void;
}) {
  const { t } = useTranslation();
  const prevIdx = info.index - 2; // 0-based prev index
  const nextIdx = info.index; // 0-based next index
  const prevId = prevIdx >= 0 ? info.siblingIds[prevIdx] : null;
  const nextId =
    nextIdx < info.siblingIds.length ? info.siblingIds[nextIdx] : null;
  return (
    <div className="inline-flex items-center gap-0.5 text-[10.5px] text-[var(--muted-foreground)]">
      <button
        type="button"
        onClick={() => prevId !== null && onSwitch(prevId)}
        disabled={prevId === null}
        aria-label={t("Previous branch")}
        className="rounded p-0.5 transition-colors hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-30"
      >
        <ChevronLeft size={12} strokeWidth={1.8} />
      </button>
      <span className="select-none tabular-nums">
        {info.index} / {info.total}
      </span>
      <button
        type="button"
        onClick={() => nextId !== null && onSwitch(nextId)}
        disabled={nextId === null}
        aria-label={t("Next branch")}
        className="rounded p-0.5 transition-colors hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-30"
      >
        <ChevronRight size={12} strokeWidth={1.8} />
      </button>
    </div>
  );
}

function DeleteTurnButton({ onDelete }: { onDelete: () => void }) {
  const { t } = useTranslation();
  const [confirm, setConfirm] = useState(false);
  if (!confirm) {
    return (
      <RoughActionButton
        icon={Trash2}
        label={t("Delete")}
        onClick={() => setConfirm(true)}
      />
    );
  }
  return (
    <div className="inline-flex items-center gap-1.5 text-[11px]">
      <span className="text-[var(--muted-foreground)]">
        {t("Delete this turn?")}
      </span>
      <button
        type="button"
        onClick={() => {
          onDelete();
          setConfirm(false);
        }}
        className="rounded-md px-1.5 py-0.5 font-medium text-[var(--destructive)] hover:bg-destructive/10"
      >
        {t("Delete")}
      </button>
      <button
        type="button"
        onClick={() => setConfirm(false)}
        className="rounded-md px-1.5 py-0.5 font-medium text-[var(--muted-foreground)] hover:bg-muted/40"
      >
        {t("Cancel")}
      </button>
    </div>
  );
}

export const UserMessage = memo(function UserMessage({
  msg,
  index,
  onPreviewAttachment,
  onCopy,
  onEdit,
  onDiscardFailedSubmission,
  onRetryFailedSubmission,
  editDisabled,
  siblingInfo,
  onSwitchBranch,
  availableKbNames,
  kbDisplayNames,
  showModeBadge,
  onOpenConsultation,
}: {
  msg: ChatMessageItem;
  index: number;
  onPreviewAttachment?: (attachment: MessageAttachment) => void;
  /** Optional inline citation peek handler (passed by `/chat`, omitted inside ReadingCompanion). */
  onPeekCitation?: (
    citation: Citation,
    openFullReader: (targetPage?: number) => Promise<void>,
  ) => void;
  onCopy?: CopyHandler;
  onEdit?: (messageId: number, newContent: string) => void | boolean | Promise<void | boolean>;
  onDiscardFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  onRetryFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  editDisabled?: boolean;
  siblingInfo?: SiblingInfo;
  onSwitchBranch?: (parentMessageId: number | null, childId: number) => void;
  /** Names of KBs confirmed to exist. Omitted when the KB list is unavailable. */
  availableKbNames?: Set<string>;
  /** Qualified KB ref -> display name from the selection catalog; the chip
   *  label falls back to the raw ref when no entry matches. */
  kbDisplayNames?: Record<string, string>;
  /** Label the bubble with its capability. A single-capability surface
   *  already names the mode in its own chrome. */
  showModeBadge?: boolean;
  onOpenConsultation?: () => void;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(msg.content);
  const [discarding, setDiscarding] = useState(false);
  const [discardFailed, setDiscardFailed] = useState(false);
  const [submittingEdit, setSubmittingEdit] = useState(false);
  const [editFailed, setEditFailed] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const { isComposingRef, onCompositionStart, onCompositionEnd } =
    useImeComposing();
  // Connected subagents ride in knowledge_bases (same selection path) but are
  // agents, not KBs — this maps a selected name to its backend kind so the
  // reference chip can badge it with the agent's brand icon.
  const consultation = useConsultationReference(msg.requestSnapshot?.config);
  // ``msg.id`` can be a negative client-side sentinel for optimistic
  // (just-sent, not yet reconciled with the server) rows. We still allow
  // the Edit button to surface — ``editMessage`` in the context handles
  // the optimistic case by triggering a session reload to resolve the
  // real id before submitting the branch.
  const [userMathEnabled, setUserMathEnabled] = useUserMathRenderPreference();
  const [replacementAvailable, setReplacementAvailable] = useState(false);
  const needsReplacement = Boolean(msg.failedSubmission && onEdit);
  useEffect(() => {
    if (!needsReplacement) return;
    let active = true;
    void supportsSubmissionReplacement().then(value => {
      if (active) setReplacementAvailable(value);
    });
    return () => { active = false; };
  }, [needsReplacement]);
  if (msg.content.startsWith("[Quiz Performance]")) return null;
  const canEdit =
    Boolean(onEdit) && typeof msg.id === "number" && !editDisabled && (!msg.failedSubmission || replacementAvailable);
  const discardDraft = async () => {
    if (!onDiscardFailedSubmission || typeof msg.id !== "number" || editDisabled || discarding) return;
    setDiscarding(true);
    setDiscardFailed(false);
    try {
      if (!await onDiscardFailedSubmission(msg.id)) setDiscardFailed(true);
    } catch {
      setDiscardFailed(true);
    } finally {
      setDiscarding(false);
    }
  };
  const startEdit = () => {
    if (!canEdit) return;
    setDraft(msg.content);
    setEditing(true);
  };
  const cancelEdit = () => {
    setEditing(false);
    setDraft(msg.content);
  };
  const submitEdit = async () => {
    if (submittingEdit) return;
    const trimmed = draft.trim();
    if (!trimmed || trimmed === msg.content) {
      cancelEdit();
      return;
    }
    if (typeof msg.id !== "number") return;
    setSubmittingEdit(true);
    setEditFailed(false);
    try {
      if (await onEdit?.(msg.id, trimmed) === false) setEditFailed(true);
      else setEditing(false);
    } catch {
      setEditFailed(true);
    } finally {
      setSubmittingEdit(false);
    }
  };

  // Everything this turn carried — file attachments plus the request
  // snapshot's Space references — rendered as one collapsed tree under
  // the bubble (the sent-message mirror of the composer's tree).
  const snap = msg.requestSnapshot;
  const hasMathCandidate =
    msg.content.includes("$") || msg.content.includes("\\");
  const renderUserMath = shouldRenderUserMath(msg.content, userMathEnabled);
  const renderedUserText = renderUserMath
    ? escapeCurrencyDollarsForMath(msg.content)
    : msg.content;
  const handedTo = parseAnswerBy(snap?.config?.answer_by);
  const refTreeItems: ContextTreeItem[] = [
    ...(consultation ? [{
      key: `${consultation.kind}-${consultation.id}`,
      icon: consultation.kind === "partner_group" ? UsersRound : UserRound,
      kind: t(consultation.kind === "partner_group" ? "Organize partner discussion" : "Ask partner"),
      label: consultation.name,
      onClick: onOpenConsultation,
    }] : []),
    ...(msg.attachments ?? []).filter((a) => !isQuoteAttachment(a)).map((a, ai): ContextTreeItem => {
      const filename = a.filename || t("Attachment");
      const spec = docIconFor(filename);
      const src = a.type === "image" ? imageSrcForAttachment(a) : null;
      return {
        key: `att-${ai}`,
        icon: spec.Icon,
        kind: spec.label,
        label: filename,
        thumbnailUrl: src ?? undefined,
        onClick: onPreviewAttachment ? () => onPreviewAttachment(a) : undefined,
      };
    }),
    ...(snap?.knowledgeBases ?? [])
      .filter(
        (name) =>
          !availableKbNames || availableKbNames.has(name),
      )
      .map((name): ContextTreeItem => {
        return {
          key: `kb-${name}`,
          icon: Database,
          kind: t("Knowledge"),
          label: kbDisplayNames?.[name] ?? name,
        };
      }),
    ...(snap?.bookReferences ?? []).map((ref): ContextTreeItem => ({
      key: `book-${ref.book_id}`,
      icon: BookOpen,
      kind: t("Book"),
      label: `${ref.page_ids.length} ${t("chapters")}`,
    })),
    ...(snap?.readingReferences ?? []).map((ref): ContextTreeItem => ({
      key: `reading-${ref.material_id}-r${ref.revision}`,
      icon: BookMarked,
      kind: t("Reading"),
      label: `${ref.locators.length} ${t("reading sections")}`,
    })),
    ...(snap?.notebookReferences ?? []).map((ref): ContextTreeItem => ({
      key: `nb-${ref.notebook_id}`,
      icon: BookOpen,
      kind: t("Notebook"),
      label: `${ref.record_ids.length} ${t("records")}`,
    })),
    // Imported agent conversations are folded into the same history_references
    // payload but carry the `imported_` id prefix — split them back out so they
    // read as "My Agents" rather than "Chat History" (mirrors the composer).
    ...(snap?.historyReferences ?? [])
      .filter((sid) => !sid.startsWith("imported_"))
      .map((sid): ContextTreeItem => ({
        key: `hist-${sid}`,
        icon: MessageSquare,
        kind: t("Chat History"),
        label: "",
      })),
    ...(snap?.historyReferences ?? [])
      .filter((sid) => sid.startsWith("imported_"))
      .map((sid): ContextTreeItem => ({
        key: `agent-${sid}`,
        icon: Bot,
        kind: t("My Agents"),
        label: "",
      })),
    ...(snap?.questionNotebookReferences?.length
      ? [
          {
            key: "qb",
            icon: ClipboardList,
            kind: t("Question Bank"),
            label: `${snap.questionNotebookReferences.length} ${t("items")}`,
          } satisfies ContextTreeItem,
        ]
      : []),
    ...(snap?.persona
      ? [
          {
            key: "persona",
            icon: UserRound,
            kind: t("Persona"),
            label: snap.persona,
          } satisfies ContextTreeItem,
        ]
      : []),
    ...(snap?.memoryReferences ?? []).map((file): ContextTreeItem => ({
      key: `mem-${file}`,
      icon: Brain,
      kind: t("Memory"),
      label: file === "summary" ? t("Summary") : t("Profile"),
    })),
  ];

  return (
    <div key={`${msg.role}-${index}`} className="group flex justify-end">
      {/* ``data-turn-key`` is the scroll target the turn navigator jumps
          to; ``data-turn-bubble`` is what it flashes on arrival. Both keys
          come from ``turnAnchorKey`` so the rail and the transcript can
          never disagree about which bubble a tick means. */}
      <div
        data-turn-key={turnAnchorKey(msg, index)}
        className="flex max-w-[min(78%,560px)] flex-col items-end gap-1.5"
      >
        {handedTo ? (
          <HandedToBadge kind={handedTo.kind} id={handedTo.id} />
        ) : showModeBadge ? (
          <div className="flex justify-end pr-1">
            <span className="text-[10px] tracking-wide text-[var(--muted-foreground)]">
              {t(getModeBadgeLabel(msg.capability))}
            </span>
          </div>
        ) : null}
        {editing ? (
          <div className="w-[min(620px,75vw)] rounded-2xl border border-primary/40 bg-[var(--secondary)] px-3 py-2.5 text-[14px] leading-relaxed text-[var(--foreground)]">
            <textarea
              aria-label={t("Edit")}
              autoFocus
              value={draft}
              disabled={submittingEdit}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (isComposingRef.current || isImeComposing(e)) return;
                if (e.key === "Escape") {
                  e.stopPropagation();
                  e.preventDefault();
                  cancelEdit();
                } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  submitEdit();
                } else if (shouldSubmitOnEnter(e, isComposingRef.current)) {
                  e.preventDefault();
                  submitEdit();
                }
              }}
              onCompositionStart={onCompositionStart}
              onCompositionEnd={onCompositionEnd}
              rows={Math.min(8, Math.max(2, draft.split("\n").length))}
              className="w-full resize-none border-0 bg-transparent text-[14px] leading-relaxed text-[var(--foreground)] outline-none focus:outline-none"
            />
            <div className="mt-1 flex items-center justify-between gap-2">
              <span className="text-[10.5px] text-muted-foreground/80">
                {t("Use the arrows below to switch between branches.")}
              </span>
              <div className="flex shrink-0 items-center gap-1.5">
                <button
                  type="button"
                  onClick={cancelEdit}
                  disabled={submittingEdit}
                  className="rounded-md px-2 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)] hover:bg-muted/40"
                >
                  {t("Cancel")}
                </button>
                <button
                  type="button"
                  onClick={submitEdit}
                  disabled={submittingEdit || !draft.trim() || draft.trim() === msg.content}
                  className="rounded-md bg-[var(--primary)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {t("Send")}
                </button>
              </div>
            </div>
            {editFailed && <p role="alert" className="text-xs text-[var(--destructive)]">{t("The edit could not be sent. Your draft is still here; please retry.")}</p>}
          </div>
        ) : (
          <div
            data-turn-bubble="true"
            className="rounded-2xl border border-border/60 bg-secondary px-4 py-2.5 text-sm leading-relaxed text-foreground"
          >
            {snap?.readingSelection ? (
              <ReadingPassageQuote
                quote={snap.readingSelection.quote}
                href={
                  snap.readingMaterialId && snap.readingSelection.locator
                    ? readingPassageHref(
                        snap.readingMaterialId,
                        snap.readingSelection.locator,
                        snap.readingMaterialRevision,
                      )
                    : undefined
                }
              />
            ) : null}
            {(msg.attachments ?? []).filter(isQuoteAttachment).map((a, qi) => (
              <div
                key={`quote-${qi}`}
                className={`mb-1.5 line-clamp-3 whitespace-pre-line ${QUOTE_RULE_CLASS}`}
              >
                <InlineMathText text={quoteText(a)} inlineDisplayMath />
              </div>
            ))}
            <div dir="auto" className="whitespace-pre-wrap">
              <LearningText size={14}>
                {renderUserMath ? (
                  <InlineMathText text={renderedUserText} />
                ) : (
                  msg.content
                )}
              </LearningText>
            </div>
          </div>
        )}
        {/* Recovery records are local to this browser. Keep their actions
            visible so an old pending submission can be resolved in place. */}
        {!editing && msg.failedSubmission ? (
          <div
            data-unsent="true"
            className="flex items-center gap-1 pr-1 text-[11px] font-medium text-[var(--destructive)]"
          >
            <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
            {t("Not sent")}
            {onRetryFailedSubmission && !msg.failedSubmissionNeedsReview && typeof msg.id === "number" && (
              <button type="button" disabled={editDisabled || retrying} onClick={async () => {
                if (retrying || typeof msg.id !== "number") return;
                setRetrying(true);
                try { await onRetryFailedSubmission(msg.id); } finally { setRetrying(false); }
              }} className="ml-2 rounded-md px-2 py-1 disabled:opacity-40">{t("Retry")}</button>
            )}
            {onDiscardFailedSubmission && typeof msg.id === "number" && msg.id < 0 && (
              <button type="button" onClick={() => void discardDraft()} disabled={editDisabled || discarding}
                className="ml-2 rounded-md px-2 py-1 text-[var(--muted-foreground)] transition-colors hover:bg-muted/50 disabled:cursor-not-allowed disabled:opacity-40">
                {discarding ? t("Discarding…") : t("Discard unsent draft")}
              </button>
            )}
          </div>
        ) : null}
        {discardFailed && <p role="alert" className="max-w-full text-right text-xs text-[var(--destructive)]">
          {t("This draft could not be discarded. Please retry or copy it before leaving.")}
        </p>}
        {!editing && refTreeItems.length > 0 && (
          <div className="pr-1">
            <ContextReferenceTree
              items={refTreeItems}
              direction="down"
              align="right"
              summaryNoun={t("attachments")}
            />
          </div>
        )}
        {/* Branch navigation is the only way back to the pre-edit branch
            after an edit forks the transcript (#1410): it stays on this
            action row, outside the hover reveal that gates Copy/Edit, so
            the way back to history is visible without hovering. */}
        {!editing && (onCopy || canEdit || siblingInfo || hasMathCandidate) && msg.content && (
          <div className="flex h-7 items-center justify-end gap-1">
            {siblingInfo && siblingInfo.total > 1 && (
              <BranchNavigator
                info={siblingInfo}
                onSwitch={(childId) =>
                  onSwitchBranch?.(siblingInfo.parentId, childId)
                }
              />
            )}
            {(onCopy || canEdit || hasMathCandidate) && (
              <div data-study-actions="" className="flex items-center gap-1 [@media(hover:hover)_and_(pointer:fine)]:opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                {hasMathCandidate && (
                  <Tooltip
                    label={
                      userMathEnabled
                        ? t("chatQuote.mathToggleOn")
                        : t("chatQuote.mathToggleOff")
                    }
                    side="top"
                  >
                    <button
                      type="button"
                      role="switch"
                      aria-checked={userMathEnabled}
                      aria-label={t("chatQuote.mathToggleLabel")}
                      data-testid="user-math-render-toggle"
                      onClick={() => setUserMathEnabled(!userMathEnabled)}
                      className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                        userMathEnabled
                          ? "bg-[var(--accent)] text-[var(--primary)]"
                          : "text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      <Sigma size={13} strokeWidth={1.7} aria-hidden="true" />
                      <span>{t("chatQuote.mathToggleShort")}</span>
                    </button>
                  </Tooltip>
                )}
                {onCopy && (
                  <CopyActionButton content={msg.content} onCopy={onCopy} />
                )}
                {canEdit && (
                  <RoughActionButton
                    icon={Pencil}
                    label={t("Edit")}
                    onClick={startEdit}
                  />
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
});

UserMessage.displayName = "UserMessage";

/**
 * The passage a reading question was asked about, at the top of its bubble.
 *
 * A link, not a label: it is written in the reader's citation form, so the
 * reader's own capture-phase handler scrolls the document back to it.
 */
function ReadingPassageQuote({ quote, href }: { quote: string; href?: string }) {
  const { t } = useTranslation();
  const className = `mb-1.5 block ${QUOTE_RULE_CLASS}`;
  const text = (
    <span className="line-clamp-3">
      <InlineMathText text={quote} inlineDisplayMath />
    </span>
  );
  return href ? (
    <a
      href={href}
      aria-label={`${t("Go to this passage")}: ${quote}`}
      className={`${className} transition-colors hover:text-[var(--foreground)]`}
    >
      {text}
    </a>
  ) : (
    <div className={className}>{text}</div>
  );
}

type RecoveryKind = "auth" | "permission" | "service" | "network" | "rate" | "balance" | "free" | null;

// Match status fields first. A duration such as "429 ms" is not an HTTP response.
function terminalRecovery(raw: string, status?: number, code?: string): RecoveryKind {
  const httpStatus = status ?? Number(raw.match(/\b(?:http(?:\/[\d.]+)?|status(?:_code)?|error code)[:=\s]+(401|403|402|429|502|503|504)\b/i)?.[1] || 0);
  if (httpStatus === 401) return "auth";
  if (httpStatus === 403) return "permission";
  if (httpStatus === 402) return "balance";
  // An upstream server replied. Local proxy changes are for connection failures.
  if (httpStatus === 502 || httpStatus === 503 || httpStatus === 504) return "service";
  if (code === "free_rate_limit" || /free_upstream.*429|kilo.*429|local_rate_limit/i.test(raw)) return "free";
  if (code === "insufficient_balance" || code === "insufficient_quota") return "balance";
  if (code === "rate_limit") return "rate";
  if (/insufficient[ _-]?(?:balance|quota|credits?)|no credits left|billing_hard_limit|余额不足|额度已用尽/i.test(raw)) return "balance";
  if (httpStatus === 429) return "rate";
  if (code === "authentication_error" || /invalid.?api.?key|unauthorized|authentication_error|incorrect api key/i.test(raw)) return "auth";
  if (/rate[ _-]?limit|too many requests|请求过于频繁|限流/i.test(raw)) return "rate";
  if (/timeout|timed out|econnrefused|econnreset|connect|proxy|network|socket|fetch failed|ssl|certificate|gateway_not_running|unreachable|无法连接|超时|代理/i.test(raw)) return "network";
  return null;
}

/** In-place recovery actions for provider, network and proxy errors. */
function ErrorSelfHealActions({
  kind,
  onRetry,
}: {
  kind: RecoveryKind;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  const [healing, setHealing] = useState<"" | "direct" | "proxy">("");
  const [healNote, setHealNote] = useState("");
  const isAuthError = kind === "auth" || kind === "permission";
  const isRateLimitOrQuotaError = kind === "rate" || kind === "balance";
  const isNetworkError = kind === "network";

  if (!isAuthError && !isRateLimitOrQuotaError && !isNetworkError) return null;

  const switchDirectAndRetry = async () => {
    setHealing("direct");
    setHealNote("");
    try {
      const stRes = await apiFetch(apiUrl("/api/settings/network/gateway"));
      if (!stRes.ok) throw new Error();
      const st = (await stRes.json()) as { revision: string };
      const putRes = await apiFetch(apiUrl("/api/settings/network/gateway"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision: st.revision, mode: "direct", onboarding: "done" }),
      });
      if (!putRes.ok) throw new Error();
      notify(t("Switched to direct connection, retrying...", { defaultValue: "已切换直连并正在重试…" }), {
        tone: "success",
      });
      onRetry?.();
    } catch {
      setHealNote(t("Could not switch automatically; open Network settings.", { defaultValue: "自动切换未完成，请前往网络设置调整。" }));
    } finally {
      setHealing("");
    }
  };

  const switchLocalProxyAndRetry = async () => {
    setHealing("proxy");
    setHealNote("");
    try {
      const scanRes = await apiFetch(apiUrl("/api/settings/network/local-proxies"), { method: "POST" });
      if (!scanRes.ok) throw new Error();
      const scanned = (await scanRes.json()) as { candidates?: Array<{ proxy_url: string; verified?: boolean }> };
      const best = scanned.candidates?.find((c) => c.verified) ?? scanned.candidates?.[0];
      if (!best?.proxy_url) {
        setHealNote(t("No local proxy detected. Start your local HTTP proxy first or check Network settings.", { defaultValue: "未检测到运行中的本机代理，请先启动本地 HTTP 代理或前往网络设置。" }));
        return;
      }
      const stRes = await apiFetch(apiUrl("/api/settings/network/gateway"));
      if (!stRes.ok) throw new Error();
      const st = (await stRes.json()) as { revision: string };
      const putRes = await apiFetch(apiUrl("/api/settings/network/gateway"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          revision: st.revision,
          mode: "local_proxy",
          local_proxy_url: best.proxy_url,
          onboarding: "done",
        }),
      });
      if (!putRes.ok) throw new Error();
      notify(
        t("Connected via local proxy {{url}}, retrying...", {
          url: best.proxy_url,
          defaultValue: `已接入本机代理 ${best.proxy_url}，正在重试…`,
        }),
        { tone: "success" },
      );
      onRetry?.();
    } catch {
      setHealNote(t("Could not connect local proxy automatically; open Network settings.", { defaultValue: "自动接管本机代理失败，请前往网络设置检查。" }));
    } finally {
      setHealing("");
    }
  };

  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-destructive/15 pt-2">
      {isNetworkError && (
        <>
          <button
            type="button"
            disabled={Boolean(healing)}
            onClick={() => void switchDirectAndRetry()}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-0.5 text-[11px] font-medium text-foreground hover:bg-muted disabled:opacity-50"
          >
            {healing === "direct" ? (
              t("Switching...", { defaultValue: "切换中…" })
            ) : (
              <>
                <Zap size={12} aria-hidden="true" />
                {t("Use direct & retry", { defaultValue: "设为直连并重试" })}
              </>
            )}
          </button>
          <button
            type="button"
            disabled={Boolean(healing)}
            onClick={() => void switchLocalProxyAndRetry()}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-0.5 text-[11px] font-medium text-foreground hover:bg-muted disabled:opacity-50"
          >
            {healing === "proxy" ? (
              t("Scanning...", { defaultValue: "扫描中…" })
            ) : (
              <>
                <Globe size={12} aria-hidden="true" />
                {t("Use local proxy & retry", { defaultValue: "一键连本机代理重试" })}
              </>
            )}
          </button>
        </>
      )}
      {isRateLimitOrQuotaError && (
        <Link
          href="/settings/llm"
          data-testid="chat-error-switch-model-link"
          className="inline-flex items-center gap-1 rounded-md border border-destructive/30 bg-background px-2 py-0.5 text-xs font-medium text-destructive hover:bg-destructive/10"
        >
          <KeyRound size={12} aria-hidden="true" />
          {t("Switch model")}
        </Link>
      )}
      {isAuthError && (
        <Link
          href="/settings/llm"
          data-testid="chat-error-update-key-link"
          className="inline-flex items-center gap-1 rounded-md border border-destructive/30 bg-background px-2 py-0.5 text-xs font-medium text-destructive hover:bg-destructive/10"
        >
          <KeyRound size={12} aria-hidden="true" />
          {kind === "permission"
            ? t("chat.checkModelAccess")
            : t("Update API key", { defaultValue: "原地去换 API Key" })}
        </Link>
      )}
      {healNote && (
        <span className="w-full text-[11px] text-muted-foreground">{healNote}</span>
      )}
    </div>
  );
}

export const ChatMessageList = memo(function ChatMessageList({
  messages,
  isStreaming,
  sessionId,
  language,
  onCopyAssistantMessage,
  onRegenerateMessage,
  canResendLastTurn = false,
  onResendLastTurn,
  onRetryTurn,
  onPreviewAttachment,
  onOpenConsultation,
  onDeleteTurn,
  onDiscardFailedSubmission,
  onRetryFailedSubmission,
  onRetryUserMessage,
  selectedBranches,
  onEditMessage,
  onSwitchBranch,
  availableKbNames,
  kbDisplayNames,
  onSubmitUserReply,
  onAnswerMasteryQuestion,
  onSkipMasteryQuestion,
  onChallengeMasteryQuestion,
  showModeBadge = true,
  onLoadMessageTrace,
  onReleaseMessageTrace,
  assistantActions,
  compactActions = false,
  density,
  omitVideoTasks = false,
  threadsByMessageId,
  onOpenThread,
  onDeleteThread,
  onDetachThread,
  materialId,
  materialTitle,
  materialKind,
  defaultLocator,
  onPrefillInput,
  onPeekCitation,
  onJumpToCitation,
  onPedagogyAction,
  onSaveReply,
  savedReplies,
  onQuoteReply,
}: {
  messages: ChatMessageItem[];
  omitVideoTasks?: boolean;
  isStreaming: boolean;
  sessionId?: string | null;
  language?: string;
  density?: "prose" | "compact";
  onCopyAssistantMessage: CopyHandler;
  onSaveReply?: (content: string, messageId: number | undefined, replyKey: string) => void;
  savedReplies?: ReadonlyMap<string, string>;
  onRegenerateMessage: (options?: { strictAnswerReview?: boolean }) => void;
  /** True when the last turn failed (not cancelled) and streaming has
   *  stopped. Drives the Resend affordance on the trailing assistant. */
  canResendLastTurn?: boolean;
  onResendLastTurn?: () => void;
  /** Take a finished turn back into the composer to edit and send again. */
  onRetryTurn?: (userMessage: ChatMessageItem) => void;
  /** Retained as an optional no-op prop for sibling workspace callers. */
  onConfirmOutline?: (
    outline: Array<{ title: string; overview: string }>,
    topic: string,
    researchConfig?: Record<string, unknown> | null,
    requestSnapshot?: MessageRequestSnapshot | null,
  ) => void;
  onPreviewAttachment?: (attachment: MessageAttachment) => void;
  /** Optional inline citation peek handler (passed by `/chat`, omitted inside ReadingCompanion). */
  onPeekCitation?: (
    citation: Citation,
    openFullReader: (targetPage?: number) => Promise<void>,
  ) => void;
  /** Optional in-place citation jump handler (passed by ReadingCompanion). */
  onJumpToCitation?: (
    citation: Citation,
    targetPage: number,
    options?: { compare?: boolean },
  ) => boolean | Promise<boolean>;
  onOpenConsultation?: (events: StreamEvent[]) => void;
  onDeleteTurn?: (messageId: number) => void;
  onDiscardFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  onRetryFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  /** Re-run a user message as a fresh turn (right-click → 重试本条). */
  onRetryUserMessage?: (text: string) => void;
  /** Edit-branching: selected sibling at each branch point. */
  selectedBranches?: Record<string, number>;
  onEditMessage?: (messageId: number, newContent: string) => void | boolean | Promise<void | boolean>;
  onSwitchBranch?: (parentMessageId: number | null, childId: number) => void;
  /**
   * Deliver an ``ask_user`` reply back to the backend so the agentic
   * loop resumes on the same turn. Forwarded into each
   * ``AssistantMessage`` so the card UI rendered alongside the paused
   * assistant bubble can submit selections / free-form text. Accepts
   * either a string (legacy) or a structured object with per-question
   * ``answers`` (v2).
   */
  onSubmitUserReply?: (
    reply:
      | string
      | {
          text?: string;
          answers?: Array<{ questionId: string; text: string }>;
        },
  ) => void | boolean | Promise<void | boolean>;
  /**
   * Answer a mastery question card by starting the next turn (see
   * ``AssistantMessage``). Separate from ``onSubmitUserReply`` because these
   * cards outlive their turn by design.
   */
  onAnswerMasteryQuestion?: (answer: {
    questionId: string;
    text: string;
    answers?: Array<{ questionId: string; text: string }>;
  }) => void | boolean | Promise<void | boolean>;
  /** Drop a question instead of answering it; also starts a turn. */
  onSkipMasteryQuestion?: (
    questionId: string,
  ) => void | boolean | Promise<void | boolean>;
  onChallengeMasteryQuestion?: (questionId: string) => void | boolean | Promise<void | boolean>;
  /** Names of KBs confirmed to exist. Omitted when the KB list is unavailable. */
  availableKbNames?: Set<string>;
  /** Qualified KB ref -> display name, from the same catalog the composer
   *  resolves against. Snapshots store the ref; only the chip label should
   *  show the human-readable name (falls back to the ref when unmapped). */
  kbDisplayNames?: Record<string, string>;
  /** Label each user bubble with its capability. Off on surfaces that run a
   *  single capability and already name it in its own chrome. */
  showModeBadge?: boolean;
  onLoadMessageTrace?: (messageId: number) => Promise<void>;
  onReleaseMessageTrace?: (messageId: number) => void;
  /** A surface's own actions on a finished reply, after the shared ones —
   *  the note companion's "add to the page" lives here. */
  assistantActions?: (message: ChatMessageItem) => ReactNode;
  /** A narrow side surface keeps only copy, regenerate and its own actions:
   *  read-aloud, delete and the usage line belong to the full chat. */
  compactActions?: boolean;
  /** Little Tutor threads opened from a message, keyed by that message id
   *  (``String(message.id)`` so SQLite and PocketBase ids group alike).
   *  Omitted where the surface has no message-level thread entry point. */
  threadsByMessageId?: ReadonlyMap<string, SessionSummary[]>;
  onOpenThread?: (thread: SessionSummary) => void;
  onDeleteThread?: (thread: SessionSummary) => Promise<void>;
  /** Detach a thread from this message without deleting its conversation. */
  onDetachThread?: (thread: SessionSummary) => Promise<void>;
  materialId?: string;
  materialTitle?: string;
  materialKind?: "general" | "paper";
  defaultLocator?: number;
  onPrefillInput?: (text: string) => void;
  onPedagogyAction?: (action: TurnPedagogyActionPayload) => void;
  onQuoteReply?: (payload: {
    quote: string;
    messageId?: number | string;
    role: "assistant" | "user";
  }) => void;
}) {
  const { t } = useTranslation();
  // One lookup for both bubbles; the map is memoized by the chat page, so a
  // message without threads costs a miss and no render branch.
  const threadsForMessage = (messageId?: number) =>
    messageId != null && threadsByMessageId
      ? threadsByMessageId.get(String(messageId))
      : undefined;
  // Visible path: when no branching has happened the result is identical
  // to the input. After an edit, sibling branches are filtered out so the
  // UI shows exactly one continuous thread, with arrow nav exposed on the
  // user message where branching diverges.
  const { messages: visibleMessages, siblingsByMessageId } = useMemo(
    () => buildVisiblePath(messages, selectedBranches),
    [messages, selectedBranches],
  );

  // Deep-research two-turn merge.
  //
  // The capability runs in two BE turns: turn-1 emits rephrase +
  // decompose + an outline-preview result; turn-2 (after the user
  // confirms the outline) emits the research blocks + the final
  // report. The user wants both turns to live in ONE assistant
  // bubble so the rephrase trace, the Q&A summary, the (collapsed)
  // outline editor, and the research / reporting traces are all
  // visually contiguous instead of split across two bubbles.
  //
  // For each parent (outline-preview) msg with a followup
  // deep_research msg, we synthesise a merged msg with:
  //
  // * events  — parent.events ++ followup.events (preserving order
  //   so TraceFlow's call_id grouping keeps working).
  // * content — followup.content (the report). The parent's
  //   rephrase preface is already represented inside the trace card,
  //   so concatenating again would duplicate it above the report.
  //
  // The followup is dropped from the visible row list so only the
  // merged bubble renders.
  // One callback for every row rather than a closure per row per render.
  // ``AssistantMessage`` is memoized, and a fresh function defeats that
  // outright: every message in the conversation re-rendered on every streamed
  // delta of the turn at the bottom.
  const handleTraceToggle = useCallback(
    (messageId: number, open: boolean) => {
      if (open) {
        void onLoadMessageTrace?.(messageId);
      } else {
        onReleaseMessageTrace?.(messageId);
      }
    },
    [onLoadMessageTrace, onReleaseMessageTrace],
  );

  const deepResearchMergeMap = useMemo(() => {
    const map = new Map<
      number,
      { mergedEvents: StreamEvent[]; mergedContent: string }
    >();
    const followupIndices = new Set<number>();
    for (let i = 0; i < visibleMessages.length; i++) {
      const msg = visibleMessages[i];
      if (msg.role !== "assistant" || msg.capability !== "deep_research")
        continue;
      const resultEv = msg.events?.find((e) => e.type === "result");
      const meta = resultEv?.metadata as Record<string, unknown> | undefined;
      if (!meta?.outline_preview) continue;
      const nextResearchAssistantIdx = visibleMessages
        .slice(i + 1)
        .findIndex(
          (m) => m.role === "assistant" && m.capability === "deep_research",
        );
      if (nextResearchAssistantIdx === -1) continue;
      const absoluteFollowupIdx = i + 1 + nextResearchAssistantIdx;
      const followup = visibleMessages[absoluteFollowupIdx];
      if (!isConfirmedResearchFollowup(followup.events)) continue;
      const mergedEvents = [...(msg.events ?? []), ...(followup.events ?? [])];
      const mergedContent = authoritativeResearchReport(
        followup.events,
        followup.content || msg.content,
      );
      map.set(i, { mergedEvents, mergedContent });
      followupIndices.add(absoluteFollowupIdx);
    }
    return { mergedByParent: map, followupIndices };
  }, [visibleMessages]);

  // One pass for the whole conversation: a question posed in one turn can be
  // graded in a later one, and the card that asked it shows the verdict.
  const masteryGrades = useMemo(
    () => collectMasteryGrades(visibleMessages),
    [visibleMessages],
  );
  const masterySkips = useMemo(
    () => collectMasterySkips(visibleMessages),
    [visibleMessages],
  );
  const masteryAnswerRejections = useMemo(
    () => collectMasteryAnswerRejections(visibleMessages),
    [visibleMessages],
  );

  const outlineStatusByIndex = useMemo(() => {
    const map = new Map<
      number,
      "editing" | "researching" | "done" | "failed"
    >();
    for (let i = 0; i < visibleMessages.length; i++) {
      const msg = visibleMessages[i];
      if (msg.role !== "assistant" || msg.capability !== "deep_research")
        continue;
      const resultEv = msg.events?.find((e) => e.type === "result");
      const meta = resultEv?.metadata as Record<string, unknown> | undefined;
      if (!meta?.outline_preview) continue;
      const followup = visibleMessages
        .slice(i + 1)
        .find(
          (m) => m.role === "assistant" && m.capability === "deep_research",
        );
      if (followup && isConfirmedResearchFollowup(followup.events)) {
        map.set(i, researchFollowupStatus(followup.events));
      } else {
        // The first deep_research turn only plans/rephrases/decomposes and
        // returns an outline preview. While that turn is still flushing
        // post-result events, the outline must already be editable; only the
        // hidden follow-up turn created by "Start Research" means research is
        // actually underway.
        map.set(i, "editing");
      }
    }
    return map;
  }, [visibleMessages]);

  const messageRows = useMemo(() => {
    // System messages are backend grounding (e.g. quiz follow-up context) and
    // must never be rendered as a chat bubble. Filter them out defensively in
    // addition to the hydration-time filter in UnifiedChatContext.
    return visibleMessages
      .map((msg, index) => ({ msg, originalIndex: index }))
      .filter(({ msg, originalIndex }) => {
        if (msg.role === "system") return false;
        // Drop deep_research followup msgs — their events were merged
        // into the parent (outline-preview) bubble.
        if (deepResearchMergeMap.followupIndices.has(originalIndex))
          return false;
        return true;
      })
      .map(({ msg, originalIndex }) => {
        // Splice in the merged event stream when this row owns a
        // deep_research two-turn pair.
        const merged = deepResearchMergeMap.mergedByParent.get(originalIndex);
        const effectiveMsg: ChatMessageItem = merged
          ? {
              ...msg,
              events: merged.mergedEvents,
              content: merged.mergedContent,
            }
          : msg;
        if (effectiveMsg.role === "user") {
          return {
            msg: effectiveMsg,
            originalIndex,
            pairedUserMessage: null as ChatMessageItem | null,
          };
        }
        const pairedUserMessage =
          [...visibleMessages.slice(0, originalIndex)]
            .reverse()
            .find((previous) => previous.role === "user") ?? null;
        return { msg: effectiveMsg, originalIndex, pairedUserMessage };
      });
  }, [visibleMessages, deepResearchMergeMap]);

  const usageByRow = useMemo(() => {
    const totals = cumulativeMessageUsage(messageRows.map(row => row.msg));
    return new Map(messageRows.map((row, index) => [row.originalIndex, totals[index]]));
  }, [messageRows]);

  const lastRenderedAssistantIndex = useMemo(() => {
    for (let idx = messageRows.length - 1; idx >= 0; idx -= 1) {
      if (messageRows[idx].msg.role === "assistant")
        return messageRows[idx].originalIndex;
    }
    return -1;
  }, [messageRows]);

  // Auto-play (when enabled) must fire only for a reply that JUST finished
  // generating — never when loading history. We capture the last-assistant
  // index at the moment streaming flips off; the matching speaker button
  // plays once. Switching sessions clears the marker. Uses the "adjust state
  // during render" pattern (state-vs-prop comparison, like the API-key reset
  // in ServiceConfigEditor) — both branches are conditional and bounded.
  const [prevStreaming, setPrevStreaming] = useState(isStreaming);
  const [prevSession, setPrevSession] = useState(sessionId);
  const [extraRevealedTurns, setExtraRevealedTurns] = useState(0);
  const [freshlyCompletedIndex, setFreshlyCompletedIndex] = useState<
    number | null
  >(null);
  const [sessionGuards, setSessionGuards] = useState<Record<string, TurnGuardRecord>>({});
  const [unfoldedGuardIds, setUnfoldedGuardIds] = useState<ReadonlySet<string>>(() => new Set());
  if (prevSession !== sessionId) {
    setPrevSession(sessionId);
    setPrevStreaming(false);
    setExtraRevealedTurns(0);
    setFreshlyCompletedIndex(null);
    setSessionGuards({});
    setUnfoldedGuardIds(new Set());
  } else if (prevStreaming !== isStreaming) {
    setPrevStreaming(isStreaming);
    if (!isStreaming && lastRenderedAssistantIndex >= 0) {
      setFreshlyCompletedIndex(lastRenderedAssistantIndex);
    }
  }

  useEffect(() => {
    const sid = (sessionId || "").trim();
    return subscribeLiveTurnGuards((guard) => {
      if (sid && guard.session_id && guard.session_id !== sid) return;
      setSessionGuards((prev) => ({
        ...prev,
        ...(guard.turn_id ? { [guard.turn_id]: guard } : {}),
        ...(guard.assistant_message_id != null
          ? { [String(guard.assistant_message_id)]: guard }
          : {}),
      }));
    });
  }, [sessionId]);

  useEffect(() => {
    const sid = (sessionId || "").trim();
    if (!sid || isStreaming) return;
    let active = true;
    const loadGuards = () => {
      void import("@/lib/closed-loop-api")
        .then((mod) => mod.fetchSessionTurnGuards(sid))
        .then((res) => {
          if (active && res) setSessionGuards((prev) => ({ ...prev, ...res }));
        })
        .catch(() => {
          // Non-critical post-stream guard telemetry
        });
    };
    loadGuards();
    const timer1 = window.setTimeout(loadGuards, 600);
    const timer2 = window.setTimeout(loadGuards, 2200);
    return () => {
      active = false;
      window.clearTimeout(timer1);
      window.clearTimeout(timer2);
    };
  }, [sessionId, isStreaming, lastRenderedAssistantIndex]);

  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
    role: "user" | "assistant";
    text: string;
    messageId?: number | string;
    selectedText?: string;
    turnUserId: number | null;
  } | null>(null);

  // Right-click acts on the bubble under the pointer: copy it, re-run it, or
  // (last, in red) drop the whole turn. The item list is built per role — a
  // reply has nothing to "retry as a question", and a question has no reply to
  // delete on its own, so the destructive item always names the turn.
  const contextMenuItems = (target: {
    role: "user" | "assistant";
    text: string;
    messageId?: number | string;
    selectedText?: string;
    turnUserId: number | null;
  }): ContextMenuItem[] => {
    const items: ContextMenuItem[] = [
      {
        label: t("Copy original text"),
        icon: Copy,
        onSelect: () => onCopyAssistantMessage(target.text),
      },
    ];
    if (target.role === "assistant" && onQuoteReply && target.text.trim()) {
      items.push({
        label: t("chatQuote.replyAction"),
        icon: Quote,
        onSelect: () =>
          onQuoteReply({
            quote: target.selectedText || buildQuoteExcerpt(target.text),
            messageId: target.messageId,
            role: "assistant",
          }),
      });
    }
    if (target.role === "user" && onRetryUserMessage && !isStreaming && target.text.trim()) {
      items.push({
        label: t("Retry this message"),
        icon: RefreshCcw,
        onSelect: () => onRetryUserMessage(target.text),
      });
    }
    if (target.turnUserId != null && onDeleteTurn) {
      items.push({
        label: t("Delete this turn"),
        icon: Trash2,
        danger: true,
        onSelect: () => onDeleteTurn(target.turnUserId as number),
      });
    }
    return items;
  };
  const { rate: voiceRate, setRate: setVoiceRate } = useVoicePlaybackRate(
    sessionId ? JSON.stringify([activeWorkspaceId(), sessionId]) : undefined,
  );
  const windowSlice = useMemo(
    () => computeMessageWindow(messageRows.length, extraRevealedTurns, 40),
    [messageRows.length, extraRevealedTurns],
  );
  const visibleMessageRows = windowSlice.isWindowed
    ? messageRows.slice(windowSlice.startIndex)
    : messageRows;

  return (
    <>
      {windowSlice.isWindowed ? (
        <div className="mb-3 flex justify-center">
          <button
            type="button"
            data-testid="chat-load-earlier-turns"
            onClick={() => setExtraRevealedTurns((prev) => prev + 40)}
            className="inline-flex items-center gap-1.5 rounded-full border border-border/80 bg-card/90 px-3.5 py-1.5 text-xs font-medium text-muted-foreground shadow-sm transition-colors hover:border-primary/40 hover:text-foreground"
          >
            <RefreshCcw className="h-3 w-3" aria-hidden="true" />
            <span>
              {({
                cn: `展开更早 ${windowSlice.hiddenCount} 条对话`,
                other: `Show ${windowSlice.hiddenCount} earlier messages`,
              } as const)[language === "zh" ? "cn" : "other"]}
            </span>
          </button>
        </div>
      ) : null}
      {visibleMessageRows.map(({ msg, originalIndex, pairedUserMessage }, slicedIndex) => {
        const rowIndex = windowSlice.startIndex + slicedIndex;
        const i = originalIndex;
        const isHistoricalRow =
          !isStreaming && slicedIndex < Math.max(0, visibleMessageRows.length - 6);
        if (msg.role === "user") {
          if (
            (videoTaskKind(msg) || (Boolean(materialId) && isAutoReadingActionMessage(msg))) &&
            !msg.failedSubmission &&
            !msg.orphanedFailedTurn
          ) {
            return null;
          }
          const sib =
            msg.id !== undefined ? siblingsByMessageId.get(msg.id) : undefined;
          const reply = messageRows[rowIndex + 1]?.msg;
          const orphanedFailure =
            reply?.role === "assistant" && reply.parentMessageId === msg.id
              ? null
              : msg.orphanedFailedTurn;
          const consultationEvents = reply?.role === "assistant"
            ? (reply.events ?? []).filter(event => event.metadata?.trace_kind === "subagent_event")
            : [];
          return (
            <div
              key={`${msg.role}-${i}`}
              className="w-full"
              style={isHistoricalRow ? HISTORICAL_ROW_STYLE : undefined}
              data-chat-message-id={msg.id}
              data-chat-message-role={msg.role}
              onContextMenu={(event) => {
                event.preventDefault();
                setContextMenu({
                  x: event.clientX,
                  y: event.clientY,
                  role: "user",
                  text: msg.content || "",
                  turnUserId: msg.id ?? null,
                });
              }}
            >
              <UserMessage
                msg={msg}
                index={i}
                onPreviewAttachment={onPreviewAttachment}
                onCopy={onCopyAssistantMessage}
                onEdit={onEditMessage}
                onDiscardFailedSubmission={onDiscardFailedSubmission}
                onRetryFailedSubmission={onRetryFailedSubmission}
                editDisabled={isStreaming}
                siblingInfo={sib}
                onSwitchBranch={onSwitchBranch}
                availableKbNames={availableKbNames}
                kbDisplayNames={kbDisplayNames}
                showModeBadge={showModeBadge}
                onOpenConsultation={consultationEvents.length && onOpenConsultation
                  ? () => onOpenConsultation(consultationEvents)
                  : undefined}
              />
              {orphanedFailure ? (
                <div
                  role="alert"
                  data-orphaned-failed-turn={orphanedFailure.turn_id}
                  className="mt-3 flex w-full max-w-[min(520px,90%)] items-center gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 text-[var(--destructive)]" />
                  <span className="min-w-0 flex-1 text-[12px] leading-[1.5] text-[var(--foreground)]">
                    {orphanedFailure.error || t("The turn was interrupted.")}
                  </span>
                  {!isStreaming && rowIndex === messageRows.length - 1 &&
                    canResendLastTurn && orphanedFailure.retryable && onResendLastTurn ? (
                    <button
                      type="button"
                      onClick={onResendLastTurn}
                      className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--destructive)] hover:bg-destructive/10"
                    >
                      {t("Retry")}
                    </button>
                  ) : null}
                </div>
              ) : null}
              {(() => {
                const threads = threadsForMessage(msg.id);
                return threads?.length && onOpenThread && onDeleteThread ? (
                  <MessageThreadMarker
                    threads={threads}
                    align="right"
                    onOpen={onOpenThread}
                    onDelete={onDeleteThread}
                    onDetach={onDetachThread}
                  />
                ) : null;
              })()}
            </div>
          );
        }

        const isActiveAssistant =
          isStreaming && i === lastRenderedAssistantIndex;
        const msgDone = !isActiveAssistant;
        const answerOnly = videoTaskKind(pairedUserMessage);
        if (omitVideoTasks && answerOnly) return null;
        const events = msg.events ?? [];
        const terminalError = [...events].reverse().find(
          (event) => event.type === "error" && Boolean(event.metadata?.turn_terminal),
        ) ?? (!hasVisibleMarkdownContent(msg.content)
          ? [...events].reverse().find((event) => event.type === "error")
          : undefined);
        const stopped = terminalError?.metadata?.status === "cancelled" ||
          events.some((event) => event.type === "done" && event.metadata?.status === "cancelled");
        const emptyResponse = !hasVisibleMarkdownContent(msg.content) &&
          !msg.attachments?.length &&
          !events.some((event) => ["result", "tool_call", "tool_result", "wait_for_input"].includes(event.type));
        const terminalErrorRetryable = Boolean(
          (terminalError?.metadata as { retryable?: boolean } | undefined)
            ?.retryable,
        );
        const costSummary = msgDone ? messageUsage(msg.events) : null;
        const inlineDoneEvent = msgDone
          ? [...events].reverse().find((ev) => ev.type === "done")
          : undefined;
        const inlineDoneMetadata = inlineDoneEvent?.metadata as
          | {
              turn_guard?: TurnGuardRecord;
              turn_pedagogy_meta?: TurnPedagogyMeta;
              trust_posture_meta?: TrustPostureMeta;
            }
          | undefined;
        const inlineDoneGuard = inlineDoneMetadata?.turn_guard;
        const turnPedagogyMeta = msgDone
          ? (msg.turnPedagogyMeta ?? inlineDoneMetadata?.turn_pedagogy_meta ?? null)
          : null;
        const trustPostureMeta = msgDone
          ? (msg.trustPostureMeta ?? inlineDoneMetadata?.trust_posture_meta ?? null)
          : null;
        const guardKey =
          msg.id != null ? String(msg.id) : inlineDoneGuard?.turn_id || `idx_${i}`;
        const turnGuard = msgDone
          ? (msg.id != null ? sessionGuards[String(msg.id)] : undefined) ??
            (inlineDoneGuard?.turn_id ? sessionGuards[inlineDoneGuard.turn_id] : undefined) ??
            inlineDoneGuard ??
            null
          : null;
        const isGuardUnfolded = guardKey ? unfoldedGuardIds.has(guardKey) : false;
        const shouldFoldLeak = Boolean(
          turnGuard?.leaked &&
            turnGuard.leak_fold_char_offset !== null &&
            !isGuardUnfolded,
        );
        const fullAssistantContent =
          turnGuard?.full_content && turnGuard.full_content.length >= msg.content.length
            ? turnGuard.full_content
            : msg.content;
        const foldedContent =
          shouldFoldLeak && turnGuard?.leak_fold_char_offset != null
            ? fullAssistantContent.slice(0, Math.max(0, turnGuard.leak_fold_char_offset))
            : isGuardUnfolded
              ? fullAssistantContent
              : msg.content;
        const renderedAssistantMsg =
          shouldFoldLeak || (isGuardUnfolded && fullAssistantContent !== msg.content)
            ? { ...msg, content: foldedContent, events: events.filter((event) => event.type !== "content") }
            : msg;
        const visibleAnswer = answerOnly
          ? (msgDone ? videoAnswerContent(renderedAssistantMsg.content, renderedAssistantMsg.events ?? []) : "")
          : renderedAssistantMsg.content;
        const showActions = msgDone && hasVisibleMarkdownContent(visibleAnswer);
        const replyKey = turnAnchorKey(msg, i);
        const saved = savedReplies?.get(replyKey) === visibleAnswer;
        const isLastAssistant = i === lastRenderedAssistantIndex;
        const showRegenerate =
          !isStreaming &&
          isLastAssistant &&
          msg === messages.at(-1) &&
          Boolean(pairedUserMessage) &&
          (!pairedUserMessage?.capability ||
            pairedUserMessage?.capability === "chat") &&
          (showActions || shouldFoldLeak || terminalErrorRetryable);
        const showResend =
          !isStreaming &&
          isLastAssistant &&
          canResendLastTurn &&
          Boolean(pairedUserMessage?.requestSnapshot) &&
          Boolean(onResendLastTurn);
        // Retry takes a turn the server has saved: its new attempt is a
        // sibling of this one, under the same parent.
        const retryTarget =
          onRetryTurn &&
          (showRegenerate || showResend) &&
          pairedUserMessage?.id != null &&
          pairedUserMessage.id > 0 &&
          !pairedUserMessage.failedSubmission
            ? pairedUserMessage
            : null;
        const deletableTurnUserId =
          msgDone && pairedUserMessage?.id != null && onDeleteTurn
            ? pairedUserMessage.id
            : null;
        const showDelete = deletableTurnUserId != null;
        const canRetryFolded = shouldFoldLeak && showRegenerate;
        const hasReplyControls = showActions || canRetryFolded || showDelete;

        const studyActions = !isActiveAssistant &&
          !isStreaming &&
          !stopped &&
          !terminalError &&
          !emptyResponse &&
          !(turnGuard?.leaked && !isGuardUnfolded) &&
          !events.some((ev) => ev.type === "wait_for_input") ? (
            <TurnPostActionBar
              userPrompt={pairedUserMessage?.content}
              assistantAnswer={visibleAnswer || msg.content}
              sessionId={sessionId}
              turnId={String(msg.id ?? "")}
              materialId={materialId}
              materialTitle={materialTitle}
              materialKind={materialKind}
              locator={(() => {
                const text = visibleAnswer || msg.content || "";
                const m = /[\[【]\s*(?:pp?\.\s*(\d+)|第\s*(\d+)\s*页)/i.exec(text);
                return m ? Number(m[1] || m[2]) : (defaultLocator ?? 0);
              })()}
              language={language}
              capability={pairedUserMessage?.capability}
              isLastAssistant={isLastAssistant}
              compactActions={compactActions}
              hasInlineCards={Boolean(
                events.some(
                  (ev) =>
                    ev.type === "wait_for_input" ||
                    ev.metadata?.ask_user ||
                    ev.metadata?.study_plan_proposal ||
                    ev.metadata?.mastery_course_proposal ||
                    ev.metadata?.mastery_handoff ||
                    ev.metadata?.course_handoff ||
                    ev.metadata?.creation_draft ||
                    ev.metadata?.partner_draft,
                ),
              )}
              hasMasteryQuestion={Boolean(extractMasteryQuestion(events))}
              turnPedagogyMeta={turnPedagogyMeta ?? undefined}
              onSendFollowup={onRetryUserMessage}
              onPedagogyAction={
                onPedagogyAction ??
                (onRetryUserMessage
                  ? ({ prompt }) => onRetryUserMessage(prompt)
                  : undefined)
              }
              onPrefillComposer={onPrefillInput ?? onRetryUserMessage}
            />
          ) : null;

        return (
          <div
            key={`${msg.role}-${i}`}
            className="group/turn w-full"
            style={isHistoricalRow ? HISTORICAL_ROW_STYLE : undefined}
            data-chat-message-id={msg.id}
            data-chat-message-role={msg.role}
            onContextMenu={(event) => {
              event.preventDefault();
              setContextMenu({
                x: event.clientX,
                y: event.clientY,
                role: "assistant",
                text: visibleAnswer || "",
                messageId: msg.id,
                selectedText: getActiveQuoteSelection(event.currentTarget),
                turnUserId: deletableTurnUserId,
              });
            }}
          >
            <InlineFileCardProvider
              attachments={msg.attachments ?? []}
              events={msg.events}
              onOpen={onPreviewAttachment}
            >
              {answerOnly ? (isActiveAssistant ? <Loader2 role="status" aria-label={t("Working")} size={15} className="animate-spin motion-reduce:animate-none" /> : <AssistantResponse
                density={density}
                content={visibleAnswer}
                readingMaterialId={
                  pairedUserMessage?.requestSnapshot?.readingMaterialId ||
                  inferredReadingMaterialId(events) ||
                  materialId
                }
                readingMaterialRevision={pairedUserMessage?.requestSnapshot?.readingMaterialId ? pairedUserMessage?.requestSnapshot?.readingMaterialRevision : undefined}
                events={events}
                language={language}
              />) : <AssistantMessage
                density={density}
                msg={renderedAssistantMsg}
                isStreaming={isActiveAssistant}
                outlineStatus={outlineStatusByIndex.get(i)}
                sessionId={sessionId}
                language={language}
                onSubmitUserReply={onSubmitUserReply}
                onAnswerMasteryQuestion={onAnswerMasteryQuestion}
                onSkipMasteryQuestion={onSkipMasteryQuestion}
                onChallengeMasteryQuestion={onChallengeMasteryQuestion}
                researchRequestSnapshot={
                  pairedUserMessage?.requestSnapshot ?? null
                }
                fallbackReadingMaterialId={materialId}
                onTraceToggle={handleTraceToggle}
                masteryGrades={masteryGrades}
                masterySkips={masterySkips}
                masteryAnswerRejections={masteryAnswerRejections}
                onPeekCitation={onPeekCitation}
                onJumpToCitation={onJumpToCitation}
                onStrictRetry={
                  isLastAssistant && !isStreaming && !isActiveAssistant
                    ? () => onRegenerateMessage({ strictAnswerReview: true })
                    : undefined
                }
                turnPedagogyMeta={turnPedagogyMeta}
                isLeakFolded={shouldFoldLeak}
              />}
            </InlineFileCardProvider>
            <GeneratedFileCards
              attachments={msg.attachments ?? []}
              events={msg.events}
              content={visibleAnswer}
              onOpen={onPreviewAttachment}
              onAskSegment={onPrefillInput}
              sessionId={sessionId}
            />
            {!isActiveAssistant && !terminalError && !emptyResponse && trustPostureMeta ? (
              <TrustPostureRibbon posture={trustPostureMeta} />
            ) : null}
            {(turnGuard && guardKey) ||
            trustPostureMeta?.consistency_status === "mismatch" ? (
              <RuntimeTurnGuardBanner
                guard={turnGuard}
                unfolded={isGuardUnfolded}
                onToggleUnfold={() => {
                  if (!guardKey) return;
                  setUnfoldedGuardIds((prev) => {
                    const next = new Set(prev);
                    if (next.has(guardKey)) next.delete(guardKey);
                    else next.add(guardKey);
                    return next;
                  });
                }}
                onPrefillComposer={onPrefillInput ?? onRetryUserMessage}
                turnPedagogyMeta={turnPedagogyMeta}
                trustPostureMeta={trustPostureMeta}
                materialKind={materialKind}
              />
            ) : null}
            {isLastAssistant &&
            !isActiveAssistant &&
            !isStreaming &&
            !stopped &&
            !terminalError &&
            !emptyResponse &&
            !(turnGuard?.leaked && !isGuardUnfolded) &&
            onRetryUserMessage &&
            pairedUserMessage?.capability !== "quiz" &&
            pairedUserMessage?.capability !== "mastery_path" &&
            !events.some((ev) => ev.type === "wait_for_input") ? (
              <ChatChoiceBar
                content={visibleAnswer || msg.content}
                active
                onSend={onRetryUserMessage}
                onFillInput={onPrefillInput}
              />
            ) : null}
            {isLastAssistant && studyActions}
            {(() => {
              // A turn that died (LLM/provider failure, interruption) ends
              // with a turn_terminal error event. Surface it as an error
              // card with an inline retry instead of leaving a bare trace.
              if (isActiveAssistant) return null;
              if (stopped) return (
                <div role="status" className="mt-3 flex items-center gap-2 text-sm text-[var(--muted-foreground)]">
                  <Square className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("Stopped")}</span>
                </div>
              );
              if (!terminalError && !emptyResponse) return null;
              const errMeta = (terminalError?.metadata ?? {}) as {
                http_status?: number;
                retry_after_seconds?: number;
                error_code?: string;
              };
              const rawErr = String(terminalError?.content ?? "");
              const recovery = terminalRecovery(rawErr, errMeta.http_status, errMeta.error_code);
              const isBrokenStream =
                /free_upstream_(invalid_stream|stream_interrupted|stream_start_timeout)/i.test(
                  rawErr,
                ) ||
                Boolean(terminalError && hasVisibleMarkdownContent(msg.content) && !rawErr.trim());
              const hitLengthLimit = events.some((ev) => {
                const meta = (ev.metadata ?? {}) as {
                  finish_reason?: string;
                  incomplete_reason?: string;
                };
                return (
                  meta.finish_reason === "length" ||
                  meta.finish_reason === "max_tokens" ||
                  meta.incomplete_reason === "max_output_tokens"
                );
              });
              const reasoningExhausted =
                !terminalError &&
                emptyResponse &&
                hitLengthLimit &&
                (costSummary?.reasoning_tokens ?? 0) > 0;
              const seconds = Math.ceil(errMeta.retry_after_seconds ?? 0);
              const hasWait = Number.isFinite(seconds) && seconds > 0;
              const alertMessage = (() => {
                switch (recovery) {
                  case "free":
                    return hasWait
                      ? t("Free model is temporarily busy. Retry after {{seconds}}s.", { seconds })
                      : t("Free model is temporarily busy.");
                  case "rate":
                    return hasWait
                      ? t("Model service rate limit reached (429). Retry after {{seconds}}s.", { seconds })
                      : t("Model service rate limit reached (429). Please wait a moment and retry.");
                  case "balance":
                    return t("chat.providerBalanceHint");
                  case "service":
                    return hasWait
                      ? t("chat.providerUnavailableRetryHint", { seconds })
                      : t("chat.providerUnavailableHint");
                  case "auth":
                    return t("chat.providerAuthHint");
                  case "permission":
                    return t("chat.providerAccessHint");
                }
                if (isBrokenStream) return t("Response reception was interrupted.");
                if (reasoningExhausted) return t("Output token limit was spent on reasoning.");
                return terminalError?.content ||
                  (terminalError
                    ? t("The turn was interrupted.")
                    : t("No response was generated. Please try again."));
              })();
              const retryCallback = showRegenerate
                ? () => onRegenerateMessage()
                : showResend
                  ? () => onResendLastTurn?.()
                  : undefined;
              return (
                <div role="alert" className="mt-3 w-full max-w-[min(560px,92%)] rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2">
                  <div className="flex items-center gap-2">
                    <AlertCircle className="h-4 w-4 shrink-0 text-[var(--destructive)]" />
                    <span className="min-w-0 flex-1 text-[12px] leading-[1.5] text-[var(--foreground)]">
                      {alertMessage}
                      {reasoningExhausted && (
                        <>
                          {" "}
                          <Link
                            href="/settings/llm"
                            className="font-medium underline underline-offset-2"
                          >
                            {t("Adjust reasoning or output limit")}
                          </Link>
                        </>
                      )}
                    </span>
                    {showRegenerate ? (
                      <button
                        type="button"
                        onClick={() => onRegenerateMessage()}
                        className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--destructive)] hover:bg-destructive/10"
                      >
                        {t("Retry")}
                      </button>
                    ) : null}
                    {showResend && !showRegenerate ? (
                      <button
                        type="button"
                        onClick={() => onResendLastTurn?.()}
                        className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                      >
                        {t("Resend")}
                      </button>
                    ) : null}
                  </div>
                  {terminalError && (
                    <ErrorSelfHealActions
                      kind={recovery}
                      onRetry={retryCallback}
                    />
                  )}
                </div>
              );
            })()}
            {(hasReplyControls || costSummary) && (
              <div data-study-actions="" className="mt-3 flex flex-wrap items-center gap-1">
                {hasReplyControls && (
                  <div className="flex min-w-0 flex-wrap items-center gap-1">
                    {showActions && (
                      <CopyActionButton
                        content={visibleAnswer}
                        onCopy={onCopyAssistantMessage}
                      />
                    )}
                    {showActions && onSaveReply && visibleAnswer.trim() && (
                      <RoughActionButton
                        icon={saved ? BookmarkCheck : BookmarkPlus}
                        label={saved ? t("notebook.replySaved") : t("notebook.clipReply")}
                        testId="clip-reply-btn"
                        onClick={() => onSaveReply(visibleAnswer, msg.id, replyKey)}
                      />
                    )}
                    {showActions && onQuoteReply && visibleAnswer.trim() && (
                      <RoughActionButton
                        icon={Quote}
                        label={t("chatQuote.replyAction")}
                        testId="quote-reply-btn"
                        onMouseDown={(event) => {
                          // Prevent mousedown focus shift from collapsing the learner's text selection.
                          event.preventDefault();
                        }}
                        onClick={(event) => {
                          const container = event.currentTarget.closest(
                            "[data-chat-message-role='assistant']",
                          );
                          const selected = getActiveQuoteSelection(container);
                          onQuoteReply({
                            quote: selected || buildQuoteExcerpt(visibleAnswer),
                            messageId: msg.id,
                            role: "assistant",
                          });
                        }}
                      />
                    )}
                    {showActions && !compactActions && (
                      <PlayAudioButton
                        playbackRate={voiceRate}
                        onPlaybackRateChange={i === lastRenderedAssistantIndex ? setVoiceRate : undefined}
                        content={visibleAnswer}
                        conversationKey={sessionId ?? undefined}
                        autoPlayFresh={
                          isLastAssistant && freshlyCompletedIndex === i
                        }
                      />
                    )}
                    {showActions && !compactActions && visibleAnswer.trim() && (
                      <RoughActionButton
                        icon={Presentation}
                        label={t("whiteboard.customLecture.launchBtn", {
                          defaultValue: "Whiteboard Walkthrough",
                        })}
                        testId="chat-custom-lecture-btn"
                        showLabel
                        onClick={() => {
                          dispatchOpenCustomLecture({
                            request: {
                              source_kind: "free_question",
                              question_text: questionForChatLecture(
                                pairedUserMessage?.content ?? "",
                                visibleAnswer,
                                Boolean(pairedUserMessage?.attachments?.length),
                              ),
                            },
                            workspaceId: activeWorkspaceId() ?? undefined,
                            sessionId: sessionId ?? undefined,
                          });
                        }}
                      />
                    )}
                    {/* One way to try a turn again. Where the surface can
                        take the turn back into its composer, Retry does that
                        and the learner edits before sending; elsewhere it
                        reruns the turn as it was. Regenerate and Resend were
                        two identical icons offered side by side. */}
                    {retryTarget ? (
                      <RoughActionButton
                        icon={RotateCcw}
                        label={t("Retry")}
                        onClick={() => onRetryTurn?.(retryTarget)}
                      />
                    ) : (showActions || shouldFoldLeak) && showRegenerate ? (
                      <RoughActionButton
                        icon={RefreshCcw}
                        label={t("Regenerate")}
                        onClick={() => onRegenerateMessage()}
                      />
                    ) : showResend ? (
                      <RoughActionButton
                        icon={RefreshCcw}
                        label={t("Resend")}
                        onClick={() => onResendLastTurn?.()}
                      />
                    ) : null}
                    {showDelete && !compactActions && (
                      <DeleteTurnButton
                        onDelete={() => onDeleteTurn?.(deletableTurnUserId)}
                      />
                    )}
                    {showActions && assistantActions?.(msg)}
                  </div>
                )}
                {!isLastAssistant && studyActions}
                {costSummary && !compactActions && (
                  // The room left beside the actions is what the usage pill
                  // measures itself against (see UsageFooter).
                  <div data-history-usage={!isLastAssistant || undefined} className={`flex min-w-0 flex-1 justify-end pl-2 [container-type:inline-size] ${isLastAssistant ? "" : "[@media(hover:hover)]:opacity-0 group-hover/turn:opacity-100 group-focus-within/turn:opacity-100"}`}>
                    <UsageFooter turn={costSummary} session={usageByRow.get(i) ?? costSummary} />
                  </div>
                )}
              </div>
            )}
            {(() => {
              const threads = threadsForMessage(msg.id);
              return threads?.length && onOpenThread && onDeleteThread ? (
                <MessageThreadMarker
                  threads={threads}
                  align="left"
                  onOpen={onOpenThread}
                  onDelete={onDeleteThread}
                  onDetach={onDetachThread}
                />
              ) : null;
            })()}
          </div>
        );
      })}
      {contextMenu ? (
        <ContextMenu
          x={contextMenu.x}
          y={contextMenu.y}
          label={t("Message actions")}
          items={contextMenuItems(contextMenu)}
          onClose={() => setContextMenu(null)}
        />
      ) : null}
    </>
  );
});

ChatMessageList.displayName = "ChatMessageList";

function getActiveQuoteSelection(container: Element | null): string {
  if (typeof window === "undefined") return "";
  try {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed) return "";
    if (container) {
      const anchor = sel.anchorNode;
      const focus = sel.focusNode;
      if (!anchor || !focus || !container.contains(anchor) || !container.contains(focus)) {
        return "";
      }
    }
    return sel.toString().trim().slice(0, 600);
  } catch {
    return "";
  }
}

function buildQuoteExcerpt(text: string, maxChars = 600): string {
  const cleaned = (text || "").replace(/\s*\r?\n+\s*/g, " ").trim();
  if (cleaned.length <= maxChars) return cleaned;
  const slice = cleaned.slice(0, maxChars).trimEnd();
  return `${slice}…`;
}

/** Above a message handed to someone: their mark and "Handed to <name>". */
function HandedToBadge({
  kind,
  id,
  agentKind,
}: {
  kind: "partner" | "subagent";
  id: string;
  agentKind?: string;
}) {
  const { t } = useTranslation();
  const name = id;
  return (
    <div className="flex items-center justify-end gap-1.5 pr-1 text-[11px] text-[var(--muted-foreground)]">
      <AnswererMark answerer={{ kind, id, name, agent: agentKind }} size={14} />
      <span>{t("trace.answerer.handedTo", { name })}</span>
    </div>
  );
}
