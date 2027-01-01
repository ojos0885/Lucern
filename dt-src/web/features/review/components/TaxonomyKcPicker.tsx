"use client";

import { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { CanonicalKcItem } from "@/lib/closed-loop-api";
import {
  getSubjectsOverview,
  updateEntryKcAndTaxonomy,
  type EntryTaxonomyUpdateResponse,
  type SubjectOverviewNode,
  type SubjectsOverviewResponse,
} from "../transport/review-workbench-api";
import { STEM_GRADE_BAND_ORDER } from "../model/review-scope";

export interface TaxonomyKcPickerProps {
  entryId: number;
  initialGradeBand?: string;
  initialSubjectId?: string;
  initialModuleId?: string;
  initialKcId?: string;
  initialKcLabel?: string;
  canonicalKcs?: CanonicalKcItem[];
  overview?: SubjectsOverviewResponse | null;
  workspaceId?: string;
  onSaved?: (updated: EntryTaxonomyUpdateResponse) => void | Promise<void>;
  onSaveLegacy?: (
    entryId: number,
    payload: {
      kc_label: string;
      kc_id?: string;
      merge_old_alias?: boolean;
      grade_band?: string;
      subject_id?: string;
      module_id?: string;
    },
  ) => Promise<void>;
  onClose: () => void;
  className?: string;
}

export function TaxonomyKcPicker({
  entryId,
  initialGradeBand = "",
  initialSubjectId = "",
  initialModuleId = "",
  initialKcId = "",
  initialKcLabel = "",
  canonicalKcs = [],
  overview: externalOverview,
  workspaceId,
  onSaved,
  onSaveLegacy,
  onClose,
  className = "",
}: TaxonomyKcPickerProps) {
  const { t } = useTranslation();
  const [loadedOverview, setLoadedOverview] = useState<SubjectsOverviewResponse | null>(
    externalOverview ?? null,
  );
  const [gradeBand, setGradeBand] = useState(initialGradeBand);
  const [subjectId, setSubjectId] = useState(initialSubjectId);
  const [moduleId, setModuleId] = useState(initialModuleId);
  const [kcId, setKcId] = useState(initialKcId);
  const [kcDraftLabel, setKcDraftLabel] = useState(initialKcLabel);
  const [mergeAlias, setMergeAlias] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const overview = externalOverview ?? loadedOverview;

  useEffect(() => {
    if (externalOverview) return;
    let active = true;
    void getSubjectsOverview({ workspaceId })
      .then((res) => {
        if (active && res) setLoadedOverview(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [externalOverview, workspaceId]);

  const subjectOptions = useMemo(() => {
    if (!overview) return [] as SubjectOverviewNode[];
    const allStem = STEM_GRADE_BAND_ORDER.flatMap(
      (band) => overview.stem_groups?.[band] ?? [],
    );
    const allCustom = overview.custom_subjects ?? [];
    if (!gradeBand) return [...allStem, ...allCustom];
    if (gradeBand === "custom") return allCustom;
    return overview.stem_groups?.[gradeBand] ?? [];
  }, [gradeBand, overview]);

  const moduleOptions = useMemo(() => {
    if (!subjectId) return [];
    const target = subjectOptions.find((s) => s.subject_id === subjectId);
    return target?.modules ?? [];
  }, [subjectId, subjectOptions]);

  const handleSave = async (labelOverride?: string, idOverride?: string) => {
    if (saving) return;
    const nextLabel = (labelOverride ?? kcDraftLabel).trim();
    const nextKcId = (idOverride ?? kcId).trim();
    if (!nextLabel && !nextKcId && !subjectId && !gradeBand) return;
    setError("");
    setSaving(true);
    try {
      if (onSaveLegacy) {
        await onSaveLegacy(entryId, {
          kc_label: nextLabel,
          ...(nextKcId ? { kc_id: nextKcId } : {}),
          merge_old_alias: mergeAlias,
          ...(gradeBand ? { grade_band: gradeBand } : {}),
          ...(subjectId ? { subject_id: subjectId } : {}),
          ...(moduleId ? { module_id: moduleId } : {}),
        });
      } else {
        const res = await updateEntryKcAndTaxonomy(
          entryId,
          {
            kc_label: nextLabel,
            kc_id: nextKcId,
            grade_band: gradeBand || null,
            subject_id: subjectId || null,
            module_id: moduleId || null,
            merge_old_alias: mergeAlias,
          },
          workspaceId,
        );
        await onSaved?.(res);
      }
      onClose();
    } catch {
      setError(t("Could not save."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      data-testid="kc-retag-popover"
      onKeyDown={(event) => {
        if (isImeComposing(event)) return;
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
      className={`w-72 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--popover)] p-3 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)] ${className}`}
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
          {t("kcRetag.title")}
        </span>
        <button
          type="button"
          onClick={onClose}
          aria-label={t("Close")}
          className="rounded-[var(--dt-radius-sm)] p-1 text-[var(--muted-foreground)] transition-colors hover:bg-muted"
        >
          <X size={13} />
        </button>
      </div>

      {overview && (
        <div className="mb-2 grid grid-cols-1 gap-1.5">
          <select
            aria-label={t("reviewWorkbench.taxonomy.gradeLabel")}
            data-testid="taxonomy-grade-select"
            value={gradeBand}
            onChange={(e) => {
              const nextGrade = e.target.value;
              setGradeBand(nextGrade);
              setSubjectId("");
              setModuleId("");
            }}
            className="h-8 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] text-[var(--foreground)]"
          >
            <option value="">{t("reviewWorkbench.taxonomy.anyGrade")}</option>
            <option value="junior_high">{t("reviewWorkbench.gradeBand.junior_high")}</option>
            <option value="high_school">{t("reviewWorkbench.gradeBand.high_school")}</option>
            <option value="university">{t("reviewWorkbench.gradeBand.university")}</option>
            <option value="custom">{t("reviewWorkbench.gradeBand.custom")}</option>
          </select>

          {subjectOptions.length > 0 && (
            <select
              aria-label={t("reviewWorkbench.taxonomy.subjectLabel")}
              data-testid="taxonomy-subject-select"
              value={subjectId}
              onChange={(e) => {
                const nextSub = e.target.value;
                setSubjectId(nextSub);
                setModuleId("");
                const matched = subjectOptions.find((s) => s.subject_id === nextSub);
                if (matched && !gradeBand) {
                  setGradeBand(matched.grade_band);
                }
              }}
              className="h-8 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] text-[var(--foreground)]"
            >
              <option value="">{t("reviewWorkbench.taxonomy.anySubject")}</option>
              {subjectOptions.map((subj) => (
                <option key={`${subj.content_workspace_id}:${subj.subject_id}`} value={subj.subject_id}>
                  {stripMathDelimitersToPlainText(subj.name)}
                </option>
              ))}
            </select>
          )}

          {moduleOptions.length > 0 && (
            <select
              aria-label={t("reviewWorkbench.taxonomy.moduleLabel")}
              data-testid="taxonomy-module-select"
              value={moduleId}
              onChange={(e) => setModuleId(e.target.value)}
              className="h-8 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2 text-[12.5px] text-[var(--foreground)]"
            >
              <option value="">{t("reviewWorkbench.taxonomy.anyModule")}</option>
              {moduleOptions.map((mod) => (
                <option key={mod.module_id} value={mod.module_id}>
                  {stripMathDelimitersToPlainText(mod.name)}
                </option>
              ))}
            </select>
          )}
        </div>
      )}

      <input
        aria-label={t("kcRetag.placeholder")}
        type="text"
        data-testid="kc-retag-input"
        value={kcDraftLabel}
        onChange={(e) => {
          setKcDraftLabel(e.target.value);
          setKcId("");
        }}
        onKeyDown={(event) => {
          if (isImeComposing(event)) return;
          if (event.key === "Enter" && kcDraftLabel.trim()) {
            event.preventDefault();
            void handleSave(kcDraftLabel.trim(), kcId || undefined);
          }
        }}
        placeholder={t("kcRetag.placeholder")}
        className="w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] text-[var(--foreground)] focus:border-[var(--ring)] focus:outline-none"
      />

      {canonicalKcs.length > 0 && (
        <div className="mt-2 max-h-28 overflow-y-auto">
          <div className="mb-1 text-[12.5px] font-medium text-[var(--muted-foreground)]">
            {t("kcRetag.mergeHint")}
          </div>
          <div className="flex flex-wrap gap-1">
            {canonicalKcs.slice(0, 12).map((kc) => (
              <button
                key={kc.kc_id}
                type="button"
                data-testid={`kc-retag-option-${kc.kc_id}`}
                disabled={saving}
                onClick={() => void handleSave(kc.label, kc.kc_id)}
                className="rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-muted/50 px-2 py-0.5 text-[12.5px] text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-primary/10"
              >
                <InlineMathText text={kc.label} inlineDisplayMath />
              </button>
            ))}
          </div>
        </div>
      )}

      <label className="mt-2 flex items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]">
        <input
          type="checkbox"
          checked={mergeAlias}
          onChange={(e) => setMergeAlias(e.target.checked)}
          className="h-3.5 w-3.5 accent-[var(--primary)]"
        />
        <span>{t("kcRetag.mergeOldAlias")}</span>
      </label>

      {error && (
        <p role="alert" className="mt-2 text-[12.5px] text-[var(--danger-text)]">
          {error}
        </p>
      )}

      <div className="mt-2.5 flex justify-end gap-1.5">
        <button
          type="button"
          onClick={onClose}
          className="rounded-[var(--dt-radius-sm)] border border-[var(--border)] px-2.5 py-1 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:bg-muted"
        >
          {t("Cancel")}
        </button>
        <button
          type="button"
          data-testid="kc-retag-save-btn"
          disabled={saving || (!kcDraftLabel.trim() && !subjectId && !gradeBand)}
          onClick={() => void handleSave()}
          className="rounded-[var(--dt-radius-sm)] bg-[var(--primary)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--primary-foreground)] disabled:opacity-40"
        >
          {t("kcRetag.save")}
        </button>
      </div>
    </div>
  );
}
