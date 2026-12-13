"use client";

import { useEffect } from "react";

import type { SessionViewerPanelHandle } from "@/components/chat/home/SessionViewerPanel";
import { useGeogebraTabOpener } from "@/context/GeogebraTabContext";
import { useQuizFollowupController } from "@/context/QuizFollowupContext";
import { subscribeOpenVisualArtifactTab } from "@/lib/visual-artifact-bridge";

/** Connect in-message Quiz/GeoGebra/Visual Artifact actions to a surface's shared viewer. */
export function ChatViewerBridges({
  viewerPanelRef,
}: {
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  const quiz = useQuizFollowupController();
  const geogebra = useGeogebraTabOpener();

  useEffect(() => {
    quiz.setOpenTabHandler((context) => {
      viewerPanelRef.current?.openQuizFollowupTab(context);
    });
    return () => quiz.setOpenTabHandler(null);
  }, [quiz, viewerPanelRef]);

  useEffect(() => {
    if (!geogebra) return;
    geogebra.setOpenHandler((payload) => {
      viewerPanelRef.current?.openGeogebraTab(payload);
    });
    return () => geogebra.setOpenHandler(null);
  }, [geogebra, viewerPanelRef]);

  useEffect(() => {
    return subscribeOpenVisualArtifactTab((payload) => {
      viewerPanelRef.current?.openVisualArtifactTab?.(payload);
    });
  }, [viewerPanelRef]);

  return null;
}
