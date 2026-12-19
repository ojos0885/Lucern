"use client";

import dynamic from "next/dynamic";
import {
  Component,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  ArrowRight,
  Atom,
  BookmarkPlus,
  Check,
  ChevronDown,
  ChevronRight,
  Download,
  Loader2,
  MapPin,
  MessageCircleQuestion,
  MessageSquareText,
  Minus,
  Plus,
  RotateCcw,
  Sparkles,
  ZoomIn,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { preloadRichMarkdownRenderer } from "@/components/common/preload-rich-markdown";
import { browserStorage } from "@/shared/storage";
import { normalizeChemProseAndMath } from "@/lib/katex-config";
import { DiagramSvgFrame } from "@/components/learning/practice/DiagramSvgFrame";
import { ProgressRing } from "@/components/space/learning/ProgressRing";
import { IntuitionHookMicroCard } from "@/components/learning/IntuitionHookMicroCard";
import { resolveIntuitionHookPreset } from "@/lib/p1-hook-presets";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { notify } from "@/lib/notifications";
import { OverlayDepth, registerOverlay } from "@/shared/ui/overlay-stack";
import {
  SandboxedKitFrame,
  type SandboxedKitKeyframe,
} from "@/shared/ui/SandboxedKitFrame";
import { useWhiteboardViewport } from "../hooks/useWhiteboardViewport";
import { formatLatexForInline } from "../lib/exportSvgAsset";
import { enhanceWhiteboardKitHtml } from "../lib/kitLabHtml";
import { fetchInternationalWhiteboard } from "../transport/enrichment-api";
import {
  askWhiteboardBtw,
  exportWhiteboardSvgToWiki,
  fetchWhiteboardLessonDeck,
  gradeWhiteboardQuickCheck,
  listWhiteboardHighlights,
  saveWhiteboardHighlight,
  type CausalDependencyTreeSpec,
  type ContrastPairCardSpec,
  type FormulaAnatomyCardSpec,
  type FunctionMicroElementSpec,
  type KpiComparisonBarSpec,
  type MatrixGridTransformSpec,
  type NormalizedMicroChartSpec,
  type QuickCheckGradeResponse,
  type VectorForceDiagramSpec,
  type WhiteboardBlock,
  type WhiteboardKitLabBlock,
  type WhiteboardLessonDeck,
  type WhiteboardOutcomeItem,
} from "../transport/whiteboard-api";
import { WhiteboardSubtitleBar } from "./WhiteboardSubtitleBar";
import { WhiteboardTutorRail } from "./WhiteboardTutorRail";
import {
  WhiteboardInlineQaSection,
  type InlineInterruptQaItem,
} from "./WhiteboardInlineQaCard";
import {
  FormulaAnatomyHost,
  useFormulaAnatomyOpen,
} from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import { dispatchOpenFormulaAnatomy } from "@/features/formula-anatomy/model/events";
import { extractPrimaryDisplayFormula } from "@/features/formula-anatomy/model/formula-detect";
import { TokenSavingsTrustPill } from "@/shared/ui/TokenSavingsTrustPill";
import type { WhiteboardPaperSurface } from "./WhiteboardCanvasControlsPill";
import "../whiteboard.css";

const LazyWhiteboardCanvasControlsPill = dynamic(
  () =>
    import("./WhiteboardCanvasControlsPill").then(
      (m) => m.WhiteboardCanvasControlsPill,
    ),
  { ssr: false },
);

function MicroCardSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="h-[180px] rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="mb-3 h-4 w-1/3 rounded bg-[var(--secondary)]" />
      <div className="h-[116px] rounded-lg bg-[var(--secondary)]" />
    </div>
  );
}

const DynamicFormulaAnatomyCard = dynamic(
  () => import("../charts/FormulaAnatomyCard").then((m) => m.FormulaAnatomyCard),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const DynamicKpiComparisonBar = dynamic(
  () => import("../charts/KpiComparisonBar").then((m) => m.KpiComparisonBar),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const DynamicCausalDependencyTree = dynamic(
  () =>
    import("../charts/CausalDependencyTree").then((m) => m.CausalDependencyTree),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const DynamicFunctionMicroElement = dynamic(
  () =>
    import("../charts/FunctionMicroElement").then((m) => m.FunctionMicroElement),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const DynamicVectorForceDiagram = dynamic(
  () => import("../charts/VectorForceDiagram").then((m) => m.VectorForceDiagram),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const DynamicMatrixGridTransform = dynamic(
  () => import("../charts/MatrixGridTransform").then((m) => m.MatrixGridTransform),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const DynamicContrastPairCard = dynamic(
  () => import("../charts/ContrastPairCard").then((m) => m.ContrastPairCard),
  { ssr: false, loading: () => <MicroCardSkeleton /> },
);
const LazyLectureQuickCheckOverlay = dynamic(
  () =>
    import("./LectureQuickCheckOverlay").then(
      (m) => m.LectureQuickCheckOverlay,
    ),
  { ssr: false },
);

interface ChartErrorBoundaryProps {
  fallbackMessage: string;
  children: ReactNode;
}

interface ChartErrorBoundaryState {
  hasError: boolean;
}

class ChartErrorBoundary extends Component<
  ChartErrorBoundaryProps,
  ChartErrorBoundaryState
> {
  state: ChartErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ChartErrorBoundaryState {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="status"
          className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-4 text-[13px] text-[var(--muted-foreground)]"
        >
          {this.props.fallbackMessage}
        </div>
      );
    }
    return this.props.children;
  }
}

function normalizeBoardHeadingText(raw: string): string {
  return raw
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

const TEMPLATE_HEADING_SUBTITLES = new Set([
  "准备进入闯关",
  "核心直觉与引入动机",
  "分步拆解",
  "条件核验",
]);

function shortHash8(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

function KitLabIframe({
  html,
  title,
  kitId,
  params,
  keyframe,
  highlightRefs,
  exportRequestId,
  onReady,
  onHover,
  onChallenge,
  onSvgSnapshot,
}: {
  html: string;
  title: string;
  kitId?: string;
  params?: Record<string, unknown>;
  keyframe?: SandboxedKitKeyframe | null;
  highlightRefs?: string[] | null;
  exportRequestId?: string | null;
  onReady?: (payload: { kitId: string; engine: string; capabilities: string[] }) => void;
  onHover?: (refs: string[] | null) => void;
  onChallenge?: (payload: { sceneId: string; passed: boolean }) => void;
  onSvgSnapshot?: (requestId: string, safeSvg: string) => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [inViewport, setInViewport] = useState(true);
  const [docVisible, setDocVisible] = useState(
    () => typeof document === "undefined" || !document.hidden,
  );

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisibility = () => {
      setDocVisible(!document.hidden);
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  useEffect(() => {
    const node = containerRef.current;
    if (!node || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) {
          setInViewport(entry.isIntersecting || entry.intersectionRatio > 0);
        }
      },
      { threshold: 0.05 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const paused = !inViewport || !docVisible;
  const enhancedHtml = useMemo(() => enhanceWhiteboardKitHtml(html), [html]);

  return (
    <div ref={containerRef} className="w-full">
      <SandboxedKitFrame
        html={enhancedHtml}
        title={title}
        kitId={kitId}
        paused={paused}
        kitParams={params}
        keyframe={keyframe}
        highlightRefs={highlightRefs}
        exportRequestId={exportRequestId}
        onReady={onReady}
        onHover={onHover}
        onChallenge={onChallenge}
        onSvgSnapshot={onSvgSnapshot}
        testId="wb-kit-lab-iframe"
        defaultHeight={460}
        className="w-full overflow-hidden border-0 bg-[var(--card)]"
      />
    </div>
  );
}

export interface WhiteboardLectureStageProps {
  pathId: string;
  kpId: string;
  kpTitle?: string;
  subjectId?: string;
  language?: "zh" | "en";
  workspaceId?: string;
  internationalMode?: boolean;
  onEnterPractice?: () => void;
  onFamiliarProgressChange?: (progress: number) => void;
}

const SYNC_BOARD_INLINE_TOKEN_RE =
  /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\n])+?(?<!\s)\$|\*\*[^*\n]+?\*\*)/g;

function renderSyncBoardInline(text: string): ReactNode {
  const normalized = normalizeChemProseAndMath(text);
  const parts = normalized.split(SYNC_BOARD_INLINE_TOKEN_RE);
  return parts.map((part, idx) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-[var(--foreground)]">
          <InlineMathText text={part.slice(2, -2)} inlineDisplayMath />
        </strong>
      );
    }
    return <InlineMathText key={idx} text={part} inlineDisplayMath />;
  });
}

/**
 * Render simple `board_markdown` blocks (paragraphs, headings, lists, `**bold**`, and
 * KaTeX/mhchem formulas) synchronously on frame 1 so `LoadingRichMarkdown` never flashes
 * `"…"` inline math placeholders (`3… + 4… -> … + 4…`). Complex markdown (code fences,
 * tables, links, blockquotes, raw HTML) falls through to `<Markdown enableMath />`.
 */
function renderSyncBoardMarkdown(raw: string): ReactNode | null {
  const text = (raw || "").trim();
  if (!text) return null;
  if (
    text.includes("```") ||
    text.includes("`") ||
    /^\|/m.test(text) ||
    /^>/m.test(text) ||
    /\[[^\]]+\]\([^)]+\)/.test(text) ||
    /<\/?[A-Za-z][^>\n]*>/.test(text)
  ) {
    return null;
  }

  const blocks = text.split(/\n{2,}/);
  return (
    <div className="space-y-1.5">
      {blocks.map((block, bIdx) => {
        const lines = block
          .split(/\r?\n/)
          .map((l) => l.trim())
          .filter(Boolean);
        if (lines.length === 0) return null;

        const allBullets = lines.every((l) => /^[-*+]\s+/.test(l));
        if (allBullets) {
          return (
            <ul key={bIdx} className="list-disc space-y-1 pl-5">
              {lines.map((l, lIdx) => (
                <li key={lIdx}>{renderSyncBoardInline(l.replace(/^[-*+]\s+/, ""))}</li>
              ))}
            </ul>
          );
        }

        const allOrdered = lines.every((l) => /^\d+\.\s+/.test(l));
        if (allOrdered) {
          return (
            <ol key={bIdx} className="list-decimal space-y-1 pl-5">
              {lines.map((l, lIdx) => (
                <li key={lIdx}>{renderSyncBoardInline(l.replace(/^\d+\.\s+/, ""))}</li>
              ))}
            </ol>
          );
        }

        if (lines.length === 1 && /^#{1,4}\s+/.test(lines[0])) {
          const headingText = lines[0].replace(/^#{1,4}\s+/, "");
          return (
            <p key={bIdx} className="m-0 font-semibold text-[var(--foreground)]">
              {renderSyncBoardInline(headingText)}
            </p>
          );
        }

        return (
          <p key={bIdx} className="m-0">
            {lines.map((l, lIdx) => (
              <span key={lIdx}>
                {lIdx > 0 ? <br /> : null}
                {renderSyncBoardInline(l)}
              </span>
            ))}
          </p>
        );
      })}
    </div>
  );
}

function summarizeSpecForPin(spec: NormalizedMicroChartSpec): string {
  switch (spec.kind) {
    case "formula_anatomy_card": {
      const hero = formatLatexForInline(spec.hero_formula_latex, true);
      return [hero, spec.intuition_one_liner_zh || ""].filter(Boolean).join("\n\n");
    }
    case "kpi_comparison_bar":
      return (spec.bars ?? []).map((b) => `- ${b.label}: ${b.value}`).join("\n");
    case "causal_dependency_tree":
      return spec.chain_rule_summary_latex
        ? formatLatexForInline(spec.chain_rule_summary_latex, true)
        : (spec.nodes ?? []).map((n) => n.label_zh || n.symbol_latex).join(" → ");
    case "function_micro_element":
      return (spec.process_steps ?? [])
        .map((s) => `- ${s.label}: ${s.description}`)
        .join("\n") || spec.title_zh;
    case "vector_force_diagram":
      return (spec.vectors ?? []).map((v) => v.label).filter(Boolean).join(", ");
    case "matrix_grid_transform":
      return spec.det_caption || spec.title_zh;
    case "contrast_pair_card":
      return [
        `**${spec.left.heading}**: ${(spec.left.bullets ?? []).join("; ")}`,
        `**${spec.right.heading}**: ${(spec.right.bullets ?? []).join("; ")}`,
      ].join("\n\n");
    default:
      return "";
  }
}

function renderMicroChart(
  block: Extract<WhiteboardBlock, { kind: "micro_chart" }>,
  opts: {
    anchorId: string;
    isPulsed: boolean;
    onPinHighlight?: () => void;
    compactFormula?: boolean;
    activeByrneRefs?: string[] | null;
    onByrneHover?: (refs: string[] | null) => void;
  },
) {
  const spec = block.normalized_spec;
  const kind = spec?.kind || block.chart_type;

  switch (kind) {
    case "formula_anatomy_card":
      return (
        <DynamicFormulaAnatomyCard
          spec={spec as FormulaAnatomyCardSpec}
          titleOverride={block.title_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
          compact={opts.compactFormula}
          activeByrneRefs={opts.activeByrneRefs}
          onByrneHover={opts.onByrneHover}
        />
      );
    case "kpi_comparison_bar":
      return (
        <DynamicKpiComparisonBar
          spec={spec as KpiComparisonBarSpec}
          titleOverride={block.title_zh}
          subtitleOverride={block.subtitle_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
          onPinHighlight={opts.onPinHighlight}
        />
      );
    case "causal_dependency_tree":
      return (
        <DynamicCausalDependencyTree
          spec={spec as CausalDependencyTreeSpec}
          titleOverride={block.title_zh}
          subtitleOverride={block.subtitle_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
          onPinHighlight={opts.onPinHighlight}
        />
      );
    case "function_micro_element":
      return (
        <DynamicFunctionMicroElement
          spec={spec as FunctionMicroElementSpec}
          titleOverride={block.title_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
        />
      );
    case "vector_force_diagram":
      return (
        <DynamicVectorForceDiagram
          spec={spec as VectorForceDiagramSpec}
          titleOverride={block.title_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
          onPinHighlight={opts.onPinHighlight}
        />
      );
    case "matrix_grid_transform":
      return (
        <DynamicMatrixGridTransform
          spec={spec as MatrixGridTransformSpec}
          titleOverride={block.title_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
          onPinHighlight={opts.onPinHighlight}
        />
      );
    case "contrast_pair_card":
    default: {
      const safeSpec: ContrastPairCardSpec =
        spec && spec.kind === "contrast_pair_card"
          ? spec
          : {
              kind: "contrast_pair_card",
              title_zh: block.title_zh || "",
              left: { heading: block.title_zh || "", tone: "info", bullets: [] },
              right: { heading: block.subtitle_zh || "", tone: "focal", bullets: [] },
            };
      return (
        <DynamicContrastPairCard
          spec={safeSpec}
          titleOverride={block.title_zh}
          anchorId={opts.anchorId}
          isPulsed={opts.isPulsed}
          onPinHighlight={opts.onPinHighlight}
        />
      );
    }
  }
}

type QuickDraft = {
  input: string;
  result: QuickCheckGradeResponse | null;
  skipped: boolean;
};

type RequestKind = "initial" | "upgrade" | "grade" | "highlights" | "pin";

function useWhiteboardRequests(identity: string) {
  const requests = useRef({
    identity, epoch: 0, initial: 0, upgrade: 0, grade: 0, highlights: 0, pin: 0,
  });
  const invalidate = useCallback(() => {
    requests.current.epoch++;
  }, []);
  useLayoutEffect(() => {
    requests.current.identity = identity;
    return invalidate;
  }, [identity, invalidate]);
  const begin = useCallback((kind: RequestKind) => {
    const current = requests.current;
    const { epoch, identity: owner } = current;
    const token = ++current[kind];
    return () => current.epoch === epoch && current.identity === owner && current[kind] === token;
  }, []);
  return { begin, invalidate };
}

function bookmarkKey(workspaceId: string | undefined, deck: WhiteboardLessonDeck) {
  return "lucern:whiteboard:position:" + JSON.stringify([
    workspaceId, deck.path_id, deck.kp_id, deck.deck_id,
  ]);
}

function readPosition(key: string, deck: WhiteboardLessonDeck, fallback = 0) {
  const server = deck.frames.findIndex((frame) => frame.frame_id === deck.last_frame_id);
  try {
    const local = JSON.parse(browserStorage.readRaw("local", key) ?? "null");
    // A different valid server checkpoint supersedes the last local browsing session.
    if (local && (server < 0 || local.serverFrame === deck.last_frame_id)) {
      const index = deck.frames.findIndex((frame) => frame.frame_id === local.frame);
      if (index >= 0) return index;
    }
  } catch {
    // Private browsing and malformed bookmarks must not block lesson loading.
  }
  return server >= 0 ? server : fallback;
}

function writePosition(key: string, frame: string, serverFrame: string | null) {
  try {
    browserStorage.writeRaw("local", key, JSON.stringify({ frame, serverFrame }));
  } catch {
    // Storage can be unavailable. Drafts still live in this lesson's memory.
  }
}

function isCompleteUpgrade(deck: WhiteboardLessonDeck) {
  const phases = ["p1_hook", "p2_build", "p2_build", "p3_l0_demo"];
  return (
    deck.source_mode === "cloud_llm_stream" &&
    deck.total_frames === phases.length &&
    deck.frames.length === phases.length &&
    new Set(deck.frames.map((frame) => frame.frame_id)).size === phases.length &&
    deck.frames.every((frame, index) =>
      frame.frame_id && frame.frame_index === index + 1 && frame.lesson_phase === phases[index] &&
      frame.keypoint_zh.trim() && frame.narration.spoken_narration_zh.trim() &&
      frame.blocks.some((block) => block.kind === "board_markdown" && block.markdown.trim()) &&
      (!frame.quick_check || (
        frame.quick_check.check_id && frame.quick_check.kc_id === deck.kp_id &&
        frame.quick_check.anchor_frame_id === frame.frame_id &&
        frame.quick_check.question_zh.trim() && frame.quick_check.expected_answer_canonical.trim()
      )),
    )
  );
}

export function WhiteboardLectureStage(props: WhiteboardLectureStageProps) {
  const { workspaceId, pathId, kpId, language, internationalMode } = props;
  const key = JSON.stringify([workspaceId, pathId, kpId, language, internationalMode]);
  return <WhiteboardLesson key={key} {...props} />;
}

function WhiteboardLesson({
  pathId,
  kpId,
  kpTitle,
  subjectId,
  language = "zh",
  workspaceId,
  internationalMode = false,
  onEnterPractice,
  onFamiliarProgressChange,
}: WhiteboardLectureStageProps) {
  const { t } = useTranslation();
  const {
    containerRef,
    canvasRef,
    viewport,
    locked,
    setLocked,
    zoomIn,
    zoomOut,
    resetViewport,
    centerOnElement,
    containerStyle,
    canvasStyle,
    bindContainerProps,
  } = useWhiteboardViewport();

  const [paperSurface, setPaperSurface] = useState<WhiteboardPaperSurface>("warm-parchment");
  const [answersHidden, setAnswersHidden] = useState(false);
  const [offlineExporting, setOfflineExporting] = useState(false);

  const [deck, setDeck] = useState<WhiteboardLessonDeck | null>(null);
  const [loading, setLoading] = useState(true);
  const [upgradingAi, setUpgradingAi] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [framePos, setFramePos] = useState(0);
  const [familiarProgress, setFamiliarProgress] = useState(0);
  const [highlights, setHighlights] = useState<WhiteboardOutcomeItem[]>([]);
  const [pinnedNotice, setPinnedNotice] = useState(false);
  const [pulsedBlockId, setPulsedBlockId] = useState<string | null>(null);
  const [activeNarratedBlockId, setActiveNarratedBlockId] = useState<string | null>(null);
  const [interruptPaused, setInterruptPaused] = useState(false);
  const [tutorDrawerOpen, setTutorDrawerOpen] = useState(false);
  const formulaAnatomyOpen = useFormulaAnatomyOpen();
  const [drawerPauseSignal, setDrawerPauseSignal] = useState(0);
  const [narrationResumeSignal, setNarrationResumeSignal] = useState(0);
  const [narrationPlaying, setNarrationPlaying] = useState(false);
  const [inlineQaComposerOpen, setInlineQaComposerOpen] = useState(false);
  const [inlineQaAsking, setInlineQaAsking] = useState(false);
  const [inlineQaWasPlaying, setInlineQaWasPlaying] = useState(false);
  const [inlineQaByFrame, setInlineQaByFrame] = useState<
    Record<string, InlineInterruptQaItem[]>
  >({});
  const [zoomControlsOpen, setZoomControlsOpen] = useState(false);
  const [isNarrowViewport, setIsNarrowViewport] = useState(false);
  const [persistentVisualOpen, setPersistentVisualOpen] = useState(true);
  const [activeByrneRefs, setActiveByrneRefs] = useState<string[] | null>(null);
  const [labCapabilities, setLabCapabilities] = useState<string[]>([]);
  const [exportRequestId, setExportRequestId] = useState<string | null>(null);
  const [svgSaving, setSvgSaving] = useState(false);
  const [svgWikiNotice, setSvgWikiNotice] = useState<"saved" | "error" | null>(null);
  const [challengeState, setChallengeState] = useState<{
    sceneId: string;
    passed: boolean;
  } | null>(null);

  // Quick check state
  const [qcInput, setQcInput] = useState("");
  const [qcGrading, setQcGrading] = useState(false);
  const [qcResult, setQcResult] = useState<QuickCheckGradeResponse | null>(null);
  const [qcSkipped, setQcSkipped] = useState(false);

  const pulseTimerRef = useRef<number | null>(null);
  const pinnedTimerRef = useRef<number | null>(null);
  const svgNoticeTimerRef = useRef<number | null>(null);
  const exportSeqRef = useRef(0);
  const drawerRef = useRef<HTMLElement | null>(null);
  const parentOverlayDepth = useContext(OverlayDepth);
  const drawerDepth = parentOverlayDepth + 1;

  const frames = useMemo(() => deck?.frames ?? [], [deck?.frames]);
  const currentFrame = frames[framePos] ?? null;
  const identity = JSON.stringify([
    workspaceId, pathId, kpId, deck?.deck_id, currentFrame?.frame_id,
    currentFrame?.quick_check?.check_id,
  ]);
  const { begin, invalidate } = useWhiteboardRequests(identity);
  const drafts = useRef(new Map<string, QuickDraft>());
  const serverFrame = useRef<string | null>(null);
  const progressCallback = useRef(onFamiliarProgressChange);
  useLayoutEffect(() => {
    progressCallback.current = onFamiliarProgressChange;
  }, [onFamiliarProgressChange]);

  const loadHighlights = useCallback(async () => {
    if (!pathId || internationalMode) return;
    const current = begin("highlights");
    try {
      const rows = await listWhiteboardHighlights({ pathId, kpId, workspaceId });
      if (current()) setHighlights(Array.isArray(rows) ? rows : []);
    } catch {
      // Keep existing highlights on transient errors.
    }
  }, [begin, internationalMode, kpId, pathId, workspaceId]);

  useEffect(() => {
    setActiveNarratedBlockId(null);
  }, [framePos, deck?.deck_id]);

  useEffect(() => {
    if (deck && !upgradingAi) void loadHighlights();
  }, [deck, framePos, loadHighlights, upgradingAi]);

  const handleUpgradeToAiLesson = useCallback(async () => {
    if (!pathId || !kpId || internationalMode || upgradingAi) return;
    invalidate();
    const current = begin("upgrade");
    setQcGrading(false);
    setUpgradingAi(true);
    try {
      const upgraded = await fetchWhiteboardLessonDeck(pathId, kpId, {
        language,
        workspaceId,
        aiLive: true,
      });
      if (!current()) return;
      if (
        upgraded.path_id !== pathId || upgraded.kp_id !== kpId ||
        !upgraded.deck_id || !isCompleteUpgrade(upgraded)
      ) {
        throw new Error();
      }
      drafts.current.clear();
      serverFrame.current = upgraded.last_frame_id ?? null;
      const pos = readPosition(bookmarkKey(workspaceId, upgraded), upgraded, Math.min(framePos, 3));
      setDeck(upgraded);
      setFramePos(pos);
      setQcInput("");
      setQcResult(null);
      setQcSkipped(false);
      setQcGrading(false);
      const progress = upgraded.familiar_progress ?? 0;
      if (progress > familiarProgress) {
        setFamiliarProgress(progress);
        progressCallback.current?.(progress);
      }
      notify(
        t("whiteboard.upgradeAiSuccess", {
          defaultValue: "已生成 AI 深度精讲板书",
        }),
        { tone: "success", placement: "top-center" },
      );
    } catch {
      if (!current()) return;
      notify(
        t("whiteboard.upgradeAiFallback", {
          defaultValue: "暂未检测到可用 AI 模型，已为你保留离线精讲板书。",
        }),
        { tone: "info", placement: "top-center" },
      );
    } finally {
      if (current()) setUpgradingAi(false);
    }
  }, [
    begin, familiarProgress, framePos, internationalMode, invalidate, kpId,
    language, pathId, t, upgradingAi, workspaceId,
  ]);

  useEffect(() => {
    if ((!pathId && !internationalMode) || !kpId) return;
    const current = begin("initial");
    async function load() {
      try {
        const data = internationalMode
          ? await fetchInternationalWhiteboard(kpId, workspaceId)
          : await fetchWhiteboardLessonDeck(pathId, kpId, { language, workspaceId });
        if (!current()) return;
        if (!data.deck_id || data.kp_id !== kpId || (!internationalMode && data.path_id !== pathId)) return;
        serverFrame.current = data.last_frame_id ?? null;
        setDeck(data);
        setFramePos(readPosition(bookmarkKey(workspaceId, data), data));
        setInlineQaByFrame({});
        setInlineQaComposerOpen(false);
        setInlineQaWasPlaying(false);
        const initialProgress = data.familiar_progress ?? 0;
        setFamiliarProgress(initialProgress);
        progressCallback.current?.(initialProgress);
      } catch (err) {
        if (current()) setLoadError(err instanceof Error ? err.message : String(err));
      } finally {
        if (current()) setLoading(false);
      }
    }
    void load();
  }, [begin, internationalMode, kpId, language, pathId, workspaceId]);

  useEffect(() => {
    return () => {
      if (pulseTimerRef.current) window.clearTimeout(pulseTimerRef.current);
      if (pinnedTimerRef.current) window.clearTimeout(pinnedTimerRef.current);
      if (svgNoticeTimerRef.current) window.clearTimeout(svgNoticeTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(max-width: 1023px)");
    const update = () => setIsNarrowViewport(Boolean(mq.matches));
    update();
    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", update);
      return () => mq.removeEventListener("change", update);
    }
    return undefined;
  }, []);

  useEffect(() => {
    const root = drawerRef.current;
    if (!tutorDrawerOpen || !root) return;
    return registerOverlay({
      root,
      depth: drawerDepth,
      modal: false,
      onEscape: () => setTutorDrawerOpen(false),
    });
  }, [tutorDrawerOpen, drawerDepth]);

  const totalFrames = frames.length;
  const isFinalFrame = totalFrames > 0 && framePos === totalFrames - 1;
  const hasActiveQuickCheck = Boolean(currentFrame?.quick_check && !qcSkipped);

  useEffect(() => {
    setPersistentVisualOpen(!(isNarrowViewport && hasActiveQuickCheck));
  }, [currentFrame?.frame_id, isNarrowViewport, hasActiveQuickCheck]);
  const normalizedLessonTitle = kpTitle ? normalizeBoardHeadingText(kpTitle) : "";
  const firstFrameHeadingTitle = useMemo(() => {
    const firstHead = frames[0]?.blocks.find((b) => b.kind === "concept_heading");
    return firstHead?.kind === "concept_heading"
      ? normalizeBoardHeadingText(firstHead.title)
      : "";
  }, [frames]);
  const persistentVisual = deck?.persistent_visual ?? null;
  const pinnedLab: WhiteboardKitLabBlock | null = useMemo(() => {
    if (!deck) return null;
    if (deck.pinned_lab && deck.pinned_lab.kind === "kit_lab") {
      return deck.pinned_lab;
    }
    if (deck.persistent_visual?.kind === "kit_lab") {
      return deck.persistent_visual;
    }
    return null;
  }, [deck]);
  const pinnedLabActive = Boolean(pinnedLab?.html && !isNarrowViewport);
  const activeKeyframe: SandboxedKitKeyframe | null = useMemo(() => {
    const kfs = pinnedLab?.step_keyframes;
    if (!pinnedLab || !Array.isArray(kfs) || kfs.length === 0) return null;
    return kfs.find((kf) => kf.frame_index === currentFrame?.frame_index) ?? null;
  }, [currentFrame?.frame_index, pinnedLab]);

  useEffect(() => {
    const refs = activeKeyframe?.highlight_refs;
    setActiveByrneRefs(refs && refs.length > 0 ? refs : null);
  }, [kpId, currentFrame?.frame_id, activeKeyframe]);

  const effectivePersistentVisual = useMemo(() => {
    if (pinnedLabActive && persistentVisual?.kind === "kit_lab") return null;
    if (persistentVisual) return persistentVisual;
    if (!pinnedLabActive && pinnedLab) return pinnedLab;
    return null;
  }, [persistentVisual, pinnedLab, pinnedLabActive]);

  const persistentVisualTitle = useMemo(() => {
    if (!effectivePersistentVisual) return "";
    if (effectivePersistentVisual.kind === "micro_chart") {
      return effectivePersistentVisual.title_zh;
    }
    if (effectivePersistentVisual.kind === "diagram_svg") {
      return effectivePersistentVisual.caption;
    }
    return effectivePersistentVisual.title;
  }, [effectivePersistentVisual]);

  const blockAnchorIds = useMemo(
    () => (currentFrame?.blocks ?? []).map((b) => `wb-block-${b.id}`),
    [currentFrame?.blocks],
  );

  const frameContextText = useMemo(() => {
    if (!currentFrame) return "";
    const parts: string[] = [currentFrame.keypoint_zh];
    for (const b of currentFrame.blocks) {
      if (b.kind === "concept_heading") parts.push(`${b.title} ${b.subtitle ?? ""}`);
      else if (b.kind === "board_markdown") parts.push(b.markdown);
      else if (b.kind === "micro_chart") parts.push(b.title_zh);
    }
    return parts.join("\n").slice(0, 1200);
  }, [currentFrame]);

  const jumpToAnchor = useCallback(
    (rawAnchorId: string) => {
      const normalizedId = rawAnchorId.startsWith("wb-block-")
        ? rawAnchorId
        : `wb-block-${rawAnchorId}`;
      const el =
        document.getElementById(normalizedId) ??
        document.getElementById(rawAnchorId);
      if (el) {
        centerOnElement(el);
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      setPulsedBlockId(normalizedId);
      if (pulseTimerRef.current) window.clearTimeout(pulseTimerRef.current);
      pulseTimerRef.current = window.setTimeout(() => {
        setPulsedBlockId(null);
      }, 650);
    },
    [centerOnElement],
  );

  const showPinnedToast = useCallback(() => {
    setPinnedNotice(true);
    if (pinnedTimerRef.current) window.clearTimeout(pinnedTimerRef.current);
    pinnedTimerRef.current = window.setTimeout(() => setPinnedNotice(false), 2400);
  }, []);

  const showSvgWikiNotice = useCallback((kind: "saved" | "error") => {
    setSvgWikiNotice(kind);
    if (svgNoticeTimerRef.current) window.clearTimeout(svgNoticeTimerRef.current);
    svgNoticeTimerRef.current = window.setTimeout(() => setSvgWikiNotice(null), 3200);
  }, []);

  const handleRequestExportSvg = useCallback(() => {
    if (svgSaving || !pinnedLab) return;
    setSvgSaving(true);
    setSvgWikiNotice(null);
    exportSeqRef.current += 1;
    setExportRequestId(`wb-svg-${kpId}-${exportSeqRef.current}`);
  }, [kpId, pinnedLab, svgSaving]);

  const handleSvgSnapshot = useCallback(
    async (_requestId: string, safeSvg: string) => {
      if (!safeSvg) {
        setSvgSaving(false);
        return;
      }
      try {
        await exportWhiteboardSvgToWiki(
          {
            source_kind: "manual_clip",
            idempotency_key: `kit-svg:${kpId}:${shortHash8(safeSvg)}`,
            title: pinnedLab?.title || kpTitle || kpId,
            excerpt_markdown: `\`\`\`svg\n${safeSvg}\n\`\`\``,
            target_kc_id: kpId,
            metadata: {
              origin: "whiteboard_kit_svg_export",
              scene_id: pinnedLab?.scene_id || pinnedLab?.template_id || "",
              frame_index: currentFrame?.frame_index ?? framePos + 1,
            },
          },
          workspaceId,
        );
        showSvgWikiNotice("saved");
      } catch {
        showSvgWikiNotice("error");
      } finally {
        setSvgSaving(false);
      }
    },
    [
      currentFrame?.frame_index,
      framePos,
      kpId,
      kpTitle,
      pinnedLab?.scene_id,
      pinnedLab?.template_id,
      pinnedLab?.title,
      showSvgWikiNotice,
      workspaceId,
    ],
  );

  const handlePinFrameHighlight = useCallback(async () => {
    if (!currentFrame) return;
    const title = currentFrame.keypoint_zh || kpTitle || kpId;
    const bodyLines = currentFrame.blocks
      .map((b) => {
        if (b.kind === "concept_heading") return `**${b.title}**`;
        if (b.kind === "board_markdown") return b.markdown;
        if (b.kind === "micro_chart") return summarizeSpecForPin(b.normalized_spec);
        return "";
      })
      .filter(Boolean);
    const body = bodyLines.join("\n\n") || title;
    const current = begin("pin");
    try {
      await saveWhiteboardHighlight(
        {
          kind: "note",
          title,
          body,
          prompt: "",
          confirmed: true,
          metadata: {
            path_id: pathId,
            kp_id: kpId,
            frame_id: currentFrame.frame_id,
            block_id: blockAnchorIds[0] ?? "",
            anchor_index: currentFrame.frame_index,
            highlight_kind: "frame",
            include_in_cheatsheet: true,
          },
        },
        workspaceId,
      );
      if (!current()) return;
      showPinnedToast();
      void loadHighlights();
    } catch {
      /* non-fatal */
    }
  }, [
    begin,
    blockAnchorIds,
    currentFrame,
    kpId,
    kpTitle,
    loadHighlights,
    pathId,
    showPinnedToast,
    workspaceId,
  ]);

  useEffect(() => {
    if (typeof preloadRichMarkdownRenderer === "function") {
      void preloadRichMarkdownRenderer().catch(() => {});
    }
  }, []);

  const handlePinChartHighlight = useCallback(
    async (
      block: Extract<WhiteboardBlock, { kind: "micro_chart" }>,
      anchorIndex: number,
    ) => {
      if (!currentFrame) return;
      const body = summarizeSpecForPin(block.normalized_spec) || block.title_zh;
      const current = begin("pin");
      try {
        await saveWhiteboardHighlight(
          {
            kind: "note",
            title: block.title_zh || currentFrame.keypoint_zh || kpId,
            body,
            prompt: "",
            confirmed: true,
            metadata: {
              path_id: pathId,
              kp_id: kpId,
              frame_id: currentFrame.frame_id,
              block_id: `wb-block-${block.id}`,
              anchor_index: anchorIndex,
              highlight_kind: "micro_chart",
              include_in_cheatsheet: true,
            },
          },
          workspaceId,
        );
        if (!current()) return;
        showPinnedToast();
        void loadHighlights();
      } catch {
        /* non-fatal */
      }
    },
    [begin, currentFrame, kpId, loadHighlights, pathId, showPinnedToast, workspaceId],
  );

  const goToFrame = useCallback(
    (nextIdx: number) => {
      if (!deck || !currentFrame || nextIdx < 0 || nextIdx >= totalFrames || nextIdx === framePos) return;
      invalidate();
      setUpgradingAi(false);
      setQcGrading(false);
      drafts.current.set(currentFrame.frame_id, {
        input: qcInput, result: qcResult, skipped: qcSkipped,
      });
      const next = frames[nextIdx];
      const draft = drafts.current.get(next.frame_id);
      setFramePos(nextIdx);
      setInlineQaComposerOpen(false);
      setInlineQaWasPlaying(false);
      setQcInput(draft?.input ?? "");
      setQcResult(draft?.result ?? null);
      setQcSkipped(draft?.skipped ?? false);
      writePosition(bookmarkKey(workspaceId, deck), next.frame_id, serverFrame.current);
      setPersistentVisualOpen(!(isNarrowViewport && next.quick_check && !draft?.skipped));
      resetViewport();
      const ratio = (nextIdx + 1) / totalFrames;
      const clamped = Math.min(0.85, Math.round(ratio * 100) / 100);
      if (clamped > familiarProgress) {
        setFamiliarProgress(clamped);
        progressCallback.current?.(clamped);
      }
    },
    [
      currentFrame, deck, familiarProgress, framePos, frames, invalidate, isNarrowViewport,
      qcInput, qcResult, qcSkipped, resetViewport, totalFrames, workspaceId,
    ],
  );

  useEffect(() => {
    if (
      typeof window === "undefined" ||
      loading ||
      loadError ||
      !deck ||
      !currentFrame ||
      totalFrames <= 1
    ) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.isComposing ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey ||
        tutorDrawerOpen ||
        formulaAnatomyOpen
      ) {
        return;
      }
      const target = event.target;
      if (target instanceof Element) {
        if (
          target.closest(
            'input, textarea, select, [contenteditable="true"], [contenteditable=""], iframe, [aria-modal="true"], [data-dialog-layer]',
          ) ||
          (target instanceof HTMLElement && target.isContentEditable)
        ) {
          return;
        }
      }
      if (
        typeof document !== "undefined" &&
        document.activeElement?.tagName === "IFRAME"
      ) {
        return;
      }
      if (event.key === "ArrowLeft" && framePos > 0) {
        event.preventDefault();
        goToFrame(framePos - 1);
      } else if (event.key === "ArrowRight" && framePos < totalFrames - 1) {
        event.preventDefault();
        goToFrame(framePos + 1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    currentFrame,
    deck,
    framePos,
    goToFrame,
    loadError,
    loading,
    totalFrames,
    tutorDrawerOpen,
    formulaAnatomyOpen,
  ]);

  const handleToggleTutorDrawer = () => {
    setTutorDrawerOpen((prev) => {
      const next = !prev;
      if (next) {
        setDrawerPauseSignal((n) => n + 1);
      }
      return next;
    });
  };

  const handleOpenInlineInterruptQa = () => {
    if (inlineQaComposerOpen) {
      setInlineQaComposerOpen(false);
      return;
    }
    if (narrationPlaying) {
      setInlineQaWasPlaying(true);
      setDrawerPauseSignal((n) => n + 1);
    }
    setInlineQaComposerOpen(true);
  };

  const handlePauseNarration = useCallback(() => {
    setDrawerPauseSignal((n) => n + 1);
  }, []);

  const handleResumeNarration = useCallback(() => {
    setInlineQaWasPlaying(false);
    setInterruptPaused(false);
    setNarrationResumeSignal((n) => n + 1);
  }, []);

  const handleSubmitInlineInterruptQa = useCallback(
    async (rawQuestion: string) => {
      const q = rawQuestion.trim().slice(0, 1000);
      if (!q || !currentFrame || inlineQaAsking) return;
      if (narrationPlaying) {
        setInlineQaWasPlaying(true);
        setDrawerPauseSignal((n) => n + 1);
      }
      setInlineQaAsking(true);
      setInterruptPaused(true);
      const targetFrameId = currentFrame.frame_id;
      const targetFrameNumber = framePos + 1;
      try {
        const res = await askWhiteboardBtw(
          {
            question: q,
            context_excerpt: frameContextText.slice(0, 2900),
            frame_id: targetFrameId,
            language,
          },
          workspaceId,
        );
        const rawReplyAnchor = res.jump_anchor_id?.trim() || "";
        const normalizedReplyAnchor = rawReplyAnchor
          ? rawReplyAnchor.startsWith("wb-block-")
            ? rawReplyAnchor
            : `wb-block-${rawReplyAnchor}`
          : "";
        const matchedIdx = normalizedReplyAnchor
          ? blockAnchorIds.indexOf(normalizedReplyAnchor)
          : -1;
        const anchorId =
          matchedIdx >= 0
            ? blockAnchorIds[matchedIdx]
            : (blockAnchorIds[0] ?? null);
        const anchorNumber =
          matchedIdx >= 0
            ? matchedIdx + 1
            : blockAnchorIds.length > 0
              ? 1
              : targetFrameNumber;
        const item: InlineInterruptQaItem = {
          id: `iqa-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          frameId: targetFrameId,
          question: q,
          answer:
            res.answer ||
            res.spoiler_notice ||
            t("whiteboard.inlineQaFallbackAnswer"),
          collapsed: false,
          anchorId,
          anchorNumber,
        };
        setInlineQaByFrame((prev) => ({
          ...prev,
          [targetFrameId]: [...(prev[targetFrameId] ?? []), item],
        }));
      } catch (err) {
        const item: InlineInterruptQaItem = {
          id: `iqa-err-${Date.now()}`,
          frameId: targetFrameId,
          question: q,
          answer: err instanceof Error ? err.message : String(err),
          collapsed: false,
          anchorId: blockAnchorIds[0] ?? null,
          anchorNumber: blockAnchorIds.length > 0 ? 1 : targetFrameNumber,
        };
        setInlineQaByFrame((prev) => ({
          ...prev,
          [targetFrameId]: [...(prev[targetFrameId] ?? []), item],
        }));
      } finally {
        setInlineQaAsking(false);
        setInterruptPaused(false);
      }
    },
    [
      blockAnchorIds,
      currentFrame,
      frameContextText,
      framePos,
      inlineQaAsking,
      language,
      narrationPlaying,
      t,
      workspaceId,
    ],
  );

  const handleToggleInlineQaCard = useCallback(
    (cardId: string) => {
      if (!currentFrame) return;
      const fid = currentFrame.frame_id;
      setInlineQaByFrame((prev) => ({
        ...prev,
        [fid]: (prev[fid] ?? []).map((item) =>
          item.id === cardId ? { ...item, collapsed: !item.collapsed } : item,
        ),
      }));
    },
    [currentFrame],
  );

  const handleRemoveInlineQaCard = useCallback(
    (cardId: string) => {
      if (!currentFrame) return;
      const fid = currentFrame.frame_id;
      setInlineQaByFrame((prev) => ({
        ...prev,
        [fid]: (prev[fid] ?? []).filter((item) => item.id !== cardId),
      }));
    },
    [currentFrame],
  );

  const handleQuickCheckSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!deck || !currentFrame?.quick_check || !qcInput.trim() || qcGrading || upgradingAi) return;
    const current = begin("grade");
    setQcResult(null);
    setQcGrading(true);
    try {
      const res = await gradeWhiteboardQuickCheck(
        pathId,
        {
          deck_id: deck.deck_id,
          kp_id: kpId,
          check_id: currentFrame.quick_check.check_id,
          frame_id: currentFrame.frame_id,
          learner_answer: qcInput.trim(),
          language,
        },
        workspaceId,
      );
      if (!current() || res.kp_id !== kpId || res.check_id !== currentFrame.quick_check.check_id) return;
      serverFrame.current = currentFrame.frame_id;
      writePosition(bookmarkKey(workspaceId, deck), currentFrame.frame_id, serverFrame.current);
      setQcResult(res);
      if (res.familiar_progress > familiarProgress) {
        setFamiliarProgress(res.familiar_progress);
        progressCallback.current?.(res.familiar_progress);
      }
    } catch (err) {
      if (!current()) return;
      setQcResult({
        check_id: currentFrame.quick_check.check_id,
        kp_id: kpId,
        verdict: "uncertain",
        tier_hit: "tier3_tutor",
        latency_ms: 0,
        feedback_zh: err instanceof Error ? err.message : String(err),
        familiar_progress: familiarProgress,
        mutates_verified_mastered: false,
        mutates_fsrs: false,
      });
    } finally {
      if (current()) setQcGrading(false);
    }
  };

  if (loading) {
    return (
      <div
        data-testid="wb-stage-loading"
        className="wb-stage-shell flex min-h-[420px] items-center justify-center gap-2 rounded-[var(--dt-radius-xl)] border border-[var(--border)] p-8 text-[14px] text-[var(--muted-foreground)]"
      >
        <Loader2 size={18} className="animate-spin text-[var(--primary)]" aria-hidden="true" />
        <span>{t("whiteboard.loadingDeck", { defaultValue: "Loading whiteboard lesson…" })}</span>
      </div>
    );
  }

  if (loadError || !deck || !currentFrame) {
    return (
      <div
        data-testid="wb-stage-error"
        className="wb-stage-shell flex min-h-[320px] flex-col items-center justify-center gap-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] p-8 text-center"
      >
        <p className="text-[14px] text-[var(--destructive)]">
          {loadError || t("whiteboard.chartRenderError")}
        </p>
        {onEnterPractice ? (
          <button
            type="button"
            onClick={onEnterPractice}
            className="inline-flex min-h-[40px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)]"
          >
            <span>{t("whiteboard.enterPracticeCta", { defaultValue: "Start Zen Practice" })}</span>
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        ) : null}
      </div>
    );
  }

  const isOfflineSource =
    deck.source_mode === "offline_s2d_a3" || deck.source_mode === "offline_compiled";
  const ctaPrimary = familiarProgress >= 0.8 || isFinalFrame;
  const hasFeynmanIntuition = Boolean(deck.feynman_intuition_zh?.trim());
  const normalizedFrameKeypoint = currentFrame.keypoint_zh
    ? normalizeBoardHeadingText(currentFrame.keypoint_zh)
    : "";

  const frameBlocks = currentFrame.blocks;
  const hasStandaloneVisualInBlocks = frameBlocks.some(
    (b) => b.kind === "diagram_svg" || b.kind === "kit_lab",
  );
  const hasPersistentStandaloneVisual = Boolean(
    pinnedLab ||
      (persistentVisual &&
        (persistentVisual.kind === "diagram_svg" ||
          persistentVisual.kind === "kit_lab")),
  );
  const hasOtherStandaloneVisual =
    hasStandaloneVisualInBlocks || hasPersistentStandaloneVisual;
  const formulaAnatomyBlock = frameBlocks.find(
    (b): b is Extract<WhiteboardBlock, { kind: "micro_chart" }> =>
      b.kind === "micro_chart" &&
      (b.normalized_spec?.kind || b.chart_type) === "formula_anatomy_card",
  );
  const routeFormulaAnatomyLeft = Boolean(
    formulaAnatomyBlock && hasOtherStandaloneVisual,
  );
  const normalizedHeroFormula =
    routeFormulaAnatomyLeft &&
    formulaAnatomyBlock?.normalized_spec?.kind === "formula_anatomy_card"
      ? formulaAnatomyBlock.normalized_spec.hero_formula_latex
          .replace(/\$/g, "")
          .replace(/\s+/g, "")
      : "";

  type ClassifiedBlockEntry = {
    block: WhiteboardBlock;
    bIdx: number;
    domId: string;
    isPulsed: boolean;
  };
  const leftEntries: ClassifiedBlockEntry[] = [];
  const rightEntries: ClassifiedBlockEntry[] = [];
  let leftPlainTextLen = 0;
  let hasFormulaAnatomyInLeft = false;

  frameBlocks.forEach((block, bIdx) => {
    const domId = `wb-block-${block.id}`;
    const isPulsed = pulsedBlockId === domId || activeNarratedBlockId === domId;

    if (block.kind === "concept_heading") {
      const subtitleTrimmed = block.subtitle?.trim() ?? "";
      const hasDistinctSubtitle =
        Boolean(subtitleTrimmed) && !TEMPLATE_HEADING_SUBTITLES.has(subtitleTrimmed);
      const hasCitation = Boolean(block.citation?.label);
      const normalizedBlockTitle = normalizeBoardHeadingText(block.title);
      const matchesRedundantHeading =
        Boolean(normalizedBlockTitle) &&
        (normalizedBlockTitle === normalizedFrameKeypoint ||
          (Boolean(normalizedLessonTitle) &&
            (normalizedBlockTitle === normalizedLessonTitle ||
              normalizedBlockTitle.includes(normalizedLessonTitle))) ||
          (Boolean(firstFrameHeadingTitle) &&
            (normalizedBlockTitle === firstFrameHeadingTitle ||
              normalizedBlockTitle.includes(firstFrameHeadingTitle))));
      if (!hasDistinctSubtitle && !hasCitation && matchesRedundantHeading) {
        return;
      }
      leftPlainTextLen += normalizeBoardHeadingText(
        `${block.title} ${block.subtitle ?? ""}`,
      ).length;
      leftEntries.push({ block, bIdx, domId, isPulsed });
      return;
    }

    if (block.kind === "board_markdown") {
      const normalizedBlockMd = normalizeBoardHeadingText(block.markdown);
      if (
        normalizedFrameKeypoint &&
        normalizedBlockMd.length <= 120 &&
        normalizedBlockMd === normalizedFrameKeypoint
      ) {
        return;
      }
      if (routeFormulaAnatomyLeft && normalizedHeroFormula) {
        const rawTrimmed = block.markdown.trim();
        const isSingleLine = !rawTrimmed.includes("\n") && !rawTrimmed.includes("\r");
        const cjkCount = (rawTrimmed.match(/[\u4e00-\u9fff]/g) ?? []).length;
        const hasMathSignal = /[$\\=+\-*/^_{}|<>≤≥≠]/.test(rawTrimmed);
        const normalizedFormulaMd = rawTrimmed.replace(/\$/g, "").replace(/\s+/g, "");
        if (
          isSingleLine &&
          hasMathSignal &&
          cjkCount <= 4 &&
          normalizedFormulaMd.length >= 3 &&
          normalizedHeroFormula.includes(normalizedFormulaMd)
        ) {
          return;
        }
      }
      leftPlainTextLen += normalizedBlockMd.replace(/\$/g, "").trim().length;
      leftEntries.push({ block, bIdx, domId, isPulsed });
      return;
    }

    if (block.kind === "quick_check_anchor") {
      if (currentFrame.quick_check) {
        return;
      }
      leftPlainTextLen += normalizeBoardHeadingText(block.prompt).length;
      leftEntries.push({ block, bIdx, domId, isPulsed });
      return;
    }

    if (block.kind === "diagram_svg" || block.kind === "kit_lab") {
      if (block.kind === "kit_lab" && pinnedLabActive) {
        return;
      }
      rightEntries.push({ block, bIdx, domId, isPulsed });
      return;
    }

    if (block.kind === "micro_chart") {
      const chartKind = block.normalized_spec?.kind || block.chart_type;
      if (routeFormulaAnatomyLeft && chartKind === "formula_anatomy_card") {
        hasFormulaAnatomyInLeft = true;
        leftEntries.push({ block, bIdx, domId, isPulsed });
        return;
      }
      rightEntries.push({ block, bIdx, domId, isPulsed });
    }
  });

  const hasVisualZone =
    rightEntries.length > 0 || Boolean(effectivePersistentVisual);
  const isLightPinnedFrame =
    pinnedLabActive &&
    !hasFormulaAnatomyInLeft &&
    !hasActiveQuickCheck &&
    rightEntries.length === 0 &&
    !effectivePersistentVisual &&
    leftPlainTextLen < 140;
  const lightPinnedRefData = (() => {
    if (!isLightPinnedFrame || !deck) return null;
    const isEnglishMode = language === "en" || Boolean(internationalMode);
    const safeLangText = (val?: string | null): string => {
      const s = (val || "").trim();
      if (!s) return "";
      if (isEnglishMode && /[\u4e00-\u9fff]/.test(s)) return "";
      return s;
    };

    let formulaLatex = "";
    let intuition = "";
    let trap = "";
    for (const f of frames) {
      for (const b of f.blocks) {
        if (
          b.kind === "micro_chart" &&
          (b.normalized_spec?.kind || b.chart_type) === "formula_anatomy_card"
        ) {
          const spec = b.normalized_spec as FormulaAnatomyCardSpec;
          formulaLatex = (spec.hero_formula_latex || "").trim();
          intuition = safeLangText(spec.intuition_one_liner_zh);
          trap = safeLangText(spec.top_trap?.trap_zh);
          break;
        }
      }
      if (formulaLatex || intuition) break;
    }

    if (!intuition && !isEnglishMode) {
      intuition = safeLangText(deck.feynman_intuition_zh);
    }

    let summary = "";
    if (!formulaLatex && !intuition) {
      const f0Keypoint = safeLangText(frames[0]?.keypoint_zh);
      if (f0Keypoint && f0Keypoint !== normalizedFrameKeypoint) {
        summary = f0Keypoint;
      }
    }

    if (!formulaLatex && !intuition && !trap && !summary) return null;
    return { formulaLatex, intuition, trap, summary };
  })();

  const useCenteredVisualLayout =
    !pinnedLabActive &&
    hasVisualZone &&
    !hasFormulaAnatomyInLeft &&
    !hasActiveQuickCheck &&
    leftPlainTextLen <= 100;
  const kitLabMaxHeight = useCenteredVisualLayout
    ? "clamp(400px, calc(100vh - 205px), 620px)"
    : "clamp(360px, calc(100vh - 195px), 560px)";

  const leftBlockNodes: ReactNode[] = leftEntries.map(({ block, domId, isPulsed }) => {
    if (block.kind === "concept_heading") {
      return (
        <div
          key={block.id}
          id={domId}
          data-anchor-pulse={isPulsed ? "true" : undefined}
          className={`wb-anchor-target rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] ${
            useCenteredVisualLayout ? "px-3.5 py-2" : "px-4 py-3"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="wb-board-serif text-[17px] font-semibold text-[var(--foreground)]">
              <InlineMathText text={block.title} inlineDisplayMath />
            </h3>
            {block.citation?.label ? (
              <span className="wb-mono-num rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-0.5 text-[12px] text-[var(--muted-foreground)]">
                {block.citation.label}
              </span>
            ) : null}
          </div>
          {block.subtitle ? (
            <p className="mt-1 text-[13.5px] leading-[21px] text-[var(--foreground-secondary)]">
              <InlineMathText text={block.subtitle} inlineDisplayMath />
            </p>
          ) : null}
        </div>
      );
    }

    if (block.kind === "board_markdown") {
      const toneClass =
        block.tone === "pitfall"
          ? "border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)]"
          : block.tone === "analogy"
            ? "border-[var(--info)] bg-[var(--info-surface)]"
            : "border-[var(--border)] bg-[var(--card)]";
      const syncNode = renderSyncBoardMarkdown(block.markdown);
      const syncFormula = syncNode ? extractPrimaryDisplayFormula(block.markdown) : null;
      return (
        <div
          key={block.id}
          id={domId}
          data-anchor-pulse={isPulsed ? "true" : undefined}
          className={`wb-anchor-target group/wb-formula relative rounded-[var(--dt-radius-xl)] border text-[14.5px] leading-[1.65] text-[var(--foreground)] ${
            useCenteredVisualLayout ? "px-3.5 py-2" : "px-4 py-3"
          } ${toneClass}`}
        >
          {syncFormula ? (
            <button
              type="button"
              data-testid="wb-formula-anatomy-badge"
              data-wb-interactive="true"
              data-formula-tex={syncFormula}
              aria-label={t("v130Formula.dissectFormulaAria", {
                formula: syncFormula.slice(0, 60),
              })}
              onClick={(e) => {
                e.stopPropagation();
                dispatchOpenFormulaAnatomy({
                  latex: syncFormula,
                  context: currentFrame.keypoint_zh || kpTitle || "",
                  source: "whiteboard",
                });
              }}
              className="absolute right-2 top-2 z-10 inline-flex min-h-[26px] items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--primary)] opacity-0 transition-opacity duration-short ease-standard hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] group-hover/wb-formula:opacity-100 group-focus-within/wb-formula:opacity-100 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] max-sm:opacity-100"
            >
              <Atom size={12} aria-hidden="true" />
              <span>{t("v130Formula.wbDissectBadge")}</span>
            </button>
          ) : null}
          {syncNode ?? <Markdown content={normalizeChemProseAndMath(block.markdown)} enableMath />}
        </div>
      );
    }

    if (block.kind === "quick_check_anchor") {
      return (
        <div
          key={block.id}
          id={domId}
          data-anchor-pulse={isPulsed ? "true" : undefined}
          className="wb-anchor-target rounded-[var(--dt-radius-lg)] border border-[var(--primary)] bg-[var(--accent)] px-4 py-2.5 text-[13.5px] font-medium text-[var(--accent-foreground)]"
        >
          <InlineMathText text={block.prompt} inlineDisplayMath />
        </div>
      );
    }

    // micro_chart routed into left column (formula_anatomy_card)
    const microBlock = block as Extract<WhiteboardBlock, { kind: "micro_chart" }>;
    const leftFormulaLatex =
      microBlock.normalized_spec?.kind === "formula_anatomy_card"
        ? (microBlock.normalized_spec.hero_formula_latex || "").trim()
        : "";
    return (
      <div key={block.id} className="group/wb-formula relative">
        {leftFormulaLatex ? (
          <button
            type="button"
            data-testid="wb-formula-anatomy-badge"
            data-wb-interactive="true"
            data-formula-tex={leftFormulaLatex}
            aria-label={t("v130Formula.dissectFormulaAria", {
              formula: leftFormulaLatex.slice(0, 60),
            })}
            onClick={(e) => {
              e.stopPropagation();
              dispatchOpenFormulaAnatomy({
                latex: leftFormulaLatex,
                context: currentFrame.keypoint_zh || kpTitle || "",
                source: "whiteboard",
              });
            }}
            className="absolute right-2.5 top-2.5 z-10 inline-flex min-h-[26px] items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--primary)] opacity-0 transition-opacity duration-short ease-standard hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] group-hover/wb-formula:opacity-100 group-focus-within/wb-formula:opacity-100 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] max-sm:opacity-100"
          >
            <Atom size={12} aria-hidden="true" />
            <span>{t("v130Formula.wbDissectBadge")}</span>
          </button>
        ) : null}
        <ChartErrorBoundary
          fallbackMessage={t("whiteboard.chartRenderError", {
            defaultValue: "Chart failed to render; board text remains intact.",
          })}
        >
          {renderMicroChart(microBlock, {
            anchorId: domId,
            isPulsed,
            compactFormula: true,
            activeByrneRefs,
            onByrneHover: setActiveByrneRefs,
          })}
        </ChartErrorBoundary>
      </div>
    );
  });

  const rightBlockNodes: ReactNode[] = rightEntries.map(({ block, bIdx, domId, isPulsed }) => {
    if (block.kind === "diagram_svg") {
      return (
        <div
          key={block.id}
          id={domId}
          data-anchor-pulse={isPulsed ? "true" : undefined}
          className="wb-anchor-target rounded-[var(--dt-radius-xl)]"
        >
          <DiagramSvgFrame svg={block.svg} title={block.caption} />
        </div>
      );
    }

    if (block.kind === "kit_lab") {
      const kitKey = `${kpId}:${block.template_id || block.id || "kit"}:${bIdx}`;
      return (
        <div
          key={kitKey}
          id={domId}
          data-wb-interactive="true"
          data-anchor-pulse={isPulsed ? "true" : undefined}
          className="wb-anchor-target overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]"
        >
          {block.html ? (
            <div
              data-testid="wb-kit-lab-scroll-wrapper"
              style={{ maxHeight: kitLabMaxHeight }}
              className="overflow-y-auto overscroll-contain pb-4"
            >
              <KitLabIframe
                key={kitKey}
                html={block.html}
                title={block.title}
                params={block.params}
              />
            </div>
          ) : (
            <div className="p-4 text-[13.5px] text-[var(--foreground-secondary)]">
              <InlineMathText text={block.title} inlineDisplayMath />
            </div>
          )}
        </div>
      );
    }

    const microBlock = block as Extract<WhiteboardBlock, { kind: "micro_chart" }>;
    const rightFormulaLatex =
      microBlock.normalized_spec?.kind === "formula_anatomy_card"
        ? (microBlock.normalized_spec.hero_formula_latex || "").trim()
        : "";
    return (
      <div key={block.id} className="group/wb-formula relative">
        {rightFormulaLatex ? (
          <button
            type="button"
            data-testid="wb-formula-anatomy-badge"
            data-wb-interactive="true"
            data-formula-tex={rightFormulaLatex}
            aria-label={t("v130Formula.dissectFormulaAria", {
              formula: rightFormulaLatex.slice(0, 60),
            })}
            onClick={(e) => {
              e.stopPropagation();
              dispatchOpenFormulaAnatomy({
                latex: rightFormulaLatex,
                context: currentFrame.keypoint_zh || kpTitle || "",
                source: "whiteboard",
              });
            }}
            className="absolute right-2.5 top-2.5 z-10 inline-flex min-h-[26px] items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--primary)] opacity-0 transition-opacity duration-short ease-standard hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] group-hover/wb-formula:opacity-100 group-focus-within/wb-formula:opacity-100 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] max-sm:opacity-100"
          >
            <Atom size={12} aria-hidden="true" />
            <span>{t("v130Formula.wbDissectBadge")}</span>
          </button>
        ) : null}
        <ChartErrorBoundary
          fallbackMessage={t("whiteboard.chartRenderError", {
            defaultValue: "Chart failed to render; board text remains intact.",
          })}
        >
          {renderMicroChart(microBlock, {
            anchorId: domId,
            isPulsed,
            onPinHighlight: () => void handlePinChartHighlight(microBlock, bIdx + 1),
            activeByrneRefs,
            onByrneHover: setActiveByrneRefs,
          })}
        </ChartErrorBoundary>
      </div>
    );
  });

  const persistentVisualNode =
    rightBlockNodes.length === 0 && effectivePersistentVisual ? (
      <section
        data-testid="wb-persistent-visual-panel"
        className="relative overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)]"
      >
        <button
          type="button"
          data-testid="wb-persistent-visual-toggle"
          aria-expanded={persistentVisualOpen}
          onClick={() => setPersistentVisualOpen((v) => !v)}
          className={`flex w-full min-w-0 items-center justify-between gap-3 px-4 py-2.5 text-left text-[13px] font-semibold text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] ${
            persistentVisualOpen ? "border-b border-[var(--border)]" : ""
          }`}
        >
          <span className="inline-flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden">
            {persistentVisualOpen ? (
              <ChevronDown
                size={14}
                className="shrink-0 text-[var(--muted-foreground)]"
                aria-hidden="true"
              />
            ) : (
              <ChevronRight
                size={14}
                className="shrink-0 text-[var(--muted-foreground)]"
                aria-hidden="true"
              />
            )}
            <span className="block min-w-0 flex-1 truncate">
              <InlineMathText
                text={
                  persistentVisualTitle ||
                  t("whiteboard.persistentVisualTitle", {
                    defaultValue: "Core Visual Reference",
                  })
                }
                inlineDisplayMath
              />
            </span>
          </span>
          <span className="shrink-0 whitespace-nowrap text-[12px] font-medium text-[var(--muted-foreground)]">
            {persistentVisualOpen
              ? t("whiteboard.collapseVisual", { defaultValue: "Collapse" })
              : t("whiteboard.expandCoreVisual", {
                  defaultValue: "Expand core visual",
                })}
          </span>
        </button>
        {persistentVisualOpen ? (
          <div
            data-testid="wb-persistent-visual-body"
            className="p-2.5 sm:p-3"
          >
            {effectivePersistentVisual.kind === "diagram_svg" ? (
              <DiagramSvgFrame
                svg={effectivePersistentVisual.svg}
                title={effectivePersistentVisual.caption}
                embedded
              />
            ) : effectivePersistentVisual.kind === "kit_lab" ? (
              effectivePersistentVisual.html ? (
                <div
                  data-testid="wb-kit-lab-scroll-wrapper"
                  data-wb-interactive="true"
                  style={{ maxHeight: kitLabMaxHeight }}
                  className="overflow-y-auto overscroll-contain rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] pb-4"
                >
                  <KitLabIframe
                    html={effectivePersistentVisual.html}
                    title={effectivePersistentVisual.title}
                    kitId={effectivePersistentVisual.template_id}
                    params={effectivePersistentVisual.params}
                    keyframe={activeKeyframe}
                    highlightRefs={activeByrneRefs}
                    exportRequestId={exportRequestId}
                    onReady={({ capabilities }) => setLabCapabilities(capabilities)}
                    onHover={setActiveByrneRefs}
                    onChallenge={(payload) => setChallengeState(payload)}
                    onSvgSnapshot={(reqId, safeSvg) => void handleSvgSnapshot(reqId, safeSvg)}
                  />
                </div>
              ) : (
                <div className="text-[13.5px] text-[var(--foreground-secondary)]">
                  <InlineMathText text={effectivePersistentVisual.title} inlineDisplayMath />
                </div>
              )
            ) : (
              <ChartErrorBoundary
                fallbackMessage={t("whiteboard.chartRenderError", {
                  defaultValue: "Chart failed to render; board text remains intact.",
                })}
              >
                {renderMicroChart(effectivePersistentVisual, {
                  anchorId: `wb-block-${effectivePersistentVisual.id}`,
                  isPulsed:
                    pulsedBlockId === `wb-block-${effectivePersistentVisual.id}` ||
                    activeNarratedBlockId === `wb-block-${effectivePersistentVisual.id}`,
                  activeByrneRefs,
                  onByrneHover: setActiveByrneRefs,
                })}
              </ChartErrorBoundary>
            )}
          </div>
        ) : null}
      </section>
    ) : null;

  const quickCheckNode =
    currentFrame.quick_check && !qcSkipped ? (
      <section
        data-testid="wb-quick-check-card"
        data-wb-interactive="true"
        className="rounded-[var(--dt-radius-xl)] border border-[var(--primary)] bg-[var(--card)] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[14px] font-semibold text-[var(--primary)]">
            {t("whiteboard.quickCheckTitle", {
              defaultValue: "15s Quick Check",
            })}
          </h3>
          <button
            type="button"
            data-testid="wb-quick-check-skip-btn"
            onClick={() => {
              begin("grade");
              setQcGrading(false);
              setQcSkipped(true);
            }}
            className="text-[12.5px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            {t("whiteboard.quickCheckSkip", { defaultValue: "Skip" })}
          </button>
        </div>

        <p className="mt-2 text-[14.5px] leading-[22px] text-[var(--foreground)]">
          <InlineMathText
            text={currentFrame.quick_check.question_zh}
            inlineDisplayMath
          />
        </p>

        <form
          onSubmit={(e) => void handleQuickCheckSubmit(e)}
          className="mt-2.5 flex flex-wrap items-center gap-2"
        >
          <input
            type="text"
            data-testid="wb-quick-check-input"
            value={qcInput}
            onChange={(e) => {
              begin("grade");
              setQcGrading(false);
              setQcResult(null);
              setQcInput(e.target.value);
            }}
            placeholder={t("whiteboard.quickCheckPlaceholder", {
              defaultValue: "Enter answer or brief reasoning…",
            })}
            className="min-h-[38px] min-w-[180px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-[13.5px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          />
          <button
            type="submit"
            data-liquid-control="primary"
            data-tactile="commit"
            data-testid="wb-quick-check-submit-btn"
            disabled={qcGrading || upgradingAi || !qcInput.trim()}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
          >
            {qcGrading ? (
              <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
            ) : null}
            <span>
              {t("whiteboard.quickCheckSubmit", { defaultValue: "Check" })}
            </span>
          </button>
        </form>

        {qcResult ? (
          <div
            data-testid="wb-quick-check-feedback"
            className={`wb-answer-layer mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-md)] border px-3.5 py-2 text-[13.5px] ${
              qcResult.verdict === "correct"
                ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--foreground)]"
                : "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--foreground)]"
            }`}
          >
            <div className="min-w-0 flex-1">
              <InlineMathText
                text={
                  language === "en" && qcResult.feedback_en
                    ? qcResult.feedback_en
                    : qcResult.feedback_zh
                }
                inlineDisplayMath
              />
            </div>
            <button
              type="button"
              data-testid="wb-quick-check-locate-btn"
              onClick={() =>
                jumpToAnchor(
                  qcResult.jump_anchor_id ||
                    currentFrame.quick_check?.anchor_block_id ||
                    blockAnchorIds[0] ||
                    "",
                )
              }
              className="inline-flex min-h-[30px] shrink-0 items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] font-medium text-[var(--primary)] hover:border-[var(--primary)]"
            >
              <MapPin size={12} aria-hidden="true" />
              <span>
                {t("whiteboard.quickCheckLocate", {
                  defaultValue: "Locate on Board",
                })}
              </span>
            </button>
          </div>
        ) : null}
      </section>
    ) : null;

  const p1HookCardNode =
    currentFrame.lesson_phase === "p1_hook" && !currentFrame.quick_check ? (
      <IntuitionHookMicroCard
        preset={resolveIntuitionHookPreset({
          subjectId: deck.subject_id ?? subjectId,
        })}
        compact
        testId="wb-p1-hook-card"
      />
    ) : null;

  const currentFrameInlineQaItems = currentFrame
    ? (inlineQaByFrame[currentFrame.frame_id] ?? [])
    : [];

  const inlineQaNode = (
    <WhiteboardInlineQaSection
      frameIndex={framePos}
      composerOpen={inlineQaComposerOpen}
      asking={inlineQaAsking}
      items={currentFrameInlineQaItems}
      narrationPlaying={narrationPlaying}
      wasPausedByInterrupt={inlineQaWasPlaying}
      onSubmitQuestion={handleSubmitInlineInterruptQa}
      onToggleCollapse={handleToggleInlineQaCard}
      onRemoveCard={handleRemoveInlineQaCard}
      onCloseComposer={() => setInlineQaComposerOpen(false)}
      onPauseNarration={handlePauseNarration}
      onResumeNarration={handleResumeNarration}
      onJumpToAnchor={jumpToAnchor}
    />
  );

  return (
    <div
      data-testid="whiteboard-lecture-stage"
      className="wb-stage-shell relative flex h-full min-h-0 flex-1 flex-col overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)]"
    >
      {/* Compact Single-Row Top Toolbar (~40px) */}
      <div className="flex min-h-[40px] flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-1">
        <div className="flex min-w-0 items-center gap-2">
          <h2
            data-testid="wb-top-frame-title"
            className="wb-board-serif min-w-0 truncate text-[15px] font-semibold text-[var(--foreground)]"
          >
            <InlineMathText
              text={currentFrame.keypoint_zh || kpTitle || kpId}
              inlineDisplayMath
            />
          </h2>

          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[12px] font-medium text-[var(--muted-foreground)]">
            <Sparkles size={11} className="text-[var(--primary)]" aria-hidden="true" />
            <span>
              {isOfflineSource
                ? t("whiteboard.sourceOfflineBadge", {
                    defaultValue: "Offline 0-API Lesson",
                  })
                : t("whiteboard.sourceStreamBadge", {
                    defaultValue: "Dynamic Whiteboard",
                  })}
            </span>
          </span>

          {isOfflineSource ? (
            <TokenSavingsTrustPill
              surface="learning"
              mode="local_zero_token"
              engineLabel="SymPy"
              align="left"
              className="hidden sm:inline-flex"
            />
          ) : null}

          {isOfflineSource && !internationalMode ? (
            <button
              type="button"
              data-testid="wb-upgrade-ai-btn"
              disabled={upgradingAi}
              onClick={() => void handleUpgradeToAiLesson()}
              className="inline-flex min-h-[26px] shrink-0 items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] disabled:opacity-60"
            >
              {upgradingAi ? (
                <Loader2 size={11} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
              ) : (
                <Sparkles size={11} aria-hidden="true" />
              )}
              <span>
                {upgradingAi
                  ? t("whiteboard.upgradingAiBtn", { defaultValue: "AI 精讲生成中…" })
                  : t("whiteboard.upgradeAiBtn", { defaultValue: "AI 深度精讲" })}
              </span>
            </button>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            data-testid="wb-export-offline-html-btn"
            disabled={offlineExporting}
            onClick={() => {
              if (!deck || offlineExporting) return;
              setOfflineExporting(true);
              void import("../lib/offline-lecture-exporter")
                .then(({ buildOfflineInteractiveHtml }) => {
                  const html = buildOfflineInteractiveHtml(deck, {
                    title: kpTitle || currentFrame.keypoint_zh || undefined,
                    paperSurface,
                    includeAnswerMask: true,
                    language: language === "en" ? "en" : "zh",
                  });
                  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `lucern-whiteboard-${(kpId || "lesson").replace(/[^a-zA-Z0-9_-]+/g, "_")}.html`;
                  document.body.appendChild(a);
                  a.click();
                  a.remove();
                  URL.revokeObjectURL(url);
                  notify(t("whiteboard.exportDoneNotice"), { tone: "success" });
                })
                .catch(() => {})
                .finally(() => setOfflineExporting(false));
            }}
            className="inline-flex min-h-[30px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--accent-foreground)] disabled:opacity-55"
          >
            <Download size={13} className="text-[var(--primary)]" aria-hidden="true" />
            <span>
              {offlineExporting
                ? t("whiteboard.exportingOffline")
                : t("whiteboard.exportOfflineHtmlBtn")}
            </span>
          </button>

          <button
            type="button"
            data-testid="wb-pin-frame-btn"
            onClick={() => void handlePinFrameHighlight()}
            className="inline-flex min-h-[30px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--accent-foreground)]"
          >
            <BookmarkPlus size={13} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("whiteboard.pinHighlight", { defaultValue: "Pin Keypoint" })}</span>
          </button>

          {pinnedNotice ? (
            <span
              role="status"
              data-testid="wb-pinned-toast"
              className="inline-flex items-center gap-1 rounded-full border border-[var(--success)] bg-[var(--success-surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--success)]"
            >
              <Check size={12} aria-hidden="true" />
              <span>{t("whiteboard.pinnedToast", { defaultValue: "Pinned to My Keypoints" })}</span>
            </span>
          ) : null}

          {/* Collapsible Zoom Controls */}
          {zoomControlsOpen || viewport.zoom !== 1 ? (
            <div className="inline-flex items-center gap-0.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5">
              <button
                type="button"
                data-testid="wb-zoom-out-btn"
                onClick={zoomOut}
                aria-label={t("whiteboard.zoomOut", { defaultValue: "Zoom out" })}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--foreground-secondary)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <Minus size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                data-testid="wb-zoom-reset-btn"
                onClick={() => {
                  resetViewport();
                  setZoomControlsOpen(false);
                }}
                aria-label={t("whiteboard.zoomReset", { defaultValue: "Reset zoom & center" })}
                className="wb-mono-num inline-flex h-7 min-w-[48px] items-center justify-center gap-1 rounded-[var(--dt-radius-sm)] px-1.5 text-[12px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                <span>{Math.round(viewport.zoom * 100)}%</span>
                <RotateCcw size={11} className="opacity-60" aria-hidden="true" />
              </button>
              <button
                type="button"
                data-testid="wb-zoom-in-btn"
                onClick={zoomIn}
                aria-label={t("whiteboard.zoomIn", { defaultValue: "Zoom in" })}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--foreground-secondary)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <Plus size={13} aria-hidden="true" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              data-testid="wb-zoom-toggle-btn"
              aria-expanded={zoomControlsOpen}
              onClick={() => setZoomControlsOpen(true)}
              className="inline-flex min-h-[30px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12px] font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <ZoomIn size={13} aria-hidden="true" />
              <span>{t("whiteboard.zoomControlToggle", { defaultValue: "Zoom" })}</span>
            </button>
          )}

          {/* Compact Class Keypoints ProgressRing */}
          <div className="inline-flex min-h-[30px] items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--background)] px-2 py-0.5">
            <ProgressRing value={familiarProgress} size={18} stroke={2} showLabel={false} />
            <span className="wb-mono-num text-[12px] font-medium text-[var(--muted-foreground)]">
              {Math.round(familiarProgress * 100)}%
            </span>
            <span className="text-[12px] font-medium text-[var(--foreground-secondary)]">
              {t("whiteboard.keypointsProgress", { defaultValue: "Class Keypoints" })}
            </span>
          </div>

          {/* Mid-lecture In-Place Interrupt Q&A Trigger */}
          <button
            type="button"
            data-testid="wb-interrupt-ask-btn"
            aria-expanded={inlineQaComposerOpen}
            onClick={handleOpenInlineInterruptQa}
            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--accent-foreground)]"
          >
            <MessageCircleQuestion size={13} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("whiteboard.interruptAskBtn")}</span>
            {currentFrameInlineQaItems.length > 0 ? (
              <span
                data-testid="wb-interrupt-ask-count"
                className="wb-mono-num rounded-full bg-[var(--accent)] px-1.5 text-[12px] font-semibold text-[var(--accent-foreground)]"
              >
                {currentFrameInlineQaItems.length}
              </span>
            ) : null}
          </button>

          {/* Ask Tutor Slide-Over Drawer Toggle */}
          <button
            type="button"
            data-testid="wb-tutor-drawer-toggle"
            aria-expanded={tutorDrawerOpen}
            onClick={handleToggleTutorDrawer}
            className={`inline-flex min-h-[30px] items-center gap-1.5 rounded-full border px-2.5 text-[12.5px] font-semibold transition-colors ${
              tutorDrawerOpen
                ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                : "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)] hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
            }`}
          >
            <MessageSquareText size={13} aria-hidden="true" />
            <span>{t("whiteboard.askTutorTrigger", { defaultValue: "Ask Tutor" })}</span>
            {highlights.length > 0 ? (
              <span
                data-testid="wb-tutor-drawer-badge"
                className="wb-mono-num rounded-full bg-[var(--card)] px-1.5 text-[12px] font-semibold text-[var(--foreground)]"
              >
                {highlights.length}
              </span>
            ) : hasFeynmanIntuition ? (
              <span
                data-testid="wb-tutor-drawer-intuition-dot"
                title={t("whiteboard.askTutorIntuitionReady", {
                  defaultValue: "30s Intuition available",
                })}
                aria-label={t("whiteboard.askTutorIntuitionReady", {
                  defaultValue: "30s Intuition available",
                })}
                className="h-2 w-2 rounded-full bg-[var(--primary)]"
              />
            ) : null}
          </button>
        </div>
      </div>

      {/* Main Full-Width Dot-Grid Canvas + Optional Desktop Pinned Lab + Unified Bottom Bar */}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <div
          className={
            pinnedLabActive
              ? "grid min-h-0 flex-1 grid-cols-1 overflow-hidden lg:grid-cols-12"
              : "flex min-h-0 flex-1 flex-col overflow-hidden"
          }
        >
          <div
            ref={containerRef}
            {...bindContainerProps}
            data-paper-surface={paperSurface}
            data-answers-hidden={answersHidden ? "true" : "false"}
            style={containerStyle}
            className={`wb-dot-grid wb-paper-surface relative min-h-0 flex-1 overflow-y-auto overflow-x-auto overscroll-contain p-3 sm:p-4 ${
              pinnedLabActive
                ? isLightPinnedFrame
                  ? "lg:col-span-4"
                  : "lg:col-span-5"
                : ""
            }`}
          >
            <div
              ref={canvasRef}
              data-panning={viewport.isPanning ? "true" : undefined}
              style={canvasStyle}
              className={`wb-viewport-canvas mx-auto ${
                useCenteredVisualLayout ? "space-y-2 pb-0" : "space-y-3 pb-3"
              } ${hasVisualZone && !pinnedLabActive ? "max-w-[1200px]" : "max-w-[740px]"}`}
            >
              {useCenteredVisualLayout ? (
                <div
                  data-testid="wb-centered-visual-layout"
                  className="mx-auto flex w-full max-w-[760px] flex-col gap-2.5"
                >
                  {leftBlockNodes.length > 0 ? (
                    <div
                      data-testid="wb-left-zone"
                      className="mx-auto w-full max-w-[760px] space-y-2"
                    >
                      {leftBlockNodes}
                      {p1HookCardNode}
                    </div>
                  ) : null}
                  <div
                    data-testid="wb-right-zone"
                    className="mx-auto w-full max-w-[760px] space-y-2.5"
                  >
                    {rightBlockNodes}
                    {persistentVisualNode}
                  </div>
                </div>
              ) : hasVisualZone && !pinnedLabActive ? (
                <div
                  data-testid="wb-two-col-layout"
                  className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:items-start"
                >
                  <div
                    data-testid="wb-left-zone"
                    className="space-y-3 lg:col-span-5"
                  >
                    {leftBlockNodes}
                    {p1HookCardNode}
                    {quickCheckNode}
                  </div>
                  <div
                    data-testid="wb-right-zone"
                    className="space-y-3 lg:col-span-7"
                  >
                    {rightBlockNodes}
                    {persistentVisualNode}
                  </div>
                </div>
              ) : (
                <div data-testid="wb-single-col-layout" className="space-y-3">
                  {leftBlockNodes}
                  {p1HookCardNode}
                  {lightPinnedRefData ? (
                    <aside
                      data-testid="wb-light-frame-ref-card"
                      className="rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-3.5 space-y-2"
                    >
                      <div className="text-[12px] font-semibold text-[var(--muted-foreground)]">
                        {t("whiteboard.lightFrameRefTitle", {
                          defaultValue: "Core Formula & Key Takeaways",
                        })}
                      </div>
                      {lightPinnedRefData.formulaLatex ? (
                        <div className="group/wb-formula relative rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[14px] text-[var(--foreground)]">
                          <button
                            type="button"
                            data-testid="wb-formula-anatomy-badge"
                            data-wb-interactive="true"
                            data-formula-tex={lightPinnedRefData.formulaLatex}
                            aria-label={t("v130Formula.dissectFormulaAria", {
                              formula: lightPinnedRefData.formulaLatex.slice(0, 60),
                            })}
                            onClick={(e) => {
                              e.stopPropagation();
                              dispatchOpenFormulaAnatomy({
                                latex: lightPinnedRefData.formulaLatex,
                                context: currentFrame.keypoint_zh || kpTitle || "",
                                source: "whiteboard",
                              });
                            }}
                            className="absolute right-1.5 top-1.5 z-10 inline-flex min-h-[24px] items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--primary)] opacity-0 transition-opacity duration-short ease-standard hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] group-hover/wb-formula:opacity-100 group-focus-within/wb-formula:opacity-100 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] max-sm:opacity-100"
                          >
                            <Atom size={12} aria-hidden="true" />
                            <span>{t("v130Formula.wbDissectBadge")}</span>
                          </button>
                          <InlineMathText
                            text={formatLatexForInline(lightPinnedRefData.formulaLatex, true)}
                            inlineDisplayMath
                          />
                        </div>
                      ) : null}
                      {lightPinnedRefData.intuition ? (
                        <p className="m-0 text-[13px] leading-[1.55] text-[var(--foreground-secondary)]">
                          <InlineMathText text={lightPinnedRefData.intuition} inlineDisplayMath />
                        </p>
                      ) : null}
                      {lightPinnedRefData.trap ? (
                        <p className="m-0 rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12.5px] leading-[1.5] text-[var(--warning-foreground)]">
                          <InlineMathText text={lightPinnedRefData.trap} inlineDisplayMath />
                        </p>
                      ) : null}
                      {lightPinnedRefData.summary ? (
                        <p className="m-0 text-[13px] leading-[1.55] text-[var(--foreground-secondary)]">
                          <InlineMathText text={lightPinnedRefData.summary} inlineDisplayMath />
                        </p>
                      ) : null}
                    </aside>
                  ) : null}
                  {rightBlockNodes}
                  {persistentVisualNode}
                  {quickCheckNode}
                </div>
              )}
              {inlineQaNode}
              {isFinalFrame && !internationalMode ? (
                <div className="mt-3" data-testid="wb-final-closure-slot">
                  <LazyLectureQuickCheckOverlay
                    mode="end_card"
                    closureSource={{
                      question: currentFrame.keypoint_zh || kpTitle || kpId,
                      explanation: deck.feynman_intuition_zh || "",
                      knowledge_point_id: kpId,
                      mastery_path_id: pathId,
                      deck_id: deck.deck_id,
                      frame_id: currentFrame.frame_id,
                    }}
                  />
                </div>
              ) : null}
            </div>
            <div className="pointer-events-none sticky bottom-3 z-10 mt-3 flex justify-end pr-1">
              <div className="pointer-events-auto">
                <LazyWhiteboardCanvasControlsPill
                  zoom={viewport.zoom}
                  onResetZoom={resetViewport}
                  onCenter={() => centerOnElement(canvasRef.current)}
                  answersHidden={answersHidden}
                  onToggleAnswersHidden={setAnswersHidden}
                  paperSurface={paperSurface}
                  onPaperSurfaceChange={setPaperSurface}
                  locked={locked}
                  onToggleLocked={setLocked}
                  positioning="inline"
                  draggable
                />
              </div>
            </div>
          </div>

          {pinnedLabActive && pinnedLab?.html ? (
            <aside
              data-testid="wb-pinned-lab-panel"
              data-wb-interactive="true"
              className={`flex min-h-0 flex-col overflow-hidden border-t border-[var(--border)] bg-[var(--card)] ${
                isLightPinnedFrame ? "lg:col-span-8" : "lg:col-span-7"
              } lg:border-l lg:border-t-0`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--background)] px-3 py-1.5">
                <div className="flex min-w-0 items-center gap-2">
                  <span className="truncate text-[13px] font-semibold text-[var(--foreground)]">
                    <InlineMathText
                      text={t("whiteboard.pinnedLabLabel", {
                        defaultValue: "Pinned Interactive Lab",
                      })}
                      inlineDisplayMath
                    />
                  </span>
                  {challengeState ? (
                    <span
                      role="status"
                      data-testid="wb-kit-challenge-badge"
                      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] font-medium ${
                        challengeState.passed
                          ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success)]"
                          : "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning)]"
                      }`}
                    >
                      {challengeState.passed ? (
                        <Check size={12} aria-hidden="true" />
                      ) : null}
                      <span>
                        {challengeState.passed
                          ? t("whiteboard.kitChallengePassed", {
                              defaultValue: "Exploration check passed",
                            })
                          : t("whiteboard.kitChallengeRetry", {
                              defaultValue: "Keep adjusting parameters to verify",
                            })}
                      </span>
                    </span>
                  ) : null}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {svgWikiNotice === "saved" ? (
                    <span
                      role="status"
                      data-testid="wb-wiki-svg-saved-toast"
                      className="inline-flex items-center gap-1 rounded-full border border-[var(--success)] bg-[var(--success-surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--success)]"
                    >
                      <Check size={12} aria-hidden="true" />
                      <span>
                        {t("whiteboard.wikiSvgSaved", {
                          defaultValue: "Saved SVG snapshot to Wiki (no mastery change)",
                        })}
                      </span>
                    </span>
                  ) : svgWikiNotice === "error" ? (
                    <span
                      role="status"
                      data-testid="wb-wiki-svg-error-toast"
                      className="inline-flex items-center rounded-full border border-[var(--warning)] bg-[var(--warning-surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--warning)]"
                    >
                      {t("whiteboard.wikiSvgSaveFailed", {
                        defaultValue: "Could not save SVG to Wiki",
                      })}
                    </span>
                  ) : null}
                  {labCapabilities.includes("export-svg") ? (
                    <button
                      type="button"
                      data-testid="wb-export-svg-wiki-btn"
                      disabled={svgSaving}
                      onClick={handleRequestExportSvg}
                      className="inline-flex min-h-[30px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--accent-foreground)] disabled:opacity-50"
                    >
                      <Download size={13} className="text-[var(--primary)]" aria-hidden="true" />
                      <span>
                        {svgSaving
                          ? t("whiteboard.savingSvgToWiki", { defaultValue: "Saving SVG…" })
                          : t("whiteboard.saveSvgToWiki", { defaultValue: "Save SVG to Wiki" })}
                      </span>
                    </button>
                  ) : null}
                </div>
              </div>
              <div
                data-testid="wb-kit-lab-scroll-wrapper"
                className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-1.5 pb-4"
              >
                <SandboxedKitFrame
                  key={`${kpId}:${pinnedLab.template_id}`}
                  html={enhanceWhiteboardKitHtml(pinnedLab.html)}
                  title={pinnedLab.title || kpTitle || kpId}
                  kitId={pinnedLab.template_id}
                  kitParams={pinnedLab.params}
                  keyframe={activeKeyframe}
                  highlightRefs={activeByrneRefs}
                  exportRequestId={exportRequestId}
                  onReady={({ capabilities }) => setLabCapabilities(capabilities)}
                  onHover={setActiveByrneRefs}
                  onChallenge={(payload) => setChallengeState(payload)}
                  onSvgSnapshot={(reqId, safeSvg) => void handleSvgSnapshot(reqId, safeSvg)}
                  testId="wb-kit-lab-iframe"
                  defaultHeight={520}
                  className="w-full overflow-hidden border-0 bg-[var(--card)]"
                />
              </div>
            </aside>
          ) : null}
        </div>

        <WhiteboardSubtitleBar
          frameId={currentFrame.frame_id}
          narration={currentFrame.narration}
          language={language}
          pausedByInterrupt={interruptPaused}
          pauseSignal={drawerPauseSignal}
          resumeSignal={narrationResumeSignal}
          onPlayingChange={setNarrationPlaying}
          onActiveBlockChange={(blockId) => {
            setActiveNarratedBlockId(
              blockId
                ? blockId.startsWith("wb-block-")
                  ? blockId
                  : `wb-block-${blockId}`
                : null,
            );
          }}
          frameIndex={framePos}
          totalFrames={totalFrames}
          isFinalFrame={isFinalFrame}
          ctaPrimary={ctaPrimary}
          onPrevFrame={() => goToFrame(framePos - 1)}
          onNextFrame={() => goToFrame(framePos + 1)}
          onEnterPractice={onEnterPractice}
        />
      </div>

      {/* Slide-Over Tutor Drawer (Collapsed by default; LIFO Esc via registerOverlay) */}
      {tutorDrawerOpen ? (
        <>
          <div
            data-testid="wb-tutor-drawer-backdrop"
            aria-hidden="true"
            onClick={() => setTutorDrawerOpen(false)}
            className="absolute inset-0 z-20 bg-[var(--overlay)]"
          />
          <aside
            ref={drawerRef}
            data-testid="wb-tutor-drawer"
            aria-label={t("whiteboard.tabAskTutor", { defaultValue: "Ask Tutor" })}
            className="wb-tutor-drawer absolute inset-y-0 right-0 z-30 flex w-[360px] max-w-[92vw] flex-col overflow-hidden border-l border-[var(--border)] bg-[var(--card)] shadow-lg"
          >
            <OverlayDepth.Provider value={drawerDepth}>
              <WhiteboardTutorRail
                pathId={pathId}
                kpId={kpId}
                subjectId={deck.subject_id ?? subjectId}
                currentFrameId={currentFrame.frame_id}
                currentFrameIndex={currentFrame.frame_index}
                frameContextText={frameContextText}
                blockAnchorIds={blockAnchorIds}
                highlights={highlights}
                feynmanIntuitionZh={deck.feynman_intuition_zh}
                suggestedQuestionsZh={deck.suggested_questions_zh}
                language={language}
                workspaceId={workspaceId}
                onJumpToAnchor={jumpToAnchor}
                onHighlightSaved={loadHighlights}
                onAskActivityChange={setInterruptPaused}
                onClose={() => setTutorDrawerOpen(false)}
              />
            </OverlayDepth.Provider>
          </aside>
        </>
      ) : null}
      <FormulaAnatomyHost />
    </div>
  );
}
export default WhiteboardLectureStage;
