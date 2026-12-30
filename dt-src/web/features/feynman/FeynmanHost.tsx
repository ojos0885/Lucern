"use client";

import dynamic from "next/dynamic";
import { useEffect, useId, useSyncExternalStore } from "react";
import { PendingDialog } from "@/shared/ui/PendingDialog";
import {
  clearPendingFeynmanRubric,
  consumePendingFeynmanRubric,
  FEYNMAN_RUBRIC_OPEN_EVENT,
  setFeynmanHostListenerActive,
  type OpenFeynmanRubricDetail,
} from "./events";

const FeynmanRubricDialog = dynamic(
  () => import("./FeynmanRubricDialog").then((module) => module.FeynmanRubricDialog),
  { ssr: false, loading: () => <PendingDialog onClose={closeFeynmanRubric} /> },
);

interface FeynmanHostSnapshot {
  ownerId: string | null;
  open: boolean;
  request: OpenFeynmanRubricDetail | null;
}

const mountedHosts: string[] = [];
const subscribers = new Set<() => void>();

let storeOpen = false;
let storeRequest: OpenFeynmanRubricDetail | null = null;
let cachedSnapshot: FeynmanHostSnapshot = {
  ownerId: null,
  open: false,
  request: null,
};
let windowListenerBound = false;

const SERVER_SNAPSHOT: FeynmanHostSnapshot = {
  ownerId: null,
  open: false,
  request: null,
};

function emitStoreChange(): void {
  cachedSnapshot = {
    ownerId: mountedHosts[0] ?? null,
    open: storeOpen,
    request: storeRequest,
  };
  for (const fn of subscribers) fn();
}

function handleGlobalOpenEvent(event: Event): void {
  const detail = (event as CustomEvent<OpenFeynmanRubricDetail>).detail;
  if (!detail || typeof detail.conceptTitle !== "string" || !detail.conceptTitle.trim()) {
    return;
  }
  storeRequest = { ...detail };
  storeOpen = true;
  emitStoreChange();
}

function syncGlobalListener(): void {
  if (typeof window === "undefined") return;
  if (mountedHosts.length > 0 && !windowListenerBound) {
    window.addEventListener(FEYNMAN_RUBRIC_OPEN_EVENT, handleGlobalOpenEvent);
    windowListenerBound = true;
    setFeynmanHostListenerActive(true);
    const pending = consumePendingFeynmanRubric();
    if (pending) {
      storeRequest = { ...pending };
      storeOpen = true;
    }
  } else if (mountedHosts.length === 0 && windowListenerBound) {
    window.removeEventListener(FEYNMAN_RUBRIC_OPEN_EVENT, handleGlobalOpenEvent);
    windowListenerBound = false;
    setFeynmanHostListenerActive(false);
    queueMicrotask(() => {
      if (mountedHosts.length === 0 && (storeOpen || storeRequest !== null)) {
        storeOpen = false;
        storeRequest = null;
        emitStoreChange();
      }
    });
  }
}

function subscribeHost(callback: () => void): () => void {
  subscribers.add(callback);
  return () => {
    subscribers.delete(callback);
  };
}

function getHostSnapshot(): FeynmanHostSnapshot {
  return cachedSnapshot;
}

function getServerHostSnapshot(): FeynmanHostSnapshot {
  return SERVER_SNAPSHOT;
}

export function closeFeynmanRubric(): void {
  clearPendingFeynmanRubric();
  if (!storeOpen) return;
  storeOpen = false;
  emitStoreChange();
}

export function useFeynmanRubricOpen(): boolean {
  return useSyncExternalStore(
    subscribeHost,
    getHostSnapshot,
    getServerHostSnapshot,
  ).open;
}

/**
 * Ref-counted singleton host listening for `lucern:open-feynman-rubric` events.
 * Guarantees at most ONE global listener and ONE portaled FeynmanRubricDialog even
 * when mounted across multiple entry surfaces or under React StrictMode.
 */
export function FeynmanHost() {
  const hostId = useId();
  const snapshot = useSyncExternalStore(
    subscribeHost,
    getHostSnapshot,
    getServerHostSnapshot,
  );
  const isOwner = snapshot.ownerId === hostId;

  useEffect(() => {
    mountedHosts.push(hostId);
    syncGlobalListener();
    emitStoreChange();
    return () => {
      const idx = mountedHosts.indexOf(hostId);
      if (idx !== -1) {
        mountedHosts.splice(idx, 1);
      }
      syncGlobalListener();
      emitStoreChange();
    };
  }, [hostId]);

  if (!isOwner || !snapshot.open) return null;

  return (
    <FeynmanRubricDialog
      open={snapshot.open}
      request={snapshot.request}
      onClose={closeFeynmanRubric}
    />
  );
}

export default FeynmanHost;
