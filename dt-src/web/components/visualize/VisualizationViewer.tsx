"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, Code2, Copy, Check, ExternalLink, Eye, EyeOff, FlaskConical, Loader2, Maximize2, PanelRightOpen, RotateCcw, X } from "lucide-react";
import { openLabIntent } from "@/features/lab/model/lab-intent-bridge";
import { sanitizeVisualState } from "@/lib/visual-artifact-bridge";
import { publishObservedVisualState } from "@/lib/visual-state-store";
import {
  buildVisualRepairKey,
  markVisualRepairFailed,
  MAX_AUTO_REPAIRS,
  requestSilentVisualRepair,
  runVisualRepairOnce,
  type VisualRepairRequestInput,
  type VisualRepairResult,
  type VisualRuntimeErrorPhase,
  type VisualRuntimeHealthFailure,
} from "@/lib/visual-self-heal";
import { useTranslation } from "react-i18next";
import { Mermaid } from "@/components/Mermaid";
import {
  createIframeBridgeNonce,
  loadIframeMathHead,
  prepareIframeHtml,
  readHostIframeTheme,
} from "@/lib/iframe-html";
import { sanitizeSvg, splitSvgBlocks } from "@/lib/svg-sanitize";
import { subscribeToThemeChanges } from "@/lib/theme";
import {
  isManimResult,
  type VisualizeCanvasResult,
  type VisualizeResult,
} from "@/lib/visualize-types";
import "./svg-theme.css";

export { sanitizeSvg };

const Geogebra = dynamic(() => import("@/components/Geogebra"), {
  ssr: false,
});

const InteractiveMathLab = dynamic(
  () => import("@/components/visualize/InteractiveMathLab"),
  { ssr: false },
);

const ReactiveNotebookLab = dynamic(
  () => import("@/components/visualize/ReactiveNotebookLab"),
  { ssr: false },
);

function stripCodeFence(source: string): string {
  const trimmed = source.trim();
  const fenced = trimmed.match(
    /^```(?:json|javascript|js)?\s*([\s\S]*?)\s*```$/i,
  );
  return fenced ? fenced[1].trim() : trimmed;
}

function parseChartConfig(source: string): unknown {
  const raw = stripCodeFence(source);
  try {
    return JSON.parse(raw);
  } catch {
    const jsonish = raw
      .replace(/([{,]\s*)([A-Za-z_$][\w$]*)\s*:/g, '$1"$2":')
      .replace(/'([^'\\]*(?:\\.[^'\\]*)*)'/g, (_match, value: string) =>
        JSON.stringify(value.replace(/\\'/g, "'")),
      )
      .replace(/,\s*([}\]])/g, "$1");
    return JSON.parse(jsonish);
  }
}

function ChartJsRenderer({ config }: { config: string }) {
  const { t } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<unknown>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function render() {
      if (!canvasRef.current) return;

      try {
        const ChartModule = await import("chart.js/auto");
        const Chart = ChartModule.default;

        if (chartRef.current) {
          (chartRef.current as InstanceType<typeof Chart>).destroy();
          chartRef.current = null;
        }

        const parsedConfig = parseChartConfig(config) as ConstructorParameters<
          typeof Chart
        >[1];

        if (cancelled) return;

        chartRef.current = new Chart(canvasRef.current, parsedConfig);
        setError(null);
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : t("Failed to render chart"),
          );
        }
      }
    }

    void render();

    return () => {
      cancelled = true;
      if (chartRef.current) {
        (chartRef.current as { destroy: () => void }).destroy();
        chartRef.current = null;
      }
    };
  }, [config, t]);

  if (error) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 dark:border-red-900/60 dark:bg-red-950/30">
        <p className="text-sm font-medium text-red-600 dark:text-red-400">
          {t("Chart rendering error")}
        </p>
        <pre className="mt-2 whitespace-pre-wrap text-xs text-red-500">
          {error}
        </pre>
      </div>
    );
  }

  return (
    <div className="dt-chart-wrap relative w-full">
      <canvas ref={canvasRef} />
    </div>
  );
}

function postIframeTheme(
  iframe: HTMLIFrameElement | null,
  forcedMode?: "light" | "dark",
) {
  const win = iframe?.contentWindow;
  if (!win) return;
  win.postMessage(
    { type: "dt:theme-change", ...readHostIframeTheme(forcedMode) },
    "*",
  );
}

function HtmlRenderer({
  html,
  title,
  description,
  altText,
  visualId,
  sessionKey,
  onRequestRepair,
  maxAutoRepairs = MAX_AUTO_REPAIRS,
  hideOpenInNewTab = false,
  openInNewTabRef,
  externalPreservedNotice = false,
}: {
  html: string;
  title?: string;
  description?: string;
  altText?: string;
  visualId?: string;
  sessionKey?: string | null;
  onRequestRepair?: (input: VisualRepairRequestInput) => Promise<VisualRepairResult>;
  maxAutoRepairs?: number;
  hideOpenInNewTab?: boolean;
  openInNewTabRef?: { current: (() => void) | null };
  externalPreservedNotice?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(560);
  const [activeHtml, setActiveHtml] = useState(html || "");
  const [bridgeNonce, setBridgeNonce] = useState(() => createIframeBridgeNonce());
  const [healthState, setHealthState] = useState<
    "idle" | "ok" | "repairing" | "repaired" | "degraded"
  >("idle");
  const [preservedNotice, setPreservedNotice] = useState(false);
  const [lastFailure, setLastFailure] = useState<VisualRuntimeHealthFailure | null>(null);
  const repairKey = useMemo(() => buildVisualRepairKey(visualId, html || ""), [visualId, html]);
  const mountedRef = useRef(true);
  const hasHealthyRenderRef = useRef(false);
  const hasAppliedRepairRef = useRef(false);
  const isRepairingRef = useRef(false);
  const lastAppliedSrcdocRef = useRef<string>("");
  const lastPropHtmlRef = useRef<string>(html || "");

  // Sync incoming HTML updates while NEVER blanking an already-rendered diagram on empty/429 updates.
  useEffect(() => {
    const incoming = html || "";
    if (incoming === lastPropHtmlRef.current) return;
    lastPropHtmlRef.current = incoming;
    const trimmed = incoming.trim();
    const looksTransientError =
      !trimmed ||
      (!trimmed.includes("<") &&
        /429|rate.?limit|too many requests|network|timeout|error/i.test(trimmed));
    if (looksTransientError) {
      if (activeHtml) {
        setPreservedNotice(true);
      }
      return;
    }
    setPreservedNotice(false);
    setBridgeNonce(createIframeBridgeNonce());
    setActiveHtml(incoming);
  }, [html, activeHtml]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      isRepairingRef.current = false;
    };
  }, []);

  const [localHead, setLocalHead] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    loadIframeMathHead().then(
      head => { if (active) setLocalHead(head); },
      () => { if (active) setLocalHead(""); },
    );
    return () => { active = false; };
  }, []);

  // Capture initial host theme only when `activeHtml` changes; theme switches use
  // `postMessage('dt:theme-change')` so `srcdoc` never reloads and resets state.
  const prepared = useMemo(
    () =>
      localHead === null
        ? ""
        : prepareIframeHtml(activeHtml || "", readHostIframeTheme(), localHead, {
            nonce: bridgeNonce,
          }),
    [activeHtml, bridgeNonce, localHead],
  );

  useEffect(() => {
    const iframe = iframeRef.current;
    if (!iframe || !prepared || healthState === "degraded") {
      if (healthState === "degraded") {
        lastAppliedSrcdocRef.current = "";
      }
      return;
    }
    if (lastAppliedSrcdocRef.current === prepared) return;
    lastAppliedSrcdocRef.current = prepared;
    iframe.srcdoc = prepared;
  }, [prepared, healthState]);

  const syncTheme = useCallback((forcedMode?: "light" | "dark") => {
    postIframeTheme(iframeRef.current, forcedMode);
  }, []);

  useEffect(() => subscribeToThemeChanges((resolved) => syncTheme(resolved)), [syncTheme]);

  // Listen for the iframe bridge: sendPrompt(), passive slider state observation,
  // nonce-verified runtime health telemetry (with max-1 silent self-heal), and height.
  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      const iframe = iframeRef.current;
      if (!iframe || e.source !== iframe.contentWindow) return;
      if (
        e.origin !== "null" &&
        e.origin !== "" &&
        e.origin !== window.location.origin
      ) {
        return;
      }
      const data = e.data as {
        type?: string;
        nonce?: unknown;
        text?: string;
        state?: unknown;
        height?: number;
        status?: string;
        phase?: string;
        message?: string;
        line?: unknown;
        col?: unknown;
        stack?: unknown;
      };
      if (!data || typeof data !== "object") return;
      const incomingNonce = typeof data.nonce === "string" ? data.nonce : "";
      const hasValidNonce = Boolean(incomingNonce) && incomingNonce === bridgeNonce;

      if (data.type === "dt:visualize-health") {
        if (!hasValidNonce) return;
        if (data.status === "ok") {
          hasHealthyRenderRef.current = true;
          setPreservedNotice(false);
          setHealthState((prev) =>
            prev === "repairing" || prev === "repaired" ? "repaired" : "ok",
          );
          return;
        }
        if (data.status === "error") {
          const rawPhase = String(data.phase || "runtime_error");
          const phase: VisualRuntimeErrorPhase =
            rawPhase === "unhandled_rejection" || rawPhase === "blank_render"
              ? rawPhase
              : "runtime_error";
          const failure: VisualRuntimeHealthFailure = {
            phase,
            message: String(data.message || phase).trim().slice(0, 320),
            ...(typeof data.line === "number" && Number.isFinite(data.line) && data.line > 0
              ? { line: Math.floor(data.line) }
              : {}),
            ...(typeof data.col === "number" && Number.isFinite(data.col) && data.col > 0
              ? { col: Math.floor(data.col) }
              : {}),
            ...(typeof data.stack === "string" && data.stack.trim()
              ? { stack: data.stack.trim().slice(0, 360) }
              : {}),
          };
          if (isRepairingRef.current) {
            return;
          }
          // Transient 429/rate-limit/network errors after a healthy diagram render MUST NOT clear the diagram.
          const isTransientNetError = /429|rate.?limit|too many requests|network|timeout|abort/i.test(
            failure.message,
          );
          if (hasHealthyRenderRef.current && isTransientNetError) {
            setPreservedNotice(true);
            return;
          }
          setLastFailure(failure);
          if (hasAppliedRepairRef.current) {
            markVisualRepairFailed(repairKey, failure.message);
            if (hasHealthyRenderRef.current) {
              setPreservedNotice(true);
              return;
            }
            setHealthState("degraded");
            return;
          }
          const visualKey = repairKey;
          const repairFn = onRequestRepair ?? requestSilentVisualRepair;
          const lang: "zh" | "en" = String(i18n.language || "zh")
            .toLowerCase()
            .startsWith("zh")
            ? "zh"
            : "en";
          const repairPromise = runVisualRepairOnce(visualKey, maxAutoRepairs, () =>
            repairFn({
              visualKey,
              title,
              description,
              html: activeHtml,
              failure,
              language: lang,
            }),
          );
          if (!repairPromise) {
            if (hasHealthyRenderRef.current) {
              setPreservedNotice(true);
              return;
            }
            setHealthState("degraded");
            return;
          }
          isRepairingRef.current = true;
          setHealthState("repairing");
          void repairPromise
            .then((repairRes) => {
              isRepairingRef.current = false;
              if (!mountedRef.current) return;
              if (repairRes.ok && repairRes.repairedHtml) {
                hasAppliedRepairRef.current = true;
                setBridgeNonce(createIframeBridgeNonce());
                setActiveHtml(repairRes.repairedHtml);
                setHealthState("repaired");
              } else if (
                hasHealthyRenderRef.current ||
                /429|rate.?limit|too many requests|timeout|network/i.test(
                  String(repairRes.reason || ""),
                )
              ) {
                setPreservedNotice(true);
                setHealthState("ok");
              } else {
                setHealthState("degraded");
              }
            })
            .catch(() => {
              isRepairingRef.current = false;
              if (!mountedRef.current) return;
              if (hasHealthyRenderRef.current) {
                setPreservedNotice(true);
                setHealthState("ok");
              } else {
                setHealthState("degraded");
              }
            });
        }
        return;
      }

      if (data.type === "dt:visualize-state") {
        if (!hasValidNonce) return;
        const cleanState = sanitizeVisualState(data.state);
        if (cleanState) {
          publishObservedVisualState({
            visualId: visualId || title || repairKey,
            title,
            state: cleanState,
            sessionKey,
          });
        }
        return;
      }

      if (
        (data.type === "lucern-kit-height" ||
          data.type === "lk:height" ||
          data.type === "deeptutor:visualization:resize") &&
        typeof data.height === "number" &&
        Number.isFinite(data.height)
      ) {
        setHeight(Math.min(2400, Math.max(240, Math.ceil(data.height) + 20)));
        return;
      }

      if (incomingNonce && !hasValidNonce) return;

      if (data.type === "dt:visualize-prompt" && typeof data.text === "string") {
        const cleanText = data.text.trim().slice(0, 500);
        if (cleanText) {
          const cleanState = sanitizeVisualState(data.state);
          window.dispatchEvent(
            new CustomEvent("dt:visualize-prompt", {
              detail: cleanState
                ? { text: cleanText, state: cleanState, ...(title ? { title } : {}) }
                : cleanText,
            }),
          );
        }
      } else if (
        data.type === "dt:visualize-height" &&
        typeof data.height === "number" &&
        Number.isFinite(data.height)
      ) {
        setHeight(Math.min(2400, Math.max(240, Math.ceil(data.height) + 20)));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [
    activeHtml,
    bridgeNonce,
    description,
    i18n.language,
    maxAutoRepairs,
    onRequestRepair,
    repairKey,
    sessionKey,
    title,
    visualId,
  ]);

  const handleOpenInNewTab = () => {
    try {
      const liveHtml = prepareIframeHtml(
        activeHtml || "",
        readHostIframeTheme(),
        localHead ?? "",
      );
      const contentUrl = URL.createObjectURL(
        new Blob([liveHtml], { type: "text/html" }),
      );
      const wrapper = `<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${t("Visualization").replace(/[&<>]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[char]!)}</title><style>html,body,iframe{height:100%;width:100%;margin:0;border:0;}</style></head><body><iframe sandbox="allow-scripts" src="${contentUrl}"></iframe></body></html>`;
      const url = URL.createObjectURL(
        new Blob([wrapper], { type: "text/html" }),
      );
      window.open(url, "_blank", "noopener,noreferrer");
      setTimeout(() => {
        URL.revokeObjectURL(url);
        URL.revokeObjectURL(contentUrl);
      }, 60_000);
    } catch {
      /* no-op */
    }
  };

  useEffect(() => {
    if (!openInNewTabRef) return;
    openInNewTabRef.current = prepared ? handleOpenInNewTab : null;
    return () => {
      openInNewTabRef.current = null;
    };
  });

  if (healthState === "degraded") {
    return (
      <div
        role="status"
        data-testid="viz-honest-degradation"
        className="rounded-lg border border-[var(--warning)] bg-[var(--warning-surface)] p-4 text-[var(--foreground)]"
      >
        <div className="flex items-start gap-2.5">
          <AlertTriangle
            size={16}
            strokeWidth={1.8}
            aria-hidden="true"
            className="mt-0.5 shrink-0 text-[var(--warning)]"
          />
          <div className="min-w-0 flex-1 space-y-1.5">
            <p className="m-0 text-[13.5px] font-semibold text-[var(--foreground)]">
              {t("inlineVisual.degradedTitle")}
            </p>
            <p className="m-0 text-[13px] leading-relaxed text-[var(--foreground-secondary)]">
              {altText || description || t("inlineVisual.degradedDescription")}
            </p>
            {lastFailure?.message ? (
              <p className="m-0 font-mono text-[12px] text-[var(--muted-foreground)]">
                {t("inlineVisual.degradedReason", { reason: lastFailure.message })}
              </p>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative w-full">
      {healthState === "repairing" ? (
        <div
          role="status"
          data-testid="viz-self-healing-banner"
          className="mb-2 flex items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-[12.5px] text-[var(--foreground)]"
        >
          <Loader2
            size={13}
            strokeWidth={1.8}
            aria-hidden="true"
            className="shrink-0 animate-spin text-[var(--primary)] motion-reduce:animate-none"
          />
          <span>{t("inlineVisual.selfHealRepairing")}</span>
        </div>
      ) : healthState === "repaired" ? (
        <div
          role="status"
          data-testid="viz-self-healed-badge"
          className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-[var(--success)] bg-[var(--success-surface)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--success)]"
        >
          <Check size={12} aria-hidden="true" />
          <span>{t("inlineVisual.selfHealRecovered")}</span>
        </div>
      ) : null}
      {preservedNotice || externalPreservedNotice ? (
        <div
          role="status"
          data-testid="v130-preserved-notice"
          className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-xs text-[var(--muted-foreground)]"
        >
          <AlertTriangle size={12} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
          <span>{t("v130Diagram.preservedOnError")}</span>
        </div>
      ) : null}
      {!hideOpenInNewTab ? (
        <div
          data-testid="viz-html-header-bar"
          className="flex items-center justify-end gap-2 border-b border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5"
        >
          <button
            type="button"
            disabled={!prepared}
            onClick={handleOpenInNewTab}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] disabled:opacity-50"
          >
            <ExternalLink size={11} strokeWidth={1.8} />
            {t("Open in new tab")}
          </button>
        </div>
      ) : null}
      {localHead === "" && <p role="status">{t("Local math fonts and formulas are unavailable.")}</p>}
      <iframe
        ref={iframeRef}
        title={t("HTML visualization")}
        sandbox="allow-scripts"
        data-bridge-nonce={bridgeNonce}
        onLoad={() => syncTheme()}
        className={`w-full bg-[var(--card)] ${hideOpenInNewTab ? "rounded-lg border border-[var(--border)]" : "block"}`}
        style={{ minHeight: 320, height }}
      />
    </div>
  );
}

function PluginIframeRenderer({ result }: { result: VisualizeCanvasResult }) {
  const { t } = useTranslation();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(560);
  const entryUrl = result.renderer.entry_url;

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const iframe = iframeRef.current;
      if (!iframe || event.source !== iframe.contentWindow) return;
      if (
        event.origin !== "null" &&
        event.origin !== "" &&
        event.origin !== window.location.origin
      ) {
        return;
      }
      const data = event.data as {
        type?: string;
        text?: string;
        state?: unknown;
        height?: number;
      };
      if (!data || typeof data !== "object") return;
      if (
        (data.type === "deeptutor:visualization:prompt" ||
          data.type === "dt:visualize-prompt") &&
        typeof data.text === "string"
      ) {
        const cleanText = data.text.trim().slice(0, 500);
        if (cleanText) {
          const cleanState = sanitizeVisualState(data.state);
          const vizTitle = result.presentation.title || undefined;
          window.dispatchEvent(
            new CustomEvent("dt:visualize-prompt", {
              detail: cleanState
                ? { text: cleanText, state: cleanState, ...(vizTitle ? { title: vizTitle } : {}) }
                : cleanText,
            }),
          );
        }
      }
      if (
        (data.type === "deeptutor:visualization:resize" ||
          data.type === "dt:visualize-height") &&
        typeof data.height === "number" &&
        Number.isFinite(data.height)
      ) {
        setHeight(Math.min(2400, Math.max(240, Math.ceil(data.height) + 20)));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [result.presentation.title]);

  useEffect(
    () => subscribeToThemeChanges((resolved) => postIframeTheme(iframeRef.current, resolved)),
    [],
  );

  if (!entryUrl) {
    return (
      <div className="p-4 text-sm text-red-600">
        {t("Visualizer renderer is unavailable")}
      </div>
    );
  }

  return (
    <iframe
      ref={iframeRef}
      src={entryUrl}
      title={result.presentation.title || result.renderer.id}
      sandbox="allow-scripts"
      className="w-full rounded-lg border-0 bg-[var(--card)]"
      style={{ minHeight: 320, height }}
      onLoad={() => {
        iframeRef.current?.contentWindow?.postMessage(
          {
            type: "deeptutor:visualization:render",
            schema_version: result.schema_version,
            renderer: result.renderer,
            payload: result.payload,
            presentation: result.presentation,
            interaction: result.interaction,
          },
          "*",
        );
        postIframeTheme(iframeRef.current);
      }}
    />
  );
}

interface DiagramParamSpec {
  name: string;
  label: string;
  min: number;
  max: number;
  step: number;
  value: number;
  unit?: string;
}

interface DiagramSelectedElem {
  id: string;
  label: string;
  value: string;
  relation: string;
  relGroup: string;
}

function parseDiagramParams(svgHtml: string): DiagramParamSpec[] {
  const m = svgHtml.match(/data-params-json="([^"]+)"/i);
  if (!m) return [];
  try {
    const decoded = m[1]
      .replace(/&quot;/g, '"')
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">");
    const parsed = JSON.parse(decoded);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item): item is DiagramParamSpec =>
          Boolean(item) &&
          typeof item === "object" &&
          typeof item.name === "string" &&
          typeof item.min === "number" &&
          typeof item.max === "number" &&
          typeof item.value === "number" &&
          Number.isFinite(item.min) &&
          Number.isFinite(item.max) &&
          Number.isFinite(item.value) &&
          item.max > item.min,
      )
      .slice(0, 4);
  } catch {
    return [];
  }
}

function SvgFigure({ svg, visualId }: { svg: string; visualId?: string }) {
  const { t } = useTranslation();
  const rootRef = useRef<HTMLDivElement>(null);
  const trimmed = svg.trim();
  const looksSvg = trimmed.startsWith("<svg") || trimmed.startsWith("<?xml");

  // Client-only component (mounted via dynamic ssr:false), so DOMParser is
  // always available and there's no SSR/hydration concern — sanitize in useMemo.
  const safe = useMemo(
    () => (looksSvg ? sanitizeSvg(trimmed) : ""),
    [looksSvg, trimmed],
  );

  // Preserve the last valid rendered SVG so transient 429 / malformed updates NEVER blank the figure.
  const [lastValidSvg, setLastValidSvg] = useState<string>(() => safe);
  const prevValidSvgRef = useRef<string>(safe);
  const [hideAux, setHideAux] = useState(false);
  const [selectedElem, setSelectedElem] = useState<DiagramSelectedElem | null>(null);
  const [paramValues, setParamValues] = useState<Record<string, number>>({});

  useEffect(() => {
    if (safe) {
      setLastValidSvg(safe);
      if (prevValidSvgRef.current && prevValidSvgRef.current !== safe) {
        setSelectedElem(null);
        setParamValues({});
      }
      prevValidSvgRef.current = safe;
    }
  }, [safe]);

  const effectiveSvg = safe || lastValidSvg;
  const isPreservedAfterError = !safe && Boolean(lastValidSvg);

  const hasAuxLines = useMemo(
    () => Boolean(effectiveSvg && effectiveSvg.includes('data-aux="true"')),
    [effectiveSvg],
  );
  const hasInteractiveElems = useMemo(
    () => Boolean(effectiveSvg && effectiveSvg.includes("data-elem-id=")),
    [effectiveSvg],
  );
  const paramSpecs = useMemo(
    () => (effectiveSvg ? parseDiagramParams(effectiveSvg) : []),
    [effectiveSvg],
  );

  // Sync DOM highlight classes cleanly when selected element changes.
  useEffect(() => {
    const host = rootRef.current;
    if (!host) return;
    host.querySelectorAll(".dt-diagram-selected").forEach((el) => {
      el.classList.remove("dt-diagram-selected");
    });
    if (!selectedElem) return;
    host.querySelectorAll("[data-elem-id]").forEach((el) => {
      const eid = el.getAttribute("data-elem-id") || "";
      const grp = el.getAttribute("data-rel-group") || "";
      if (eid === selectedElem.id || (selectedElem.relGroup && grp === selectedElem.relGroup)) {
        el.classList.add("dt-diagram-selected");
      }
    });
  }, [selectedElem, effectiveSvg]);

  if (!effectiveSvg) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 dark:border-red-900/60 dark:bg-red-950/30">
        <p className="text-sm font-medium text-red-600 dark:text-red-400">
          {t("SVG rendering error")}
        </p>
        <pre className="mt-2 whitespace-pre-wrap text-xs text-red-500">
          {looksSvg
            ? t("SVG could not be safely rendered")
            : t("Invalid SVG: does not start with <svg")}
        </pre>
      </div>
    );
  }

  // Inline (not <img>) so host CSS and the SVG's own <style> apply. Clicking a
  // node carrying data-prompt drops a follow-up question into the composer;
  // clicking a data-elem-id node highlights its geometric relation and value.
  const onSvgClick = (e: MouseEvent<HTMLDivElement>) => {
    const target = e.target as Element;
    const promptNode = target.closest?.("[data-prompt]");
    const prompt = promptNode?.getAttribute("data-prompt")?.trim();
    if (prompt) {
      window.dispatchEvent(
        new CustomEvent("dt:visualize-prompt", { detail: prompt }),
      );
    }
    const elemNode = target.closest?.("[data-elem-id]");
    if (elemNode) {
      const id = elemNode.getAttribute("data-elem-id") || "";
      if (selectedElem && selectedElem.id === id) {
        setSelectedElem(null);
      } else {
        setSelectedElem({
          id,
          label: elemNode.getAttribute("data-elem-label") || id,
          value: elemNode.getAttribute("data-elem-value") || "",
          relation: elemNode.getAttribute("data-elem-relation") || "",
          relGroup: elemNode.getAttribute("data-rel-group") || "",
        });
      }
    } else if (selectedElem) {
      setSelectedElem(null);
    }
  };

  const handleParamChange = (spec: DiagramParamSpec, nextVal: number) => {
    const nextMap = {
      ...Object.fromEntries(paramSpecs.map((sp) => [sp.name, paramValues[sp.name] ?? sp.value])),
      [spec.name]: nextVal,
    };
    setParamValues(nextMap);
    window.dispatchEvent(
      new CustomEvent("dt:diagram-param-change", {
        detail: {
          visualId,
          param: spec.name,
          value: nextVal,
          values: nextMap,
        },
      }),
    );
  };

  const handleResetParams = () => {
    const defaults = Object.fromEntries(paramSpecs.map((sp) => [sp.name, sp.value]));
    setParamValues(defaults);
    window.dispatchEvent(
      new CustomEvent("dt:diagram-param-change", {
        detail: { visualId, param: "__reset__", value: 0, values: defaults },
      }),
    );
  };

  const showControlStrip = hasAuxLines || hasInteractiveElems || paramSpecs.length > 0 || isPreservedAfterError;

  return (
    <div className="w-full space-y-1.5 bg-transparent">
      <div
        ref={rootRef}
        data-hide-aux={hideAux ? "true" : "false"}
        className={`dt-svg-root flex justify-center overflow-x-auto${selectedElem ? " dt-diagram-has-selection" : ""}`}
        onClick={onSvgClick}
        dangerouslySetInnerHTML={{ __html: effectiveSvg }}
      />
      {showControlStrip ? (
        <div
          data-testid="v130-diagram-controls"
          className="flex flex-wrap items-center justify-center gap-2 pt-0.5 text-xs text-[var(--muted-foreground)]"
        >
          {selectedElem ? (
            <span
              data-testid="v130-selected-relation"
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--secondary)] px-2.5 py-0.5 text-xs text-[var(--foreground)]"
            >
              <strong className="font-semibold text-[var(--primary)]">{selectedElem.label}</strong>
              {selectedElem.value ? (
                <span className="font-mono text-xs">{selectedElem.value}</span>
              ) : null}
              {selectedElem.relation ? (
                <span className="text-[var(--muted-foreground)]">· {selectedElem.relation}</span>
              ) : null}
              <button
                type="button"
                aria-label={t("v130Diagram.clearSelection")}
                onClick={() => setSelectedElem(null)}
                className="ml-0.5 inline-flex size-4 items-center justify-center rounded-full text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              >
                <X size={11} aria-hidden="true" />
              </button>
            </span>
          ) : hasInteractiveElems ? (
            <span className="text-xs text-[var(--muted-foreground)] opacity-80">
              {t("v130Diagram.inspectHint")}
            </span>
          ) : null}

          {hasAuxLines ? (
            <button
              type="button"
              data-testid="v130-aux-toggle"
              aria-pressed={hideAux}
              onClick={() => setHideAux((prev) => !prev)}
              className="inline-flex items-center gap-1 rounded-full bg-transparent px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              {hideAux ? (
                <Eye size={12} strokeWidth={1.8} aria-hidden="true" />
              ) : (
                <EyeOff size={12} strokeWidth={1.8} aria-hidden="true" />
              )}
              <span>{hideAux ? t("v130Diagram.showAux") : t("v130Diagram.hideAux")}</span>
            </button>
          ) : null}

          {paramSpecs.length > 0 ? (
            <div
              data-testid="v130-param-controls"
              className="inline-flex flex-wrap items-center gap-2.5"
            >
              {paramSpecs.map((spec) => {
                const curVal = paramValues[spec.name] ?? spec.value;
                return (
                  <label
                    key={spec.name}
                    className="inline-flex items-center gap-1.5 text-xs text-[var(--muted-foreground)]"
                  >
                    <span>{spec.label}</span>
                    <input
                      type="range"
                      aria-label={spec.label}
                      min={spec.min}
                      max={spec.max}
                      step={spec.step || 0.1}
                      value={curVal}
                      onChange={(ev) => handleParamChange(spec, Number(ev.target.value))}
                      className="h-1 w-20 cursor-pointer accent-[var(--primary)]"
                    />
                    <span className="font-mono text-xs text-[var(--foreground)]">
                      {curVal}
                      {spec.unit || ""}
                    </span>
                  </label>
                );
              })}
              <button
                type="button"
                data-testid="v130-reset-params"
                onClick={handleResetParams}
                className="inline-flex items-center gap-1 rounded-full bg-transparent px-2 py-0.5 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              >
                <RotateCcw size={11} strokeWidth={1.8} aria-hidden="true" />
                <span>{t("v130Diagram.resetParams")}</span>
              </button>
            </div>
          ) : null}

          {isPreservedAfterError ? (
            <span
              role="status"
              data-testid="v130-preserved-notice"
              className="inline-flex items-center gap-1 rounded-full bg-[var(--secondary)] px-2 py-0.5 text-xs text-[var(--muted-foreground)]"
            >
              <AlertTriangle size={11} aria-hidden="true" className="text-[var(--primary)]" />
              <span>{t("v130Diagram.preservedOnError")}</span>
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function SvgRenderer({ svg, visualId }: { svg: string; visualId?: string }) {
  const blocks = useMemo(() => splitSvgBlocks(svg.trim()), [svg]);
  if (blocks.length <= 1) {
    return <SvgFigure svg={blocks[0] ?? svg} visualId={visualId} />;
  }
  return (
    <div className="flex w-full flex-col gap-4">
      {blocks.map((block, i) => (
        <SvgFigure key={i} svg={block} visualId={visualId ? `${visualId}-${i}` : undefined} />
      ))}
    </div>
  );
}

function CanvasVisualization({
  result,
  visualId,
  sessionKey,
  onRequestRepair,
  maxAutoRepairs,
  hideOpenInNewTab = false,
  openInNewTabRef,
}: {
  result: VisualizeCanvasResult;
  visualId?: string;
  sessionKey?: string | null;
  onRequestRepair?: (input: VisualRepairRequestInput) => Promise<VisualRepairResult>;
  maxAutoRepairs?: number;
  hideOpenInNewTab?: boolean;
  openInNewTabRef?: { current: (() => void) | null };
}) {
  const { t } = useTranslation();
  const lastValidHtmlRef = useRef<{ visualId?: string; html: string } | null>(null);
  if (result.renderer.target === "iframe") {
    return <PluginIframeRenderer result={result} />;
  }

  const renderer = result.renderer.native_renderer || result.render_type;
  if (renderer === "svg") {
    return <SvgRenderer svg={result.code.content} visualId={visualId} />;
  }
  if (renderer === "mermaid" || renderer === "mindmap") {
    return <Mermaid chart={result.code.content} />;
  }
  if (renderer === "html") {
    const rawHtml = result.code.content || "";
    const trimmedHtml = rawHtml.trim();
    const isTransientHtmlError =
      !trimmedHtml ||
      (!trimmedHtml.includes("<") &&
        /429|rate.?limit|too many requests|network|timeout|error/i.test(trimmedHtml));
    let effectiveHtml = rawHtml;
    let htmlPreservedOnError = false;
    if (!isTransientHtmlError) {
      lastValidHtmlRef.current = { visualId, html: rawHtml };
    } else if (
      lastValidHtmlRef.current &&
      lastValidHtmlRef.current.visualId === visualId &&
      lastValidHtmlRef.current.html
    ) {
      effectiveHtml = lastValidHtmlRef.current.html;
      htmlPreservedOnError = true;
    }
    return (
      <HtmlRenderer
        key={buildVisualRepairKey(visualId, effectiveHtml)}
        html={effectiveHtml}
        title={result.presentation.title || undefined}
        description={result.presentation.description || undefined}
        altText={result.presentation.alt_text || undefined}
        visualId={visualId}
        sessionKey={sessionKey}
        onRequestRepair={onRequestRepair}
        maxAutoRepairs={maxAutoRepairs}
        hideOpenInNewTab={hideOpenInNewTab}
        openInNewTabRef={openInNewTabRef}
        externalPreservedNotice={htmlPreservedOnError}
      />
    );
  }
  if (renderer === "chartjs") {
    return <ChartJsRenderer config={result.code.content} />;
  }
  if (renderer === "interactive_math") {
    const raw = result.payload.data;
    const mathPayload =
      raw && typeof raw === "object" && "view" in (raw as Record<string, unknown>)
        ? (raw as import("@/lib/math-lab-eval").MathLabPayload)
        : undefined;
    return (
      <InteractiveMathLab
        payload={mathPayload}
        rawJson={mathPayload ? undefined : result.code.content}
        title={result.presentation.title}
      />
    );
  }
  if (renderer === "reactive_notebook") {
    const raw = result.payload.data;
    let parsed: import("@/lib/reactive-notebook-runtime").ReactiveNotebookPayload | undefined;
    if (raw && typeof raw === "object" && "cells" in (raw as Record<string, unknown>)) {
      parsed = raw as import("@/lib/reactive-notebook-runtime").ReactiveNotebookPayload;
    } else if (result.code.content) {
      try {
        parsed = JSON.parse(result.code.content) as import("@/lib/reactive-notebook-runtime").ReactiveNotebookPayload;
      } catch {
        parsed = undefined;
      }
    }
    return <ReactiveNotebookLab payload={parsed} title={result.presentation.title} />;
  }
  if (renderer === "geogebra") {
    const raw = result.payload.data;
    const payload =
      raw &&
      typeof raw === "object" &&
      Array.isArray((raw as { commands?: unknown }).commands)
        ? (raw as {
            app_name?: string;
            commands: string[];
            view?: {
              x_min: number;
              x_max: number;
              y_min: number;
              y_max: number;
            };
          })
        : undefined;
    return (
      <Geogebra
        payload={payload}
        script={payload ? "" : result.code.content}
        title={result.presentation.title}
      />
    );
  }
  return (
    <div className="p-4 text-sm text-red-600">
      {t("No native renderer is registered for {{renderer}}.", {
        renderer: renderer || result.render_type,
      })}
    </div>
  );
}

function visualizationLabel(result: VisualizeCanvasResult): string {
  const renderer = result.renderer.native_renderer || result.render_type;
  if (renderer === "chartjs") {
    return `Chart.js · ${result.analysis.chart_type || "chart"}`;
  }
  if (renderer === "mermaid") {
    return `Mermaid · ${result.analysis.chart_type || "diagram"}`;
  }
  if (renderer === "mindmap") {
    return `Mind map · ${result.presentation.title || "topics"}`;
  }
  return result.presentation.title
    ? `${result.renderer.id} · ${result.presentation.title}`
    : result.renderer.id;
}

export default function VisualizationViewer({
  result,
  onPinToCanvas,
  inSidePanel = false,
  hidePinAction = false,
  hideOpenInNewTab = false,
  frameless = false,
  openInNewTabRef,
  visualId,
  sessionKey,
  onRequestRepair,
  maxAutoRepairs,
}: {
  result: VisualizeResult;
  onPinToCanvas?: () => void;
  inSidePanel?: boolean;
  hidePinAction?: boolean;
  hideOpenInNewTab?: boolean;
  frameless?: boolean;
  openInNewTabRef?: { current: (() => void) | null };
  visualId?: string;
  sessionKey?: string | null;
  onRequestRepair?: (input: VisualRepairRequestInput) => Promise<VisualRepairResult>;
  maxAutoRepairs?: number;
}) {
  const { t } = useTranslation();

  // All hooks must run unconditionally before any early return — React
  // requires a stable hook order across renders. The text-path body below
  // is the only consumer of these states; the manim path returns earlier
  // and ignores them.
  const [showCode, setShowCode] = useState(false);
  const [copied, setCopied] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    if (!fullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFullscreen(false);
    };
    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [fullscreen]);

  if (isManimResult(result)) {
    return (
      <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 text-xs text-[var(--muted-foreground)]">
        {t("visualize.manimUnavailable")}
      </div>
    );
  }

  // TypeScript narrows ``result`` to the text-only variant from here on.
  // HTML iframe already provides its own "Open in new tab" affordance; the
  // sandboxed iframe also doesn't behave well inside a re-rendered modal.
  const supportsFullscreen =
    result.renderer.target !== "iframe" &&
    result.renderer.native_renderer !== "html";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(result.code.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard API may be unavailable */
    }
  };

  return (
    <div className={frameless ? "space-y-1.5" : "space-y-3"}>
      {/* Visualization area */}
      <div
        data-testid={frameless ? "viz-frameless-surface" : undefined}
        className={`relative ${
          frameless
            ? "bg-transparent"
            : result.renderer.target === "iframe" ||
                result.renderer.native_renderer === "html"
              ? "overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--background)]"
              : "overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--background)] p-4"
        }`}
      >
        {supportsFullscreen && !frameless && (
          <button
            type="button"
            onClick={() => setFullscreen(true)}
            className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[10px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
          >
            <Maximize2 size={10} strokeWidth={1.8} />
            {t("Fullscreen")}
          </button>
        )}
        <CanvasVisualization
          result={result}
          visualId={visualId}
          sessionKey={sessionKey}
          onRequestRepair={onRequestRepair}
          maxAutoRepairs={maxAutoRepairs}
          hideOpenInNewTab={hideOpenInNewTab}
          openInNewTabRef={openInNewTabRef}
        />
      </div>

      {/* Toolbar */}
      {!frameless && (
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => setShowCode((prev) => !prev)}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          <Code2 size={12} strokeWidth={1.8} />
          {showCode ? t("Hide code") : t("Show code")}
        </button>

        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          {copied ? (
            <Check size={12} strokeWidth={1.8} />
          ) : (
            <Copy size={12} strokeWidth={1.8} />
          )}
          {copied ? t("Copied") : t("Copy code")}
        </button>

        {!inSidePanel && !hidePinAction && onPinToCanvas ? (
          <button
            type="button"
            data-testid="viz-pin-to-canvas-btn"
            onClick={onPinToCanvas}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
          >
            <PanelRightOpen size={12} strokeWidth={1.8} />
            {t("inlineVisual.pinToCanvas")}
          </button>
        ) : null}

        {((result.renderer.native_renderer || result.render_type) === "interactive_math" ||
          (result.renderer.native_renderer || result.render_type) === "reactive_notebook") && (
          <button
            type="button"
            onClick={() => {
              const kind = result.renderer.native_renderer || result.render_type;
              const raw = result.payload.data;
              if (kind === "interactive_math") {
                const mp =
                  raw && typeof raw === "object" && "view" in (raw as Record<string, unknown>)
                    ? (raw as import("@/lib/math-lab-eval").MathLabPayloadV2)
                    : undefined;
                openLabIntent({
                  version: 1,
                  mode: "math",
                  displayTarget: "page",
                  title: result.presentation.title,
                  origin: { source: "chat_visualization" },
                  mathPayload: mp,
                });
              } else {
                const rp =
                  raw && typeof raw === "object" && "cells" in (raw as Record<string, unknown>)
                    ? (raw as import("@/lib/reactive-notebook-runtime").ReactiveNotebookPayloadV2)
                    : undefined;
                openLabIntent({
                  version: 1,
                  mode: "reactive",
                  displayTarget: "page",
                  title: result.presentation.title,
                  origin: { source: "chat_visualization" },
                  reactivePayload: rp,
                });
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-xs font-medium text-[var(--primary)] transition-colors hover:bg-[var(--accent)]"
          >
            <FlaskConical size={12} strokeWidth={1.8} aria-hidden="true" />
            {t("lab.actions.expandInFullLab")}
          </button>
        )}

        <span className="ml-auto text-[10px] uppercase tracking-wider text-muted-foreground/50">
          {visualizationLabel(result)}
        </span>
      </div>
      )}

      {/* Code panel — matches the always-dark .md-code-block style used by the
          markdown renderers so a "Show code" toggle inside a chart message
          looks identical to a fenced code block in the assistant response. */}
      {showCode && (
        <div className="md-code-block overflow-hidden rounded-xl border border-[var(--border)] bg-[#1f2937]">
          <div className="border-b border-white/10 px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-[#9ca3af]">
            {result.code.language}
          </div>
          <pre className="max-h-80 overflow-auto p-4 text-[13px] leading-relaxed text-[#e5e7eb]">
            <code>{result.code.content}</code>
          </pre>
        </div>
      )}

      {/* Review notes */}
      {result.review.changed && result.review.review_notes && (
        <p className="text-[11px] text-[var(--muted-foreground)]">
          {t("Review")}: {result.review.review_notes}
        </p>
      )}

      {/* Fullscreen overlay — rendered via portal: the message bubble sits
          inside transformed/overflow ancestors (streaming animations, chat
          scroll root), which break position:fixed and put the composer above
          the overlay. document.body has neither problem. */}
      {fullscreen &&
        supportsFullscreen &&
        createPortal(
          <div
            className="fixed inset-0 z-[120] flex flex-col bg-black/85 p-4"
            onClick={() => setFullscreen(false)}
          >
            <div className="mb-2 flex shrink-0 items-center justify-between text-white">
              <div className="text-xs uppercase tracking-wider opacity-80">
                {visualizationLabel(result)}
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setFullscreen(false);
                }}
                className="inline-flex items-center gap-1 rounded-md bg-white/10 px-2.5 py-1.5 text-[11px] font-medium text-white transition-colors hover:bg-white/20"
              >
                <X size={12} strokeWidth={1.8} />
                {t("Close")}
              </button>
            </div>
            {/* m-auto (not items-center/justify-center) so oversized content
                stays scrollable from its start edge instead of clipping. */}
            <div
              className="flex flex-1 overflow-auto rounded-xl bg-[var(--card)] p-6 shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="dt-viz-fullscreen m-auto w-full max-w-[1600px]">
                <CanvasVisualization
                  result={result}
                  visualId={visualId}
                  sessionKey={sessionKey}
                  onRequestRepair={onRequestRepair}
                  maxAutoRepairs={maxAutoRepairs}
                />
              </div>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}
