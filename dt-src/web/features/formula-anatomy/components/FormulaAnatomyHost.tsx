"use client";

import { useEffect, useId, useState, useSyncExternalStore } from "react";
import {
  FORMULA_ANATOMY_OPEN_EVENT,
  type OpenFormulaAnatomyDetail,
} from "../model/events";
import { FormulaAnatomyDialog } from "./FormulaAnatomyDialog";

/**
 * Ref-counted singleton owner registry so mounting `<FormulaAnatomyHost />` inside
 * multiple entry surfaces (MarkdownRenderer, PdfSnipActions, AnnotationActions,
 * WhiteboardLectureStage) guarantees exactly ONE active global event listener and
 * ONE portaled Dialog at any time—without editing global layout shells.
 */
const mountedHosts: string[] = [];
const subscribers = new Set<() => void>();

function notifyHostChange() {
  for (const fn of subscribers) fn();
}

function subscribeHost(callback: () => void) {
  subscribers.add(callback);
  return () => {
    subscribers.delete(callback);
  };
}

function getActiveHostId(): string | null {
  return mountedHosts[0] ?? null;
}

function getServerActiveHostId(): string | null {
  return null;
}

export function FormulaAnatomyHost() {
  const hostId = useId();
  const activeOwner = useSyncExternalStore(
    subscribeHost,
    getActiveHostId,
    getServerActiveHostId,
  );
  const isOwner = activeOwner === hostId;

  const [open, setOpen] = useState(false);
  const [request, setRequest] = useState<OpenFormulaAnatomyDetail | null>(null);

  useEffect(() => {
    mountedHosts.push(hostId);
    notifyHostChange();
    return () => {
      const idx = mountedHosts.indexOf(hostId);
      if (idx !== -1) {
        mountedHosts.splice(idx, 1);
        notifyHostChange();
      }
    };
  }, [hostId]);

  useEffect(() => {
    if (!isOwner || typeof window === "undefined") return;
    const onOpen = (event: Event) => {
      const detail = (event as CustomEvent<OpenFormulaAnatomyDetail>).detail;
      if (!detail || typeof detail.latex !== "string") return;
      setRequest({ ...detail });
      setOpen(true);
    };
    window.addEventListener(FORMULA_ANATOMY_OPEN_EVENT, onOpen);
    return () => {
      window.removeEventListener(FORMULA_ANATOMY_OPEN_EVENT, onOpen);
    };
  }, [isOwner]);

  if (!isOwner || !open) return null;

  return (
    <FormulaAnatomyDialog
      open={open}
      request={request}
      onClose={() => setOpen(false)}
    />
  );
}
