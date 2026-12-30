"use client";

import dynamic from "next/dynamic";
import { useEffect, useId, useSyncExternalStore } from "react";
import { PendingDialog } from "@/shared/ui/PendingDialog";
import {
  FORMULA_ANATOMY_OPEN_EVENT,
  type OpenFormulaAnatomyDetail,
} from "../model/events";

// Listen immediately, but load the renderer only for an actual request.
const FormulaAnatomyDialog = dynamic(
  () => import("./FormulaAnatomyDialog").then((module) => module.FormulaAnatomyDialog),
  { ssr: false, loading: () => <PendingDialog onClose={closeFormulaAnatomy} /> },
);

/**
 * Ref-counted singleton owner + shared external store so mounting `<FormulaAnatomyHost />`
 * across multiple entry surfaces (MarkdownRenderer, PdfSnipActions, AnnotationActions,
 * WhiteboardLectureStage) guarantees:
 * 1. Exactly ONE global `lucern:open-formula-anatomy` listener & ONE portaled Dialog.
 * 2. Seamless owner handoff: if the first mounted host unmounts while the Dialog is open,
 *    the next mounted host immediately preserves `{ open, request }` without dropping the card.
 * 3. Entry surfaces like `PdfSnipActions` can subscribe to `useFormulaAnatomyOpen()` so
 *    scroll/outside-click handlers never dismiss the host while the card is open.
 */
interface FormulaHostSnapshot {
  ownerId: string | null;
  open: boolean;
  request: OpenFormulaAnatomyDetail | null;
}

const mountedHosts: string[] = [];
const subscribers = new Set<() => void>();

let storeOpen = false;
let storeRequest: OpenFormulaAnatomyDetail | null = null;
let cachedSnapshot: FormulaHostSnapshot = {
  ownerId: null,
  open: false,
  request: null,
};
let windowListenerBound = false;

const SERVER_SNAPSHOT: FormulaHostSnapshot = {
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
  const detail = (event as CustomEvent<OpenFormulaAnatomyDetail>).detail;
  if (!detail || typeof detail.latex !== "string") return;
  storeRequest = { ...detail };
  storeOpen = true;
  emitStoreChange();
}

function syncGlobalListener(): void {
  if (typeof window === "undefined") return;
  if (mountedHosts.length > 0 && !windowListenerBound) {
    window.addEventListener(FORMULA_ANATOMY_OPEN_EVENT, handleGlobalOpenEvent);
    windowListenerBound = true;
  } else if (mountedHosts.length === 0 && windowListenerBound) {
    window.removeEventListener(FORMULA_ANATOMY_OPEN_EVENT, handleGlobalOpenEvent);
    windowListenerBound = false;
    // Defer teardown check by one microtask so React StrictMode / sibling reorders
    // that briefly unmount+remount in the same commit preserve an open dialog.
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

function getHostSnapshot(): FormulaHostSnapshot {
  return cachedSnapshot;
}

function getServerHostSnapshot(): FormulaHostSnapshot {
  return SERVER_SNAPSHOT;
}

export function closeFormulaAnatomy(): void {
  if (!storeOpen) return;
  storeOpen = false;
  emitStoreChange();
}

export function useFormulaAnatomyOpen(): boolean {
  return useSyncExternalStore(
    subscribeHost,
    getHostSnapshot,
    getServerHostSnapshot,
  ).open;
}

export function FormulaAnatomyHost() {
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
    <FormulaAnatomyDialog
      open={snapshot.open}
      request={snapshot.request}
      onClose={closeFormulaAnatomy}
    />
  );
}
