"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import { sanitizeSvg } from "@/lib/svg-sanitize";
import type {
  CameraKeyframe,
  KitParamInterpolation,
  MotionEasing,
  MotionSceneFrame,
  SvgStrokeReveal,
  WordTimingSpan,
} from "../lib/offline-lecture-exporter";
import "../whiteboard-paper-surface.css";

export const WHITEBOARD_KARAOKE_I18N_CATALOG = {
  "whiteboard.motion.karaokeStageAria": {
    en: "Animated whiteboard playback stage",
    zh: "动态板书同步播放画布",
  },
  "whiteboard.motion.formulaBarAria": {
    en: "Synchronized formula highlights",
    zh: "同步高亮公式符号项",
  },
  "whiteboard.motion.transcriptAria": {
    en: "Synchronized word-level narration",
    zh: "词级同步讲解字幕",
  },
  "whiteboard.motion.svgTraceAria": {
    en: "Vector handwriting diagram",
    zh: "矢量笔迹板书图解",
  },
  "whiteboard.motion.reducedMotionBadge": {
    en: "Reduced motion: static presentation",
    zh: "已开启减少动态效果：静默无闪烁呈现",
  },
} as const;

export type WhiteboardKaraokeI18nKey = keyof typeof WHITEBOARD_KARAOKE_I18N_CATALOG;

export interface KaraokeFormulaTokenItem {
  tokenId: string;
  symbol: string;
  roleLabel?: string;
}

export interface ComputedStrokeRevealState {
  elementId: string;
  progress: number;
  dashArray: number;
  dashOffset: number;
  visible: boolean;
}

export interface ComputedCameraState {
  zoom: number;
  tx: number;
  ty: number;
  focusBlockId: string | null;
}

export interface MotionKaraokeRendererProps {
  /** Optional compiled MotionSceneFrame providing timings, keyframes, strokes, SVG & formula tokens. */
  frame?: MotionSceneFrame | null;
  /** Current playback clock in milliseconds. */
  currentMs: number;
  /** Explicit overrides when rendering standalone without a full MotionSceneFrame. */
  wordTimings?: WordTimingSpan[];
  cameraKeyframes?: CameraKeyframe[];
  svgStrokeReveals?: SvgStrokeReveal[];
  kitParamInterpolations?: KitParamInterpolation[];
  svgMarkup?: string;
  formulaTokens?: KaraokeFormulaTokenItem[];
  /** Optional explicit reduced-motion override; defaults to OS prefers-reduced-motion media query. */
  reducedMotion?: boolean;
  onActiveFormulaTokenChange?: (tokenId: string | null) => void;
  onKitParamsChange?: (paramsByKit: Record<string, Record<string, number>>) => void;
  children?: ReactNode;
  className?: string;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(1, Math.max(0, value));
}

export function applyMotionEasing(tRaw: number, easing: MotionEasing = "ease_in_out"): number {
  const t = clamp01(tRaw);
  if (easing === "linear") return t;
  if (easing === "ease_out") return 1 - (1 - t) ** 3;
  if (easing === "spring") {
    // Critically damped gentle overshoot settle
    return 1 - Math.exp(-6 * t) * Math.cos(Math.PI * 1.5 * t) * (1 - t);
  }
  // ease_in_out cubic
  return t < 0.5 ? 4 * t * t * t : 1 - ((-2 * t + 2) ** 3) / 2;
}

export function computeStrokeRevealState(
  reveal: SvgStrokeReveal,
  currentMs: number,
  reducedMotion: boolean,
): ComputedStrokeRevealState {
  const pathLen = Math.max(1, Number.isFinite(reveal.path_length_hint) ? reveal.path_length_hint : 320);
  if (reducedMotion) {
    return {
      elementId: reveal.element_id,
      progress: 1,
      dashArray: Math.round(pathLen * 100) / 100,
      dashOffset: 0,
      visible: true,
    };
  }
  const safeMs = Number.isFinite(currentMs) ? currentMs : 0;
  const duration = Math.max(1, reveal.duration_ms);
  const rawProgress = clamp01((safeMs - reveal.start_ms) / duration);
  const eased = applyMotionEasing(rawProgress, reveal.easing ?? "ease_out");
  const dashOffset = Math.round(pathLen * (1 - eased) * 100) / 100;
  return {
    elementId: reveal.element_id,
    progress: Math.round(eased * 1000) / 1000,
    dashArray: Math.round(pathLen * 100) / 100,
    dashOffset,
    visible: safeMs >= reveal.start_ms,
  };
}

export function findActiveWordSpanIndex(
  wordTimings: readonly WordTimingSpan[],
  currentMs: number,
): number {
  if (!wordTimings.length || !Number.isFinite(currentMs) || currentMs < 0) {
    return -1;
  }
  for (let i = 0; i < wordTimings.length; i += 1) {
    const span = wordTimings[i];
    const isLast = i === wordTimings.length - 1;
    if (isLast) {
      if (currentMs >= span.start_ms && currentMs <= span.end_ms) {
        return i;
      }
    } else if (currentMs >= span.start_ms && currentMs < span.end_ms) {
      return i;
    }
  }
  // Exact boundary fallback when consecutive spans share an edge
  for (let i = 0; i < wordTimings.length; i += 1) {
    const span = wordTimings[i];
    if (currentMs >= span.start_ms && currentMs <= span.end_ms) {
      return i;
    }
  }
  return -1;
}

export function interpolateCameraState(
  keyframes: readonly CameraKeyframe[],
  currentMs: number,
  reducedMotion: boolean,
): ComputedCameraState {
  if (reducedMotion || keyframes.length === 0) {
    return { zoom: 1, tx: 0, ty: 0, focusBlockId: null };
  }
  const sorted = [...keyframes].sort((a, b) => a.at_ms - b.at_ms);
  const safeMs = Math.max(0, Number.isFinite(currentMs) ? currentMs : 0);

  if (safeMs < sorted[0].at_ms) {
    const first = sorted[0];
    return {
      zoom: first.zoom,
      tx: first.tx,
      ty: first.ty,
      focusBlockId: first.focus_block_id ?? null,
    };
  }
  const last = sorted[sorted.length - 1];
  if (safeMs >= last.at_ms) {
    return {
      zoom: last.zoom,
      tx: last.tx,
      ty: last.ty,
      focusBlockId: last.focus_block_id ?? null,
    };
  }

  // Find the last keyframe with at_ms <= safeMs so duplicate timestamps step cleanly
  let leftIdx = 0;
  for (let i = 0; i < sorted.length; i += 1) {
    if (sorted[i].at_ms <= safeMs) {
      leftIdx = i;
    } else {
      break;
    }
  }
  const a = sorted[leftIdx];
  const b = sorted[leftIdx + 1];
  if (!b || safeMs === a.at_ms || b.at_ms <= a.at_ms) {
    return {
      zoom: a.zoom,
      tx: a.tx,
      ty: a.ty,
      focusBlockId: a.focus_block_id ?? null,
    };
  }
  const span = b.at_ms - a.at_ms;
  const t = applyMotionEasing((safeMs - a.at_ms) / span, b.easing ?? "ease_in_out");
  return {
    zoom: Math.round((a.zoom + (b.zoom - a.zoom) * t) * 1000) / 1000,
    tx: Math.round((a.tx + (b.tx - a.tx) * t) * 100) / 100,
    ty: Math.round((a.ty + (b.ty - a.ty) * t) * 100) / 100,
    focusBlockId: (t >= 0.5 ? b.focus_block_id : a.focus_block_id) ?? null,
  };
}

export function evaluateKitParamInterpolations(
  interpolations: readonly KitParamInterpolation[],
  currentMs: number,
  reducedMotion: boolean,
): Record<string, Record<string, number>> {
  const out: Record<string, Record<string, number>> = {};
  if (!interpolations.length) return out;
  const safeMs = Math.max(0, Number.isFinite(currentMs) ? currentMs : 0);

  // Group multi-segment timelines by (kit_id, param_name) so later segments never clobber earlier active segments
  const grouped = new Map<string, Map<string, KitParamInterpolation[]>>();
  for (const item of interpolations) {
    let byParam = grouped.get(item.kit_id);
    if (!byParam) {
      byParam = new Map<string, KitParamInterpolation[]>();
      grouped.set(item.kit_id, byParam);
    }
    const list = byParam.get(item.param_name) ?? [];
    list.push(item);
    byParam.set(item.param_name, list);
  }

  for (const [kitId, byParam] of grouped.entries()) {
    out[kitId] = {};
    for (const [paramName, segs] of byParam.entries()) {
      const ordered = [...segs].sort(
        (a, b) => a.start_ms - b.start_ms || a.end_ms - b.end_ms,
      );
      const first = ordered[0];
      const last = ordered[ordered.length - 1];
      let val: number;
      if (reducedMotion || safeMs >= last.end_ms) {
        val = last.to_value;
      } else if (safeMs <= first.start_ms) {
        val = first.from_value;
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
          const eased = applyMotionEasing(raw, active.easing ?? "ease_in_out");
          val = active.from_value + (active.to_value - active.from_value) * eased;
        }
      }
      out[kitId][paramName] = Math.round(val * 1000) / 1000;
    }
  }
  return out;
}

function usePrefersReducedMotion(override?: boolean): boolean {
  const [mediaReduced, setMediaReduced] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return Boolean(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  });

  useEffect(() => {
    if (override !== undefined) return;
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mql = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setMediaReduced(Boolean(mql.matches));
    update();
    if (typeof mql.addEventListener === "function") {
      mql.addEventListener("change", update);
      return () => mql.removeEventListener("change", update);
    }
    if (typeof mql.addListener === "function") {
      mql.addListener(update);
      return () => mql.removeListener(update);
    }
    return undefined;
  }, [override]);

  return override !== undefined ? override : mediaReduced;
}

function extractFrameFormulaTokens(frame?: MotionSceneFrame | null): KaraokeFormulaTokenItem[] {
  if (!frame) return [];
  const items: KaraokeFormulaTokenItem[] = [];
  const seen = new Set<string>();
  for (const block of frame.blocks || []) {
    if (
      block.kind === "micro_chart" &&
      block.normalized_spec?.kind === "formula_anatomy_card"
    ) {
      const spec = block.normalized_spec;
      for (let i = 0; i < (spec.symbol_breakdowns?.length ?? 0); i += 1) {
        const sym = spec.symbol_breakdowns[i];
        const tokenId = sym.byrne_ref?.trim() || `${block.id}:sym:${i}`;
        if (seen.has(tokenId)) continue;
        seen.add(tokenId);
        items.push({
          tokenId,
          symbol: sym.symbol_latex,
          roleLabel: sym.role_label_zh,
        });
      }
    }
  }
  return items;
}

function extractFrameSvgMarkup(frame?: MotionSceneFrame | null): string {
  if (!frame) return "";
  for (const block of frame.blocks || []) {
    if (block.kind === "diagram_svg" && block.svg?.trim()) {
      return block.svg;
    }
  }
  return "";
}

function matchesScopedSvgId(actualId: string | null, targetId: string): boolean {
  if (!actualId || !targetId) return false;
  if (actualId === targetId) return true;
  if (/^dtsvg\d+-/.test(actualId)) {
    const dash = actualId.indexOf("-");
    return dash >= 0 && actualId.slice(dash + 1) === targetId;
  }
  return false;
}

export function MotionKaraokeRenderer({
  frame,
  currentMs,
  wordTimings: propWordTimings,
  cameraKeyframes: propCameraKeyframes,
  svgStrokeReveals: propSvgStrokeReveals,
  kitParamInterpolations: propKitParamInterpolations,
  svgMarkup: propSvgMarkup,
  formulaTokens: propFormulaTokens,
  reducedMotion: reducedMotionOverride,
  onActiveFormulaTokenChange,
  onKitParamsChange,
  children,
  className = "",
}: MotionKaraokeRendererProps) {
  const { t, i18n } = useTranslation();
  const isEn = String(i18n.language || "zh").toLowerCase().startsWith("en");
  const tr = useCallback(
    (key: WhiteboardKaraokeI18nKey): string => {
      const entry = WHITEBOARD_KARAOKE_I18N_CATALOG[key];
      return String(t(key, { defaultValue: isEn ? entry.en : entry.zh }));
    },
    [isEn, t],
  );

  const reducedMotion = usePrefersReducedMotion(reducedMotionOverride);
  const svgHostRef = useRef<HTMLDivElement | null>(null);

  const wordTimings = useMemo(
    () => propWordTimings ?? frame?.word_timings ?? [],
    [propWordTimings, frame?.word_timings],
  );
  const cameraKeyframes = useMemo(
    () => propCameraKeyframes ?? frame?.camera_keyframes ?? [],
    [propCameraKeyframes, frame?.camera_keyframes],
  );
  const svgStrokeReveals = useMemo(
    () => propSvgStrokeReveals ?? frame?.svg_stroke_reveals ?? [],
    [propSvgStrokeReveals, frame?.svg_stroke_reveals],
  );
  const kitParamInterpolations = useMemo(
    () => propKitParamInterpolations ?? frame?.kit_param_interpolations ?? [],
    [propKitParamInterpolations, frame?.kit_param_interpolations],
  );
  const rawSvg = propSvgMarkup ?? extractFrameSvgMarkup(frame);

  const formulaTokens = useMemo(() => {
    if (propFormulaTokens && propFormulaTokens.length > 0) return propFormulaTokens;
    const fromFrame = extractFrameFormulaTokens(frame);
    if (fromFrame.length > 0) return fromFrame;
    // Synthesize pills from unique formula_token_ids referenced by word_timings
    const fallback: KaraokeFormulaTokenItem[] = [];
    const seen = new Set<string>();
    for (const wt of wordTimings) {
      if (wt.formula_token_id && !seen.has(wt.formula_token_id)) {
        seen.add(wt.formula_token_id);
        fallback.push({ tokenId: wt.formula_token_id, symbol: wt.word });
      }
    }
    return fallback;
  }, [frame, propFormulaTokens, wordTimings]);

  const sanitizedSvg = useMemo(() => {
    if (!rawSvg.trim()) return "";
    return sanitizeSvg(rawSvg);
  }, [rawSvg]);
  const svgInnerHtml = useMemo(() => ({ __html: sanitizedSvg }), [sanitizedSvg]);

  const activeWordIdx = useMemo(
    () => findActiveWordSpanIndex(wordTimings, currentMs),
    [wordTimings, currentMs],
  );
  const activeFormulaTokenId =
    activeWordIdx >= 0 ? (wordTimings[activeWordIdx]?.formula_token_id ?? null) : null;

  const camera = useMemo(
    () => interpolateCameraState(cameraKeyframes, currentMs, reducedMotion),
    [cameraKeyframes, currentMs, reducedMotion],
  );

  const strokeStates = useMemo(
    () =>
      svgStrokeReveals.map((rev) =>
        computeStrokeRevealState(rev, currentMs, reducedMotion),
      ),
    [svgStrokeReveals, currentMs, reducedMotion],
  );

  const kitParams = useMemo(
    () => evaluateKitParamInterpolations(kitParamInterpolations, currentMs, reducedMotion),
    [kitParamInterpolations, currentMs, reducedMotion],
  );

  const onFormulaCbRef = useRef(onActiveFormulaTokenChange);
  const onKitCbRef = useRef(onKitParamsChange);
  const lastEmittedFormulaRef = useRef<string | null | undefined>(undefined);
  const lastEmittedKitJsonRef = useRef<string>("");

  useEffect(() => {
    onFormulaCbRef.current = onActiveFormulaTokenChange;
  }, [onActiveFormulaTokenChange]);

  useEffect(() => {
    onKitCbRef.current = onKitParamsChange;
  }, [onKitParamsChange]);

  useEffect(() => {
    if (lastEmittedFormulaRef.current === activeFormulaTokenId) return;
    lastEmittedFormulaRef.current = activeFormulaTokenId;
    onFormulaCbRef.current?.(activeFormulaTokenId);
  }, [activeFormulaTokenId]);

  useEffect(() => {
    if (Object.keys(kitParams).length === 0) return;
    const serialized = JSON.stringify(kitParams);
    if (lastEmittedKitJsonRef.current === serialized) return;
    lastEmittedKitJsonRef.current = serialized;
    onKitCbRef.current?.(kitParams);
  }, [kitParams]);

  // Apply computed stroke-dasharray & stroke-dashoffset onto matching sanitized SVG elements
  useEffect(() => {
    const host = svgHostRef.current;
    if (!host) return;
    if (strokeStates.length === 0) {
      for (const prev of host.querySelectorAll<SVGElement>("[data-stroke-id]")) {
        prev.removeAttribute("stroke-dasharray");
        prev.removeAttribute("stroke-dashoffset");
        prev.removeAttribute("data-stroke-id");
        prev.removeAttribute("data-stroke-progress");
      }
      return;
    }
    const idNodes = Array.from(host.querySelectorAll<SVGElement>("[id]"));
    const drawableNodes = Array.from(
      host.querySelectorAll<SVGElement>(
        "path, line, polyline, polygon, circle, ellipse, rect",
      ),
    ).filter(
      (el) => !el.closest("defs, clipPath, mask, marker, pattern, symbol"),
    );
    const applied = new Set<SVGElement>();
    for (const st of strokeStates) {
      let target = idNodes.find((el) =>
        matchesScopedSvgId(el.getAttribute("id"), st.elementId),
      );
      if (!target) {
        const idxMatch = /_stroke_(\d+)$/.exec(st.elementId);
        if (idxMatch) {
          const pos = Number(idxMatch[1]) - 1;
          if (pos >= 0 && pos < drawableNodes.length) {
            target = drawableNodes[pos];
          }
        }
      }
      if (!target) continue;
      applied.add(target);
      let effectiveLen = st.dashArray;
      const geom = target as unknown as { getTotalLength?: () => number };
      if (typeof geom.getTotalLength === "function") {
        try {
          const measured = geom.getTotalLength();
          if (Number.isFinite(measured) && measured > 0) {
            effectiveLen = Math.round(measured * 100) / 100;
          }
        } catch {
          /* fallback to path_length_hint */
        }
      }
      const effectiveOffset =
        Math.round(effectiveLen * (1 - st.progress) * 100) / 100;
      target.setAttribute("stroke-dasharray", String(effectiveLen));
      target.setAttribute("stroke-dashoffset", String(effectiveOffset));
      target.setAttribute("data-stroke-id", st.elementId);
      target.setAttribute("data-stroke-progress", String(st.progress));
    }
    for (const prev of host.querySelectorAll<SVGElement>("[data-stroke-id]")) {
      if (!applied.has(prev)) {
        prev.removeAttribute("stroke-dasharray");
        prev.removeAttribute("stroke-dashoffset");
        prev.removeAttribute("data-stroke-id");
        prev.removeAttribute("data-stroke-progress");
      }
    }
  }, [sanitizedSvg, strokeStates]);

  const stageTransform = reducedMotion
    ? "translate3d(0px, 0px, 0) scale(1)"
    : `translate3d(${camera.tx}px, ${camera.ty}px, 0) scale(${camera.zoom})`;

  return (
    <div
      data-testid="wb-motion-karaoke-renderer"
      data-reduced-motion={reducedMotion ? "true" : "false"}
      data-active-formula-token={activeFormulaTokenId ?? ""}
      data-camera-zoom={String(camera.zoom)}
      data-camera-focus={camera.focusBlockId ?? ""}
      aria-label={tr("whiteboard.motion.karaokeStageAria")}
      className={`flex flex-col gap-3 ${className}`.trim()}
    >
      <div className="overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-4">
        <div
          data-testid="wb-karaoke-camera-stage"
          data-reduced-motion={reducedMotion ? "true" : "false"}
          style={{ transform: stageTransform }}
          className="wb-karaoke-stage flex flex-col gap-3"
        >
          {sanitizedSvg ? (
            <div
              ref={svgHostRef}
              role="img"
              aria-label={tr("whiteboard.motion.svgTraceAria")}
              data-testid="wb-karaoke-svg-host"
              className="flex justify-center"
              dangerouslySetInnerHTML={svgInnerHtml}
            />
          ) : strokeStates.length > 0 ? (
            <svg
              role="img"
              aria-label={tr("whiteboard.motion.svgTraceAria")}
              data-testid="wb-karaoke-svg-fallback"
              viewBox={`0 0 360 ${Math.max(48, strokeStates.length * 28 + 16)}`}
              className="mx-auto w-full max-w-[360px]"
            >
              {strokeStates.map((st, idx) => {
                const y = 20 + idx * 26;
                return (
                  <line
                    key={st.elementId}
                    data-stroke-id={st.elementId}
                    data-stroke-progress={String(st.progress)}
                    x1={16}
                    y1={y}
                    x2={344}
                    y2={y}
                    stroke="var(--primary)"
                    strokeWidth={2.5}
                    strokeLinecap="round"
                    strokeDasharray={st.dashArray}
                    strokeDashoffset={st.dashOffset}
                  />
                );
              })}
            </svg>
          ) : null}

          {children}
        </div>
      </div>

      {formulaTokens.length > 0 ? (
        <div
          role="group"
          data-testid="wb-karaoke-formula-bar"
          aria-label={tr("whiteboard.motion.formulaBarAria")}
          className="flex flex-wrap items-center gap-2"
        >
          {formulaTokens.map((item) => {
            const active = activeFormulaTokenId === item.tokenId;
            return (
              <span
                key={item.tokenId}
                data-testid={`wb-karaoke-formula-${item.tokenId}`}
                data-formula-token-id={item.tokenId}
                data-formula-active={active ? "true" : "false"}
                className="wb-karaoke-formula-pill"
              >
                <span>{item.symbol}</span>
                {item.roleLabel ? (
                  <span className="text-xs text-[var(--muted-foreground)]">
                    {item.roleLabel}
                  </span>
                ) : null}
              </span>
            );
          })}
        </div>
      ) : null}

      {wordTimings.length > 0 ? (
        <div
          data-testid="wb-karaoke-transcript"
          aria-label={tr("whiteboard.motion.transcriptAria")}
          className="flex flex-wrap items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-sm leading-relaxed"
        >
          {wordTimings.map((span, idx) => {
            const isActive = idx === activeWordIdx;
            const isSpoken = currentMs >= span.end_ms;
            return (
              <span
                key={`${span.cue_id ?? "w"}-${idx}-${span.start_ms}`}
                data-testid={`wb-karaoke-word-${idx}`}
                data-active={isActive ? "true" : "false"}
                data-spoken={isSpoken ? "true" : "false"}
                data-formula-token-id={span.formula_token_id ?? ""}
                className="wb-karaoke-word"
              >
                {span.word}
              </span>
            );
          })}
        </div>
      ) : null}

      {reducedMotion ? (
        <span
          data-testid="wb-karaoke-reduced-motion-note"
          className="text-xs text-[var(--muted-foreground)]"
        >
          {tr("whiteboard.motion.reducedMotionBadge")}
        </span>
      ) : null}
    </div>
  );
}

export default MotionKaraokeRenderer;
