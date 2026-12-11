"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { sanitizeSvg } from "@/lib/svg-sanitize";
import { subscribeToThemeChanges } from "@/lib/theme";
import {
  buildSandboxedKitSrcDoc,
  generateKitNonce,
  getUtf8ByteLength,
  KIT_MAX_HTML_BYTES,
} from "@/lib/viz-kit";

export interface SandboxedKitKeyframe {
  frame_index: number;
  values?: Record<string, number | string | boolean>;
  reveal_aux_up_to?: number;
  highlight_refs?: string[];
  camera?: { yaw_deg: number; pitch_deg: number };
}

export interface SandboxedKitFrameProps {
  html: string;
  title: string;
  testId?: string;
  kitId?: string;
  defaultHeight?: number;
  minHeight?: number;
  maxHeight?: number;
  className?: string;
  paused?: boolean;
  kitParams?: Record<string, unknown> | null;
  keyframe?: SandboxedKitKeyframe | null;
  highlightRefs?: string[] | null;
  exportRequestId?: string | null;
  onReady?: (payload: { kitId: string; engine: string; capabilities: string[] }) => void;
  onHover?: (refs: string[] | null) => void;
  onChallenge?: (payload: { sceneId: string; passed: boolean }) => void;
  onSvgSnapshot?: (requestId: string, safeSvg: string) => void;
}

interface SyncSnapshot {
  hostTheme: "light" | "dark";
  paused?: boolean;
  kitParams?: Record<string, unknown> | null;
  keyframe?: SandboxedKitKeyframe | null;
  highlightRefs?: string[] | null;
}

function readHostTheme(): "light" | "dark" {
  if (typeof document === "undefined") return "light";
  const html = document.documentElement;
  if (
    html.classList.contains("dark") ||
    html.dataset.themeMode === "dark" ||
    html.dataset.theme === "dark"
  ) {
    return "dark";
  }
  return "light";
}

function postTheme(win: Window, theme: "light" | "dark", nonce: string) {
  win.postMessage({ type: "lucern-theme", theme }, "*");
  win.postMessage({ v: 2, type: "lk:theme", theme, nonce }, "*");
}

function postPaused(win: Window, paused: boolean, nonce: string) {
  win.postMessage({ type: "lucern-kit-pause", paused, nonce }, "*");
  win.postMessage({ v: 2, type: "lk:lifecycle", active: !paused, nonce }, "*");
}

function postParams(win: Window, params: Record<string, unknown>, nonce: string) {
  win.postMessage({ v: 2, type: "lk:set-params", values: params, nonce }, "*");
  win.postMessage({ type: "lucern-kit-params", params, nonce }, "*");
}

function syncFrameState(win: Window, nonce: string, s: SyncSnapshot) {
  postTheme(win, s.hostTheme, nonce);
  if (s.paused !== undefined) postPaused(win, s.paused, nonce);
  if (s.kitParams) postParams(win, s.kitParams, nonce);
  if (s.keyframe) win.postMessage({ v: 2, type: "lk:keyframe", ...s.keyframe, nonce }, "*");
  if (s.highlightRefs !== undefined) {
    win.postMessage({ v: 2, type: "lk:highlight", refs: s.highlightRefs ?? null, nonce }, "*");
  }
}

export function SandboxedKitFrame({
  html,
  title,
  testId = "sandboxed-kit-frame",
  kitId,
  defaultHeight = 360,
  minHeight = 260,
  maxHeight = 2400,
  className = "w-full overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)]",
  paused,
  kitParams,
  keyframe,
  highlightRefs,
  exportRequestId,
  onReady,
  onHover,
  onChallenge,
  onSvgSnapshot,
}: SandboxedKitFrameProps) {
  const { t } = useTranslation();
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [hostTheme, setHostTheme] = useState<"light" | "dark">(() => readHostTheme());
  const [initialTheme] = useState<"light" | "dark">(() => readHostTheme());

  const trimmedHtml = (html || "").trim();
  const byteLength = useMemo(() => getUtf8ByteLength(trimmedHtml), [trimmedHtml]);
  const isEmpty = trimmedHtml.length === 0;
  const isTooLarge = byteLength > KIT_MAX_HTML_BYTES;

  const frameNonce = useMemo(() => {
    void trimmedHtml;
    return generateKitNonce();
  }, [trimmedHtml]);

  const [heightState, setHeightState] = useState<{ html: string; height: number }>(() => ({
    html: trimmedHtml,
    height: defaultHeight,
  }));
  const iframeHeight = heightState.html === trimmedHtml ? heightState.height : defaultHeight;

  const srcDoc = useMemo(() => {
    if (isEmpty || isTooLarge) return "";
    return buildSandboxedKitSrcDoc(trimmedHtml, frameNonce, { initialTheme, kitId });
  }, [trimmedHtml, frameNonce, initialTheme, kitId, isEmpty, isTooLarge]);

  const callbacksRef = useRef({ onReady, onHover, onChallenge, onSvgSnapshot });
  const latestSyncRef = useRef<SyncSnapshot>({
    hostTheme,
    paused,
    kitParams,
    keyframe,
    highlightRefs,
  });
  useEffect(() => {
    callbacksRef.current = { onReady, onHover, onChallenge, onSvgSnapshot };
    latestSyncRef.current = { hostTheme, paused, kitParams, keyframe, highlightRefs };
  });

  useEffect(() => {
    const unsub = subscribeToThemeChanges((next) => setHostTheme(next));
    if (typeof MutationObserver === "undefined" || typeof document === "undefined") {
      return unsub;
    }
    const observer = new MutationObserver(() => setHostTheme(readHostTheme()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme", "data-theme-mode"],
    });
    return () => {
      unsub();
      observer.disconnect();
    };
  }, []);

  useEffect(() => {
    const win = iframeRef.current?.contentWindow;
    if (!isEmpty && !isTooLarge && win) postTheme(win, hostTheme, frameNonce);
  }, [hostTheme, frameNonce, isEmpty, isTooLarge]);

  useEffect(() => {
    const win = iframeRef.current?.contentWindow;
    if (!isEmpty && !isTooLarge && paused !== undefined && win) postPaused(win, paused, frameNonce);
  }, [paused, frameNonce, isEmpty, isTooLarge]);

  useEffect(() => {
    const win = iframeRef.current?.contentWindow;
    if (!isEmpty && !isTooLarge && kitParams && win) postParams(win, kitParams, frameNonce);
  }, [kitParams, frameNonce, isEmpty, isTooLarge]);

  useEffect(() => {
    const win = iframeRef.current?.contentWindow;
    if (!isEmpty && !isTooLarge && keyframe && win) {
      win.postMessage({ v: 2, type: "lk:keyframe", ...keyframe, nonce: frameNonce }, "*");
    }
  }, [keyframe, frameNonce, isEmpty, isTooLarge]);

  useEffect(() => {
    const win = iframeRef.current?.contentWindow;
    if (!isEmpty && !isTooLarge && highlightRefs !== undefined && win) {
      win.postMessage({ v: 2, type: "lk:highlight", refs: highlightRefs ?? null, nonce: frameNonce }, "*");
    }
  }, [highlightRefs, frameNonce, isEmpty, isTooLarge]);

  useEffect(() => {
    const win = iframeRef.current?.contentWindow;
    if (!isEmpty && !isTooLarge && exportRequestId && win) {
      win.postMessage(
        {
          v: 2,
          type: "lk:export-svg",
          request_id: exportRequestId,
          resolved_theme: latestSyncRef.current.hostTheme,
          nonce: frameNonce,
        },
        "*",
      );
    }
  }, [exportRequestId, frameNonce, isEmpty, isTooLarge]);

  useEffect(() => {
    if (isEmpty || isTooLarge) return;
    const minBound = Math.max(260, minHeight);
    const maxBound = Math.min(2400, Math.max(minBound, maxHeight));
    const onMessage = (event: MessageEvent) => {
      const iframe = iframeRef.current;
      if (!iframe || !iframe.contentWindow) return;
      if (event.source !== iframe.contentWindow) return;
      if (event.origin && event.origin !== "null") return;
      const data = event.data as Record<string, unknown> | null | undefined;
      if (!data || typeof data !== "object" || typeof data.type !== "string") return;
      if (data.nonce !== frameNonce) return;
      if (data.type.startsWith("lk:") && data.v !== 2) return;
      let serialized = "";
      try {
        serialized = JSON.stringify(data);
      } catch {
        return;
      }
      if (getUtf8ByteLength(serialized) > KIT_MAX_HTML_BYTES) return;

      if (data.type === "lucern-kit-height" || data.type === "lk:height") {
        if (typeof data.height !== "number" || !Number.isFinite(data.height) || data.height <= 0) {
          return;
        }
        const clamped = Math.max(minBound, Math.min(maxBound, Math.ceil(data.height) + 8));
        setHeightState({ html: trimmedHtml, height: clamped });
      } else if (data.type === "lk:ready") {
        syncFrameState(iframe.contentWindow, frameNonce, latestSyncRef.current);
        const capabilities = Array.isArray(data.capabilities)
          ? data.capabilities.filter((c): c is string => typeof c === "string")
          : [];
        callbacksRef.current.onReady?.({
          kitId: typeof data.kit_id === "string" ? data.kit_id : kitId || "",
          engine: typeof data.engine === "string" ? data.engine : "",
          capabilities,
        });
      } else if (data.type === "lk:hover") {
        const refs = Array.isArray(data.refs)
          ? data.refs.filter((r): r is string => typeof r === "string")
          : null;
        callbacksRef.current.onHover?.(refs && refs.length > 0 ? refs : null);
      } else if (data.type === "lk:challenge") {
        callbacksRef.current.onChallenge?.({
          sceneId: typeof data.scene_id === "string" ? data.scene_id : "",
          passed: Boolean(data.passed),
        });
      } else if (data.type === "lk:svg-snapshot") {
        const requestId = typeof data.request_id === "string" ? data.request_id : "";
        const safeSvg = sanitizeSvg(typeof data.svg === "string" ? data.svg : "");
        if (safeSvg) callbacksRef.current.onSvgSnapshot?.(requestId, safeSvg);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [frameNonce, isEmpty, isTooLarge, kitId, maxHeight, minHeight, trimmedHtml]);

  if (isEmpty || isTooLarge) {
    return (
      <div
        role="status"
        data-testid={`${testId}-fallback`}
        className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-[13px] text-[var(--muted-foreground)]"
      >
        {isEmpty ? t("v1_1_kit.emptyHtml") : t("v1_1_kit.frameTooLarge")}
      </div>
    );
  }

  return (
    <iframe
      ref={iframeRef}
      data-testid={testId}
      sandbox="allow-scripts"
      srcDoc={srcDoc}
      title={title}
      scrolling="no"
      onLoad={() => {
        const win = iframeRef.current?.contentWindow;
        if (win) syncFrameState(win, frameNonce, latestSyncRef.current);
      }}
      style={{ height: `${iframeHeight}px` }}
      className={className}
    />
  );
}
export default SandboxedKitFrame;
