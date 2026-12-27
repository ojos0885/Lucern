"use client";

import Link from "next/link";
import { BookOpen, ChevronDown, FileText, Flame, PencilRuler } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { KaoyanTrack } from "@/features/exam-heatmap/transport/exam-heatmap-api";
import type { AtlasEditionSummary } from "@/features/pedagogy/transport/stem-atlas-api";
import { scopedUrl } from "@/lib/workspace-scope";

const action = "inline-flex h-8 items-center gap-1.5 rounded-lg px-2 font-medium hover:bg-[var(--muted)] focus-visible:outline-2";
const tracks = ["M1", "M2", "M3"] as const;

interface CalculusShortcutsProps {
  workspaceId?: string;
  editions: AtlasEditionSummary[];
  selectedEdition: string;
  showingEdition: boolean;
  onSelectEdition: (edition: string) => void;
  track: KaoyanTrack;
  onTrackChange: (next: KaoyanTrack) => void;
  heatmap: boolean;
  onToggleHeatmap: () => void;
  onOpenSheet: () => void;
}

export function CalculusShortcuts({
  workspaceId, editions, selectedEdition, showingEdition, onSelectEdition, track, onTrackChange,
  heatmap, onToggleHeatmap, onOpenSheet,
}: CalculusShortcutsProps) {
  const { t, i18n } = useTranslation();
  const editionName = (ed: AtlasEditionSummary) =>
    i18n.language?.startsWith("zh") ? ed.edition_name_zh : ed.edition_name_en || ed.edition_name_zh;
  const current = editions.find((ed) => ed.edition_id === selectedEdition) ?? editions[0];
  const title = current ? editionName(current) : t("Choose textbook");
  return (
    <nav
      aria-label={t("calculus.prep")}
      data-testid="calculus-tools"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-[var(--foreground)]"
    >
      <button type="button" className={action} data-testid="calculus-cheatsheet" onClick={onOpenSheet}>
        <FileText size={15} className="text-[var(--primary)]" aria-hidden="true" />
        {t("closedLoop.cheatsheetBtn")}
      </button>
      <Link
        data-testid="calculus-drill"
        href={scopedUrl(`/learning/practice?tab=calc300&track=${track}`, workspaceId)}
        className={action}
      >
        <PencilRuler size={15} className="text-[var(--primary)]" aria-hidden="true" />
        {t("calculus.drill")}
      </Link>
      {editions.length > 0 && (
        <label className="relative inline-flex min-w-0 max-w-full items-center gap-1.5 pl-2">
          <BookOpen size={15} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
          <select
            data-testid="calculus-edition"
            aria-label={t("Choose textbook")}
            className="h-8 w-64 min-w-0 cursor-pointer appearance-none truncate rounded-lg border border-[var(--border)] bg-[var(--background)] pl-2 pr-7 focus-visible:ring-2 focus-visible:ring-[var(--primary)]"
            title={title}
            value={showingEdition && current ? current.edition_id : ""}
            onChange={(event) => onSelectEdition(event.target.value)}
          >
            {/* Selecting the displayed edition from the map also opens its outline. */}
            <option value="" hidden>{title}</option>
            {editions.map((ed) => (
              <option key={ed.edition_id} value={ed.edition_id}>{editionName(ed)}</option>
            ))}
          </select>
          <ChevronDown
            size={14}
            aria-hidden="true"
            className="pointer-events-none absolute right-2 text-[var(--muted-foreground)]"
          />
        </label>
      )}
      <div
        role="group"
        aria-label={t("calcDrill.trackSwitcherAria")}
        className="ml-auto inline-flex items-center gap-1"
      >
        <span className="mr-1 text-xs text-[var(--muted-foreground)]">{t("calculus.track")}</span>
        {tracks.map((value) => (
          <button
            key={value}
            type="button"
            data-testid={`calculus-track-${value}`}
            aria-pressed={value === track}
            className={`${action} aria-pressed:bg-[var(--accent)] aria-pressed:text-[var(--accent-foreground)]`}
            onClick={() => onTrackChange(value)}
          >
            {t(`calculus.${value}`)}
          </button>
        ))}
        <button
          type="button"
          data-testid="calculus-heatmap"
          aria-pressed={heatmap}
          aria-label={t("examHeatmap.toggle.label")}
          onClick={onToggleHeatmap}
          className={`${action} aria-pressed:bg-[var(--primary)] aria-pressed:text-[var(--primary-foreground)]`}
        >
          <Flame size={15} aria-hidden="true" />
          {t("calculus.heatmap")}
        </button>
      </div>
    </nav>
  );
}
