"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Clock, Loader2, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { FunctionMicroElement } from "@/features/whiteboard/charts/FunctionMicroElement";
import type { FunctionMicroElementSpec } from "@/features/whiteboard/transport/whiteboard-api";
import {
  DeterministicVerificationBadge,
  type StemSubjectId,
  type TenSubjectVerificationSummary,
  type VerificationSurface,
  type VerifiedQuantityItem,
} from "@/shared/ui/DeterministicVerificationBadge";

export interface NumericCurveLandmarkZero {
  curve_id: string;
  x: number;
  y: number;
  exact_x?: string;
}

export interface NumericCurveLandmarkExtremum {
  curve_id: string;
  kind: "local_max" | "local_min" | "stationary" | string;
  x: number;
  y: number;
  exact_x?: string;
  exact_y?: string;
}

export interface NumericCurveLandmarkIntersection {
  curve_ids: string[];
  x: number;
  y: number;
  exact_x?: string;
  exact_y?: string;
}

export interface NumericCurveLandmarkSingularity {
  curve_id: string;
  x: number;
  y?: number;
  kind: "pole" | "removable" | string;
  exact_x?: string;
  limit?: string;
}

export interface NumericCurveLandmarkIntegral {
  curve_id: string;
  x0: number;
  x1: number;
  value: number;
  exact?: string;
}

export interface NumericCurveVerificationMeta {
  elapsed_ms: number;
  sympy_verified: boolean;
  engine_type?: string;
  sandbox_mode?: string;
  sample_count?: number;
  exact_landmarks?: {
    zeros?: NumericCurveLandmarkZero[];
    extrema?: NumericCurveLandmarkExtremum[];
    intersections?: NumericCurveLandmarkIntersection[];
    singularities?: NumericCurveLandmarkSingularity[];
    integral?: NumericCurveLandmarkIntegral | null;
  };
}

export interface NumericCurveApiResponse extends FunctionMicroElementSpec {
  verification_meta: NumericCurveVerificationMeta;
  verification_summary?: TenSubjectVerificationSummary | null;
}

export interface NumericCurveRequestPayload {
  expressions: Array<
    | string
    | {
        id?: string;
        expr?: string;
        x_expr?: string;
        y_expr?: string;
        t_range?: [number, number];
        label?: string;
        tone?: "focal" | "info" | "ok" | "risk";
        kind?: "explicit" | "parametric";
        include_derivative?: boolean;
      }
  >;
  x_range?: [number, number];
  shaded_area?:
    | [number, number]
    | { curve_id?: string; x0: number; x1: number; label?: string }
    | null;
  sample_count?: number;
  title_zh?: string;
  include_derivatives?: boolean;
  subject_id?: StemSubjectId;
  surface?: VerificationSurface;
  language?: "zh" | "en";
}

export interface NumericCurvePreviewCardProps {
  initialData?: NumericCurveApiResponse | null;
  request?: NumericCurveRequestPayload | null;
  subjectId?: StemSubjectId;
  surface?: VerificationSurface;
  fetchCurve?: (
    payload: NumericCurveRequestPayload,
    signal?: AbortSignal,
  ) => Promise<NumericCurveApiResponse>;
  onPinHighlight?: () => void;
  className?: string;
}

function isValidCurveResponse(
  candidate: NumericCurveApiResponse | null | undefined,
): candidate is NumericCurveApiResponse {
  return Boolean(
    candidate &&
      candidate.kind === "function_micro_element" &&
      Array.isArray(candidate.curves) &&
      candidate.curves.length > 0 &&
      candidate.curves.some(
        (curve) => Array.isArray(curve.points) && curve.points.length >= 2,
      ),
  );
}

async function defaultFetchCurve(
  payload: NumericCurveRequestPayload,
  signal?: AbortSignal,
): Promise<NumericCurveApiResponse> {
  const response = await fetch("/api/lab/numeric-curve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    let reason = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody?.detail) reason = errBody.detail;
    } catch {
      // keep HTTP status reason
    }
    throw new Error(reason);
  }
  return (await response.json()) as NumericCurveApiResponse;
}

export function NumericCurvePreviewCard({
  initialData = null,
  request = null,
  subjectId = "h_math",
  surface = "whiteboard",
  fetchCurve,
  onPinHighlight,
  className = "",
}: NumericCurvePreviewCardProps) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n.language || "zh").toLowerCase().startsWith("en");

  // Preserve the last known valid curve canvas so failures degrade without clearing the plot.
  const [lastValidData, setLastValidData] =
    useState<NumericCurveApiResponse | null>(() =>
      isValidCurveResponse(initialData) ? initialData : null,
    );
  const [loading, setLoading] = useState(false);
  const [degradedError, setDegradedError] = useState<string | null>(null);
  const fetchSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const initialDataSig = useMemo(
    () =>
      isValidCurveResponse(initialData)
        ? JSON.stringify({
            title_zh: initialData.title_zh,
            x_range: initialData.x_range,
            y_range: initialData.y_range,
            curves: initialData.curves.map((c) => ({
              id: c.id,
              label: c.label,
              tone: c.tone,
              points: c.points,
            })),
            shaded_area: initialData.shaded_area ?? null,
            annotations: initialData.annotations ?? [],
            verification_meta: initialData.verification_meta ?? null,
            verification_summary: initialData.verification_summary ?? null,
          })
        : "",
    [initialData],
  );
  const lastInitialSigRef = useRef(initialDataSig);

  useEffect(() => {
    if (
      initialDataSig &&
      initialDataSig !== lastInitialSigRef.current &&
      isValidCurveResponse(initialData)
    ) {
      lastInitialSigRef.current = initialDataSig;
      abortRef.current?.abort();
      fetchSeqRef.current += 1;
      setLoading(false);
      setLastValidData(initialData);
      setDegradedError(null);
    }
  }, [initialData, initialDataSig]);

  const requestKey = useMemo(
    () => (request ? JSON.stringify(request) : ""),
    [request],
  );
  const requestRef = useRef<NumericCurveRequestPayload | null>(request);
  requestRef.current = request;

  const runFetch = useCallback(
    async (reqPayload: NumericCurveRequestPayload) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const seq = ++fetchSeqRef.current;
      setLoading(true);
      try {
        const loader = fetchCurve ?? defaultFetchCurve;
        const next = await loader(reqPayload, controller.signal);
        if (seq !== fetchSeqRef.current || controller.signal.aborted) return;
        if (!isValidCurveResponse(next)) {
          throw new Error(
            isEn ? "Curve response contained no plottable segments" : "返回曲线为空，无有效采样段",
          );
        }
        setLastValidData(next);
        setDegradedError(null);
      } catch (err) {
        if (seq !== fetchSeqRef.current || controller.signal.aborted) return;
        setDegradedError(
          err instanceof Error
            ? err.message
            : isEn
              ? "Curve calculation failed"
              : "曲线计算异常",
        );
      } finally {
        if (seq === fetchSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [fetchCurve, isEn],
  );

  useEffect(() => {
    if (!requestKey || !requestRef.current) {
      abortRef.current?.abort();
      fetchSeqRef.current += 1;
      setLoading(false);
      return;
    }
    void runFetch(requestRef.current);
  }, [requestKey, runFetch]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const derivedQuantities = useMemo<VerifiedQuantityItem[]>(() => {
    const landmarks = lastValidData?.verification_meta?.exact_landmarks;
    if (!landmarks) return [];
    const items: VerifiedQuantityItem[] = [];
    for (const ex of (landmarks.extrema ?? []).slice(0, 3)) {
      items.push({
        label:
          ex.kind === "local_max"
            ? isEn
              ? "Local max"
              : "极大值"
            : ex.kind === "local_min"
              ? isEn
                ? "Local min"
                : "极小值"
              : isEn
                ? "Stationary"
                : "驻点",
        value: `(${ex.exact_x ?? ex.x}, ${ex.exact_y ?? ex.y})`,
      });
    }
    for (const z of (landmarks.zeros ?? []).slice(0, 3)) {
      items.push({
        label: isEn ? "Zero" : "零点",
        value: `x = ${z.exact_x ?? z.x}`,
      });
    }
    for (const inter of (landmarks.intersections ?? []).slice(0, 2)) {
      items.push({
        label: isEn ? "Intersection" : "交点",
        value: `(${inter.exact_x ?? inter.x}, ${inter.exact_y ?? inter.y})`,
      });
    }
    for (const sing of (landmarks.singularities ?? []).slice(0, 2)) {
      const isRem = sing.kind === "removable";
      items.push({
        label: isRem
          ? isEn
            ? "Removable"
            : "可去奇点"
          : isEn
            ? "Pole"
            : "极点",
        value: isRem
          ? `x = ${sing.exact_x ?? sing.x} → ${sing.limit ?? sing.y ?? ""}`
          : `x = ${sing.exact_x ?? sing.x}`,
      });
    }
    if (landmarks.integral && typeof landmarks.integral.value === "number") {
      items.push({
        label: isEn ? "Integral" : "定积分",
        value: landmarks.integral.exact ?? String(landmarks.integral.value),
      });
    }
    return items;
  }, [isEn, lastValidData]);

  const resolvedSubject: StemSubjectId =
    lastValidData?.verification_summary?.subject_id ??
    request?.subject_id ??
    subjectId;
  const elapsedMs = lastValidData?.verification_meta?.elapsed_ms ?? null;
  const landmarks = lastValidData?.verification_meta?.exact_landmarks;

  return (
    <article
      data-testid="numeric-curve-preview-card"
      className={`rounded-[var(--dt-radius-xl)] border-0 bg-[var(--secondary)] p-4 ${className}`}
    >
      {/* Header: borderless Warm Paper bar with timing pill + top-right DeterministicVerificationBadge */}
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2.5">
        <div className="min-w-0 space-y-1">
          <div className="text-xs font-semibold text-[var(--primary)]">
            {t("boost6c.curve.eyebrow", {
              defaultValue: isEn
                ? "Local SymPy Deterministic Curve"
                : "本地 SymPy 确定性曲线",
            })}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--muted-foreground)]">
            {typeof elapsedMs === "number" ? (
              <span
                data-testid="numeric-curve-elapsed"
                className="inline-flex items-center gap-1 font-mono tabular-nums"
              >
                <Clock size={12} aria-hidden="true" />
                <span>
                  {t("boost6c.curve.elapsedLabel", {
                    ms: Math.round(elapsedMs),
                    defaultValue: isEn
                      ? `${Math.round(elapsedMs)} ms`
                      : `耗时 ${Math.round(elapsedMs)} ms`,
                  })}
                </span>
              </span>
            ) : null}
            {loading ? (
              <span
                data-testid="numeric-curve-loading"
                className="inline-flex items-center gap-1 text-[var(--primary)]"
              >
                <Loader2
                  size={12}
                  aria-hidden="true"
                  className="animate-spin motion-reduce:animate-none"
                />
                <span>
                  {t("boost6c.curve.loading", {
                    defaultValue: isEn
                      ? "Computing verified curve in isolated worker..."
                      : "正在隔离子进程中验算曲线…",
                  })}
                </span>
              </span>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2">
          {request ? (
            <button
              type="button"
              data-testid="numeric-curve-refresh-btn"
              disabled={loading}
              onClick={() => void runFetch(request)}
              className="inline-flex min-h-7 items-center gap-1 rounded-full bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
            >
              <RefreshCw size={12} aria-hidden="true" />
              <span>
                {t("boost6c.curve.refreshBtn", {
                  defaultValue: isEn ? "Recompute" : "重新计算",
                })}
              </span>
            </button>
          ) : null}

          {lastValidData ? (
            <DeterministicVerificationBadge
              subjectId={resolvedSubject}
              surface={surface}
              engineType="sympy_symbolic"
              verified={Boolean(
                lastValidData.verification_meta?.sympy_verified,
              )}
              elapsedMs={elapsedMs}
              verifiedQuantities={
                lastValidData.verification_summary?.verified_quantities?.length
                  ? lastValidData.verification_summary.verified_quantities
                  : derivedQuantities
              }
              summary={lastValidData.verification_summary ?? undefined}
            />
          ) : null}
        </div>
      </div>

      {/* Non-destructive degradation banner: preserves existing canvas */}
      {degradedError && lastValidData ? (
        <div
          role="alert"
          data-testid="numeric-curve-degraded-banner"
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-warning/35 bg-warning-surface px-3 py-2 text-xs text-warning-foreground"
        >
          <div className="flex min-w-0 items-center gap-1.5">
            <AlertTriangle size={13} aria-hidden="true" className="shrink-0" />
            <span className="min-w-0 break-words">
              {t("boost6c.curve.degradedNotice", {
                reason: degradedError,
                defaultValue: isEn
                  ? `Curve update failed — previous canvas preserved: ${degradedError}`
                  : `本次数值曲线更新异常，已保留上一帧画布：${degradedError}`,
              })}
            </span>
          </div>
          {request ? (
            <button
              type="button"
              data-testid="numeric-curve-degraded-retry"
              onClick={() => void runFetch(request)}
              className="shrink-0 rounded-full bg-[var(--card)] px-2.5 py-0.5 font-medium text-[var(--foreground)] hover:text-[var(--primary)]"
            >
              {t("boost6c.curve.refreshBtn", {
                defaultValue: isEn ? "Recompute" : "重新计算",
              })}
            </button>
          ) : null}
        </div>
      ) : null}

      {/* Direct reuse of FunctionMicroElement (never cleared on error if lastValidData exists) */}
      {lastValidData ? (
        <div data-testid="numeric-curve-canvas-wrapper">
          <FunctionMicroElement
            spec={lastValidData}
            onPinHighlight={onPinHighlight}
          />
          {landmarks &&
          ((landmarks.zeros?.length ?? 0) > 0 ||
            (landmarks.extrema?.length ?? 0) > 0 ||
            (landmarks.intersections?.length ?? 0) > 0 ||
            (landmarks.singularities?.length ?? 0) > 0 ||
            landmarks.integral) ? (
            <div
              data-testid="numeric-curve-landmarks-bar"
              className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-[var(--foreground-secondary)]"
            >
              {(landmarks.zeros?.length ?? 0) > 0 ? (
                <span className="rounded-full bg-[var(--card)] px-2.5 py-1 font-mono tabular-nums">
                  {t("boost6c.curve.landmarksZeros", {
                    defaultValue: isEn ? "Zeros" : "零点",
                  })}
                  {`: ${landmarks.zeros!.slice(0, 3).map((z) => z.exact_x ?? z.x).join(", ")}`}
                </span>
              ) : null}
              {(landmarks.extrema?.length ?? 0) > 0 ? (
                <span className="rounded-full bg-[var(--card)] px-2.5 py-1 font-mono tabular-nums">
                  {t("boost6c.curve.landmarksExtrema", {
                    defaultValue: isEn ? "Extrema" : "极值",
                  })}
                  {`: ${landmarks.extrema!.slice(0, 2).map((e) => `(${e.exact_x ?? e.x}, ${e.exact_y ?? e.y})`).join(" · ")}`}
                </span>
              ) : null}
              {(landmarks.intersections?.length ?? 0) > 0 ? (
                <span className="rounded-full bg-[var(--card)] px-2.5 py-1 font-mono tabular-nums">
                  {t("boost6c.curve.landmarksIntersections", {
                    defaultValue: isEn ? "Intersections" : "交点",
                  })}
                  {`: ${landmarks.intersections!.slice(0, 2).map((p) => `(${p.exact_x ?? p.x}, ${p.exact_y ?? p.y})`).join(" · ")}`}
                </span>
              ) : null}
              {(landmarks.singularities?.length ?? 0) > 0 ? (
                <span className="rounded-full bg-[var(--card)] px-2.5 py-1 font-mono tabular-nums">
                  {t("boost6c.curve.landmarksSingularities", {
                    defaultValue: isEn ? "Singularities" : "奇点",
                  })}
                  {`: ${landmarks.singularities!
                    .slice(0, 2)
                    .map((s) =>
                      s.kind === "removable"
                        ? `x=${s.exact_x ?? s.x}→${s.limit ?? s.y ?? ""}`
                        : `x=${s.exact_x ?? s.x}`,
                    )
                    .join(", ")}`}
                </span>
              ) : null}
              {landmarks.integral ? (
                <span className="rounded-full bg-[var(--accent)] px-2.5 py-1 font-mono font-medium tabular-nums text-[var(--accent-foreground)]">
                  {t("boost6c.curve.landmarksIntegral", {
                    defaultValue: isEn ? "Integral" : "积分面积",
                  })}
                  {` = ${landmarks.integral.exact ?? landmarks.integral.value}`}
                </span>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : degradedError ? (
        <div
          role="alert"
          data-testid="numeric-curve-empty-fallback"
          className="rounded-[var(--dt-radius-lg)] bg-[var(--card)] p-4 text-xs text-warning-foreground"
        >
          <div className="flex items-center gap-2 font-medium">
            <AlertTriangle size={14} aria-hidden="true" className="shrink-0" />
            <span>
              {t("boost6c.curve.emptyError", {
                reason: degradedError,
                defaultValue: isEn
                  ? `Unable to render curve: ${degradedError}`
                  : `暂无法渲染曲线：${degradedError}`,
              })}
            </span>
          </div>
        </div>
      ) : null}
    </article>
  );
}

export default NumericCurvePreviewCard;
