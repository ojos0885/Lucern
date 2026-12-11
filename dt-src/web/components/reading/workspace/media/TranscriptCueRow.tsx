import { memo } from "react";
import type { TranscriptRow } from "../types";

export const TranscriptCueRow = memo(function TranscriptCueRow({
  row,
  index,
  cueText,
  active,
  selectedMatch,
  showActions,
  subtitleEditable,
  replayingThis,
  panelMode,
  replayLabel,
  stopReplayLabel,
  proofreadLabel,
  historyLabel,
  onSelectCue,
  onToggleReplay,
  onOpenPanel,
}: {
  row: TranscriptRow;
  index: number;
  cueText: string;
  active: boolean;
  selectedMatch: boolean;
  showActions: boolean;
  subtitleEditable: boolean;
  replayingThis: boolean;
  panelMode: "edit" | "history" | null;
  replayLabel: string;
  stopReplayLabel: string;
  proofreadLabel: string;
  historyLabel: string;
  onSelectCue: (row: TranscriptRow) => void;
  onToggleReplay: (row: TranscriptRow, replaying: boolean) => void;
  onOpenPanel: (locator: number, mode: "edit" | "history") => void;
}) {
  const keepActionsVisible = active || replayingThis || panelMode !== null;
  return (
    <div
      data-cue-row={row.locator}
      className={`group flex items-start gap-1 rounded-md px-1.5 py-0.5 transition-colors ${
        active
          ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)]"
          : selectedMatch
            ? "bg-[color-mix(in_srgb,var(--primary)_7%,transparent)]"
            : "hover:bg-[var(--muted)]"
      }`}
    >
      <button
        type="button"
        data-active-cue={active ? "true" : undefined}
        data-transcript-cue={index}
        onClick={() => onSelectCue(row)}
        className={`flex min-w-0 flex-1 items-baseline gap-2 rounded-sm px-1 py-0.5 text-left text-[11px] ${
          active ? "font-medium text-[var(--primary)]" : "text-[var(--foreground)]"
        }`}
      >
        <span className="w-10 shrink-0 text-right text-[10px] tabular-nums text-[var(--muted-foreground)]">
          {row.title}
        </span>
        <span className="line-clamp-2 min-w-0 leading-[1.55]">{cueText}</span>
      </button>
      {showActions && (
        <div
          className={`flex shrink-0 items-center gap-0.5 pt-0.5 transition-opacity ${
            keepActionsVisible
              ? "opacity-100"
              : "sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100"
          }`}
        >
          <button
            type="button"
            data-cue-action="replay"
            aria-label={replayingThis ? stopReplayLabel : replayLabel}
            onClick={() => onToggleReplay(row, replayingThis)}
            className={`inline-flex h-6 items-center rounded px-1.5 text-[10px] whitespace-nowrap hover:bg-[var(--background)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
              replayingThis
                ? "font-medium text-[var(--primary)]"
                : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {replayingThis ? stopReplayLabel : replayLabel}
          </button>
          {subtitleEditable && (
            <button
              type="button"
              data-cue-action="edit"
              aria-label={proofreadLabel}
              onClick={() => onOpenPanel(row.locator, "edit")}
              className={`inline-flex h-6 items-center rounded px-1.5 text-[10px] whitespace-nowrap hover:bg-[var(--background)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
                panelMode === "edit"
                  ? "bg-[var(--background)] font-medium text-[var(--foreground)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {proofreadLabel}
            </button>
          )}
          <button
            type="button"
            data-cue-action="history"
            aria-label={historyLabel}
            onClick={() => onOpenPanel(row.locator, "history")}
            className={`inline-flex h-6 items-center rounded px-1.5 text-[10px] whitespace-nowrap hover:bg-[var(--background)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
              panelMode === "history"
                ? "bg-[var(--background)] font-medium text-[var(--foreground)]"
                : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {historyLabel}
          </button>
        </div>
      )}
    </div>
  );
});
