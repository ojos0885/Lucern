"use client";

import { useEffect, useRef } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import type { LearningBrowserBridgeEvent } from "@/lib/learning-browser";
import {
  flushFocusSegments,
  sendFocusHeartbeat,
  type FocusActiveSource,
  type FocusFlushReason,
  type FocusSurfaceKind,
} from "../transport/focus-ledger-api";

export const FOCUS_HEARTBEAT_INTERVAL_MS = 30_000;
export const FOCUS_IDLE_PAUSE_MS = 105_000;
export const FOCUS_AUDIO_TICK_CAP_MS = 120_000;

const VALID_SURFACES = new Set<FocusSurfaceKind>([
  "whiteboard",
  "step_scaffold",
  "reading",
  "review_card",
  "calc_drill",
]);

export interface LearningTickDetail {
  surface_kind?: FocusSurfaceKind;
  active_source?: FocusActiveSource;
  subject_id?: string;
  path_id?: string;
  kc_id?: string;
}

export function resolveFocusSurfaceFromRoute(
  pathname: string | null | undefined,
  search: Pick<URLSearchParams, "get"> | null | undefined,
): FocusSurfaceKind | null {
  const path = (pathname || "").trim();
  if (!path) return null;
  if (path.startsWith("/learning/reading")) return "reading";
  if (path.startsWith("/learning/mastery")) {
    return search?.get("stage") === "learn" ? "whiteboard" : "step_scaffold";
  }
  if (path.startsWith("/learning/practice")) {
    return search?.get("tab") === "calc300" ? "calc_drill" : "review_card";
  }
  if (path.startsWith("/learning/watching")) return "whiteboard";
  return null;
}

function makeClientEventId(): string {
  if (
    typeof globalThis.crypto !== "undefined" &&
    typeof globalThis.crypto.randomUUID === "function"
  ) {
    return globalThis.crypto.randomUUID();
  }
  return `evt_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
}

function extractMasteryPathId(
  pathname: string | null | undefined,
  search: Pick<URLSearchParams, "get"> | null | undefined,
): string | undefined {
  const match = (pathname || "").match(/^\/learning\/mastery\/([^/]+)/);
  if (match && match[1] && match[1] !== "new") {
    try {
      return decodeURIComponent(match[1]);
    } catch {
      return match[1];
    }
  }
  const q = search?.get("path_id");
  return q ? q : undefined;
}

function currentTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function SilentFocusTracker() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const workspaceId = useActiveWorkspaceId();
  const { loading, enabled: authEnabled, authenticated } = useAuthStatus();
  const allowed = !loading && (!authEnabled || authenticated);

  const lastHumanInteractionAtRef = useRef<number>(0);
  const lastActivityAtRef = useRef<number>(0);
  const lastActiveSourceRef = useRef<FocusActiveSource>("interaction");
  const lastHeartbeatSentAtRef = useRef<number>(0);
  const activeSegmentIdRef = useRef<string | null>(null);
  const tickOverrideRef = useRef<LearningTickDetail | null>(null);

  const routeSurface = resolveFocusSurfaceFromRoute(pathname, searchParams);
  const effWorkspaceId =
    workspaceId && workspaceId !== "*" ? workspaceId : undefined;
  const routeSubjectId =
    searchParams?.get("subject") ||
    searchParams?.get("subject_id") ||
    undefined;
  const routePathId = extractMasteryPathId(pathname, searchParams);
  const routeKcId = searchParams?.get("kc") || undefined;

  useEffect(() => {
    if (!allowed || typeof window === "undefined") return;

    const nowInit = Date.now();
    lastHumanInteractionAtRef.current = nowInit;
    lastActivityAtRef.current = nowInit;
    lastHeartbeatSentAtRef.current = nowInit;
    lastActiveSourceRef.current = "interaction";
    tickOverrideRef.current = null;

    const getEffectiveSurface = (): FocusSurfaceKind | null => {
      if (routeSurface) return routeSurface;
      const candidate = tickOverrideRef.current?.surface_kind;
      return candidate && VALID_SURFACES.has(candidate) ? candidate : null;
    };

    const keepaliveFlush = (reason: FocusFlushReason) => {
      const segmentId = activeSegmentIdRef.current;
      activeSegmentIdRef.current = null;
      if (!segmentId && reason === "idle") return;
      try {
        void flushFocusSegments(
          {
            ...(segmentId ? { segment_id: segmentId } : {}),
            reason,
            observed_at: Date.now() / 1000,
          },
          effWorkspaceId,
          { keepalive: true },
        ).catch(() => {});
      } catch {
        /* never disrupt navigation/unload */
      }
    };

    const onHumanInteraction = () => {
      const now = Date.now();
      lastHumanInteractionAtRef.current = now;
      lastActivityAtRef.current = now;
      lastActiveSourceRef.current = "interaction";
    };

    const onLearningTick = (event: Event) => {
      const detail = (event as CustomEvent<LearningTickDetail | undefined>).detail;
      const source: FocusActiveSource =
        detail?.active_source === "whiteboard_audio"
          ? "whiteboard_audio"
          : "interaction";
      const now = Date.now();
      if (
        source === "whiteboard_audio" &&
        now - lastHumanInteractionAtRef.current > FOCUS_AUDIO_TICK_CAP_MS
      ) {
        return;
      }
      lastActivityAtRef.current = now;
      lastActiveSourceRef.current = source;
      if (detail?.surface_kind && VALID_SURFACES.has(detail.surface_kind)) {
        tickOverrideRef.current = detail;
      }
    };

    const onVisibilityChange = () => {
      if (document.hidden) {
        keepaliveFlush("blur");
      } else {
        const now = Date.now();
        lastHeartbeatSentAtRef.current = now;
        lastActivityAtRef.current = now;
        lastHumanInteractionAtRef.current = now;
      }
    };

    const onBlur = () => {
      keepaliveFlush("blur");
    };

    const onPageHide = () => {
      keepaliveFlush("unload");
    };

    const humanEvents: readonly (keyof WindowEventMap)[] = [
      "pointerdown",
      "keydown",
      "wheel",
      "touchstart",
      "input",
      "focus",
    ];
    for (const evtName of humanEvents) {
      window.addEventListener(evtName, onHumanInteraction, { passive: true });
    }
    window.addEventListener("dt:learning-tick", onLearningTick);
    window.addEventListener("blur", onBlur);
    window.addEventListener("pagehide", onPageHide);
    document.addEventListener("visibilitychange", onVisibilityChange);

    const unsubBrowser = window.learningBrowser?.onEvent?.(
      (ev: LearningBrowserBridgeEvent) => {
        if (ev?.type === "power-suspend") {
          keepaliveFlush("suspend");
        } else if (ev?.type === "power-resume") {
          const now = Date.now();
          lastHeartbeatSentAtRef.current = now;
          lastActivityAtRef.current = now;
          lastHumanInteractionAtRef.current = now;
        }
      },
    );

    const intervalId = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      const surface = getEffectiveSurface();
      if (!surface) return;

      const now = Date.now();
      if (now - lastActivityAtRef.current > FOCUS_IDLE_PAUSE_MS) {
        if (activeSegmentIdRef.current) {
          keepaliveFlush("idle");
        }
        return;
      }

      const elapsedSec = Math.max(
        1,
        Math.min(45, (now - lastHeartbeatSentAtRef.current) / 1000),
      );
      lastHeartbeatSentAtRef.current = now;

      const tickMeta = tickOverrideRef.current;
      void sendFocusHeartbeat(
        {
          client_event_id: makeClientEventId(),
          surface_kind: surface,
          subject_id: routeSubjectId ?? tickMeta?.subject_id ?? undefined,
          path_id: routePathId ?? tickMeta?.path_id ?? undefined,
          kc_id: routeKcId ?? tickMeta?.kc_id ?? undefined,
          workspace_id: effWorkspaceId,
          delta_sec: Number(elapsedSec.toFixed(2)),
          active_source: lastActiveSourceRef.current,
          observed_at: now / 1000,
          timezone: currentTimeZone(),
        },
        effWorkspaceId,
      )
        .then((res) => {
          if (res?.segment_id) {
            activeSegmentIdRef.current = res.segment_id;
          }
        })
        .catch(() => {
          /* silent ledger failures must never block study */
        });
    }, FOCUS_HEARTBEAT_INTERVAL_MS);

    return () => {
      window.clearInterval(intervalId);
      for (const evtName of humanEvents) {
        window.removeEventListener(evtName, onHumanInteraction);
      }
      window.removeEventListener("dt:learning-tick", onLearningTick);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("pagehide", onPageHide);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      unsubBrowser?.();
      if (activeSegmentIdRef.current) {
        keepaliveFlush("route_change");
      }
    };
  }, [allowed, effWorkspaceId, routeKcId, routePathId, routeSubjectId, routeSurface]);

  return null;
}

export default SilentFocusTracker;
