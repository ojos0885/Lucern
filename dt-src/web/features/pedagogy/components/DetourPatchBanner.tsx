"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { DockedComposerBanner } from "@/shared/ui/DockedComposerBanner";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import { popDetourFrame } from "../transport/stem-atlas-api";

export interface DetourPatchBannerProps {
  pathId: string;
  targetName: string;
  depth: number;
  maxDepth?: number;
  reason?: string;
  workspaceId?: string;
  onPopped: () => void;
}

export function DetourPatchBanner({
  pathId,
  targetName,
  depth,
  maxDepth = 2,
  reason,
  workspaceId,
  onPopped,
}: DetourPatchBannerProps) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleReturnToMainline = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await popDetourFrame(pathId, { scope: "top" }, workspaceId);
      onPopped();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("pedagogy.stem.detour.popError"),
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-4 space-y-2" data-testid="stem-detour-patch-banner">
      <DockedComposerBanner
        tone="info"
        title={t("pedagogy.stem.detour.bannerTitle", {
          target: targetName,
          depth: Math.max(1, depth),
          maxDepth,
        })}
        description={reason || t("pedagogy.stem.detour.bannerSubtitle")}
        primaryAction={{
          label: busy
            ? t("pedagogy.stem.detour.returningBtn")
            : t("pedagogy.stem.detour.returnBtn"),
          disabled: busy,
          onClick: () => void handleReturnToMainline(),
        }}
      />
      {error ? <SemanticCallout tone="danger">{error}</SemanticCallout> : null}
    </div>
  );
}
