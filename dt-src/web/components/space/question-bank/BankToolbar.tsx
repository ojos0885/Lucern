"use client";

import { useTranslation } from "react-i18next";
import {
  ArrowDownWideNarrow,
  Download,
  Loader2,
  Search,
  Settings2,
  Sparkles,
  X,
} from "lucide-react";
import type {
  AssessmentSource,
  QuestionBankMaterial,
  ScoreTrend,
} from "@/lib/notebook-api";
import type { BankSort, ReviewFilters } from "./useQuestionBank";
import Tooltip from "@/shared/ui/Tooltip";

interface BankToolbarProps {
  search: string;
  sort: BankSort;
  refreshing: boolean;
  managerOpen: boolean;
  filters: ReviewFilters;
  materials: QuestionBankMaterial[];
  stateFilter?: string;
  evidenceSort?: "recent" | "default";
  untaggedKcCount?: number;
  backfillingKc?: boolean;
  onSearchChange: (value: string) => void;
  onSortChange: (sort: BankSort) => void;
  onToggleManager: () => void;
  onFiltersChange: (filters: ReviewFilters) => void;
  onStateFilterChange?: (value: string) => void;
  onEvidenceSortChange?: (value: "recent" | "default") => void;
  onBackfillKc?: () => void;
  onOpenExport?: () => void;
}

/**
 * Search + sort + the entry point to category management.
 *
 * Search is the other half of "I can't organize this": with a few hundred
 * entries, filing the right ones starts with finding them.
 */
export default function BankToolbar({
  search,
  sort,
  refreshing,
  managerOpen,
  filters,
  materials,
  stateFilter = "all",
  evidenceSort = "recent",
  untaggedKcCount = 0,
  backfillingKc = false,
  onSearchChange,
  onSortChange,
  onToggleManager,
  onFiltersChange,
  onStateFilterChange,
  onEvidenceSortChange,
  onBackfillKc,
  onOpenExport,
}: BankToolbarProps) {
  const { t } = useTranslation();

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative min-w-[200px] flex-1">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--muted-foreground)]" />
        <input
          aria-label={t("Search questions and answers…")}
          value={search}
          onChange={(event) => onSearchChange(event.target.value)}
          placeholder={t("Search questions and answers…")}
          className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)] py-1.5 pl-8 pr-8 text-[12.5px] text-[var(--foreground)] outline-none transition-colors placeholder:text-[var(--muted-foreground)] focus:border-primary/50"
        />
        {refreshing ? (
          <Loader2 className="absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 animate-spin text-[var(--muted-foreground)]" />
        ) : search ? (
          <span className="absolute right-2.5 top-1/2 -translate-y-1/2">
            <Tooltip label={t("Clear")}>
              <button
                type="button"
                onClick={() => onSearchChange("")}
                aria-label={t("Clear")}
                className="rounded p-0.5 text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </Tooltip>
          </span>
        ) : null}
      </div>

      <Tooltip label={t("Toggle sort order")}>
        <button
          type="button"
          onClick={() => onSortChange(sort === "recent" ? "oldest" : "recent")}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)]"
        >
          <ArrowDownWideNarrow
            className={`h-3.5 w-3.5 transition-transform ${sort === "oldest" ? "rotate-180" : ""}`}
          />
          {sort === "recent" ? t("Newest first") : t("Oldest first")}
        </button>
      </Tooltip>

      <select
        value={filters.source}
        onChange={(event) =>
          onFiltersChange({
            ...filters,
            source: event.target.value as AssessmentSource | "",
            materialId: "",
          })
        }
        aria-label={t("Source")}
        className="h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-[12px] text-[var(--foreground)] outline-none"
      >
        <option value="">{t("All Sources")}</option>
        <option value="deep_question">{t("Deep Question")}</option>
        <option value="mastery_path">{t("Mastery Path")}</option>
        <option value="immersive_reading">{t("Immersive Reading")}</option>
        <option value="book">{t("Book")}</option>
        <option value="import">{t("Imported")}</option>
      </select>

      <select
        value={filters.materialId}
        onChange={(event) =>
          onFiltersChange({ ...filters, materialId: event.target.value })
        }
        aria-label={t("Material")}
        disabled={materials.length === 0}
        className="h-[34px] max-w-[180px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-[12px] text-[var(--foreground)] outline-none disabled:opacity-50"
      >
        <option value="">{t("All Materials")}</option>
        {materials
          .filter((item) => !filters.source || item.source === filters.source)
          .map((item) => (
            <option
              key={`${item.source}:${item.material_id}`}
              value={item.material_id}
            >
              {item.material_title}
            </option>
          ))}
      </select>

      <select
        value={filters.scoreTrend}
        onChange={(event) =>
          onFiltersChange({
            ...filters,
            scoreTrend: event.target.value as ScoreTrend | "",
          })
        }
        aria-label={t("Score Trend")}
        className="h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-[12px] text-[var(--foreground)] outline-none"
      >
        <option value="">{t("All Trends")}</option>
        <option value="new">{t("First Attempt")}</option>
        <option value="improved">{t("Improved")}</option>
        <option value="declined">{t("Declined")}</option>
        <option value="unchanged">{t("Unchanged")}</option>
      </select>

      {onStateFilterChange && (
        <select
          data-bank-state-filter="true"
          aria-label={t("Filter by state")}
          value={stateFilter}
          onChange={(event) => onStateFilterChange(event.target.value)}
          className="h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-[12px] text-[var(--foreground)] outline-none"
        >
          <option value="all">{t("All states")}</option>
          <option value="independent">{t("Independent")}</option>
          <option value="hinted">{t("Used hints")}</option>
          <option value="revealed">{t("Answer revealed")}</option>
          <option value="unmastered">{t("Unmastered")}</option>
          <option value="unattempted">{t("Not attempted")}</option>
        </select>
      )}

      {onEvidenceSortChange && (
        <select
          data-bank-evidence-sort="true"
          aria-label={t("Sort")}
          value={evidenceSort}
          onChange={(event) =>
            onEvidenceSortChange(event.target.value === "default" ? "default" : "recent")
          }
          className="h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-[12px] text-[var(--foreground)] outline-none"
        >
          <option value="recent">{t("Newest answered")}</option>
          <option value="default">{t("Default order")}</option>
        </select>
      )}

      {onBackfillKc && untaggedKcCount > 0 && (
        <button
          type="button"
          data-testid="kc-backfill-trigger-btn"
          disabled={backfillingKc}
          onClick={onBackfillKc}
          className="inline-flex h-[34px] shrink-0 items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/8 px-2.5 text-[12px] font-medium text-primary transition-colors hover:bg-primary/15 disabled:opacity-50"
        >
          <Sparkles size={13} />
          <span>
            {backfillingKc
              ? t("kcRetag.backfilling")
              : t("kcRetag.backfillBtn", { count: untaggedKcCount })}
          </span>
        </button>
      )}

      <button
        type="button"
        onClick={onToggleManager}
        className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[12px] transition-colors ${
          managerOpen
            ? "border-primary/40 bg-primary/10 text-[var(--primary)]"
            : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:bg-muted/60 hover:text-[var(--foreground)]"
        }`}
      >
        <Settings2 className="h-3.5 w-3.5" />
        {t("Manage tags")}
      </button>

      {onOpenExport && (
        <button
          type="button"
          data-testid="bank-open-export-btn"
          onClick={onOpenExport}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted/60"
        >
          <Download className="h-3.5 w-3.5 text-[var(--primary)]" />
          {t("export_toolbar_btn", { defaultValue: "导出 / 重做卷" })}
        </button>
      )}
    </div>
  );
}
