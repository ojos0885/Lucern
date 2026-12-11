"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getPocketCompanionStatus,
  pollPocketScratchpads,
  type PocketScratchpadShot,
} from "../transport/pocket-scratchpad-api";

export interface ScratchpadCapturedImage {
  name: string;
  dataUrl: string;
}

export function scratchpadShotToFile(shot: ScratchpadCapturedImage): File | null {
  if (!shot.dataUrl.startsWith("data:")) return null;
  const parts = shot.dataUrl.split(",");
  if (parts.length < 2) return null;
  const metaMatch = /^data:([^;]+);base64$/i.exec(parts[0]);
  const mime = metaMatch?.[1] || "image/png";
  try {
    const binary = atob(parts[1]);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    return new File([bytes], shot.name || "scratchpad.png", { type: mime });
  } catch {
    return null;
  }
}

export function usePocketScratchpadCapture({
  workspaceId,
  enabled = true,
  onImages,
}: {
  workspaceId?: string;
  enabled?: boolean;
  onImages?: (shots: ScratchpadCapturedImage[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [listening, setListening] = useState(false);
  const onImagesRef = useRef(onImages);

  useEffect(() => {
    onImagesRef.current = onImages;
  }, [onImages]);

  useEffect(() => {
    if (!enabled) {
      setOpen(false);
      setListening(false);
      return;
    }
    let active = true;
    void getPocketCompanionStatus(workspaceId, { includeQr: false })
      .then((status) => {
        if (active) setListening(status.running);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [enabled, workspaceId]);

  useEffect(() => {
    if (!enabled || !listening || open) return;
    let busy = false;
    const timer = window.setInterval(async () => {
      if (busy || document.hidden) return;
      busy = true;
      try {
        const response = await pollPocketScratchpads(workspaceId);
        if (!response.items.length) return;
        const shots = response.items.map((shot) => ({
          name: shot.filename,
          dataUrl: shot.data_url,
        }));
        onImagesRef.current?.(shots);
      } catch {
        /* Retry on next poll */
      } finally {
        busy = false;
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [enabled, listening, open, workspaceId]);

  const handleModalReceived = useCallback((shot: PocketScratchpadShot) => {
    onImagesRef.current?.([{ name: shot.filename, dataUrl: shot.data_url }]);
  }, []);

  return {
    open,
    setOpen,
    listening,
    setListening,
    handleModalReceived,
  };
}
