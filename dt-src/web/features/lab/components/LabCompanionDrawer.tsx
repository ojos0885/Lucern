"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { LAB_OPEN_EVENT, type LabLaunchIntent } from "@/features/lab/model/lab-contracts";
import type { LabOpenEventDetail } from "@/features/lab/model/lab-intent-bridge";

// Keep the event receiver and Escape handling live while the lab loads.
const LabCompanionPanel = dynamic(() => import("./LabCompanionPanel"), {
  ssr: false,
});

export interface LabCompanionDrawerProps {
  /** Called when an intent arrives so the host companion panel can ensure it is open. */
  onRequestCompanionOpen?: () => void;
}

/**
 * 380px Reading Companion inline Lab drawer (ADR-LAB-2.0, D-LAB-3).
 *
 * Externalized into `features/lab/` so `ReadingCompanion.tsx` stays well under
 * the 900-line invariant and the left PDF pane maintains >= 52% width (RL-4).
 */
export default function LabCompanionDrawer({
  onRequestCompanionOpen,
}: LabCompanionDrawerProps) {
  const [activeIntent, setActiveIntent] = useState<LabLaunchIntent | null>(null);
  const [drawerKey, setDrawerKey] = useState<number>(0);

  useEffect(() => {
    const onOpen = (event: Event) => {
      const detail = (event as CustomEvent<LabOpenEventDetail>).detail;
      if (!detail || !detail.intent) return;
      detail.handled = true;
      setActiveIntent(detail.intent);
      setDrawerKey((k) => k + 1);
      onRequestCompanionOpen?.();
    };
    window.addEventListener(LAB_OPEN_EVENT, onOpen);
    return () => window.removeEventListener(LAB_OPEN_EVENT, onOpen);
  }, [onRequestCompanionOpen]);

  useEffect(() => {
    if (!activeIntent) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setActiveIntent(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeIntent]);

  if (!activeIntent) return null;

  return (
    <LabCompanionPanel
      key={drawerKey}
      activeIntent={activeIntent}
      onClose={() => setActiveIntent(null)}
    />
  );
}
