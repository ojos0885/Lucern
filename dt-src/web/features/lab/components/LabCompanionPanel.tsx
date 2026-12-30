"use client";

import { useCallback } from "react";
import { ExternalLink, FlaskConical, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { notify } from "@/lib/notifications";
import { notifySnapshotSaved } from "./notify-snapshot-saved";
import { LabWorkspaceShell } from "@/features/lab/components/LabWorkspaceShell";
import { OfflineSympyVerifierCard } from "@/features/lab/components/OfflineSympyVerifierCard";
import {
  type LabLaunchIntent,
  type LabMode,
  type LabSourceOrigin,
} from "@/features/lab/model/lab-contracts";
import { dispatchLabSocraticFollowup } from "@/features/lab/model/lab-followup";
import { openLabIntent } from "@/features/lab/model/lab-intent-bridge";
import { createLabSnapshot } from "@/features/lab/transport/lab-client";

export default function LabCompanionPanel({
  activeIntent,
  onClose,
}: {
  activeIntent: LabLaunchIntent;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");

  const handleSaveSnapshot = useCallback(
    async (snap: {
      mode: LabMode;
      title: string;
      origin: LabSourceOrigin;
      stateJson: string;
      summaryMetrics: Array<{ label: string; value: string }>;
      stdoutExcerpt: string;
      svgPreview: string;
    }) => {
      try {
        const created = await createLabSnapshot({
          mode: snap.mode,
          title: snap.title,
          origin: snap.origin,
          state_json: snap.stateJson,
          summary_metrics: snap.summaryMetrics,
          stdout_excerpt: snap.stdoutExcerpt,
          svg_preview: snap.svgPreview,
        });
        notifySnapshotSaved(t, created.snapshot_id);
        return created.snapshot_id;
      } catch (err) {
        notify(
          err instanceof Error ? err.message : t("lab.snapshot.saveFailedToast"),
          { tone: "error" },
        );
        return null;
      }
    },
    [t],
  );

  const handleAskTutor = useCallback(
    (packet: {
      mode: LabMode;
      title: string;
      summaryLines: string[];
      socraticAntiSpoiler: boolean;
      origin: LabSourceOrigin;
      promptText: string;
    }) => {
      dispatchLabSocraticFollowup(
        {
          mode: packet.mode,
          title: packet.title,
          summaryLines: packet.summaryLines,
          socraticAntiSpoiler: packet.socraticAntiSpoiler,
          origin: packet.origin,
          hostSurface: "reading",
        },
        { promptOverride: packet.promptText, zh },
      );
      onClose();
    },
    [onClose, zh],
  );

  return (
    <div
      data-testid="lab-companion-drawer"
      role="region"
      aria-label={t("lab.drawer.ariaLabel")}
      className="absolute inset-0 z-20 flex flex-col overflow-hidden bg-[var(--background)]"
    >
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-2">
        <span className="inline-flex min-w-0 items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
          <FlaskConical size={14} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
          <span className="truncate">{activeIntent.title || t("studio.learningLab")}</span>
        </span>
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            data-testid="lab-drawer-expand-btn"
            onClick={() =>
              openLabIntent({
                ...activeIntent,
                displayTarget: "page",
              })
            }
            className="inline-flex min-h-[32px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs font-medium text-[var(--primary)] hover:bg-[var(--accent)]"
          >
            <ExternalLink size={12} aria-hidden="true" />
            <span>{t("lab.actions.expandInFullLab")}</span>
          </button>
          <button
            type="button"
            data-testid="lab-drawer-close-btn"
            aria-label={t("Close")}
            onClick={onClose}
            className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded-md border border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        <LabWorkspaceShell
          initialIntent={activeIntent}
          compact
          offlineSympySlot={<OfflineSympyVerifierCard />}
          onSaveSnapshot={handleSaveSnapshot}
          onAskTutor={handleAskTutor}
        />
      </div>
    </div>
  );
}
