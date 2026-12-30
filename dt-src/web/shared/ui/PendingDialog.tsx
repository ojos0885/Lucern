"use client";

import { useContext, useEffect } from "react";
import { OverlayDepth, registerOverlay } from "./overlay-stack";

// A cold dialog still owns Escape. Hand dismissal to Dialog once its chunk
// loads, without rendering a temporary panel or locking the page underneath.
export function PendingDialog({ onClose }: { onClose: () => void }) {
  const depth = useContext(OverlayDepth) + 1;
  useEffect(
    () => registerOverlay({ root: document.body, depth, modal: false, onEscape: onClose }),
    [depth, onClose],
  );
  return null;
}
