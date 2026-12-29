"use client";

import dynamic from "next/dynamic";
import {
  Component,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  HelpCircle,
  Info,
  Loader2,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { plainMathLabel } from "@/lib/session-title";
import { customCheckFrame, lectureHeading, lectureQuestionStem } from "../model/lecture-question";
import type {
  CausalDependencyTreeSpec,
  ContrastPairCardSpec,
  FormulaAnatomyCardSpec,
  FunctionMicroElementSpec,
  KpiComparisonBarSpec,
  MatrixGridTransformSpec,
  VectorForceDiagramSpec,
  WhiteboardBlock,
  WhiteboardLessonFrame,
  WhiteboardQuickCheckSpec,
} from "../transport/whiteboard-api";
import {
  classifyCustomLectureError,
  compileCustomLecture,
  streamCustomLecture,
  type ClosureSeedSpec,
  type CustomLectureErrorKind,
  type CustomLectureLanguage,
  type CustomLecturePaceMode,
  type CustomLectureRequest,
  type CustomLectureResponse,
  type CustomLectureSourceKind,
  type PdfAnchorSpec,
  type VerifiedFactSheet,
} from "../transport/custom-lecture-api";
import {
  WhiteboardPdfReferenceRail,
  type PdfPageExcerptLoader,
  type PdfReferenceJumpTarget,
} from "./WhiteboardPdfReferenceRail";
import type { WhiteboardPaperSurface } from "./WhiteboardCanvasControlsPill";
import "../whiteboard.css";

const LazyCustomCanvasControlsPill = dynamic(
  () =>
    import("./WhiteboardCanvasControlsPill").then(
      (m) => m.WhiteboardCanvasControlsPill,
    ),
  { ssr: false },
);

interface CustomChartErrorBoundaryProps {
  fallbackMessage: string;
  children: ReactNode;
}

class CustomChartErrorBoundary extends Component<
  CustomChartErrorBoundaryProps,
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="status"
          className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-4 text-xs text-[var(--muted-foreground)]"
        >
          {this.props.fallbackMessage}
        </div>
      );
    }
    return this.props.children;
  }
}

function CustomChartSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="h-[168px] rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="mb-3 h-4 w-1/3 rounded bg-[var(--secondary)]" />
      <div className="h-[104px] rounded-[var(--dt-radius-md)] bg-[var(--secondary)]" />
    </div>
  );
}

const LazyFormulaAnatomyCard = dynamic(
  () => import("../charts/FormulaAnatomyCard").then((m) => m.FormulaAnatomyCard),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);
const LazyKpiComparisonBar = dynamic(
  () => import("../charts/KpiComparisonBar").then((m) => m.KpiComparisonBar),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);
const LazyCausalDependencyTree = dynamic(
  () => import("../charts/CausalDependencyTree").then((m) => m.CausalDependencyTree),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);
const LazyFunctionMicroElement = dynamic(
  () => import("../charts/FunctionMicroElement").then((m) => m.FunctionMicroElement),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);
const LazyVectorForceDiagram = dynamic(
  () => import("../charts/VectorForceDiagram").then((m) => m.VectorForceDiagram),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);
const LazyMatrixGridTransform = dynamic(
  () => import("../charts/MatrixGridTransform").then((m) => m.MatrixGridTransform),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);
const LazyContrastPairCard = dynamic(
  () => import("../charts/ContrastPairCard").then((m) => m.ContrastPairCard),
  { ssr: false, loading: () => <CustomChartSkeleton /> },
);

export interface CustomLectureSubtitleSlotContext {
  frame: WhiteboardLessonFrame;
  frameIndex: number;
  totalFrames: number;
  language: CustomLectureLanguage;
  paceMode: CustomLecturePaceMode;
  onPrevFrame: () => void;
  onNextFrame: () => void;
}

export interface CustomLectureClosureSlotContext {
  lecture: CustomLectureResponse;
  closureSeed: ClosureSeedSpec;
  verifiedFacts: VerifiedFactSheet;
  language: CustomLectureLanguage;
}

export interface CustomLectureVerificationSlotContext {
  verifiedFacts: VerifiedFactSheet;
  language: CustomLectureLanguage;
}

export interface CustomLectureHostModalProps {
  open: boolean;
  onClose: () => void;
  request: CustomLectureRequest | null;
  initialLecture?: CustomLectureResponse | null;
  language?: CustomLectureLanguage;
  workspaceId?: string;
  pdfRailSide?: "right" | "left";
  useStreaming?: boolean;
  compileLectureFn?: typeof compileCustomLecture;
  streamLectureFn?: typeof streamCustomLecture;
  loadPageExcerpt?: PdfPageExcerptLoader;
  onOpenInReader?: (target: PdfReferenceJumpTarget) => void;
  onLectureReady?: (lecture: CustomLectureResponse) => void;
  renderSubtitleBar?: (ctx: CustomLectureSubtitleSlotContext) => ReactNode;
  renderClosureFooter?: (ctx: CustomLectureClosureSlotContext) => ReactNode;
  renderVerificationBadge?: (ctx: CustomLectureVerificationSlotContext) => ReactNode;
}

type ModalStatus =
  | "idle"
  | "loading_initial"
  | "regenerating"
  | "ready"
  | "error_empty"
  | "error_preserved";

interface TopBannerNotice {
  tone: "error" | "warning" | "info";
  message: string;
  canRetry: boolean;
  retryPace?: CustomLecturePaceMode;
}

const PACE_OPTIONS: readonly CustomLecturePaceMode[] = [
  "fast_45s",
  "standard",
  "socratic",
];

const INLINE_BOLD_MATH_RE =
  /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\n])+?(?<!\s)\$|\*\*(?:(?!\*\*).)+?\*\*)/g;

function renderFormattedLine(line: string): ReactNode {
  const parts = line.split(INLINE_BOLD_MATH_RE);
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

type ParsedMdBlock =
  | { kind: "heading"; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "ol"; items: string[] }
  | { kind: "quote"; lines: string[] }
  | { kind: "table"; headers: string[]; rows: string[][] }
  | { kind: "math_block"; tex: string }
  | { kind: "paragraph"; lines: string[] };

const MD_TABLE_SEP_RE = /^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?$/;

function splitMdTableRow(line: string): string[] {
  const stripped = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return stripped.split("|").map((cell) => cell.trim());
}

function boardDisplayClose(line: string): string | null {
  if (line.startsWith("$$")) return "$$";
  if (line.startsWith("\\[")) return "\\]";
  return null;
}

function parseBoardMarkdownBlocks(markdown: string): ParsedMdBlock[] {
  const rawLines = (markdown || "").replace(/\r\n/g, "\n").split("\n");
  const blocks: ParsedMdBlock[] = [];
  let idx = 0;

  while (idx < rawLines.length) {
    const trimmed = rawLines[idx].trim();
    if (!trimmed) {
      idx += 1;
      continue;
    }
    // Group the entire equation before parsing line-level Markdown. Keep
    // trailing text after a closing delimiter, including another expression.
    const close = boardDisplayClose(trimmed);
    if (close) {
      const lines: string[] = [];
      let rest = trimmed.slice(2);
      while (true) {
        const end = rest.indexOf(close);
        if (end >= 0) {
          lines.push(rest.slice(0, end));
          const suffix = rest.slice(end + close.length).trim();
          if (suffix) rawLines[idx] = suffix;
          else idx += 1;
          break;
        }
        lines.push(rest);
        idx += 1;
        if (idx >= rawLines.length) break;
        rest = rawLines[idx].trim();
      }
      const tex = lines.join("\n").trim();
      if (tex) blocks.push({ kind: "math_block", tex });
      continue;
    }
    if (/^#{1,4}\s+/.test(trimmed)) {
      blocks.push({ kind: "heading", text: trimmed.replace(/^#{1,4}\s+/, "") });
      idx += 1;
      continue;
    }
    if (/^[-*+]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (idx < rawLines.length && /^[-*+]\s+/.test(rawLines[idx].trim())) {
        items.push(rawLines[idx].trim().replace(/^[-*+]\s+/, ""));
        idx += 1;
      }
      blocks.push({ kind: "ul", items });
      continue;
    }
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (idx < rawLines.length && /^\d+\.\s+/.test(rawLines[idx].trim())) {
        items.push(rawLines[idx].trim().replace(/^\d+\.\s+/, ""));
        idx += 1;
      }
      blocks.push({ kind: "ol", items });
      continue;
    }
    if (trimmed.startsWith(">")) {
      const qLines: string[] = [];
      while (idx < rawLines.length && rawLines[idx].trim().startsWith(">")) {
        qLines.push(rawLines[idx].trim().replace(/^>\s*/, ""));
        idx += 1;
      }
      blocks.push({ kind: "quote", lines: qLines });
      continue;
    }
    if (
      trimmed.includes("|") &&
      idx + 1 < rawLines.length &&
      MD_TABLE_SEP_RE.test(rawLines[idx + 1].trim())
    ) {
      const headers = splitMdTableRow(trimmed);
      idx += 2;
      const rows: string[][] = [];
      while (idx < rawLines.length) {
        const rowLine = rawLines[idx].trim();
        if (!rowLine || !rowLine.includes("|")) break;
        rows.push(splitMdTableRow(rowLine));
        idx += 1;
      }
      blocks.push({ kind: "table", headers, rows });
      continue;
    }
    const pLines: string[] = [];
    while (idx < rawLines.length) {
      const line = rawLines[idx].trim();
      if (
        !line ||
        boardDisplayClose(line) ||
        /^#{1,4}\s+/.test(line) ||
        /^[-*+]\s+/.test(line) ||
        /^\d+\.\s+/.test(line) ||
        line.startsWith(">") ||
        (line.includes("|") &&
          idx + 1 < rawLines.length &&
          MD_TABLE_SEP_RE.test(rawLines[idx + 1].trim()))
      ) {
        break;
      }
      pLines.push(line);
      idx += 1;
    }
    if (pLines.length > 0) {
      blocks.push({ kind: "paragraph", lines: pLines });
    }
  }

  return blocks;
}

function BoardMarkdownView({ markdown }: { markdown: string }) {
  const blocks = useMemo(() => parseBoardMarkdownBlocks(markdown), [markdown]);
  return (
    <div className="space-y-2 text-sm leading-6 text-[var(--foreground)]">
      {blocks.map((block, bIdx) => {
        if (block.kind === "math_block") {
          return (
            <div key={bIdx} className="overflow-x-auto py-1">
              <InlineMathText text={`$$${block.tex}$$`} />
            </div>
          );
        }
        if (block.kind === "heading") {
          return (
            <h3
              key={bIdx}
              className="m-0 text-sm font-semibold text-[var(--foreground)]"
            >
              {renderFormattedLine(block.text)}
            </h3>
          );
        }
        if (block.kind === "ul") {
          return (
            <ul key={bIdx} className="m-0 list-disc space-y-1 pl-5">
              {block.items.map((item, lIdx) => (
                <li key={lIdx}>{renderFormattedLine(item)}</li>
              ))}
            </ul>
          );
        }
        if (block.kind === "ol") {
          return (
            <ol key={bIdx} className="m-0 list-decimal space-y-1 pl-5">
              {block.items.map((item, lIdx) => (
                <li key={lIdx}>{renderFormattedLine(item)}</li>
              ))}
            </ol>
          );
        }
        if (block.kind === "quote") {
          return (
            <blockquote
              key={bIdx}
              className="m-0 rounded-[var(--dt-radius-md)] border-l-2 border-[var(--primary)] bg-[var(--secondary)] px-3 py-2 text-xs leading-5 text-[var(--foreground)]"
            >
              {block.lines.map((l, lIdx) => (
                <div key={lIdx}>{renderFormattedLine(l)}</div>
              ))}
            </blockquote>
          );
        }
        if (block.kind === "table") {
          return (
            <div
              key={bIdx}
              className="overflow-x-auto rounded-[var(--dt-radius-md)] border border-[var(--border)]"
            >
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--secondary)]">
                    {block.headers.map((head, hIdx) => (
                      <th
                        key={hIdx}
                        className="px-2.5 py-1.5 font-semibold text-[var(--foreground)]"
                      >
                        {renderFormattedLine(head)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {block.rows.map((row, rIdx) => (
                    <tr
                      key={rIdx}
                      className="border-b border-[var(--border)] last:border-b-0"
                    >
                      {block.headers.map((_, cIdx) => (
                        <td
                          key={cIdx}
                          className="px-2.5 py-1.5 text-[var(--foreground)]"
                        >
                          {renderFormattedLine(row[cIdx] ?? "")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        return (
          <p key={bIdx} className="m-0">
            {block.lines.map((l, lIdx) => (
              <span key={lIdx}>
                {lIdx > 0 ? <br /> : null}
                {renderFormattedLine(l)}
              </span>
            ))}
          </p>
        );
      })}
    </div>
  );
}

function renderCustomMicroChart(
  block: Extract<WhiteboardBlock, { kind: "micro_chart" }>,
) {
  const spec = block.normalized_spec;
  const kind = spec?.kind || block.chart_type;
  const anchorId = `custom-chart-${block.id}`;
  switch (kind) {
    case "formula_anatomy_card":
      return (
        <LazyFormulaAnatomyCard
          spec={spec as FormulaAnatomyCardSpec}
          titleOverride={block.title_zh}
          anchorId={anchorId}
          isPulsed={false}
        />
      );
    case "kpi_comparison_bar":
      return (
        <LazyKpiComparisonBar
          spec={spec as KpiComparisonBarSpec}
          titleOverride={block.title_zh}
          subtitleOverride={block.subtitle_zh}
          anchorId={anchorId}
          isPulsed={false}
        />
      );
    case "causal_dependency_tree":
      return (
        <LazyCausalDependencyTree
          spec={spec as CausalDependencyTreeSpec}
          titleOverride={block.title_zh}
          subtitleOverride={block.subtitle_zh}
          anchorId={anchorId}
          isPulsed={false}
        />
      );
    case "function_micro_element":
      return (
        <LazyFunctionMicroElement
          spec={spec as FunctionMicroElementSpec}
          titleOverride={block.title_zh}
          anchorId={anchorId}
          isPulsed={false}
        />
      );
    case "vector_force_diagram":
      return (
        <LazyVectorForceDiagram
          spec={spec as VectorForceDiagramSpec}
          titleOverride={block.title_zh}
          anchorId={anchorId}
          isPulsed={false}
        />
      );
    case "matrix_grid_transform":
      return (
        <LazyMatrixGridTransform
          spec={spec as MatrixGridTransformSpec}
          titleOverride={block.title_zh}
          anchorId={anchorId}
          isPulsed={false}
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
              right: {
                heading: block.subtitle_zh || "",
                tone: "focal",
                bullets: [],
              },
            };
      return (
        <LazyContrastPairCard
          spec={safeSpec}
          titleOverride={block.title_zh}
          anchorId={anchorId}
          isPulsed={false}
        />
      );
    }
  }
}

function formatVerifiedExpressionMath(raw: string): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "";
  if (
    trimmed.includes("$") ||
    trimmed.includes("\\(") ||
    trimmed.includes("\\[")
  ) {
    return trimmed;
  }
  // Standalone bare environment (`\begin{aligned}...\end{aligned}`) is promoted natively by InlineMathText.
  if (/^\\begin\s*\{[A-Za-z*]+\}[\s\S]*\\end\s*\{[A-Za-z*]+\}$/.test(trimmed)) {
    return trimmed;
  }
  // Expressions containing embedded matrix environments (`A = \left[\begin{matrix}...\end{matrix}\right]`)
  // MUST be wrapped as one math span so `\left[` / `\right]` stay inside KaTeX.
  return trimmed.includes("\n") ? `$$${trimmed}$$` : `$${trimmed}$`;
}

function DefaultVerificationBadge({
  verifiedFacts,
  language,
}: {
  verifiedFacts: VerifiedFactSheet;
  language: CustomLectureLanguage;
}) {
  const { t } = useTranslation();
  const isEn = language === "en";
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();

  if (!verifiedFacts.sympy_verified) {
    const label =
      verifiedFacts.verification_mode === "conceptual"
        ? t("whiteboard.customLecture.badgeConceptual", {
            defaultValue: isEn ? "Conceptual Walkthrough" : "概念推导",
          })
        : t("whiteboard.customLecture.badgeUnverified", {
            defaultValue: isEn ? "Symbolic Check Unverified" : "未触发符号验算",
          });
    return (
      <span
        data-testid="custom-lecture-verification-badge"
        data-verified="false"
        className="inline-flex min-h-7 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]"
      >
        <Info size={13} aria-hidden="true" />
        <span>{label}</span>
      </span>
    );
  }

  const label = t("whiteboard.customLecture.badgeSympyVerified", {
    defaultValue: isEn ? "SymPy Verified" : "SymPy 已验算",
  });

  return (
    <div className="relative">
      <button
        type="button"
        data-testid="custom-lecture-verification-badge"
        data-verified="true"
        aria-expanded={expanded}
        aria-controls={detailsId}
        onClick={() => setExpanded((prev) => !prev)}
        className="inline-flex min-h-7 items-center gap-1.5 rounded-full border border-success/35 bg-success-surface px-2.5 py-0.5 text-xs font-medium text-success-foreground transition-colors duration-150 motion-reduce:transition-none hover:border-success/55 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
      >
        <CheckCircle2
          size={13}
          className="shrink-0 text-[var(--success)]"
          aria-hidden="true"
        />
        <span>{label}</span>
        <ChevronDown
          size={12}
          aria-hidden="true"
          className={`shrink-0 transition-transform duration-150 motion-reduce:transition-none ${
            expanded ? "rotate-180" : ""
          }`}
        />
      </button>
      {expanded ? (
        <div
          id={detailsId}
          data-testid="custom-lecture-verification-details"
          className="absolute left-0 top-full z-20 mt-1.5 w-[min(24rem,82vw)] space-y-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3 text-xs text-[var(--foreground)] shadow-lg"
        >
          {verifiedFacts.verification_summary ? (
            <p className="m-0 leading-5 text-[var(--foreground)]">
              <InlineMathText text={verifiedFacts.verification_summary} />
            </p>
          ) : null}
          {verifiedFacts.expressions.length > 0 ? (
            <div className="space-y-1 border-t border-[var(--border)] pt-1.5">
              {verifiedFacts.expressions.map((expr, idx) => (
                <div key={idx} className="wb-mono-num text-xs text-[var(--muted-foreground)]">
                  <InlineMathText text={formatVerifiedExpressionMath(expr)} inlineDisplayMath />
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function normalizeQuickCheckAnswer(raw: string): string {
  let s = (raw || "")
    .trim()
    .toLowerCase()
    .replace(/\\(?:d|t)?frac\s*\{(-?\d+)\}\s*\{(\d+)\}/g, "$1/$2")
    .replace(/^\$+|\$+$/g, "")
    .replace(/√\s*\(/g, "sqrt(")
    .replace(/√\s*(\d+(?:\.\d+)?|[a-z])/g, "sqrt($1)")
    .replace(/，/g, ",")
    .replace(/；/g, ",")
    .replace(/＝/g, "=")
    .replace(/－|−|–|—/g, "-")
    .replace(/×|·/g, "*")
    .replace(/²/g, "^2")
    .replace(/³/g, "^3")
    .replace(/⁴/g, "^4")
    .replace(/\*\*/g, "^")
    .replace(/\s+/g, "");
  // Normalize implicit multiplication (3*x -> 3x, 3*(x -> 3(x)
  s = s.replace(/(\d)\*([a-z(])/g, "$1$2").replace(/([a-z)])\*\(/g, "$1(");
  // Strip common LHS assignment prefixes like f'(x)=, a=, i=, r=, x=, mu=, ph=
  s = s.replace(/^(?:f'\([a-z]\)|f\([a-z]\)|y|a|i|r_?外|r_?ext|r|u|x|μ|mu|ph)=/i, "");
  // Strip trailing physical units ONLY when preceded by a digit or closing paren
  // so bare algebraic/conceptual answers like "a", "n", or "sin" are never corrupted.
  s = s.replace(/(?<=[\d)])(?:m\/s\^?2|mol\/l|mol|ohm|ω|n|a|v|w)$/i, "");
  return s;
}

function isQuickCheckMatch(rawInput: string, spec: WhiteboardQuickCheckSpec, open: boolean): boolean {
  const cleanedRaw = rawInput.trim().toLowerCase();
  const normalized = normalizeQuickCheckAnswer(rawInput);
  if (!normalized) return false;

  const accepted = [
    spec.expected_answer_canonical,
    ...(spec.accepted_variants ?? []),
  ]
    .map((item) => normalizeQuickCheckAnswer(item))
    .filter(Boolean);

  if (open) {
    // Older decks also used empty variants for a single option or a numeric key.
    // Do not grade a reflection by its keywords or by copying the rubric.
    const key = accepted[0] ?? "";
    return (
      !spec.must_include_any?.length &&
      /^(?:[a-z]|[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:\/[1-9]\d*)?)$/.test(key) &&
      key === normalized
    );
  }
  if (accepted.includes(normalized)) return true;

  // Order-insensitive match for comma-separated multi-root answers (e.g. "3, -1/2" vs "-1/2, 3")
  if (normalized.includes(",")) {
    const inputSorted = normalized
      .split(",")
      .map((part) => normalizeQuickCheckAnswer(part))
      .filter(Boolean)
      .sort()
      .join(",");
    for (const acc of accepted) {
      if (!acc.includes(",")) continue;
      const accSorted = acc
        .split(",")
        .map((part) => normalizeQuickCheckAnswer(part))
        .filter(Boolean)
        .sort()
        .join(",");
      if (inputSorted && inputSorted === accSorted) return true;
    }
  }

  // Conceptual reflection keyword groups (`must_include_any`)
  if (Array.isArray(spec.must_include_any) && spec.must_include_any.length > 0) {
    const allGroupsMatched = spec.must_include_any.every((group) =>
      group.some((kw) => cleanedRaw.includes(kw.toLowerCase())),
    );
    if (allGroupsMatched) return true;
  }

  return false;
}

function InlineQuickCheckCard({
  spec,
  language,
  reviewed,
  onReview,
}: {
  spec: WhiteboardQuickCheckSpec;
  language: CustomLectureLanguage;
  reviewed: boolean;
  onReview: (review: boolean) => void;
}) {
  const { t } = useTranslation();
  const isEn = language === "en";
  const [answer, setAnswer] = useState("");
  const [verdict, setVerdict] = useState<"idle" | "correct" | "nudge" | "compare">("idle");

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!answer.trim()) return;
    const open = !spec.sympy_expr?.trim() && !spec.accepted_variants?.some((v) => v.trim());
    const correct = isQuickCheckMatch(answer, spec, open);
    setVerdict(correct ? "correct" : open ? "compare" : "nudge");
    onReview(correct);
  };

  return (
    <div
      data-testid="custom-lecture-quick-check"
      className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3.5"
    >
      <div className="flex items-start gap-2 text-xs font-medium text-[var(--foreground)]">
        <HelpCircle
          size={15}
          className="mt-0.5 shrink-0 text-[var(--primary)]"
          aria-hidden="true"
        />
        <span>
          <InlineMathText text={spec.question_zh} />
        </span>
      </div>
      <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2">
        <input
          type="text"
          value={answer}
          onChange={(e) => {
            setAnswer(e.target.value);
            if (verdict !== "idle") setVerdict("idle");
            if (reviewed) onReview(false);
          }}
          placeholder={t("whiteboard.customLecture.quickCheckPlaceholder", {
            defaultValue: isEn ? "Type your quick answer..." : "输入你的 10 秒快检答案…",
          })}
          aria-label={t("whiteboard.customLecture.quickCheckInputAria", {
            defaultValue: isEn ? "Quick check answer" : "快检答案输入",
          })}
          className="min-h-8 min-w-[180px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        />
        <button
          type="submit"
          className="inline-flex min-h-8 items-center rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] transition-opacity duration-150 motion-reduce:transition-none hover:opacity-90"
        >
          {t("whiteboard.customLecture.quickCheckSubmit", {
            defaultValue: isEn ? "Check" : "提交核对",
          })}
        </button>
      </form>
      {verdict === "compare" ? (
        <div role="status" className="space-y-1 text-sm leading-relaxed text-[var(--foreground)]">
          {t("whiteboard.customLecture.compareWork")}
          {!reviewed && spec.gentle_nudge_zh?.trim() ? (
            <p className="m-0 text-[var(--muted-foreground)]">
              <InlineMathText text={spec.gentle_nudge_zh} />
            </p>
          ) : null}
        </div>
      ) : null}
      <button
        type="button"
        data-testid="custom-check-review"
        aria-expanded={reviewed}
        onClick={() => onReview(!reviewed)}
        className="min-h-8 rounded-md text-xs font-medium text-[var(--primary)] hover:underline"
      >
        {reviewed ? t("whiteboard.customLecture.hideWork") : t("whiteboard.customLecture.showWork")}
      </button>
      {verdict === "correct" && reviewed ? (
        <p className="m-0 rounded-[var(--dt-radius-md)] bg-success-surface px-2.5 py-1.5 text-xs text-success-foreground">
          <InlineMathText
            text={
              spec.praise_zh ||
              t("whiteboard.customLecture.quickCheckCorrect", {
                defaultValue: isEn ? "Correct!" : "回答正确，思路很稳！",
              })
            }
          />
        </p>
      ) : null}
      {reviewed ? (
        <section
          data-wb-answer=""
          data-local-reveal="true"
          className="wb-answer-layer space-y-3 border-t border-[var(--border)] pt-3 text-sm"
        >
          <div className="flex flex-wrap items-center gap-2 font-medium">
            {t("whiteboard.customLecture.referenceAnswer")}
            <InlineMathText text={spec.expected_answer_canonical} />
          </div>
          {spec.solution_markdown && spec.solution_markdown !== spec.expected_answer_canonical ? (
            <BoardMarkdownView markdown={spec.solution_markdown} />
          ) : null}
        </section>
      ) : null}
      {verdict === "nudge" && !reviewed ? (
        <p className="m-0 rounded-[var(--dt-radius-md)] bg-warning-surface px-2.5 py-1.5 text-xs text-warning-foreground">
          <InlineMathText
            text={
              spec.gentle_nudge_zh ||
              t("whiteboard.customLecture.quickCheckNudge", {
                defaultValue: isEn
                  ? "Check the key relation on the board and try once more."
                  : "结合板书核心式再核对一下关键符号与数值。",
              })
            }
          />
        </p>
      ) : null}
    </div>
  );
}

export function CustomLectureHostModal({
  open,
  onClose,
  request,
  initialLecture = null,
  language,
  workspaceId,
  pdfRailSide = "right",
  useStreaming = true,
  compileLectureFn = compileCustomLecture,
  streamLectureFn = streamCustomLecture,
  loadPageExcerpt,
  onOpenInReader,
  onLectureReady,
  renderSubtitleBar,
  renderClosureFooter,
  renderVerificationBadge,
}: CustomLectureHostModalProps) {
  const { t } = useTranslation();
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const reqSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const pressedOutsideRef = useRef(false);

  const effectiveLanguage: CustomLectureLanguage =
    language ??
    initialLecture?.custom_meta.language ??
    request?.language ??
    "zh";
  const isEn = effectiveLanguage === "en";

  const [committedLecture, setCommittedLecture] =
    useState<CustomLectureResponse | null>(initialLecture);
  const [streamingFrames, setStreamingFrames] = useState<WhiteboardLessonFrame[]>(
    [],
  );
  const [verifiedFactsPreview, setVerifiedFactsPreview] =
    useState<VerifiedFactSheet | null>(
      initialLecture?.custom_meta.verified_facts ?? null,
    );
  const [status, setStatus] = useState<ModalStatus>(
    initialLecture ? "ready" : "idle",
  );
  const formatDegradedReason = useCallback(
    (reason?: string | null): string => {
      if (reason === "no_llm_configured") {
        return t("whiteboard.customLecture.degradedNoKey", {
          defaultValue: isEn
            ? "No cloud model configured; showing the verified local lecture board."
            : "当前未配置云端模型，已基于核验事实生成本地精讲板书。",
        });
      }
      if (reason === "rate_limited_429") {
        return t("whiteboard.customLecture.degraded429", {
          defaultValue: isEn
            ? "Cloud quota busy; switched smoothly to verified local lecture board."
            : "云端模型暂时限流，已保留验算事实并无缝切换为本地精讲板书。",
        });
      }
      if (reason === "llm_timeout") {
        return t("whiteboard.customLecture.degradedTimeout", {
          defaultValue: isEn
            ? "Cloud model timed out; displaying verified local lecture board."
            : "云端生成超时，已保留验算事实并展示本地精讲板书。",
        });
      }
      return t("whiteboard.customLecture.degradedGeneric", {
        defaultValue: isEn
          ? "Switched smoothly to verified local lecture board."
          : "已无缝切换为保留核验事实的本地精讲板书。",
      });
    },
    [isEn, t],
  );

  const [topNotice, setTopNotice] = useState<TopBannerNotice | null>(() =>
    initialLecture?.custom_meta.degraded
      ? {
          tone: "info",
          message: formatDegradedReason(initialLecture.custom_meta.degraded_reason),
          canRetry: true,
        }
      : null,
  );
  const [activePace, setActivePace] = useState<CustomLecturePaceMode>(
    initialLecture?.custom_meta.pace_mode ?? request?.pace_mode ?? "standard",
  );
  const [activeFrameIdx, setActiveFrameIdx] = useState(0);
  const [pdfRailOpen, setPdfRailOpen] = useState<boolean>(
    Boolean(
      initialLecture?.custom_meta.pdf_anchor ?? request?.pdf_context?.material_id ?? request?.pdf_context?.excerpt_text,
    ),
  );
  const [customPaperSurface, setCustomPaperSurface] =
    useState<WhiteboardPaperSurface>("warm-parchment");
  const [customAnswersHidden, setCustomAnswersHidden] = useState(false);
  const [reviewedCheck, setReviewedCheck] = useState<WhiteboardQuickCheckSpec | null>(null);
  const displayFrames = useMemo(
    () => (committedLecture?.frames ?? streamingFrames).map((frame) => customCheckFrame(frame, isEn)),
    [committedLecture, streamingFrames, isEn],
  );
  useEffect(() => { setReviewedCheck(null); }, [activeFrameIdx, open]);

  // Sync external initialLecture updates without wiping user state needlessly
  const prevInitialIdRef = useRef<string | null>(initialLecture?.deck_id ?? null);
  useEffect(() => {
    const nextId = initialLecture?.deck_id ?? null;
    if (!initialLecture) {
      prevInitialIdRef.current = null;
      return;
    }
    if (nextId !== prevInitialIdRef.current) {
      prevInitialIdRef.current = nextId;
      reqSeqRef.current += 1;
      abortRef.current?.abort();
      committedRef.current = initialLecture;
      streamingFramesRef.current = [];
      streamingPaceRef.current = null;
      setCommittedLecture(initialLecture);
      setStreamingFrames([]);
      setVerifiedFactsPreview(initialLecture.custom_meta.verified_facts);
      setActivePace(initialLecture.custom_meta.pace_mode);
      setActiveFrameIdx(0);
      setStatus("ready");
      setTopNotice(
        initialLecture.custom_meta.degraded
          ? {
              tone: "info",
              message: formatDegradedReason(initialLecture.custom_meta.degraded_reason),
              canRetry: true,
              retryPace: initialLecture.custom_meta.pace_mode,
            }
          : null,
      );
      setPdfRailOpen(Boolean(initialLecture.custom_meta.pdf_anchor));
    }
  }, [formatDegradedReason, initialLecture]);

  const formatErrorMessage = useCallback(
    (kind: CustomLectureErrorKind, hasPreservedCanvas: boolean): string => {
      if (hasPreservedCanvas) {
        if (kind === "rate_limited_429") {
          return t("whiteboard.customLecture.errorPreserved429", {
            defaultValue: isEn
              ? "Rate limit reached (429). Your current lecture canvas is safely preserved — please retry shortly."
              : "当前请求过于频繁，已为你完整保留屏幕上的白板讲题内容，请稍后再试。",
          });
        }
        if (kind === "timeout") {
          return t("whiteboard.customLecture.errorPreservedTimeout", {
            defaultValue: isEn
              ? "Regeneration timed out. Your previous lecture canvas remains intact."
              : "重新生成超时，已为你完整保留上一份白板讲题内容。",
          });
        }
        return t("whiteboard.customLecture.errorPreservedNetwork", {
          defaultValue: isEn
            ? "Network request failed. Your rendered lecture canvas has been preserved."
            : "网络请求失败，已为你完整保留当前已渲染的白板讲题画布。",
        });
      }
      if (kind === "rate_limited_429") {
        return t("whiteboard.customLecture.errorEmpty429", {
          defaultValue: isEn
            ? "Service is currently busy. Please wait a moment and retry."
            : "当前请求人数较多，请稍后再试。",
        });
      }
      if (kind === "timeout") {
        return t("whiteboard.customLecture.errorEmptyTimeout", {
          defaultValue: isEn
            ? "Lecture compilation timed out. Please retry."
            : "白板讲题编译超时，请点击重试。",
        });
      }
      return t("whiteboard.customLecture.errorEmptyNetwork", {
        defaultValue: isEn
          ? "Could not reach the lecture compiler. Please check your connection and retry."
          : "暂时无法连接讲题编译服务，请检查网络后重试。",
      });
    },
    [isEn, t],
  );

  const committedRef = useRef<CustomLectureResponse | null>(committedLecture);
  committedRef.current = committedLecture;
  const streamingFramesRef = useRef<WhiteboardLessonFrame[]>(streamingFrames);
  streamingFramesRef.current = streamingFrames;
  const streamingPaceRef = useRef<CustomLecturePaceMode | null>(null);

  const runCompile = useCallback(
    async (
      targetPace: CustomLecturePaceMode,
      opts?: { preserveExisting?: boolean },
    ) => {
      if (!request) return;
      const hasRenderedCanvas = Boolean(
        committedRef.current || streamingFramesRef.current.length > 0,
      );
      const preserve = opts?.preserveExisting ?? hasRenderedCanvas;
      const seq = ++reqSeqRef.current;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setActivePace(targetPace);
      setTopNotice(null);
      const keepExistingCanvas = Boolean(preserve && hasRenderedCanvas);
      setStatus(keepExistingCanvas ? "regenerating" : "loading_initial");
      if (!keepExistingCanvas) {
        committedRef.current = null;
        streamingFramesRef.current = [];
        streamingPaceRef.current = null;
        setCommittedLecture(null);
        setVerifiedFactsPreview(null);
        setActiveFrameIdx(0);
        setStreamingFrames([]);
      }

      const payload: CustomLectureRequest = {
        ...request,
        pace_mode: targetPace,
        language: effectiveLanguage,
      };
      const attemptFrames: WhiteboardLessonFrame[] = [];

      try {
        let result: CustomLectureResponse | null = null;
        if (useStreaming) {
          result = await streamLectureFn(payload, {
            signal: controller.signal,
            workspaceId,
            onVerifiedFacts: (facts) => {
              if (reqSeqRef.current !== seq) return;
              setVerifiedFactsPreview(facts);
            },
            onDegraded: (ev) => {
              if (reqSeqRef.current !== seq) return;
              setTopNotice({
                tone: "info",
                message: ev.message || formatDegradedReason(ev.reason),
                canRetry: true,
                retryPace: targetPace,
              });
            },
            onFrameReady: (ev) => {
              if (reqSeqRef.current !== seq) return;
              // During initial load or recovery from a partial stream (no committed lecture yet),
              // stream frames live for fast TTFF. On the first fresh frame of a new attempt,
              // replace any stale partial frames from an earlier failed attempt instead of merging.
              // During regeneration with a committed lecture, keep the previous committed canvas
              // untouched until the new lecture completes!
              if (!committedRef.current) {
                const isFirstForAttempt = attemptFrames.length === 0;
                const existingIdx = attemptFrames.findIndex(
                  (f) => f.frame_index === ev.frame.frame_index,
                );
                if (existingIdx >= 0) {
                  attemptFrames[existingIdx] = ev.frame;
                } else {
                  attemptFrames.push(ev.frame);
                  attemptFrames.sort((a, b) => a.frame_index - b.frame_index);
                }
                const nextSnapshot = [...attemptFrames];
                streamingFramesRef.current = nextSnapshot;
                setStreamingFrames(nextSnapshot);
                if (isFirstForAttempt) {
                  streamingPaceRef.current = targetPace;
                  setActiveFrameIdx(0);
                }
              }
            },
          });
        } else {
          result = await compileLectureFn(payload, {
            signal: controller.signal,
            workspaceId,
          });
        }

        if (reqSeqRef.current !== seq || controller.signal.aborted) return;
        if (!result || !Array.isArray(result.frames) || result.frames.length === 0) {
          throw new Error("Empty lecture response");
        }

        committedRef.current = result;
        streamingFramesRef.current = [];
        streamingPaceRef.current = null;
        setCommittedLecture(result);
        setStreamingFrames([]);
        setVerifiedFactsPreview(result.custom_meta.verified_facts);
        setActivePace(result.custom_meta.pace_mode);
        setActiveFrameIdx(0);
        setStatus("ready");
        if (!keepExistingCanvas && result.custom_meta.pdf_anchor) {
          setPdfRailOpen(true);
        }
        if (result.custom_meta.degraded) {
          setTopNotice({
            tone: "info",
            message: formatDegradedReason(result.custom_meta.degraded_reason),
            canRetry: true,
            retryPace: targetPace,
          });
        } else {
          setTopNotice(null);
        }
        onLectureReady?.(result);
      } catch (err) {
        if (reqSeqRef.current !== seq || controller.signal.aborted) return;
        const { kind } = classifyCustomLectureError(err);
        const existing = committedRef.current;
        const hasPartialStream = streamingFramesRef.current.length > 0;
        if (existing || hasPartialStream) {
          // CANVAS-GUARD INVARIANT: NEVER clear rendered frames or activeFrameIdx on error!
          if (existing) {
            setActivePace(existing.custom_meta.pace_mode);
          } else if (streamingPaceRef.current) {
            setActivePace(streamingPaceRef.current);
          }
          setStatus("error_preserved");
          setTopNotice({
            tone: kind === "rate_limited_429" ? "warning" : "error",
            message: formatErrorMessage(kind, true),
            canRetry: true,
            retryPace: targetPace,
          });
        } else {
          setStatus("error_empty");
          setTopNotice({
            tone: "error",
            message: formatErrorMessage(kind, false),
            canRetry: true,
            retryPace: targetPace,
          });
        }
      }
    },
    [
      compileLectureFn,
      effectiveLanguage,
      formatDegradedReason,
      formatErrorMessage,
      onLectureReady,
      request,
      streamLectureFn,
      useStreaming,
      workspaceId,
    ],
  );

  // Trigger initial compile when modal opens without a preloaded lecture
  const requestSignature = useMemo(() => {
    if (!request) return "";
    return JSON.stringify([
      request.source_kind,
      request.question_text ?? "",
      request.image_description ?? "",
      request.wrong_question_id ?? "",
      request.subject_hint ?? "",
      Boolean(request.data_saver_mode),
      request.pdf_context?.material_id ?? "",
      request.pdf_context?.page_number ?? "",
      request.pdf_context?.excerpt_text ?? "",
      request.pdf_context?.quote_locator ?? "",
      request.pdf_context?.title ?? "",
      request.pdf_context?.page_anchors ?? [],
      request.pace_mode ?? "standard",
      effectiveLanguage,
    ]);
  }, [effectiveLanguage, request]);

  const lastLoadedSigRef = useRef<string>("");
  const skipNextNativeCloseRef = useRef(false);
  useEffect(() => {
    if (!open) {
      // Cancel any in-flight compilation immediately when modal closes and reconcile status/pace
      reqSeqRef.current += 1;
      abortRef.current?.abort();
      skipNextNativeCloseRef.current = false;
      if (committedRef.current) {
        setStatus("ready");
        setActivePace(committedRef.current.custom_meta.pace_mode);
      } else {
        streamingFramesRef.current = [];
        streamingPaceRef.current = null;
        setStreamingFrames([]);
        setStatus("idle");
      }
      return;
    }
    skipNextNativeCloseRef.current = false;
    if (initialLecture) {
      lastLoadedSigRef.current = requestSignature;
      return;
    }
    if (!request || !requestSignature) return;
    if (lastLoadedSigRef.current === requestSignature && committedRef.current) {
      return;
    }
    lastLoadedSigRef.current = requestSignature;
    setPdfRailOpen(
      Boolean(
        request.pdf_context?.material_id ||
          request.pdf_context?.excerpt_text ||
          request.pdf_context?.page_number,
      ),
    );
    void runCompile(request.pace_mode ?? "standard", { preserveExisting: false });
  }, [initialLecture, open, request, requestSignature, runCompile]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // Native <dialog> open / close synchronization with Modern Web Guidance fallback
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      if (typeof dialog.showModal === "function") {
        if (!dialog.open) {
          try {
            dialog.showModal();
          } catch {
            dialog.setAttribute("open", "");
          }
        }
      } else {
        dialog.setAttribute("open", "");
      }
    } else {
      if (typeof dialog.close === "function" && dialog.open) {
        dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
    }
  }, [open]);

  // Fallback light-dismiss for browsers lacking native <dialog closedby="any">
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!open || !dialog) return;
    const supportsClosedBy =
      typeof HTMLDialogElement !== "undefined" &&
      "closedBy" in HTMLDialogElement.prototype;
    if (supportsClosedBy) return;

    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) return false;
      return (
        e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom
      );
    };
    const onDown = (e: PointerEvent) => {
      pressedOutsideRef.current = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutsideRef.current && isOutside(e)) {
        onClose();
      }
      pressedOutsideRef.current = false;
    };
    dialog.addEventListener("pointerdown", onDown);
    dialog.addEventListener("pointerup", onUp);
    return () => {
      dialog.removeEventListener("pointerdown", onDown);
      dialog.removeEventListener("pointerup", onUp);
    };
  }, [onClose, open]);

  const activePdfAnchor: PdfAnchorSpec | null = useMemo(() => {
    if (committedLecture?.custom_meta.pdf_anchor) {
      return committedLecture.custom_meta.pdf_anchor;
    }
    const ctx = request?.pdf_context;
    if (ctx && (ctx.material_id || ctx.excerpt_text || ctx.page_number)) {
      return {
        material_id: ctx.material_id ?? "",
        page_number: ctx.page_number ?? 1,
        excerpt_text: ctx.excerpt_text ?? "",
        quote_locator: ctx.quote_locator ?? "",
        title: ctx.title ?? "",
        frame_page_map: {},
      };
    }
    return null;
  }, [committedLecture, request]);

  if (!open) return null;

  const safeFrameIdx = Math.min(
    Math.max(0, activeFrameIdx),
    Math.max(0, displayFrames.length - 1),
  );
  const currentFrame = displayFrames[safeFrameIdx] ?? null;
  const reviewOpen = Boolean(currentFrame?.quick_check && currentFrame.quick_check === reviewedCheck);
  const asking = currentFrame?.quick_check && !reviewOpen;
  const activeFacts = asking ? null : committedLecture?.custom_meta.verified_facts ?? verifiedFactsPreview;

  const sourceLabel = (kind: CustomLectureSourceKind): string => {
    switch (kind) {
      case "photo_problem":
        return t("whiteboard.customLecture.sourcePhoto", {
          defaultValue: isEn ? "Photo Problem" : "拍题精讲",
        });
      case "wrong_question":
        return t("whiteboard.customLecture.sourceWrong", {
          defaultValue: isEn ? "Mistake Review" : "错题重讲",
        });
      case "pdf_excerpt":
        return t("whiteboard.customLecture.sourcePdf", {
          defaultValue: isEn ? "PDF Excerpt" : "原书选段",
        });
      case "free_question":
      default:
        return t("whiteboard.customLecture.sourceFree", {
          defaultValue: isEn ? "Open Question" : "自由提问",
        });
    }
  };

  const paceLabel = (mode: CustomLecturePaceMode): string => {
    switch (mode) {
      case "fast_45s":
        return t("whiteboard.customLecture.paceFast", {
          defaultValue: isEn ? "45s Express" : "45秒速通",
        });
      case "socratic":
        return t("whiteboard.customLecture.paceSocratic", {
          defaultValue: isEn ? "Guided" : "启发引导",
        });
      case "standard":
      default:
        return t("whiteboard.customLecture.paceStandard", {
          defaultValue: isEn ? "Standard" : "标准推导",
        });
    }
  };

  const phaseLabel = (phase: WhiteboardLessonFrame["lesson_phase"]): string => {
    switch (phase) {
      case "p1_hook":
        return t("whiteboard.customLecture.phaseHook", {
          defaultValue: isEn ? "Framing" : "破题引入",
        });
      case "p3_l0_demo":
        return t("whiteboard.customLecture.phaseConclusion", {
          defaultValue: isEn ? "Synthesis" : "结论迁移",
        });
      case "p2_build":
      default:
        return t("whiteboard.customLecture.phaseBuild", {
          defaultValue: isEn ? "Derivation" : "核心推导",
        });
    }
  };

  const defaultTitle = isEn ? "Interactive Whiteboard Walkthrough" : "定制白板讲题剧场";
  const dialogLabel = t("whiteboard.customLecture.defaultModalTitle", {
    defaultValue: defaultTitle,
  }).trim() || defaultTitle;
  const modalTitle =
    lectureHeading(
      committedLecture?.custom_meta.closure_seed.capture_title,
      request?.question_text,
    ) ||
    dialogLabel;

  const questionLabel = plainMathLabel(lectureQuestionStem(request?.question_text));
  const topic = questionLabel && questionLabel.length <= 180 ? questionLabel : modalTitle;
  const activeSourceKind: CustomLectureSourceKind =
    committedLecture?.custom_meta.source_kind ??
    request?.source_kind ??
    "free_question";

  const isBusy = status === "loading_initial" || status === "regenerating";

  const handlePrevFrame = () => setActiveFrameIdx((idx) => Math.max(0, idx - 1));
  const handleNextFrame = () =>
    setActiveFrameIdx((idx) => Math.min(displayFrames.length - 1, idx + 1));

  const pdfRailElement = activePdfAnchor ? (
    <WhiteboardPdfReferenceRail
      pdfAnchor={activePdfAnchor}
      activeFrameId={currentFrame?.frame_id ?? null}
      open={pdfRailOpen}
      onToggleOpen={setPdfRailOpen}
      side={pdfRailSide}
      language={effectiveLanguage}
      workspaceId={workspaceId}
      onOpenInReader={onOpenInReader}
      loadPageExcerpt={loadPageExcerpt}
    />
  ) : null;

  return (
    <dialog
      ref={dialogRef}
      data-testid="custom-lecture-host-modal"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        skipNextNativeCloseRef.current = true;
        queueMicrotask(() => {
          skipNextNativeCloseRef.current = false;
        });
        onClose();
      }}
      onClose={() => {
        if (dialogRef.current) {
          dialogRef.current.returnValue = "";
        }
        if (skipNextNativeCloseRef.current) {
          skipNextNativeCloseRef.current = false;
          return;
        }
        if (open) {
          onClose();
        }
      }}
      {...({ closedby: "any" } as Record<string, string>)}
      className="wb-stage-shell m-auto open:flex h-[94dvh] max-h-[94dvh] w-[min(96vw,1220px)] flex-col overflow-hidden overscroll-contain rounded-2xl border border-[var(--border)] bg-[var(--background)] p-0 text-[var(--foreground)] backdrop:overflow-hidden backdrop:overscroll-contain backdrop:bg-[var(--overlay)] backdrop:backdrop-blur-[2px]"
    >
      <span className="sr-only" id={titleId}>
        {topic === dialogLabel ? dialogLabel : dialogLabel + " · " + topic}
      </span>
      {/* Top Header Bar */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-4 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span
            data-testid="custom-lecture-source-badge"
            className="inline-flex min-h-7 shrink-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 text-xs font-medium text-[var(--foreground)]"
          >
            <Sparkles size={12} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{sourceLabel(activeSourceKind)}</span>
          </span>
          <h1
            title={modalTitle}
            className="wb-board-serif m-0 min-w-0 truncate text-base font-semibold text-[var(--foreground)]"
          >
            <InlineMathText text={modalTitle} />
          </h1>
          {activeFacts ? (
            <div className="shrink-0" data-testid="custom-lecture-verification-slot">
              {renderVerificationBadge ? (
                renderVerificationBadge({
                  verifiedFacts: activeFacts,
                  language: effectiveLanguage,
                })
              ) : (
                <DefaultVerificationBadge
                  verifiedFacts={activeFacts}
                  language={effectiveLanguage}
                />
              )}
            </div>
          ) : null}
        </div>

        {/* Pace switcher, PDF rail toggle, Regenerate & Close */}
        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label={t("whiteboard.customLecture.paceGroupAria", {
              defaultValue: isEn ? "Lecture pace" : "讲题节奏切换",
            })}
            className="inline-flex items-center rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-0.5"
          >
            {PACE_OPTIONS.map((mode) => {
              const selected = activePace === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  data-testid={`custom-lecture-pace-${mode}`}
                  aria-pressed={selected}
                  disabled={!request || status === "loading_initial"}
                  onClick={() => void runCompile(mode, { preserveExisting: true })}
                  className={`min-h-8 rounded-[var(--dt-radius-md)] px-2.5 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    selected
                      ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  } disabled:cursor-not-allowed disabled:opacity-55`}
                >
                  {paceLabel(mode)}
                </button>
              );
            })}
          </div>

          {request ? (
            <button
              type="button"
              data-testid="custom-lecture-regenerate-btn"
              disabled={isBusy}
              onClick={() => void runCompile(activePace, { preserveExisting: true })}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-55 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <RefreshCw
                size={13}
                aria-hidden="true"
                className={
                  status === "regenerating"
                    ? "animate-spin motion-reduce:animate-none"
                    : ""
                }
              />
              <span>
                {status === "regenerating"
                  ? t("whiteboard.customLecture.regeneratingLabel", {
                      defaultValue: isEn ? "Regenerating..." : "重新生成中…",
                    })
                  : t("whiteboard.customLecture.regenerateBtn", {
                      defaultValue: isEn ? "Regenerate" : "重新生成",
                    })}
              </span>
            </button>
          ) : null}

          {committedLecture ? (
            <button
              type="button"
              data-testid="custom-lecture-export-html-btn"
              onClick={() => {
                void import("../lib/offline-lecture-exporter")
                  .then(({ buildOfflineInteractiveHtml }) => {
                    const html = buildOfflineInteractiveHtml(committedLecture, {
                      title: displayFrames[0]?.keypoint_zh || undefined,
                      paperSurface: customPaperSurface,
                      includeAnswerMask: true,
                      language: effectiveLanguage === "en" ? "en" : "zh",
                    });
                    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "lucern-custom-lecture.html";
                    document.body.appendChild(a);
                    a.click();
                    a.remove();
                    URL.revokeObjectURL(url);
                  })
                  .catch(() => {});
              }}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <Download size={13} aria-hidden="true" />
              <span>{t("whiteboard.exportOfflineHtmlBtn")}</span>
            </button>
          ) : null}

          {activePdfAnchor ? (
            <button
              type="button"
              data-testid="custom-lecture-pdf-toggle-btn"
              aria-pressed={pdfRailOpen}
              onClick={() => setPdfRailOpen((prev) => !prev)}
              className={`inline-flex min-h-8 items-center gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                pdfRailOpen
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
              }`}
            >
              <BookOpen size={13} aria-hidden="true" />
              <span>
                {t("whiteboard.customLecture.pdfRailToggle", {
                  defaultValue: isEn ? "PDF Source" : "原书对照",
                })}
              </span>
            </button>
          ) : null}

          <button
            type="button"
            data-testid="custom-lecture-close-btn"
            aria-label={t("whiteboard.customLecture.closeAria", {
              defaultValue: isEn ? "Close custom lecture modal" : "关闭白板讲题剧场",
            })}
            onClick={onClose}
            className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      </header>

      {/* Lightweight Top Canvas-Guard / Degraded Banner (NEVER wipes existing canvas!) */}
      {topNotice ? (
        <div
          role={topNotice.tone === "info" ? "status" : "alert"}
          data-testid="custom-lecture-guard-banner"
          data-tone={topNotice.tone}
          className={`flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2 text-xs ${
            topNotice.tone === "error"
              ? "bg-destructive/10 text-[var(--danger-text)]"
              : topNotice.tone === "warning"
                ? "bg-warning-surface text-warning-foreground"
                : "bg-[var(--secondary)] text-[var(--foreground)]"
          }`}
        >
          <div className="flex min-w-0 items-center gap-2">
            {topNotice.tone === "info" ? (
              <Info size={14} className="shrink-0" aria-hidden="true" />
            ) : (
              <AlertTriangle size={14} className="shrink-0" aria-hidden="true" />
            )}
            <span>{topNotice.message}</span>
          </div>
          <div className="flex items-center gap-2">
            {topNotice.canRetry && request ? (
              <button
                type="button"
                data-testid="custom-lecture-banner-retry-btn"
                disabled={isBusy}
                onClick={() =>
                  void runCompile(topNotice.retryPace ?? activePace, {
                    preserveExisting: Boolean(
                      committedLecture || streamingFrames.length > 0,
                    ),
                  })
                }
                className="font-medium underline hover:opacity-80 disabled:opacity-50"
              >
                {t("whiteboard.customLecture.retryAction", {
                  defaultValue: isEn ? "Retry" : "重试",
                })}
              </button>
            ) : null}
            <button
              type="button"
              aria-label={t("whiteboard.customLecture.dismissNoticeAria", {
                defaultValue: isEn ? "Dismiss notice" : "收起提示",
              })}
              onClick={() => setTopNotice(null)}
              className="inline-flex min-h-7 min-w-7 items-center justify-center rounded hover:opacity-75"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>
        </div>
      ) : null}

      {/* Main Split Workspace: Whiteboard Canvas + Optional Side-by-Side PDF Rail */}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden md:flex-row">
        {pdfRailSide === "left" ? pdfRailElement : null}

        <div
          data-paper-surface={customPaperSurface}
          data-answers-hidden={customAnswersHidden ? "true" : "false"}
          className="wb-dot-grid wb-paper-surface relative flex min-h-[240px] min-w-0 flex-1 flex-col overflow-hidden md:min-h-0"
        >
          {displayFrames.length === 0 ? (
            <div
              data-testid="custom-lecture-empty-state"
              className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center"
            >
              {status === "loading_initial" ? (
                <>
                  <Loader2
                    size={24}
                    className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                    aria-hidden="true"
                  />
                  <p className="m-0 text-sm font-medium text-[var(--foreground)]">
                    {t("whiteboard.customLecture.compilingLabel", {
                      defaultValue: isEn
                        ? "Running symbolic verification and compiling whiteboard frames..."
                        : "正在先算后讲：执行符号验算并编译互动白板分镜…",
                    })}
                  </p>
                </>
              ) : (
                <p className="m-0 text-sm text-[var(--muted-foreground)]">
                  {t("whiteboard.customLecture.noFramesYet", {
                    defaultValue: isEn
                      ? "No lecture frames available yet. Retry to generate."
                      : "暂未生成白板分镜，可点击上方重试重新编译。",
                  })}
                </p>
              )}
            </div>
          ) : (
            <>
              {/* Frame Step Pills */}
              <div className="flex shrink-0 items-center gap-2 border-b border-[var(--border)] bg-[var(--card)] px-4 py-1">
                <nav
                  aria-label={t("whiteboard.customLecture.frameNavAria", {
                    defaultValue: isEn ? "Lecture frames" : "白板分镜导航",
                  })}
                  className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto py-1"
                >
                  {displayFrames.map((frame, idx) => {
                    const isCurrent = idx === safeFrameIdx;
                    return (
                      <button
                        key={frame.frame_id}
                        type="button"
                        data-testid={`custom-lecture-frame-tab-${idx + 1}`}
                        aria-current={isCurrent ? "step" : undefined}
                        onClick={() => setActiveFrameIdx(idx)}
                        className={`inline-flex min-h-8 min-w-0 items-center gap-1.5 rounded-full border px-3 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                          isCurrent
                            ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                            : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
                        }`}
                      >
                        <span className="wb-mono-num">{idx + 1}</span>
                        <span className="min-w-0 max-w-[140px] truncate">
                          <InlineMathText text={frame.keypoint_zh} />
                        </span>
                      </button>
                    );
                  })}
                </nav>
                <LazyCustomCanvasControlsPill
                  answersHidden={customAnswersHidden}
                  onToggleAnswersHidden={(hidden) => {
                    if (hidden) setReviewedCheck(null);
                    setCustomAnswersHidden(hidden);
                  }}
                  paperSurface={customPaperSurface}
                  onPaperSurfaceChange={setCustomPaperSurface}
                  positioning="inline"
                />
              </div>

              {/* Active Frame Board Canvas */}
              {currentFrame ? (
                <div
                  key={currentFrame.frame_id}
                  data-testid="custom-lecture-canvas"
                  data-frame-id={currentFrame.frame_id}
                  className="min-h-0 min-w-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="rounded-full bg-[var(--secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
                      {phaseLabel(currentFrame.lesson_phase)}
                    </span>
                    <span className="wb-mono-num text-xs text-[var(--muted-foreground)]">
                      {t("whiteboard.customLecture.frameCounter", {
                        current: safeFrameIdx + 1,
                        total: displayFrames.length,
                        defaultValue: isEn
                          ? `Frame ${safeFrameIdx + 1} / ${displayFrames.length}`
                          : `第 ${safeFrameIdx + 1} / ${displayFrames.length} 幕`,
                      })}
                    </span>
                  </div>

                  {currentFrame.blocks.map((block) => {
                    if (block.kind === "concept_heading") {
                      return (
                        <div
                          key={block.id}
                          className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] px-4 py-3"
                        >
                          <h2 className="wb-board-serif m-0 text-base font-semibold text-[var(--foreground)]">
                            <InlineMathText text={block.title} />
                          </h2>
                          {block.subtitle ? (
                            <p className="mb-0 mt-1 text-xs text-[var(--muted-foreground)]">
                              <InlineMathText text={block.subtitle} />
                            </p>
                          ) : null}
                        </div>
                      );
                    }
                    if (block.kind === "board_markdown") {
                      return (
                        <div
                          key={block.id}
                          data-testid={`custom-lecture-board-${block.id}`}
                          className={`rounded-[var(--dt-radius-lg)] border p-4 ${
                            block.tone === "pitfall"
                              ? "border-[var(--warning)] bg-warning-surface/35"
                              : "border-[var(--border)] bg-[var(--card)]"
                          }`}
                        >
                          <BoardMarkdownView markdown={block.markdown} />
                        </div>
                      );
                    }
                    if (block.kind === "micro_chart") {
                      return (
                        <div key={block.id} data-testid={`custom-lecture-chart-${block.id}`}>
                          <CustomChartErrorBoundary
                            fallbackMessage={t("whiteboard.chartRenderError", {
                              defaultValue: isEn
                                ? "This visual could not be rendered; the board derivation remains intact."
                                : "该微图暂无法渲染，已保留板书正文。",
                            })}
                          >
                            {renderCustomMicroChart(block)}
                          </CustomChartErrorBoundary>
                        </div>
                      );
                    }
                    return null;
                  })}

                  {currentFrame.quick_check ? (
                    <InlineQuickCheckCard
                      key={currentFrame.quick_check.check_id}
                      spec={currentFrame.quick_check}
                      language={effectiveLanguage}
                      reviewed={reviewOpen}
                      onReview={(show) => setReviewedCheck(show ? currentFrame.quick_check ?? null : null)}
                    />
                  ) : null}

                  {/* Closure Footer Integration Slot (#6C) */}
                  {!asking && committedLecture && safeFrameIdx === displayFrames.length - 1 ? (
                    <footer
                      data-testid="custom-lecture-closure-slot"
                      className="pt-2"
                    >
                      {renderClosureFooter ? (
                        renderClosureFooter({
                          lecture: committedLecture,
                          closureSeed: committedLecture.custom_meta.closure_seed,
                          verifiedFacts: committedLecture.custom_meta.verified_facts,
                          language: effectiveLanguage,
                        })
                      ) : (
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
                          <span className="truncate">
                            {t("whiteboard.customLecture.closureSummaryLabel", {
                              summary: committedLecture.custom_meta.closure_seed.capture_summary,
                              defaultValue: isEn
                                ? `Ready for mistake capture & variant drill: ${committedLecture.custom_meta.closure_seed.capture_summary}`
                                : `已生成闭环种子（支持收编错题与同构变式）：${committedLecture.custom_meta.closure_seed.capture_summary}`,
                            })}
                          </span>
                        </div>
                      )}
                    </footer>
                  ) : null}
                </div>
              ) : null}

              {/* Subtitle Bar Integration Slot (#6A) */}
              {currentFrame ? (
                <div
                  data-testid="custom-lecture-subtitle-slot"
                  className={renderSubtitleBar ? "shrink-0" : "wb-subtitle-glass shrink-0 border-t border-[var(--border)] px-4 py-2"}
                >
                  {renderSubtitleBar ? (
                    renderSubtitleBar({
                      frame: currentFrame,
                      frameIndex: safeFrameIdx + 1,
                      totalFrames: displayFrames.length,
                      language: effectiveLanguage,
                      paceMode: activePace,
                      onPrevFrame: handlePrevFrame,
                      onNextFrame: handleNextFrame,
                    })
                  ) : (
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <p className="m-0 min-w-0 flex-1 text-xs leading-5 text-[var(--foreground)]">
                        <InlineMathText
                          text={
                            currentFrame.narration.subtitle_zh ||
                            currentFrame.narration.spoken_narration_zh
                          }
                        />
                      </p>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <button
                          type="button"
                          data-testid="custom-lecture-prev-frame-btn"
                          disabled={safeFrameIdx <= 0}
                          onClick={handlePrevFrame}
                          className="inline-flex min-h-8 items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          <ChevronLeft size={14} aria-hidden="true" />
                          <span>
                            {t("whiteboard.customLecture.prevFrame", {
                              defaultValue: isEn ? "Prev" : "上一幕",
                            })}
                          </span>
                        </button>
                        <button
                          type="button"
                          data-testid="custom-lecture-next-frame-btn"
                          disabled={safeFrameIdx >= displayFrames.length - 1}
                          onClick={handleNextFrame}
                          className="inline-flex min-h-8 items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--primary)] px-2.5 text-xs font-medium text-[var(--primary-foreground)] transition-opacity duration-150 motion-reduce:transition-none hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          <span>
                            {t("whiteboard.customLecture.nextFrame", {
                              defaultValue: isEn ? "Next" : "下一幕",
                            })}
                          </span>
                          <ChevronRight size={14} aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ) : null}
            </>
          )}
        </div>

        {pdfRailSide === "right" ? pdfRailElement : null}
      </div>

    </dialog>
  );
}
