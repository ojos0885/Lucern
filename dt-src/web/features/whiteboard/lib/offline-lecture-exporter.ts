/**
 * Offline Interactive HTML Packager & Zero-Dependency WebCodecs 1080p MP4 Exporter.
 *
 * Capabilities:
 * 1. `buildOfflineInteractiveHtml(sceneDeck, options)`: zero-network single-file HTML
 *    packager with Warm Paper surface switching, frame navigation, whole-page answer-layer
 *    eye toggle, karaoke timeline scrubber, strict CSP, and full PII/CDN/XSS scrubbing.
 * 2. `exportLectureToMp4(sceneDeck, options)`: native WebCodecs (`VideoEncoder` +
 *    `OffscreenCanvas`/`HTMLCanvasElement`) paired with a lightweight zero-dependency
 *    pure-TypeScript ISO-BMFF AVC MP4 muxer (`ftyp`/`mdat`/`moov`/`avc1`/`avcC`).
 *    Automatically degrades cleanly to `MediaRecorder` (WebM) or offline interactive HTML
 *    when WebCodecs is unavailable, with deterministic progress callbacks and AbortSignal
 *    cancellation without blocking the main thread or mutating any live DOM canvas.
 */

import type {
  WhiteboardBlock,
  WhiteboardKitLabBlock,
  WhiteboardLessonDeck,
  WhiteboardLessonFrame,
  WhiteboardNarration,
  WhiteboardPersistentVisual,
  WhiteboardQuickCheckSpec,
  WhiteboardSourceMode,
} from "../transport/whiteboard-api";

export type OfflinePaperSurface =
  | "warm-parchment"
  | "warm-grid"
  | "dark-study-grid";

export type MotionEasing = "linear" | "ease_in_out" | "ease_out" | "spring";

export interface WordTimingSpan {
  word: string;
  start_ms: number;
  end_ms: number;
  formula_token_id?: string | null;
  block_id?: string | null;
  cue_id?: string | null;
}

export interface CameraKeyframe {
  at_ms: number;
  focus_block_id?: string | null;
  zoom: number;
  tx: number;
  ty: number;
  easing: MotionEasing;
}

export interface SvgStrokeReveal {
  element_id: string;
  start_ms: number;
  duration_ms: number;
  path_length_hint: number;
  block_id?: string | null;
  easing?: "linear" | "ease_out" | "ease_in_out";
}

export interface KitParamInterpolation {
  kit_id: string;
  param_name: string;
  from_value: number;
  to_value: number;
  start_ms: number;
  end_ms: number;
  easing?: "linear" | "ease_in_out" | "ease_out";
  block_id?: string | null;
}

export interface LayoutElementBox {
  block_id: string;
  kind: string;
  left: number;
  top: number;
  width: number;
  height: number;
  label?: string;
}

export interface ConflictResolutionSummary {
  initial_conflict_count: number;
  resolved_conflict_count: number;
  svg_conflict_count?: number;
  auto_rearranged: boolean;
  canvas_width: number;
  canvas_height: number;
  messages: string[];
}

export interface MotionSceneFrame extends WhiteboardLessonFrame {
  duration_ms: number;
  layout_boxes?: LayoutElementBox[];
  word_timings: WordTimingSpan[];
  camera_keyframes: CameraKeyframe[];
  svg_stroke_reveals: SvgStrokeReveal[];
  kit_param_interpolations: KitParamInterpolation[];
  conflict_report?: ConflictResolutionSummary;
}

export interface MotionSceneDeck {
  schema_version: 2;
  base_schema_version?: 1;
  deck_id: string;
  familiar_progress?: number;
  last_frame_id?: string | null;
  path_id: string;
  kp_id: string;
  topic_id?: string | null;
  subject_id?: string | null;
  source_mode: WhiteboardSourceMode;
  total_frames: number;
  estimated_minutes: number;
  persistent_visual?: WhiteboardPersistentVisual | null;
  pinned_lab?: WhiteboardKitLabBlock | null;
  feynman_intuition_zh?: string;
  suggested_questions_zh?: string[];
  frames: MotionSceneFrame[];
  total_duration_ms: number;
  canvas_width?: number;
  canvas_height?: number;
  total_initial_conflicts?: number;
  total_remaining_conflicts?: number;
  auto_deconflicted?: boolean;
}

export type ExportableWhiteboardDeck = MotionSceneDeck | WhiteboardLessonDeck;

export interface BuildOfflineHtmlOptions {
  title?: string;
  paperSurface?: OfflinePaperSurface;
  includeAnswerMask?: boolean;
  language?: "zh" | "en";
}

export interface LectureExportProgress {
  phase: "preparing" | "rendering" | "muxing" | "fallback" | "done" | "aborted";
  progress: number;
  frameIndex: number;
  totalFrames: number;
  encodedVideoFrames: number;
  totalVideoFrames: number;
}

export interface ExportLectureMp4Options {
  width?: number;
  height?: number;
  fps?: number;
  bitrate?: number;
  paperSurface?: OfflinePaperSurface;
  language?: "zh" | "en";
  title?: string;
  signal?: AbortSignal;
  onProgress?: (progress: LectureExportProgress) => void;
  yieldEveryFrames?: number;
  /** Maximum rendered duration in milliseconds to protect memory (default 180_000). */
  maxDurationMs?: number;
}

export interface LectureExportResult {
  ok: boolean;
  aborted: boolean;
  degraded: boolean;
  mode: "webcodecs_mp4" | "mediarecorder_webm" | "offline_html_fallback" | "aborted";
  mimeType: string;
  filename: string;
  blob: Blob | null;
  bytes: Uint8Array | null;
  html?: string;
  width: number;
  height: number;
  fps: number;
  totalVideoFrames: number;
  fallbackReason?: string;
}

const EXTERNAL_URL_RE =
  /(?:https?|wss?):\/\/[^\s"'<>()]+|(?<![A-Za-z0-9_:/])\/\/[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}(?::\d+)?(?:\/[^\s"'<>()]*)?/gi;
const LOOPBACK_PROBE_RE =
  /(?:https?:\/\/|ws:\/\/|wss:\/\/)?(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])(?::\d+)?(?:\/[^\s"'<>()]*)?/gi;
const WINDOWS_PATH_RE =
  /(?<![A-Za-z0-9_])[A-Za-z]:\\(?:(?:[^\s"'<>|*?$}{^\\]+\\)+[^\s"'<>|*?$}{^\\]*|[^\s"'<>|*?$}{^\\]+\.[A-Za-z0-9]{1,8}(?![A-Za-z0-9_])|(?:Users|Windows|ProgramData|AppData|Temp|PerfLogs)(?![A-Za-z0-9_]))/gi;
const POSIX_LOCAL_PATH_RE =
  /(?<![A-Za-z0-9_:/])(?:\/(?:Users|home|var|tmp|private|etc|opt|mnt)\/[^\s"'<>()]+|file:\/\/[^\s"'<>()]+)/gi;
const SCRIPT_TAG_RE =
  /<\s*script\b[^>]*>[\s\S]*?<\s*\/\s*script\s*>|<\s*\/?\s*script\b[^>]*>/gi;
const FILENAME_SAFE_RE = /[^a-zA-Z0-9_-]+/g;

const SVG_NS_URI = "http://www.w3.org/2000/svg";
const SVG_NS_TOKEN = "__LUCERN_SVG_NS_2000__";
const SVG_XLINK_NS_URI = "http://www.w3.org/1999/xlink";
const SVG_XLINK_NS_TOKEN = "__LUCERN_XLINK_NS_1999__";
const SVG_LOCAL_HREF_RE = /^#[\w.:-]+$/;
const SVG_LOCAL_URL_FUNC_RE = /^url\(\s*['"]?#[\w.:-]+['"]?\s*\)$/i;
const SVG_ALLOWED_TAGS = new Set([
  "svg",
  "g",
  "path",
  "line",
  "polyline",
  "polygon",
  "rect",
  "circle",
  "ellipse",
  "text",
  "tspan",
  "textpath",
  "defs",
  "clippath",
  "marker",
  "lineargradient",
  "radialgradient",
  "stop",
  "title",
  "desc",
]);
const SVG_CANONICAL_TAGS: Record<string, string> = {
  lineargradient: "linearGradient",
  radialgradient: "radialGradient",
  clippath: "clipPath",
  textpath: "textPath",
};
const SVG_CANONICAL_ATTRS: Record<string, string> = {
  viewbox: "viewBox",
  preserveaspectratio: "preserveAspectRatio",
  markerwidth: "markerWidth",
  markerheight: "markerHeight",
  markerunits: "markerUnits",
  refx: "refX",
  refy: "refY",
  gradientunits: "gradientUnits",
  gradienttransform: "gradientTransform",
  spreadmethod: "spreadMethod",
  clippathunits: "clipPathUnits",
  startoffset: "startOffset",
  textlength: "textLength",
};
const SVG_SAFE_ATTRS = new Set([
  "id",
  "viewbox",
  "preserveaspectratio",
  "width",
  "height",
  "x",
  "y",
  "x1",
  "y1",
  "x2",
  "y2",
  "cx",
  "cy",
  "r",
  "rx",
  "ry",
  "fx",
  "fy",
  "fr",
  "d",
  "points",
  "transform",
  "fill",
  "fill-opacity",
  "fill-rule",
  "stroke",
  "stroke-width",
  "stroke-opacity",
  "stroke-linecap",
  "stroke-linejoin",
  "stroke-dasharray",
  "stroke-dashoffset",
  "stroke-miterlimit",
  "opacity",
  "font-size",
  "font-weight",
  "font-family",
  "letter-spacing",
  "text-anchor",
  "dominant-baseline",
  "startoffset",
  "textlength",
  "dx",
  "dy",
  "offset",
  "stop-color",
  "stop-opacity",
  "gradientunits",
  "gradienttransform",
  "spreadmethod",
  "clip-path",
  "clip-rule",
  "clippathunits",
  "href",
  "markerwidth",
  "markerheight",
  "markerunits",
  "refx",
  "refy",
  "orient",
  "marker-end",
  "marker-mid",
  "marker-start",
  "class",
  "role",
  "aria-label",
]);
const SVG_STRIP_DANGEROUS_BLOCKS_RE =
  /<\s*(?:script|style|foreignObject|iframe|object|embed|animate|animateMotion|animateTransform|set|feImage|use|image)\b[^>]*>[\s\S]*?<\s*\/\s*(?:script|style|foreignObject|iframe|object|embed|animate|animateMotion|animateTransform|set|feImage|use|image)\s*>|<\s*(?:script|style|foreignObject|iframe|object|embed|animate|animateMotion|animateTransform|set|feImage|use|image)\b[^>]*\/?>/gi;
const SVG_XMLNS_ATTR_RE =
  /([\s/]+)xmlns(?::([A-Za-z_][\w.-]*))?\s*=\s*(?:"([^"]*)"|'([^']*)'|((?:[^\s<>/]|\/(?!>))+))/gi;
const SVG_EVENT_ATTR_RE =
  /[\s/]+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|(?:[^\s<>/]|\/(?!>))+)/gi;
const SVG_UNSAFE_HREF_RE =
  /[\s/]+(?:xlink:)?href\s*=\s*(?:"(?!\s*#[\w.:-]+\s*")[^"]*"|'(?!\s*#[\w.:-]+\s*')[^']*'|(?!(?:["']|#[\w.:-]+(?:[\s/>]|$)))(?:[^\s<>/]|\/(?!>))+)/gi;
const SVG_UNSAFE_URL_FUNC_RE =
  /url\(\s*['"]?(?!#[\w.:-]+['"]?\s*\))[^)]*\)/gi;
const SVG_JS_SCHEME_RE = /(?:javascript|vbscript)\s*:/gi;

function scrubSensitiveText(raw: unknown): string {
  const text = String(raw ?? "");
  if (!text) return "";
  return text
    .replace(SCRIPT_TAG_RE, "")
    .replace(LOOPBACK_PROBE_RE, "[local-redacted]")
    .replace(EXTERNAL_URL_RE, "[external-link-removed]")
    .replace(WINDOWS_PATH_RE, "[path-redacted]")
    .replace(POSIX_LOCAL_PATH_RE, "[path-redacted]");
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeJsonForInlineScript(payload: unknown): string {
  return JSON.stringify(payload)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function escapeRegExp(literal: string): string {
  return literal.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function escapeXmlText(raw: string): string {
  return raw.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function escapeXmlAttr(raw: string): string {
  return escapeXmlText(raw).replace(/"/g, "&quot;");
}

function sanitizeSvgWithDomParser(withoutDoctype: string): string | null {
  if (typeof DOMParser !== "function") return null;
  let doc: Document;
  try {
    doc = new DOMParser().parseFromString(withoutDoctype, "image/svg+xml");
  } catch {
    return "";
  }
  if (!doc || doc.querySelector("parsererror")) {
    return "";
  }
  const root = doc.documentElement;
  if (!root || (root.localName || root.nodeName).toLowerCase() !== "svg") {
    return "";
  }

  let usesXlink = false;

  const serializeElement = (el: Element, isRoot: boolean): string => {
    if (el.namespaceURI && el.namespaceURI !== SVG_NS_URI) {
      return "";
    }
    const rawTag = (el.localName || el.nodeName.split(":").pop() || "").toLowerCase();
    let outTag: string;
    if (rawTag === "a") {
      // Unwrap <a> into neutral <g> so safe nested geometry survives while links are stripped
      outTag = "g";
    } else if (SVG_ALLOWED_TAGS.has(rawTag)) {
      outTag = SVG_CANONICAL_TAGS[rawTag] ?? rawTag;
    } else {
      return "";
    }

    const attrs: Array<[string, string]> = [];
    for (const attr of Array.from(el.attributes)) {
      const nameLower = attr.name.toLowerCase();
      if (nameLower === "xmlns" || nameLower.startsWith("xmlns:")) {
        continue;
      }
      if (
        attr.namespaceURI &&
        attr.namespaceURI !== SVG_XLINK_NS_URI &&
        attr.namespaceURI !== SVG_NS_URI
      ) {
        continue;
      }
      const isXlinkAttr =
        attr.namespaceURI === SVG_XLINK_NS_URI || nameLower.startsWith("xlink:");
      const localAttr = (
        attr.localName ||
        attr.name.split(":").pop() ||
        ""
      ).toLowerCase();
      if (localAttr.startsWith("on") || !SVG_SAFE_ATTRS.has(localAttr)) {
        continue;
      }
      if (rawTag === "a" && localAttr === "href") {
        continue;
      }
      const valStr = scrubSensitiveText(attr.value).trim();
      const lowVal = valStr.toLowerCase();
      if (
        lowVal.includes("javascript:") ||
        lowVal.includes("vbscript:") ||
        lowVal.includes("data:") ||
        lowVal.includes("http://") ||
        lowVal.includes("https://")
      ) {
        continue;
      }
      if (localAttr === "href") {
        if (!SVG_LOCAL_HREF_RE.test(valStr)) continue;
        if (isXlinkAttr) {
          usesXlink = true;
          attrs.push(["xlink:href", valStr]);
        } else {
          attrs.push(["href", valStr]);
        }
        continue;
      }
      if (lowVal.includes("url(") && !SVG_LOCAL_URL_FUNC_RE.test(valStr)) {
        continue;
      }
      const canonAttr = SVG_CANONICAL_ATTRS[localAttr] ?? localAttr;
      attrs.push([canonAttr, valStr]);
    }

    let inner = "";
    for (const child of Array.from(el.childNodes)) {
      if (child.nodeType === 1) {
        inner += serializeElement(child as Element, false);
      } else if (child.nodeType === 3) {
        const text = scrubSensitiveText(child.nodeValue ?? "");
        if (text) inner += escapeXmlText(text);
      }
    }

    const finalAttrs: Array<[string, string]> = isRoot
      ? [
          ["xmlns", SVG_NS_URI],
          ...(usesXlink
            ? ([["xmlns:xlink", SVG_XLINK_NS_URI]] as Array<[string, string]>)
            : []),
          ...attrs,
        ]
      : attrs;
    const attrString = finalAttrs
      .map(([k, v]) => ` ${k}="${escapeXmlAttr(v)}"`)
      .join("");
    return inner ? `<${outTag}${attrString}>${inner}</${outTag}>` : `<${outTag}${attrString}/>`;
  };

  return serializeElement(root, true);
}

function sanitizeSvgTagScopedFallback(withoutDoctype: string): string {
  // Non-DOM fallback: restrict attribute rewrites strictly to `<...>` tag bodies so
  // text nodes (e.g. `<text>one=1 and href=2</text>`) can never be corrupted.
  const removedPrefixes = new Set<string>();
  const rewriteTags = (input: string, fn: (tag: string) => string): string =>
    input.replace(/<[^>]+>/g, (tag) => (tag.startsWith("</") ? tag : fn(tag)));

  let cleaned = withoutDoctype.replace(SVG_STRIP_DANGEROUS_BLOCKS_RE, "");
  cleaned = rewriteTags(cleaned, (tag) =>
    tag.replace(
      SVG_XMLNS_ATTR_RE,
      (
        _match,
        lead: string,
        rawPrefix: string | undefined,
        dqVal: string | undefined,
        sqVal: string | undefined,
        uqVal: string | undefined,
      ) => {
        const prefix = (rawPrefix ?? "").trim();
        const uri = (dqVal ?? sqVal ?? uqVal ?? "").trim().toLowerCase();
        const sep = lead.includes("/") ? " " : lead;
        if (!prefix && uri === SVG_NS_URI) {
          return `${sep}xmlns="${SVG_NS_TOKEN}"`;
        }
        if (prefix === "xlink" && uri === SVG_XLINK_NS_URI) {
          return `${sep}xmlns:xlink="${SVG_XLINK_NS_TOKEN}"`;
        }
        if (prefix && prefix.toLowerCase() !== "xml") {
          removedPrefixes.add(prefix);
        }
        return " ";
      },
    ),
  );

  for (const prefix of removedPrefixes) {
    const escaped = escapeRegExp(prefix);
    const selfClosingRe = new RegExp(
      `<\\s*${escaped}:[A-Za-z_][\\w.-]*\\b[^>]*\\/>`,
      "g",
    );
    const pairedRe = new RegExp(
      `<\\s*${escaped}:([A-Za-z_][\\w.-]*)\\b[^>]*>[\\s\\S]*?<\\s*\\/\\s*${escaped}:\\1\\s*>`,
      "g",
    );
    const strayTagRe = new RegExp(
      `<\\s*\\/?\\s*${escaped}:[A-Za-z_][\\w.-]*\\b[^>]*>`,
      "g",
    );
    const attrRe = new RegExp(
      `[\\s/]+${escaped}:[A-Za-z_][\\w.-]*\\s*=\\s*(?:"[^"]*"|'[^']*'|(?:[^\\s<>/]|\\/(?!>))+)`,
      "g",
    );
    cleaned = cleaned.replace(selfClosingRe, "");
    for (let pass = 0; pass < 8; pass += 1) {
      const next = cleaned.replace(pairedRe, "");
      if (next === cleaned) break;
      cleaned = next;
    }
    cleaned = cleaned.replace(strayTagRe, "");
    cleaned = rewriteTags(cleaned, (tag) => tag.replace(attrRe, " "));
  }

  cleaned = rewriteTags(cleaned, (tag) =>
    tag
      .replace(SVG_EVENT_ATTR_RE, " ")
      .replace(SVG_UNSAFE_HREF_RE, " ")
      .replace(SVG_UNSAFE_URL_FUNC_RE, "none")
      .replace(SVG_JS_SCHEME_RE, ""),
  )
    .replace(LOOPBACK_PROBE_RE, "")
    .replace(EXTERNAL_URL_RE, "")
    .replace(WINDOWS_PATH_RE, "")
    .replace(POSIX_LOCAL_PATH_RE, "")
    .replaceAll(SVG_NS_TOKEN, SVG_NS_URI)
    .replaceAll(SVG_XLINK_NS_TOKEN, SVG_XLINK_NS_URI);

  if (!/<svg[\s/>]/i.test(cleaned)) return "";
  if (!/<svg\b[^>]*\bxmlns\s*=/i.test(cleaned)) {
    cleaned = cleaned.replace(/<svg(?=[\s/>])/i, `<svg xmlns="${SVG_NS_URI}"`);
  }
  if (
    /\bxlink:[A-Za-z_]/.test(cleaned) &&
    !/<svg\b[^>]*\bxmlns:xlink\s*=/i.test(cleaned)
  ) {
    cleaned = cleaned.replace(
      /<svg(?=[\s/>])/i,
      `<svg xmlns:xlink="${SVG_XLINK_NS_URI}"`,
    );
  }
  return cleaned;
}

function sanitizeSvgOffline(rawSvg: string): string {
  const trimmed = String(rawSvg ?? "").trim();
  if (!trimmed || !/<svg[\s/>]/i.test(trimmed)) return "";
  const withoutDoctype = trimmed.replace(/<!DOCTYPE[\s\S]*?>/gi, "");
  const domResult = sanitizeSvgWithDomParser(withoutDoctype);
  if (domResult !== null) {
    return domResult;
  }
  return sanitizeSvgTagScopedFallback(withoutDoctype);
}

function isMotionSceneDeck(
  deck: ExportableWhiteboardDeck,
): deck is MotionSceneDeck {
  return (deck as MotionSceneDeck).schema_version === 2;
}

function synthesizeWordTimingsFromNarration(
  narration: WhiteboardNarration,
  fallbackText: string,
): WordTimingSpan[] {
  const captions = narration.captions ?? [];
  if (captions.length > 0) {
    const out: WordTimingSpan[] = [];
    for (const cue of captions) {
      const text = (cue.text || "").trim();
      if (!text) continue;
      const start = Math.max(0, Math.round(cue.start_ms));
      const end = Math.max(start + 100, Math.round(cue.end_ms));
      out.push({
        word: text,
        start_ms: start,
        end_ms: end,
        block_id: cue.block_id || null,
        cue_id: cue.cue_id || null,
      });
    }
    if (out.length > 0) return out;
  }
  const spoken = (
    narration.subtitle_zh ||
    narration.spoken_narration_zh ||
    fallbackText ||
    ""
  ).trim();
  const dur = Math.max(1000, Math.round(narration.duration_ms || 3000));
  if (!spoken) return [];
  return [
    {
      word: spoken,
      start_ms: 0,
      end_ms: dur,
    },
  ];
}

/**
 * Normalize either a v1 `WhiteboardLessonDeck` or a v2 `MotionSceneDeck` into
 * a complete `MotionSceneDeck` structure for rendering and export.
 */
export function normalizeDeckToMotionScene(
  deck: ExportableWhiteboardDeck,
): MotionSceneDeck {
  if (isMotionSceneDeck(deck)) {
    const frames = (deck.frames ?? []).map((f) => ({
      ...f,
      duration_ms: Math.max(
        100,
        Math.round(f.duration_ms || f.narration?.duration_ms || 3000),
      ),
      word_timings: Array.isArray(f.word_timings) ? f.word_timings : [],
      camera_keyframes: Array.isArray(f.camera_keyframes)
        ? f.camera_keyframes
        : [],
      svg_stroke_reveals: Array.isArray(f.svg_stroke_reveals)
        ? f.svg_stroke_reveals
        : [],
      kit_param_interpolations: Array.isArray(f.kit_param_interpolations)
        ? f.kit_param_interpolations
        : [],
    }));
    const totalDuration = frames.reduce((acc, f) => acc + f.duration_ms, 0);
    return {
      ...deck,
      frames,
      total_duration_ms: deck.total_duration_ms || totalDuration,
    };
  }

  const frames: MotionSceneFrame[] = (deck.frames ?? []).map((frame) => {
    const dur = Math.max(100, Math.round(frame.narration?.duration_ms || 3000));
    return {
      ...frame,
      duration_ms: dur,
      word_timings: synthesizeWordTimingsFromNarration(
        frame.narration,
        frame.keypoint_zh,
      ),
      camera_keyframes: [
        {
          at_ms: 0,
          focus_block_id: frame.blocks?.[0]?.id ?? null,
          zoom: 1,
          tx: 0,
          ty: 0,
          easing: "ease_out",
        },
      ],
      svg_stroke_reveals: [],
      kit_param_interpolations: [],
    };
  });

  return {
    schema_version: 2,
    base_schema_version: 1,
    deck_id: deck.deck_id,
    familiar_progress: deck.familiar_progress,
    last_frame_id: deck.last_frame_id,
    path_id: deck.path_id,
    kp_id: deck.kp_id,
    topic_id: deck.topic_id,
    subject_id: deck.subject_id,
    source_mode: deck.source_mode,
    total_frames: Math.max(1, frames.length, deck.total_frames),
    estimated_minutes: deck.estimated_minutes,
    persistent_visual: deck.persistent_visual,
    pinned_lab: deck.pinned_lab,
    feynman_intuition_zh: deck.feynman_intuition_zh,
    suggested_questions_zh: deck.suggested_questions_zh,
    frames,
    total_duration_ms: frames.reduce((acc, f) => acc + f.duration_ms, 0),
    canvas_width: 1000,
    canvas_height: 563,
  };
}

interface OfflineBlockExport {
  id: string;
  kind: string;
  title?: string;
  subtitle?: string;
  markdown?: string;
  tone?: string;
  svg?: string;
  caption?: string;
  hero_formula?: string;
  formula_items?: Array<{
    token_id: string;
    symbol: string;
    role: string;
    explanation: string;
  }>;
  trap_zh?: string;
  prompt?: string;
  scene_id?: string;
  template_id?: string;
  params?: Record<string, string | number | boolean | null>;
}

function serializeBlockForOfflineHtml(block: WhiteboardBlock): OfflineBlockExport {
  if (block.kind === "concept_heading") {
    return {
      id: scrubSensitiveText(block.id),
      kind: "concept_heading",
      title: scrubSensitiveText(block.title),
      subtitle: scrubSensitiveText(block.subtitle || ""),
    };
  }
  if (block.kind === "board_markdown") {
    return {
      id: scrubSensitiveText(block.id),
      kind: "board_markdown",
      tone: block.tone || "neutral",
      markdown: scrubSensitiveText(block.markdown),
    };
  }
  if (block.kind === "diagram_svg") {
    return {
      id: scrubSensitiveText(block.id),
      kind: "diagram_svg",
      caption: scrubSensitiveText(block.caption || ""),
      svg: sanitizeSvgOffline(block.svg || ""),
    };
  }
  if (block.kind === "micro_chart") {
    const spec = block.normalized_spec;
    if (spec && spec.kind === "formula_anatomy_card") {
      return {
        id: scrubSensitiveText(block.id),
        kind: "micro_chart",
        title: scrubSensitiveText(block.title_zh),
        subtitle: scrubSensitiveText(block.subtitle_zh || ""),
        hero_formula: scrubSensitiveText(spec.hero_formula_latex || ""),
        formula_items: (spec.symbol_breakdowns || []).map((item, idx) => ({
          token_id: scrubSensitiveText(
            item.byrne_ref?.trim() || `${block.id}:sym:${idx}`,
          ),
          symbol: scrubSensitiveText(item.symbol_latex),
          role: scrubSensitiveText(item.role_label_zh),
          explanation: scrubSensitiveText(item.explanation_zh),
        })),
        trap_zh: spec.top_trap ? scrubSensitiveText(spec.top_trap.trap_zh) : "",
      };
    }
    return {
      id: scrubSensitiveText(block.id),
      kind: "micro_chart",
      title: scrubSensitiveText(block.title_zh),
      subtitle: scrubSensitiveText(block.subtitle_zh || ""),
    };
  }
  if (block.kind === "quick_check_anchor") {
    return {
      id: scrubSensitiveText(block.id),
      kind: "quick_check_anchor",
      prompt: scrubSensitiveText(block.prompt),
    };
  }
  if (block.kind === "kit_lab") {
    const cleanParams: Record<string, string | number | boolean | null> = {};
    for (const [k, v] of Object.entries(block.params || {})) {
      const safeKey = scrubSensitiveText(k);
      if (!safeKey) continue;
      cleanParams[safeKey] = typeof v === "string" ? scrubSensitiveText(v) : v;
    }
    return {
      id: scrubSensitiveText(block.id),
      kind: "kit_lab",
      title: scrubSensitiveText(block.title || block.template_id || ""),
      scene_id: scrubSensitiveText(block.scene_id || ""),
      template_id: scrubSensitiveText(block.template_id || ""),
      params: cleanParams,
    };
  }
  const fallbackBlock = block as { id?: string; kind?: string; title?: string };
  return {
    id: scrubSensitiveText(fallbackBlock.id || ""),
    kind: fallbackBlock.kind || "unknown",
    title: scrubSensitiveText(fallbackBlock.title || ""),
  };
}

/**
 * Package a `MotionSceneDeck` or `WhiteboardLessonDeck` into a strictly offline,
 * zero-CDN, single-file interactive HTML study notebook.
 */
export function buildOfflineInteractiveHtml(
  sceneDeck: ExportableWhiteboardDeck,
  options: BuildOfflineHtmlOptions = {},
): string {
  const scene = normalizeDeckToMotionScene(sceneDeck);
  const paperSurface: OfflinePaperSurface =
    options.paperSurface ?? "warm-parchment";
  const includeAnswerMask = options.includeAnswerMask ?? true;
  const isEn = options.language === "en";
  const rawTitle =
    options.title ||
    scene.frames[0]?.keypoint_zh ||
    scene.kp_id ||
    "Lucern Offline Whiteboard";
  const safeTitle = scrubSensitiveText(rawTitle).trim() || "Lucern Whiteboard";

  const exportedFrames = scene.frames.map((frame) => {
    const qc: WhiteboardQuickCheckSpec | null | undefined = frame.quick_check;
    return {
      frame_id: scrubSensitiveText(frame.frame_id),
      frame_index: frame.frame_index,
      keypoint: scrubSensitiveText(frame.keypoint_zh),
      duration_ms: frame.duration_ms,
      spoken: scrubSensitiveText(frame.narration?.spoken_narration_zh || ""),
      blocks: (frame.blocks || []).map(serializeBlockForOfflineHtml),
      word_timings: (frame.word_timings || []).map((w) => ({
        word: scrubSensitiveText(w.word),
        start_ms: w.start_ms,
        end_ms: w.end_ms,
        formula_token_id: w.formula_token_id
          ? scrubSensitiveText(w.formula_token_id)
          : null,
      })),
      svg_stroke_reveals: (frame.svg_stroke_reveals || []).map((s) => ({
        element_id: scrubSensitiveText(s.element_id),
        start_ms: s.start_ms,
        duration_ms: s.duration_ms,
        path_length_hint: s.path_length_hint,
      })),
      kit_param_interpolations: (frame.kit_param_interpolations || []).map((k) => ({
        kit_id: scrubSensitiveText(k.kit_id),
        param_name: scrubSensitiveText(k.param_name),
        from_value: k.from_value,
        to_value: k.to_value,
        start_ms: k.start_ms,
        end_ms: k.end_ms,
        easing: k.easing ?? "ease_in_out",
        block_id: k.block_id ? scrubSensitiveText(k.block_id) : null,
      })),
      quick_check: qc
        ? {
            question: scrubSensitiveText(qc.question_zh),
            answer: scrubSensitiveText(qc.expected_answer_canonical),
            nudge: scrubSensitiveText(qc.gentle_nudge_zh || ""),
          }
        : null,
    };
  });

  const uiLabels = {
    prev: isEn ? "Previous" : "上一幕",
    next: isEn ? "Next" : "下一幕",
    play: isEn ? "Play" : "播放",
    pause: isEn ? "Pause" : "暂停",
    eyeHide: isEn ? "Hide Answers" : "遮隐答案层",
    eyeReveal: isEn ? "Reveal Answers" : "掀开答案层",
    parchment: isEn ? "Warm Parchment" : "暖羊皮纸",
    grid: isEn ? "Warm Grid" : "细方格本",
    darkStudy: isEn ? "Dark Study" : "护眼深灰格",
    answerLabel: isEn ? "Answer & Derivation" : "参考答案与推导",
    pitfallLabel: isEn ? "Pitfall Note" : "避坑便签",
    offlineBadge: isEn ? "Offline Interactive Board" : "离线可交互板书",
  };

  const payloadJson = safeJsonForInlineScript({
    title: safeTitle,
    paperSurface,
    includeAnswerMask,
    language: isEn ? "en" : "zh",
    frames: exportedFrames,
  });
  const labelsJson = safeJsonForInlineScript(uiLabels);

  return `<!DOCTYPE html>
<html lang="${isEn ? "en" : "zh-CN"}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:;">
<title>${escapeHtml(safeTitle)}</title>
<style>
:root {
  --bg: #f7f5f0;
  --card: #ffffff;
  --fg: #1e1b18;
  --muted: #6e665d;
  --border: #e3ddd1;
  --primary: #a84b18;
  --ochre: #8f5b0a;
  --ochre-wash: #fbf3e0;
  --warn-bg: #fdf5e1;
  --warn-fg: #6b3b00;
  --font-ui: system-ui, -apple-system, "PingFang SC", "Noto Sans CJK SC", sans-serif;
  --font-serif: Georgia, "Source Han Serif SC", "Noto Serif CJK SC", serif;
  --font-mono: ui-monospace, "Cascadia Code", Menlo, Consolas, monospace;
}
body { margin: 0; min-height: 100vh; font-family: var(--font-ui); background: var(--bg); color: var(--fg); }
body[data-paper="warm-parchment"] {
  background-color: #f7f5f0;
  background-image: radial-gradient(circle, rgba(110, 102, 93, 0.14) 1px, transparent 1px);
  background-size: 22px 22px;
}
body[data-paper="warm-grid"] {
  background-color: #f7f5f0;
  background-image:
    linear-gradient(to right, rgba(110, 102, 93, 0.15) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(110, 102, 93, 0.15) 1px, transparent 1px);
  background-size: 24px 24px;
}
body[data-paper="dark-study-grid"] {
  --bg: #16181d; --card: #20232b; --fg: #e8e5df; --muted: #a39b90;
  --border: #323744; --primary: #e0834f; --ochre: #e6b450;
  --ochre-wash: #332612; --warn-bg: #382a14; --warn-fg: #fde68a;
  background-color: #16181d;
  background-image:
    linear-gradient(to right, rgba(232, 229, 223, 0.08) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(232, 229, 223, 0.08) 1px, transparent 1px);
  background-size: 24px 24px;
}
.shell { max-width: 960px; margin: 0 auto; padding: 20px 18px 92px; }
.topbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 16px; }
.title { font-family: var(--font-serif); font-size: 22px; margin: 0; }
.badge { font-size: 12px; color: var(--muted); border: 1px solid var(--border); background: var(--card); border-radius: 999px; padding: 4px 10px; }
.stage { display: grid; gap: 14px; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; }
.card h2 { font-family: var(--font-serif); font-size: 18px; margin: 0 0 6px; }
.card p { margin: 6px 0; line-height: 1.65; white-space: pre-wrap; }
.formula-hero { font-family: var(--font-mono); font-size: 15px; padding: 10px 12px; border-radius: 8px; border: 1px dashed var(--border); margin: 8px 0; }
.formula-tokens { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
.formula-pill { border: 1px solid var(--border); border-radius: 8px; padding: 4px 10px; font-size: 13px; background: var(--card); }
.formula-pill[data-active="true"] { background: var(--ochre-wash); border-color: var(--ochre); box-shadow: inset 0 -2px 0 var(--ochre); }
.svg-wrap svg { max-width: 100%; height: auto; display: block; margin: 0 auto; }
.kit-params { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.kit-param-chip { font-family: var(--font-mono); font-size: 12px; padding: 3px 8px; border-radius: 6px; border: 1px solid var(--border); background: var(--ochre-wash); }
.pitfall { background: var(--warn-bg); color: var(--warn-fg); border: 1px solid var(--border); border-left: 3px solid var(--primary); border-radius: 10px; padding: 10px 14px; }
.divider { border-top: 1px dashed var(--border); margin-top: 12px; padding-top: 10px; }
body[data-answers-hidden="true"] .answer-body:not([data-local-reveal="true"]) { filter: blur(7px); opacity: 0.42; user-select: none; }
.karaoke { margin-top: 16px; background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; }
.words { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 10px; line-height: 1.8; }
.k-word { padding: 1px 4px; border-radius: 4px; }
.k-word[data-active="true"] { background: var(--ochre-wash); box-shadow: inset 0 -2px 0 var(--ochre); font-weight: 600; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pill { position: fixed; right: 16px; bottom: 16px; display: flex; flex-wrap: wrap; gap: 6px; padding: 6px 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--card); }
button { font: inherit; font-size: 12.5px; color: var(--fg); background: transparent; border: 1px solid var(--border); border-radius: 999px; padding: 5px 10px; min-height: 28px; cursor: pointer; }
button[aria-pressed="true"] { border-color: var(--primary); color: var(--primary); background: var(--ochre-wash); font-weight: 600; }
input[type="range"] { flex: 1; min-width: 140px; accent-color: var(--primary); }
@media (prefers-reduced-motion: reduce) {
  body, .answer-body { transition: none; }
}
</style>
</head>
<body data-paper="${escapeHtml(paperSurface)}" data-answers-hidden="false">
<main class="shell">
  <header class="topbar">
    <h1 class="title">${escapeHtml(safeTitle)}</h1>
    <span class="badge" id="frame-indicator">${escapeHtml(uiLabels.offlineBadge)}</span>
  </header>
  <section class="stage" id="frame-stage"></section>
  <section class="karaoke">
    <div class="words" id="karaoke-words"></div>
    <div class="row">
      <button type="button" id="btn-prev">${escapeHtml(uiLabels.prev)}</button>
      <button type="button" id="btn-play" aria-pressed="false">${escapeHtml(uiLabels.play)}</button>
      <button type="button" id="btn-next">${escapeHtml(uiLabels.next)}</button>
      <input type="range" id="scrubber" min="0" max="1000" value="0" aria-label="Timeline">
      <span id="time-readout" style="font-family:var(--font-mono);font-size:12px;color:var(--muted);">0.0s</span>
    </div>
  </section>
</main>
<aside class="pill" role="toolbar" aria-label="Offline Canvas Controls">
  ${includeAnswerMask ? `<button type="button" id="btn-eye" aria-pressed="false">${escapeHtml(uiLabels.eyeHide)}</button>` : ""}
  <button type="button" data-paper-btn="warm-parchment">${escapeHtml(uiLabels.parchment)}</button>
  <button type="button" data-paper-btn="warm-grid">${escapeHtml(uiLabels.grid)}</button>
  <button type="button" data-paper-btn="dark-study-grid">${escapeHtml(uiLabels.darkStudy)}</button>
</aside>
<script type="application/json" id="lucern-offline-scene">${payloadJson}</script>
<script type="application/json" id="lucern-offline-labels">${labelsJson}</script>
<script>
(function() {
  var scene = JSON.parse(document.getElementById("lucern-offline-scene").textContent || "{}");
  var labels = JSON.parse(document.getElementById("lucern-offline-labels").textContent || "{}");
  var frames = Array.isArray(scene.frames) ? scene.frames : [];
  var frameIdx = 0, currentMs = 0, playing = false, timer = null, lastTick = 0;
  var stage = document.getElementById("frame-stage");
  var indicator = document.getElementById("frame-indicator");
  var wordsEl = document.getElementById("karaoke-words");
  var scrubber = document.getElementById("scrubber");
  var timeEl = document.getElementById("time-readout");
  var btnPlay = document.getElementById("btn-play");
  var btnEye = document.getElementById("btn-eye");
  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function setPaper(p) {
    document.body.setAttribute("data-paper", p);
    document.querySelectorAll("[data-paper-btn]").forEach(function(b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-paper-btn") === p ? "true" : "false");
    });
  }
  function stopPlay() {
    playing = false;
    if (timer) { clearInterval(timer); timer = null; }
    btnPlay.setAttribute("aria-pressed", "false");
    btnPlay.textContent = labels.play;
  }
  function easeKit(t, mode) {
    var c = Math.max(0, Math.min(1, t));
    if (mode === "linear") return c;
    if (mode === "ease_out") return 1 - Math.pow(1 - c, 3);
    return c < 0.5 ? 4 * c * c * c : 1 - Math.pow(-2 * c + 2, 3) / 2;
  }
  function sync() {
    var f = frames[frameIdx]; if (!f) return;
    var dur = Math.max(1, f.duration_ms || 1000);
    scrubber.max = String(dur);
    scrubber.value = String(Math.min(dur, Math.round(currentMs)));
    timeEl.textContent = (currentMs / 1000).toFixed(1) + "s / " + (dur / 1000).toFixed(1) + "s";
    var activeFormula = null;
    var wordNodes = Array.from(wordsEl.querySelectorAll(".k-word"));
    var activeIdx = -1;
    for (var wi = 0; wi < wordNodes.length; wi += 1) {
      var ws = Number(wordNodes[wi].getAttribute("data-start") || 0);
      var we = Number(wordNodes[wi].getAttribute("data-end") || 0);
      var isLast = wi === wordNodes.length - 1;
      if ((isLast && currentMs >= ws && currentMs <= we) || (!isLast && currentMs >= ws && currentMs < we)) {
        activeIdx = wi;
        break;
      }
    }
    if (activeIdx < 0) {
      for (var wj = 0; wj < wordNodes.length; wj += 1) {
        var s2 = Number(wordNodes[wj].getAttribute("data-start") || 0);
        var e2 = Number(wordNodes[wj].getAttribute("data-end") || 0);
        if (currentMs >= s2 && currentMs <= e2) { activeIdx = wj; break; }
      }
    }
    wordNodes.forEach(function(el, idx) {
      var on = idx === activeIdx;
      el.setAttribute("data-active", on ? "true" : "false");
      if (on && el.getAttribute("data-formula")) activeFormula = el.getAttribute("data-formula");
    });
    stage.querySelectorAll(".formula-pill").forEach(function(p) {
      p.setAttribute("data-active", activeFormula && p.getAttribute("data-token-id") === activeFormula ? "true" : "false");
    });
    var kitInterps = f.kit_param_interpolations || [];
    if (kitInterps.length) {
      stage.querySelectorAll(".kit-params").forEach(function(prow) {
        var bid = prow.getAttribute("data-block-id") || "";
        var sid = prow.getAttribute("data-scene-id") || "";
        var tid = prow.getAttribute("data-template-id") || "";
        var matching = kitInterps.filter(function(it) {
          return it.block_id ? it.block_id === bid : (it.kit_id === sid || it.kit_id === tid || it.kit_id === bid);
        });
        if (!matching.length) return;
        var byParam = {};
        matching.forEach(function(it) {
          if (!byParam[it.param_name]) byParam[it.param_name] = [];
          byParam[it.param_name].push(it);
        });
        Object.keys(byParam).forEach(function(pName) {
          var segs = byParam[pName].slice().sort(function(a, b) { return (a.start_ms - b.start_ms) || (a.end_ms - b.end_ms); });
          var first = segs[0], last = segs[segs.length - 1], val;
          if (reduced || currentMs >= last.end_ms) {
            val = last.to_value;
          } else if (currentMs <= first.start_ms) {
            val = first.from_value;
          } else {
            var activeSeg = first;
            for (var si = 0; si < segs.length; si += 1) {
              if (segs[si].start_ms <= currentMs) activeSeg = segs[si]; else break;
            }
            if (currentMs >= activeSeg.end_ms || activeSeg.end_ms <= activeSeg.start_ms) {
              val = activeSeg.to_value;
            } else {
              var r = (currentMs - activeSeg.start_ms) / Math.max(1, activeSeg.end_ms - activeSeg.start_ms);
              val = activeSeg.from_value + (activeSeg.to_value - activeSeg.from_value) * easeKit(r, activeSeg.easing);
            }
          }
          var rounded = Math.round(val * 100) / 100;
          var found = false;
          prow.querySelectorAll(".kit-param-chip").forEach(function(chip) {
            if (chip.getAttribute("data-param-name") === pName) {
              chip.textContent = pName + " = " + String(rounded);
              found = true;
            }
          });
          if (!found) {
            var newChip = document.createElement("span");
            newChip.className = "kit-param-chip";
            newChip.setAttribute("data-param-name", pName);
            newChip.textContent = pName + " = " + String(rounded);
            prow.appendChild(newChip);
          }
        });
      });
    }
    var idNodes = Array.from(stage.querySelectorAll("svg [id]"));
    var drawableShapes = Array.from(stage.querySelectorAll("svg path, svg line, svg polyline, svg polygon, svg circle, svg ellipse, svg rect")).filter(function(el) {
      return !el.closest("defs, clipPath, mask, marker, pattern, symbol");
    });
    (f.svg_stroke_reveals || []).forEach(function(rev) {
      var targetId = String(rev.element_id || "");
      var target = idNodes.find(function(n) { return n.getAttribute("id") === targetId; });
      if (!target) {
        var m = /_stroke_(\d+)$/.exec(targetId);
        if (m) {
          var idx = Number(m[1]) - 1;
          if (idx >= 0 && idx < drawableShapes.length) target = drawableShapes[idx];
        }
      }
      if (!target) return;
      var len = Number(rev.path_length_hint || 320);
      if (typeof target.getTotalLength === "function") {
        try {
          var measured = target.getTotalLength();
          if (Number.isFinite(measured) && measured > 0) len = measured;
        } catch (e) {}
      }
      var ratio = reduced ? 1 : Math.max(0, Math.min(1, (currentMs - rev.start_ms) / Math.max(1, rev.duration_ms)));
      target.setAttribute("stroke-dasharray", String(Math.round(len * 100) / 100));
      target.setAttribute("stroke-dashoffset", String(Math.round(len * (1 - ratio) * 100) / 100));
    });
  }
  function render() {
    var f = frames[frameIdx];
    stage.textContent = ""; wordsEl.textContent = "";
    if (!f) return;
    indicator.textContent = (frameIdx + 1) + " / " + frames.length + " · " + (f.keypoint || "");
    (f.blocks || []).forEach(function(b) {
      var card = document.createElement("article");
      card.className = "card";
      if (b.kind === "concept_heading") {
        var h = document.createElement("h2"); h.textContent = b.title || ""; card.appendChild(h);
        if (b.subtitle) { var sub = document.createElement("p"); sub.textContent = b.subtitle; sub.style.color = "var(--muted)"; card.appendChild(sub); }
      } else if (b.kind === "board_markdown") {
        if (b.tone === "pitfall") { card.className = "pitfall"; var st = document.createElement("strong"); st.textContent = labels.pitfallLabel; card.appendChild(st); }
        var p = document.createElement("p"); p.textContent = b.markdown || ""; card.appendChild(p);
      } else if (b.kind === "diagram_svg" && b.svg) {
        var wrap = document.createElement("div"); wrap.className = "svg-wrap";
        var doc = new DOMParser().parseFromString(b.svg, "image/svg+xml");
        if (doc.documentElement && doc.documentElement.nodeName.toLowerCase() === "svg" && !doc.querySelector("parsererror")) {
          wrap.appendChild(document.importNode(doc.documentElement, true));
        }
        card.appendChild(wrap);
        if (b.caption) { var cap = document.createElement("p"); cap.textContent = b.caption; cap.style.color = "var(--muted)"; card.appendChild(cap); }
      } else if (b.kind === "micro_chart") {
        var mh = document.createElement("h2"); mh.textContent = b.title || ""; card.appendChild(mh);
        if (b.hero_formula) { var fh = document.createElement("div"); fh.className = "formula-hero"; fh.textContent = b.hero_formula; card.appendChild(fh); }
        if (Array.isArray(b.formula_items) && b.formula_items.length) {
          var row = document.createElement("div"); row.className = "formula-tokens";
          b.formula_items.forEach(function(it) {
            var pill = document.createElement("span"); pill.className = "formula-pill";
            pill.setAttribute("data-token-id", it.token_id || "");
            pill.textContent = (it.symbol || "") + " · " + (it.role || "");
            row.appendChild(pill);
          });
          card.appendChild(row);
        }
        if (b.trap_zh) {
          var tp = document.createElement("div"); tp.className = "pitfall divider"; tp.textContent = b.trap_zh; card.appendChild(tp);
        }
      } else if (b.kind === "kit_lab") {
        var kh = document.createElement("h2"); kh.textContent = b.title || "Interactive Lab"; card.appendChild(kh);
        var entries = b.params ? Object.entries(b.params) : [];
        var hasInterp = (f.kit_param_interpolations || []).some(function(it) {
          return it.block_id ? it.block_id === (b.id || "") : (it.kit_id === (b.scene_id || "") || it.kit_id === (b.template_id || "") || it.kit_id === (b.id || ""));
        });
        if (entries.length || hasInterp) {
          var prow = document.createElement("div"); prow.className = "kit-params";
          prow.setAttribute("data-block-id", b.id || "");
          prow.setAttribute("data-scene-id", b.scene_id || "");
          prow.setAttribute("data-template-id", b.template_id || "");
          entries.forEach(function(pair) {
            var chip = document.createElement("span"); chip.className = "kit-param-chip";
            chip.setAttribute("data-param-name", pair[0]);
            chip.textContent = pair[0] + " = " + String(pair[1]);
            prow.appendChild(chip);
          });
          card.appendChild(prow);
        }
      } else if (b.kind === "quick_check_anchor") {
        var qp = document.createElement("p"); qp.textContent = b.prompt || ""; card.appendChild(qp);
      }
      stage.appendChild(card);
    });
    if (f.quick_check) {
      var qc = document.createElement("article"); qc.className = "card";
      var q = document.createElement("p"); q.textContent = f.quick_check.question || ""; qc.appendChild(q);
      var d = document.createElement("div"); d.className = "divider";
      var lbl = document.createElement("strong"); lbl.textContent = labels.answerLabel + ": ";
      var ans = document.createElement("span"); ans.className = "answer-body"; ans.textContent = f.quick_check.answer || "";
      d.appendChild(lbl); d.appendChild(ans); qc.appendChild(d); stage.appendChild(qc);
    }
    (f.word_timings || []).forEach(function(wt) {
      var sp = document.createElement("span"); sp.className = "k-word"; sp.textContent = wt.word || "";
      sp.setAttribute("data-start", String(wt.start_ms || 0)); sp.setAttribute("data-end", String(wt.end_ms || 0));
      if (wt.formula_token_id) sp.setAttribute("data-formula", wt.formula_token_id);
      wordsEl.appendChild(sp);
    });
    currentMs = 0; sync();
  }
  document.getElementById("btn-prev").addEventListener("click", function() { stopPlay(); if (frameIdx > 0) { frameIdx -= 1; render(); } });
  document.getElementById("btn-next").addEventListener("click", function() { stopPlay(); if (frameIdx < frames.length - 1) { frameIdx += 1; render(); } });
  scrubber.addEventListener("input", function() { currentMs = Number(scrubber.value || 0); sync(); });
  btnPlay.addEventListener("click", function() {
    if (playing) { stopPlay(); return; }
    var f = frames[frameIdx]; if (!f) return;
    var dur = Math.max(1, f.duration_ms || 1000);
    if (currentMs >= dur) { currentMs = 0; sync(); }
    playing = true; btnPlay.setAttribute("aria-pressed", "true"); btnPlay.textContent = labels.pause; lastTick = Date.now();
    timer = setInterval(function() {
      var now = Date.now(); currentMs += (now - lastTick); lastTick = now;
      var frameDur = Math.max(1, f.duration_ms || 1000);
      if (currentMs >= frameDur) { currentMs = frameDur; sync(); stopPlay(); } else { sync(); }
    }, 80);
  });
  if (btnEye) {
    btnEye.addEventListener("click", function() {
      var next = document.body.getAttribute("data-answers-hidden") !== "true";
      document.body.setAttribute("data-answers-hidden", next ? "true" : "false");
      btnEye.setAttribute("aria-pressed", next ? "true" : "false");
      btnEye.textContent = next ? labels.eyeReveal : labels.eyeHide;
    });
  }
  document.querySelectorAll("[data-paper-btn]").forEach(function(b) {
    b.addEventListener("click", function() { setPaper(b.getAttribute("data-paper-btn") || "warm-parchment"); });
  });
  window.addEventListener("keydown", function(ev) {
    var active = document.activeElement;
    if (active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName)) return;
    if (ev.key === "ArrowLeft") { stopPlay(); if (frameIdx > 0) { frameIdx -= 1; render(); } }
    if (ev.key === "ArrowRight") { stopPlay(); if (frameIdx < frames.length - 1) { frameIdx += 1; render(); } }
  });
  setPaper(scene.paperSurface || "warm-parchment");
  render();
})();
</script>
</body>
</html>
`;
}

// ============================================================================
// Lightweight Zero-Dependency Pure-TypeScript ISO-BMFF AVC (H.264) MP4 Muxer
// ============================================================================

interface EncodedMp4Sample {
  data: Uint8Array;
  durationTicks: number;
  isKey: boolean;
}

function asciiBytes(text: string): Uint8Array {
  const out = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i += 1) {
    out[i] = text.charCodeAt(i) & 0xff;
  }
  return out;
}

function concatBytes(parts: readonly Uint8Array[]): Uint8Array {
  let total = 0;
  for (const p of parts) total += p.byteLength;
  const out = new Uint8Array(total);
  let offset = 0;
  for (const p of parts) {
    out.set(p, offset);
    offset += p.byteLength;
  }
  return out;
}

function u32be(v: number): Uint8Array {
  const buf = new Uint8Array(4);
  new DataView(buf.buffer).setUint32(0, v >>> 0, false);
  return buf;
}

function u16be(v: number): Uint8Array {
  const buf = new Uint8Array(2);
  new DataView(buf.buffer).setUint16(0, v & 0xffff, false);
  return buf;
}

function mp4Box(type: string, ...payloads: Uint8Array[]): Uint8Array {
  const body = concatBytes(payloads);
  return concatBytes([u32be(8 + body.byteLength), asciiBytes(type), body]);
}

function mp4FullBox(
  type: string,
  version: number,
  flags: number,
  ...payloads: Uint8Array[]
): Uint8Array {
  const vf = new Uint8Array(4);
  vf[0] = version & 0xff;
  vf[1] = (flags >>> 16) & 0xff;
  vf[2] = (flags >>> 8) & 0xff;
  vf[3] = flags & 0xff;
  return mp4Box(type, vf, ...payloads);
}

function identityMatrix36(): Uint8Array {
  return concatBytes([
    u32be(0x00010000),
    u32be(0),
    u32be(0),
    u32be(0),
    u32be(0x00010000),
    u32be(0),
    u32be(0),
    u32be(0),
    u32be(0x40000000),
  ]);
}

/**
 * Pure TypeScript ISO-BMFF (ISO/IEC 14496-12) MP4 container muxer for H.264/AVC
 * video tracks encoded by WebCodecs `VideoEncoder`.
 */
export class IsoBmffAvcMp4Muxer {
  private readonly width: number;
  private readonly height: number;
  private readonly timescale = 90000;
  private readonly samples: EncodedMp4Sample[] = [];
  private avccPayload: Uint8Array | null = null;

  constructor(width: number, height: number) {
    this.width = Math.max(2, Math.round(width));
    this.height = Math.max(2, Math.round(height));
  }

  setDecoderConfigDescription(
    description: AllowSharedBufferSource | undefined | null,
  ): void {
    if (!description) return;
    if (ArrayBuffer.isView(description)) {
      const view = new Uint8Array(
        description.buffer,
        description.byteOffset,
        description.byteLength,
      );
      this.avccPayload = new Uint8Array(view);
      return;
    }
    this.avccPayload = new Uint8Array(new Uint8Array(description));
  }

  get sampleCount(): number {
    return this.samples.length;
  }

  addSample(data: Uint8Array, durationUs: number, isKey: boolean): void {
    const ticks = Math.max(1, Math.round((durationUs * this.timescale) / 1_000_000));
    this.samples.push({ data, durationTicks: ticks, isKey });
  }

  finalize(): Uint8Array {
    const ftyp = mp4Box(
      "ftyp",
      asciiBytes("isom"),
      u32be(0x00000200),
      asciiBytes("isom"),
      asciiBytes("iso2"),
      asciiBytes("avc1"),
      asciiBytes("mp41"),
    );

    const mdatPayload = concatBytes(this.samples.map((s) => s.data));
    const mdat = mp4Box("mdat", mdatPayload);
    const mdatDataOffset = ftyp.byteLength + 8;

    const totalDuration = Math.max(
      1,
      this.samples.reduce((sum, s) => sum + s.durationTicks, 0),
    );

    // mvhd (version 0)
    const mvhd = mp4FullBox(
      "mvhd",
      0,
      0,
      u32be(0), // creation_time
      u32be(0), // modification_time
      u32be(this.timescale),
      u32be(totalDuration),
      u32be(0x00010000), // rate 1.0
      u16be(0x0100), // volume 1.0
      new Uint8Array(10), // reserved
      identityMatrix36(),
      new Uint8Array(24), // pre_defined
      u32be(2), // next_track_ID
    );

    // tkhd (version 0, flags=3 enabled+in_movie)
    const tkhd = mp4FullBox(
      "tkhd",
      0,
      3,
      u32be(0), // creation_time
      u32be(0), // modification_time
      u32be(1), // track_ID
      u32be(0), // reserved
      u32be(totalDuration),
      new Uint8Array(8), // reserved
      u16be(0), // layer
      u16be(0), // alternate_group
      u16be(0), // volume (video = 0)
      u16be(0), // reserved
      identityMatrix36(),
      u32be(this.width << 16),
      u32be(this.height << 16),
    );

    // mdhd (version 0)
    const mdhd = mp4FullBox(
      "mdhd",
      0,
      0,
      u32be(0),
      u32be(0),
      u32be(this.timescale),
      u32be(totalDuration),
      u16be(0x55c4), // 'und'
      u16be(0),
    );

    // hdlr
    const hdlr = mp4FullBox(
      "hdlr",
      0,
      0,
      u32be(0),
      asciiBytes("vide"),
      new Uint8Array(12),
      asciiBytes("Lucern VideoHandler\0"),
    );

    // vmhd
    const vmhd = mp4FullBox("vmhd", 0, 1, new Uint8Array(8));

    // dinf -> dref -> url
    const dref = mp4FullBox("dref", 0, 0, u32be(1), mp4FullBox("url ", 0, 1));
    const dinf = mp4Box("dinf", dref);

    // avcC (decoder configuration record)
    const avccBytes =
      this.avccPayload && this.avccPayload.byteLength >= 7
        ? this.avccPayload
        : new Uint8Array([1, 0x42, 0xe0, 0x28, 0xff, 0xe0, 0x00]);
    const avcc = mp4Box("avcC", avccBytes);

    // avc1 visual sample entry
    const compressorName = new Uint8Array(32);
    const avc1 = mp4Box(
      "avc1",
      new Uint8Array(6), // reserved
      u16be(1), // data_reference_index
      u16be(0), // pre_defined
      u16be(0), // reserved
      new Uint8Array(12), // pre_defined
      u16be(this.width),
      u16be(this.height),
      u32be(0x00480000), // 72 dpi horiz
      u32be(0x00480000), // 72 dpi vert
      u32be(0), // reserved
      u16be(1), // frame_count
      compressorName,
      u16be(0x0018), // depth 24
      u16be(0xffff), // pre_defined -1
      avcc,
    );

    const stsd = mp4FullBox("stsd", 0, 0, u32be(1), avc1);

    // stts (run-length encoded sample durations)
    const sttsRuns: Array<{ count: number; delta: number }> = [];
    for (const s of this.samples) {
      const last = sttsRuns[sttsRuns.length - 1];
      if (last && last.delta === s.durationTicks) {
        last.count += 1;
      } else {
        sttsRuns.push({ count: 1, delta: s.durationTicks });
      }
    }
    const sttsParts: Uint8Array[] = [u32be(sttsRuns.length)];
    for (const run of sttsRuns) {
      sttsParts.push(u32be(run.count), u32be(run.delta));
    }
    const stts = mp4FullBox("stts", 0, 0, ...sttsParts);

    // stss (keyframe indices, 1-based; omit per ISO 14496-12 if empty)
    const keyIndices: number[] = [];
    this.samples.forEach((s, idx) => {
      if (s.isKey) keyIndices.push(idx + 1);
    });
    const stss =
      keyIndices.length > 0
        ? mp4FullBox(
            "stss",
            0,
            0,
            u32be(keyIndices.length),
            ...keyIndices.map((k) => u32be(k)),
          )
        : null;

    // stsc (1 chunk holding all samples)
    const stsc =
      this.samples.length > 0
        ? mp4FullBox(
            "stsc",
            0,
            0,
            u32be(1),
            u32be(1),
            u32be(this.samples.length),
            u32be(1),
          )
        : mp4FullBox("stsc", 0, 0, u32be(0));

    // stsz
    const stszParts: Uint8Array[] = [u32be(0), u32be(this.samples.length)];
    for (const s of this.samples) stszParts.push(u32be(s.data.byteLength));
    const stsz = mp4FullBox("stsz", 0, 0, ...stszParts);

    // stco (single chunk at mdatDataOffset)
    const stco =
      this.samples.length > 0
        ? mp4FullBox("stco", 0, 0, u32be(1), u32be(mdatDataOffset))
        : mp4FullBox("stco", 0, 0, u32be(0));

    const stblChildren: Uint8Array[] = stss
      ? [stsd, stts, stss, stsc, stsz, stco]
      : [stsd, stts, stsc, stsz, stco];
    const stbl = mp4Box("stbl", ...stblChildren);
    const minf = mp4Box("minf", vmhd, dinf, stbl);
    const mdia = mp4Box("mdia", mdhd, hdlr, minf);
    const trak = mp4Box("trak", tkhd, mdia);
    const moov = mp4Box("moov", mvhd, trak);

    return concatBytes([ftyp, mdat, moov]);
  }
}

// ============================================================================
// Detached Canvas 1080p Renderer & Feature-Detected Export Pipeline
// ============================================================================

interface CanvasThemePalette {
  bg: string;
  card: string;
  fg: string;
  muted: string;
  border: string;
  primary: string;
  ochre: string;
  ochreWash: string;
}

const CANVAS_PALETTES: Record<OfflinePaperSurface, CanvasThemePalette> = {
  "warm-parchment": {
    bg: "#f7f5f0",
    card: "#ffffff",
    fg: "#1e1b18",
    muted: "#6e665d",
    border: "#e3ddd1",
    primary: "#a84b18",
    ochre: "#8f5b0a",
    ochreWash: "#fbf3e0",
  },
  "warm-grid": {
    bg: "#f7f5f0",
    card: "#ffffff",
    fg: "#1e1b18",
    muted: "#6e665d",
    border: "#ddd6c7",
    primary: "#a84b18",
    ochre: "#8f5b0a",
    ochreWash: "#fbf3e0",
  },
  "dark-study-grid": {
    bg: "#16181d",
    card: "#20232b",
    fg: "#e8e5df",
    muted: "#a39b90",
    border: "#323744",
    primary: "#e0834f",
    ochre: "#e6b450",
    ochreWash: "#332612",
  },
};

function createDetachedCanvas(
  width: number,
  height: number,
): {
  canvas: OffscreenCanvas | HTMLCanvasElement;
  ctx: OffscreenCanvasRenderingContext2D | CanvasRenderingContext2D;
} | null {
  if (typeof OffscreenCanvas === "function") {
    try {
      const oc = new OffscreenCanvas(width, height);
      const ctx = oc.getContext("2d");
      if (ctx) return { canvas: oc, ctx };
    } catch {
      /* fall through to HTMLCanvasElement */
    }
  }
  if (typeof document !== "undefined" && typeof document.createElement === "function") {
    try {
      const c = document.createElement("canvas");
      c.width = width;
      c.height = height;
      const ctx = c.getContext("2d");
      if (ctx) return { canvas: c, ctx };
    } catch {
      return null;
    }
  }
  return null;
}

function applyKitEasing(
  tRaw: number,
  easing: KitParamInterpolation["easing"] = "ease_in_out",
): number {
  const t = Math.min(1, Math.max(0, Number.isFinite(tRaw) ? tRaw : 0));
  if (easing === "linear") return t;
  if (easing === "ease_out") return 1 - (1 - t) ** 3;
  return t < 0.5 ? 4 * t * t * t : 1 - ((-2 * t + 2) ** 3) / 2;
}

function resolveKitParamsAtMs(
  block: WhiteboardKitLabBlock,
  interpolations: readonly KitParamInterpolation[],
  localMs: number,
): Record<string, string | number | boolean | null> {
  const resolved: Record<string, string | number | boolean | null> = {
    ...(block.params || {}),
  };
  if (!interpolations.length) return resolved;

  const matching = interpolations.filter((item) => {
    if (item.block_id) {
      return item.block_id === block.id;
    }
    return (
      item.kit_id === block.scene_id ||
      item.kit_id === block.template_id ||
      item.kit_id === block.id
    );
  });
  if (!matching.length) return resolved;

  const safeMs = Math.max(0, Number.isFinite(localMs) ? localMs : 0);
  const byParam = new Map<string, KitParamInterpolation[]>();
  for (const item of matching) {
    const list = byParam.get(item.param_name) ?? [];
    list.push(item);
    byParam.set(item.param_name, list);
  }

  const interpolatedValues = new Map<string, number>();
  for (const [paramName, segs] of byParam.entries()) {
    const ordered = [...segs].sort(
      (a, b) => a.start_ms - b.start_ms || a.end_ms - b.end_ms,
    );
    const first = ordered[0];
    const last = ordered[ordered.length - 1];
    let val: number;
    if (safeMs <= first.start_ms) {
      val = first.from_value;
    } else if (safeMs >= last.end_ms) {
      val = last.to_value;
    } else {
      let active = first;
      for (const seg of ordered) {
        if (seg.start_ms <= safeMs) {
          active = seg;
        } else {
          break;
        }
      }
      if (safeMs >= active.end_ms || active.end_ms <= active.start_ms) {
        val = active.to_value;
      } else {
        const raw =
          (safeMs - active.start_ms) / Math.max(1, active.end_ms - active.start_ms);
        const eased = applyKitEasing(raw, active.easing ?? "ease_in_out");
        val = active.from_value + (active.to_value - active.from_value) * eased;
      }
    }
    interpolatedValues.set(paramName, Math.round(val * 100) / 100);
  }

  const orderedResolved: Record<string, string | number | boolean | null> = {};
  for (const [paramName, val] of interpolatedValues.entries()) {
    orderedResolved[paramName] = val;
  }
  for (const [k, v] of Object.entries(resolved)) {
    if (!(k in orderedResolved)) {
      orderedResolved[k] = v;
    }
  }
  return orderedResolved;
}

function drawMotionSceneFrame(
  ctx: OffscreenCanvasRenderingContext2D | CanvasRenderingContext2D,
  frame: MotionSceneFrame,
  frameIndex: number,
  totalFrames: number,
  localMs: number,
  width: number,
  height: number,
  paperSurface: OfflinePaperSurface,
): void {
  const palette = CANVAS_PALETTES[paperSurface];
  const scale = width / 1920;

  ctx.save();
  ctx.fillStyle = palette.bg;
  ctx.fillRect(0, 0, width, height);

  // Draw subtle notebook grid on grid themes
  if (paperSurface === "warm-grid" || paperSurface === "dark-study-grid") {
    ctx.strokeStyle = palette.border;
    ctx.lineWidth = Math.max(1, scale);
    ctx.globalAlpha = 0.35;
    const step = Math.round(48 * scale);
    ctx.beginPath();
    for (let x = step; x < width; x += step) {
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
    }
    for (let y = step; y < height; y += step) {
      ctx.moveTo(0, y);
      ctx.lineTo(width, y);
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  // Header band
  const padX = Math.round(84 * scale);
  const padY = Math.round(64 * scale);
  ctx.fillStyle = palette.primary;
  ctx.font = `600 ${Math.round(28 * scale)}px sans-serif`;
  ctx.fillText(
    `${frameIndex + 1} / ${totalFrames}`,
    padX,
    padY + Math.round(28 * scale),
  );

  ctx.fillStyle = palette.fg;
  ctx.font = `600 ${Math.round(44 * scale)}px serif`;
  ctx.fillText(
    scrubSensitiveText(frame.keypoint_zh || "").slice(0, 44),
    padX + Math.round(130 * scale),
    padY + Math.round(32 * scale),
  );

  // Content cards
  let cursorY = padY + Math.round(88 * scale);
  const cardW = width - padX * 2;
  const maxContentY = height - Math.round(200 * scale);
  for (const block of frame.blocks || []) {
    if (cursorY >= maxContentY) break;
    const cardH = Math.round(140 * scale);
    ctx.fillStyle = palette.card;
    ctx.strokeStyle = palette.border;
    ctx.lineWidth = Math.max(1, Math.round(2 * scale));
    ctx.fillRect(padX, cursorY, cardW, cardH);
    ctx.strokeRect(padX, cursorY, cardW, cardH);

    let line1 = "";
    let line2 = "";
    if (block.kind === "concept_heading") {
      line1 = block.title;
      line2 = block.subtitle || "";
    } else if (block.kind === "board_markdown") {
      const parts = scrubSensitiveText(block.markdown).split(/\r?\n/).filter(Boolean);
      line1 = parts[0] || "";
      line2 = parts[1] || "";
    } else if (block.kind === "micro_chart") {
      line1 = block.title_zh;
      line2 =
        block.normalized_spec?.kind === "formula_anatomy_card"
          ? block.normalized_spec.hero_formula_latex
          : block.subtitle_zh || "";
    } else if (block.kind === "diagram_svg") {
      line1 = block.caption || "Diagram";
    } else if (block.kind === "kit_lab") {
      line1 = block.title || block.template_id || "Interactive Lab";
      const activeParams = resolveKitParamsAtMs(
        block,
        frame.kit_param_interpolations || [],
        localMs,
      );
      const paramPairs = Object.entries(activeParams)
        .slice(0, 4)
        .map(([k, v]) => `${k}=${String(v)}`);
      line2 = paramPairs.join("  ·  ");
    } else if (block.kind === "quick_check_anchor") {
      line1 = block.prompt;
    }

    ctx.fillStyle = palette.fg;
    ctx.font = `600 ${Math.round(30 * scale)}px sans-serif`;
    ctx.fillText(
      scrubSensitiveText(line1).slice(0, 64),
      padX + Math.round(28 * scale),
      cursorY + Math.round(54 * scale),
    );
    if (line2) {
      ctx.fillStyle = palette.muted;
      ctx.font = `400 ${Math.round(24 * scale)}px sans-serif`;
      ctx.fillText(
        scrubSensitiveText(line2).slice(0, 74),
        padX + Math.round(28 * scale),
        cursorY + Math.round(102 * scale),
      );
    }
    cursorY += cardH + Math.round(24 * scale);
  }

  // Karaoke footer bar with warm-gold active span
  const footerY = height - Math.round(140 * scale);
  const footerH = Math.round(92 * scale);
  ctx.fillStyle = palette.card;
  ctx.strokeStyle = palette.border;
  ctx.fillRect(padX, footerY, cardW, footerH);
  ctx.strokeRect(padX, footerY, cardW, footerH);

  const timings = frame.word_timings || [];
  let activeWord: WordTimingSpan | undefined;
  for (let i = 0; i < timings.length; i += 1) {
    const w = timings[i];
    const isLast = i === timings.length - 1;
    if (isLast ? localMs >= w.start_ms && localMs <= w.end_ms : localMs >= w.start_ms && localMs < w.end_ms) {
      activeWord = w;
      break;
    }
  }
  if (!activeWord) {
    activeWord = timings.find((w) => localMs >= w.start_ms && localMs <= w.end_ms);
  }
  const subtitleLine = scrubSensitiveText(
    activeWord?.word ||
      frame.narration?.subtitle_zh ||
      frame.narration?.spoken_narration_zh ||
      "",
  ).slice(0, 68);
  if (activeWord) {
    ctx.fillStyle = palette.ochreWash;
    ctx.fillRect(
      padX + Math.round(20 * scale),
      footerY + Math.round(16 * scale),
      cardW - Math.round(40 * scale),
      Math.round(52 * scale),
    );
    ctx.fillStyle = palette.ochre;
    ctx.fillRect(
      padX + Math.round(20 * scale),
      footerY + Math.round(64 * scale),
      cardW - Math.round(40 * scale),
      Math.round(4 * scale),
    );
  }
  ctx.fillStyle = palette.fg;
  ctx.font = `500 ${Math.round(28 * scale)}px sans-serif`;
  ctx.fillText(
    subtitleLine,
    padX + Math.round(34 * scale),
    footerY + Math.round(52 * scale),
  );

  // Frame progress line
  const ratio = Math.min(1, Math.max(0, localMs / Math.max(1, frame.duration_ms)));
  ctx.fillStyle = palette.primary;
  ctx.fillRect(padX, height - Math.round(32 * scale), Math.round(cardW * ratio), Math.round(6 * scale));

  ctx.restore();
}

function yieldToMainThread(): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, 0);
  });
}

function waitCaptureSlice(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) return Promise.resolve();
  return new Promise((resolve) => {
    const done = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
      resolve();
    };
    const onAbort = () => {
      clearTimeout(timer);
      done();
    };
    const timer = setTimeout(done, Math.max(0, ms));
    if (signal) signal.addEventListener("abort", onAbort, { once: true });
  });
}

function makeFilename(deckId: string, ext: string): string {
  const safeStem =
    String(deckId || "lucern-lecture")
      .replace(FILENAME_SAFE_RE, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 48) || "lucern-lecture";
  return `${safeStem}.${ext}`;
}

function buildHtmlFallbackResult(
  scene: MotionSceneDeck,
  options: ExportLectureMp4Options,
  width: number,
  height: number,
  fps: number,
  reason: string,
): LectureExportResult {
  const html = buildOfflineInteractiveHtml(scene, {
    title: options.title,
    paperSurface: options.paperSurface,
    language: options.language,
  });
  const encoded = new TextEncoder().encode(html);
  const blob = new Blob([encoded], { type: "text/html;charset=utf-8" });
  options.onProgress?.({
    phase: "fallback",
    progress: 0.9,
    frameIndex: scene.frames.length,
    totalFrames: scene.frames.length,
    encodedVideoFrames: 0,
    totalVideoFrames: 0,
  });
  options.onProgress?.({
    phase: "done",
    progress: 1,
    frameIndex: scene.frames.length,
    totalFrames: scene.frames.length,
    encodedVideoFrames: 0,
    totalVideoFrames: 0,
  });
  return {
    ok: true,
    aborted: false,
    degraded: true,
    mode: "offline_html_fallback",
    mimeType: "text/html;charset=utf-8",
    filename: makeFilename(scene.deck_id, "html"),
    blob,
    bytes: encoded,
    html,
    width,
    height,
    fps,
    totalVideoFrames: 0,
    fallbackReason: reason,
  };
}

/**
 * Export a whiteboard lecture deck to 1080p MP4 using native WebCodecs + pure-TS ISO-BMFF
 * muxing (zero FFmpeg / zero TeXLive). Safely degrades to MediaRecorder WebM or self-contained
 * offline interactive HTML when WebCodecs is unsupported in the current runtime.
 */
export async function exportLectureToMp4(
  sceneDeck: ExportableWhiteboardDeck,
  options: ExportLectureMp4Options = {},
): Promise<LectureExportResult> {
  const scene = normalizeDeckToMotionScene(sceneDeck);
  // H.264/AVC requires even frame dimensions
  const width = Math.max(320, Math.round(options.width ?? 1920)) & ~1;
  const height = Math.max(180, Math.round(options.height ?? 1080)) & ~1;
  const fps = Math.max(1, Math.min(60, Math.round(options.fps ?? 30)));
  const bitrate = Math.max(500_000, Math.round(options.bitrate ?? 4_500_000));
  const paperSurface: OfflinePaperSurface =
    options.paperSurface ?? "warm-parchment";
  const yieldEvery = Math.max(1, Math.round(options.yieldEveryFrames ?? 4));
  const maxDurationMs = Math.max(1000, Math.round(options.maxDurationMs ?? 180_000));

  const abortResult = (
    encodedVideoFrames = 0,
    totalVideoFrames = 0,
  ): LectureExportResult => {
    options.onProgress?.({
      phase: "aborted",
      progress: 0,
      frameIndex: 0,
      totalFrames: scene.frames.length,
      encodedVideoFrames,
      totalVideoFrames,
    });
    return {
      ok: false,
      aborted: true,
      degraded: false,
      mode: "aborted",
      mimeType: "",
      filename: "",
      blob: null,
      bytes: null,
      width,
      height,
      fps,
      totalVideoFrames: encodedVideoFrames,
    };
  };

  if (options.signal?.aborted) {
    return abortResult(0, 0);
  }

  options.onProgress?.({
    phase: "preparing",
    progress: 0.02,
    frameIndex: 0,
    totalFrames: scene.frames.length,
    encodedVideoFrames: 0,
    totalVideoFrames: 0,
  });

  if (scene.frames.length === 0) {
    return buildHtmlFallbackResult(
      scene,
      options,
      width,
      height,
      fps,
      "empty_scene_frames",
    );
  }

  // Feature-detect WebCodecs VideoEncoder + VideoFrame
  const g = globalThis as unknown as {
    VideoEncoder?: typeof VideoEncoder;
    VideoFrame?: typeof VideoFrame;
    MediaRecorder?: typeof MediaRecorder;
  };
  const hasWebCodecs =
    typeof g.VideoEncoder === "function" && typeof g.VideoFrame === "function";

  const detached = createDetachedCanvas(width, height);
  if (!detached) {
    return buildHtmlFallbackResult(
      scene,
      options,
      width,
      height,
      fps,
      "canvas_2d_unavailable",
    );
  }

  // Tier 1: Native WebCodecs H.264/AVC -> pure-TS ISO-BMFF MP4
  if (hasWebCodecs && g.VideoEncoder && g.VideoFrame) {
    // Prefer Constrained Baseline (zero B-frames guaranteed) with realtime latencyMode
    // so decode order === presentation order across all hardware/software encoders.
    // Promote Level 4.2 profiles ahead of Level 4.0 when fps > 30 or resolution > 1080p.
    const needsLevel42 = fps > 30 || width * height > 1920 * 1080;
    const candidateCodecs = needsLevel42
      ? [
          "avc1.42E02A",
          "avc1.64002A",
          "avc1.42E028",
          "avc1.420028",
          "avc1.4d0028",
          "avc1.640028",
          "avc1.42001f",
        ]
      : [
          "avc1.42E028",
          "avc1.420028",
          "avc1.4d0028",
          "avc1.640028",
          "avc1.42E02A",
          "avc1.42001f",
        ];
    let supportedConfig: VideoEncoderConfig | null = null;

    for (const codec of candidateCodecs) {
      const cfg: VideoEncoderConfig = {
        codec,
        width,
        height,
        bitrate,
        framerate: fps,
        latencyMode: "realtime",
        avc: { format: "avc" },
      };
      try {
        if (typeof g.VideoEncoder.isConfigSupported === "function") {
          const support = await g.VideoEncoder.isConfigSupported(cfg);
          if (support?.supported) {
            supportedConfig = cfg;
            break;
          }
        } else {
          supportedConfig = cfg;
          break;
        }
      } catch {
        /* try next profile */
      }
    }

    if (supportedConfig) {
      const frameDurationUs = Math.round(1_000_000 / fps);
      const schedule: Array<{
        sceneFrame: MotionSceneFrame;
        sceneFrameIndex: number;
        localMs: number;
      }> = [];
      let totalMsAccum = 0;
      for (let fIdx = 0; fIdx < scene.frames.length; fIdx += 1) {
        const sf = scene.frames[fIdx];
        const remainingMs = Math.max(0, maxDurationMs - totalMsAccum);
        if (remainingMs <= 0) break;
        const clampedDurMs = Math.min(sf.duration_ms, remainingMs);
        const stepMs = 1000 / fps;
        const count = Math.max(1, Math.ceil(clampedDurMs / stepMs));
        for (let k = 0; k < count; k += 1) {
          schedule.push({
            sceneFrame: sf,
            sceneFrameIndex: fIdx,
            localMs: Math.min(clampedDurMs, Math.round(k * stepMs)),
          });
        }
        totalMsAccum += clampedDurMs;
      }

      const totalVideoFrames = schedule.length;
      const muxer = new IsoBmffAvcMp4Muxer(width, height);
      let encoderError: Error | null = null;
      let encoder: VideoEncoder | null = null;

      try {
        encoder = new g.VideoEncoder({
          output: (chunk, metadata) => {
            if (metadata?.decoderConfig?.description) {
              muxer.setDecoderConfigDescription(metadata.decoderConfig.description);
            }
            const buf = new Uint8Array(chunk.byteLength);
            chunk.copyTo(buf);
            const durUs =
              typeof chunk.duration === "number" && chunk.duration > 0
                ? chunk.duration
                : frameDurationUs;
            muxer.addSample(buf, durUs, chunk.type === "key");
          },
          error: (err) => {
            encoderError =
              err instanceof Error ? err : new Error(String(err || "VideoEncoder error"));
          },
        });
        encoder.configure(supportedConfig);

        for (let i = 0; i < totalVideoFrames; i += 1) {
          if (options.signal?.aborted) {
            try {
              encoder.close();
            } catch {
              /* ignore */
            }
            return abortResult(i, totalVideoFrames);
          }
          if (encoderError) {
            throw encoderError;
          }
          // Backpressure guard so large 1080p exports never spike GPU/RAM queue
          while (
            typeof encoder.encodeQueueSize === "number" &&
            encoder.encodeQueueSize > 8 &&
            !options.signal?.aborted &&
            !encoderError
          ) {
            await yieldToMainThread();
          }
          if (options.signal?.aborted) {
            try {
              encoder.close();
            } catch {
              /* ignore */
            }
            return abortResult(i, totalVideoFrames);
          }
          if (encoderError) {
            throw encoderError;
          }

          const item = schedule[i];
          drawMotionSceneFrame(
            detached.ctx,
            item.sceneFrame,
            item.sceneFrameIndex,
            scene.frames.length,
            item.localMs,
            width,
            height,
            paperSurface,
          );
          const timestampUs = i * frameDurationUs;
          const vFrame = new g.VideoFrame(detached.canvas as CanvasImageSource, {
            timestamp: timestampUs,
            duration: frameDurationUs,
          });
          try {
            encoder.encode(vFrame, { keyFrame: i === 0 || i % (fps * 2) === 0 });
          } finally {
            vFrame.close();
          }

          if (i % yieldEvery === 0 || i === totalVideoFrames - 1) {
            options.onProgress?.({
              phase: "rendering",
              progress: Number(
                (0.05 + ((i + 1) / Math.max(1, totalVideoFrames)) * 0.85).toFixed(4),
              ),
              frameIndex: item.sceneFrameIndex + 1,
              totalFrames: scene.frames.length,
              encodedVideoFrames: i + 1,
              totalVideoFrames,
            });
            await yieldToMainThread();
          }
        }

        if (options.signal?.aborted) {
          try {
            encoder.close();
          } catch {
            /* ignore */
          }
          return abortResult(totalVideoFrames, totalVideoFrames);
        }

        options.onProgress?.({
          phase: "muxing",
          progress: 0.94,
          frameIndex: scene.frames.length,
          totalFrames: scene.frames.length,
          encodedVideoFrames: totalVideoFrames,
          totalVideoFrames,
        });

        await encoder.flush();
        if (options.signal?.aborted) {
          try {
            encoder.close();
          } catch {
            /* ignore */
          }
          return abortResult(totalVideoFrames, totalVideoFrames);
        }
        if (encoderError) throw encoderError;
        encoder.close();
        encoder = null;

        if (muxer.sampleCount === 0) {
          throw new Error("VideoEncoder emitted zero samples");
        }

        const mp4Bytes = muxer.finalize();
        const blob = new Blob([mp4Bytes as BlobPart], { type: "video/mp4" });
        options.onProgress?.({
          phase: "done",
          progress: 1,
          frameIndex: scene.frames.length,
          totalFrames: scene.frames.length,
          encodedVideoFrames: totalVideoFrames,
          totalVideoFrames,
        });

        return {
          ok: true,
          aborted: false,
          degraded: false,
          mode: "webcodecs_mp4",
          mimeType: "video/mp4",
          filename: makeFilename(scene.deck_id, "mp4"),
          blob,
          bytes: mp4Bytes,
          width,
          height,
          fps,
          totalVideoFrames,
        };
      } catch {
        if (encoder) {
          try {
            encoder.close();
          } catch {
            /* ignore */
          }
        }
        if (options.signal?.aborted) {
          return abortResult(0, 0);
        }
        // Gracefully fall through to Tier 2 / Tier 3 fallback
      }
    }
  }

  // Tier 2: MediaRecorder WebM fallback (create detached HTMLCanvasElement when OffscreenCanvas was used)
  let recCanvas: HTMLCanvasElement | null = null;
  let recCtx: CanvasRenderingContext2D | null = null;
  if (
    typeof HTMLCanvasElement !== "undefined" &&
    detached.canvas instanceof HTMLCanvasElement
  ) {
    recCanvas = detached.canvas;
    recCtx = detached.ctx as CanvasRenderingContext2D;
  } else if (
    typeof document !== "undefined" &&
    typeof document.createElement === "function"
  ) {
    try {
      const c = document.createElement("canvas");
      c.width = width;
      c.height = height;
      const ctx2d = c.getContext("2d");
      if (ctx2d) {
        recCanvas = c;
        recCtx = ctx2d;
      }
    } catch {
      recCanvas = null;
      recCtx = null;
    }
  }

  if (
    recCanvas &&
    recCtx &&
    typeof recCanvas.captureStream === "function" &&
    typeof g.MediaRecorder === "function"
  ) {
    let stream: MediaStream | null = null;
    try {
      const mimeCandidates = [
        "video/webm;codecs=vp9",
        "video/webm;codecs=vp8",
        "video/webm",
      ];
      const supportedMime =
        typeof g.MediaRecorder.isTypeSupported === "function"
          ? mimeCandidates.find((m) => g.MediaRecorder!.isTypeSupported(m))
          : "video/webm";
      stream = recCanvas.captureStream(fps);
      const chunks: Blob[] = [];
      const recorder = supportedMime
        ? new g.MediaRecorder(stream, { mimeType: supportedMime })
        : new g.MediaRecorder(stream);
      let recorderError: Error | null = null;
      let recorderSettled = false;
      let resolveRecorder: () => void = () => {};
      const stoppedOrErrored = new Promise<void>((resolve) => {
        resolveRecorder = resolve;
      });
      const settleRecorder = () => {
        if (recorderSettled) return;
        recorderSettled = true;
        resolveRecorder();
      };
      const onStop = () => {
        settleRecorder();
      };
      const onError = (ev: Event) => {
        const errPayload = (ev as Event & { error?: unknown }).error;
        recorderError =
          errPayload instanceof Error
            ? errPayload
            : new Error(String(errPayload || "MediaRecorder error"));
        settleRecorder();
      };
      const onDataAvailable = (ev: BlobEvent) => {
        if (ev.data && ev.data.size > 0) chunks.push(ev.data);
      };
      const onSignalAbort = () => {
        if (!recorderSettled && recorder.state !== "inactive") {
          try {
            recorder.stop();
          } catch {
            settleRecorder();
          }
        }
      };
      recorder.addEventListener("stop", onStop, { once: true });
      recorder.addEventListener("error", onError, { once: true });
      recorder.addEventListener("dataavailable", onDataAvailable);
      if (options.signal) {
        options.signal.addEventListener("abort", onSignalAbort, { once: true });
      }

      try {
        const videoTrack =
          typeof stream.getVideoTracks === "function"
            ? (stream.getVideoTracks()[0] as
                | (MediaStreamTrack & { requestFrame?: () => void })
                | undefined)
            : undefined;
        // Hold briefly per frame so real MediaRecorder encoders capture actual VP8/VP9 clusters
        // rather than emitting an empty/truncated EBML header before the first frame arrives.
        const sliceMs = Math.max(50, Math.min(180, Math.round(1000 / Math.max(1, fps))));
        recorder.start();
        for (let idx = 0; idx < scene.frames.length; idx += 1) {
          if (recorderError) throw recorderError;
          if (options.signal?.aborted) {
            if (!recorderSettled && recorder.state !== "inactive") {
              try {
                recorder.stop();
              } catch {
                settleRecorder();
              }
              await stoppedOrErrored;
            }
            return abortResult(idx, scene.frames.length);
          }
          const sf = scene.frames[idx];
          const sampleTimes =
            sf.kit_param_interpolations.length > 0 || scene.frames.length === 1
              ? [0, Math.max(0, sf.duration_ms)]
              : [0];
          for (const sampleMs of sampleTimes) {
            if (recorderError) throw recorderError;
            if (options.signal?.aborted) break;
            drawMotionSceneFrame(
              recCtx,
              sf,
              idx,
              scene.frames.length,
              sampleMs,
              width,
              height,
              paperSurface,
            );
            try {
              videoTrack?.requestFrame?.();
            } catch {
              /* ignore */
            }
            await waitCaptureSlice(sliceMs, options.signal);
          }
          if (options.signal?.aborted) {
            if (!recorderSettled && recorder.state !== "inactive") {
              try {
                recorder.stop();
              } catch {
                settleRecorder();
              }
              await stoppedOrErrored;
            }
            return abortResult(idx, scene.frames.length);
          }
          options.onProgress?.({
            phase: "rendering",
            progress: Number((0.1 + ((idx + 1) / scene.frames.length) * 0.8).toFixed(4)),
            frameIndex: idx + 1,
            totalFrames: scene.frames.length,
            encodedVideoFrames: idx + 1,
            totalVideoFrames: scene.frames.length,
          });
          if (recorderError) throw recorderError;
        }
        if (recorderError) throw recorderError;
        if (!recorderSettled && recorder.state !== "inactive") {
          try {
            recorder.stop();
          } catch {
            settleRecorder();
          }
          await stoppedOrErrored;
        }
        if (recorderError) throw recorderError;
        if (options.signal?.aborted) {
          return abortResult(scene.frames.length, scene.frames.length);
        }
        const outMime = supportedMime?.split(";")[0] || "video/webm";
        const webmBlob = new Blob(chunks, { type: outMime });
        if (webmBlob.size > 0) {
          const bytes = new Uint8Array(await webmBlob.arrayBuffer());
          options.onProgress?.({
            phase: "done",
            progress: 1,
            frameIndex: scene.frames.length,
            totalFrames: scene.frames.length,
            encodedVideoFrames: scene.frames.length,
            totalVideoFrames: scene.frames.length,
          });
          return {
            ok: true,
            aborted: false,
            degraded: true,
            mode: "mediarecorder_webm",
            mimeType: outMime,
            filename: makeFilename(scene.deck_id, "webm"),
            blob: webmBlob,
            bytes,
            width,
            height,
            fps,
            totalVideoFrames: scene.frames.length,
            fallbackReason: hasWebCodecs
              ? "webcodecs_config_unsupported"
              : "webcodecs_unavailable",
          };
        }
      } finally {
        if (options.signal) {
          options.signal.removeEventListener("abort", onSignalAbort);
        }
        if (typeof recorder.removeEventListener === "function") {
          recorder.removeEventListener("stop", onStop);
          recorder.removeEventListener("error", onError);
          recorder.removeEventListener("dataavailable", onDataAvailable);
        }
      }
    } catch {
      /* fall through to Tier 3 */
    } finally {
      if (stream) {
        for (const track of stream.getTracks()) {
          try {
            track.stop();
          } catch {
            /* ignore */
          }
        }
      }
    }
  }

  // Tier 3: Guaranteed zero-error offline interactive HTML fallback
  return buildHtmlFallbackResult(
    scene,
    options,
    width,
    height,
    fps,
    hasWebCodecs ? "webcodecs_config_unsupported" : "webcodecs_unavailable",
  );
}
