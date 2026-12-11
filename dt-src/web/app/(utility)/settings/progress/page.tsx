"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, BookOpen } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  FeaturePage,
  PageHeader,
  pageActionClass,
} from "@/components/layout/FeaturePage";
import {
  listLearningRecords,
  type LearningRecords,
} from "@/lib/learning-records-api";
import { listReadingLibraryMaterials } from "@/lib/reading-workspace-api";

function percent(value: number): number {
  return Math.round(value * 100);
}

const ACTION_LABELS: Record<string, string> = {
  open: "Opened material",
  read: "Reading progress",
  highlight: "Added highlight",
  note: "Saved note",
  ask: "Asked side tutor",
  quiz: "Completed quiz",
};

export default function LearningProgressPage() {
  const { t } = useTranslation();
  const [records, setRecords] = useState<LearningRecords | null>(null);
  const [materialTitles, setMaterialTitles] = useState<Record<string, string>>(
    {},
  );
  const [error, setError] = useState(false);

  useEffect(() => {
    void listLearningRecords()
      .then(setRecords)
      .catch(() => setError(true));
    void listReadingLibraryMaterials()
      .then(({ materials }) =>
        setMaterialTitles(
          Object.fromEntries(
            (materials ?? []).map((material) => [
              material.material_id,
              material.title,
            ]),
          ),
        ),
      )
      .catch(() => {
        // Progress remains usable if the library catalogue is unavailable.
      });
  }, []);

  const progress = records?.progress ?? [];
  const activities = records?.activities ?? [];
  const hasRecords = progress.length > 0 || activities.length > 0;

  return (
    <FeaturePage>
      <PageHeader
        icon={BookOpen}
        title={t("Learning progress")}
        description={t("Review your own reading and learning activity.")}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/settings/general"
              className={pageActionClass("secondary")}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              {t("Back to settings")}
            </Link>
          </div>
        }
      />

      {error ? (
        <div className="rounded-2xl border border-dashed border-destructive/40 bg-[var(--card)] p-6 text-sm text-destructive">
          {t("Unable to load learning progress")}
        </div>
      ) : records === null ? (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 text-sm text-[var(--muted-foreground)]">
          {t("Loading progress")}
        </div>
      ) : !hasRecords ? (
        <div className="rounded-2xl border border-dashed border-[var(--border)] bg-[var(--card)] px-6 py-12 text-center">
          <p className="text-sm font-medium text-[var(--foreground)]">
            {t("No learning activity yet")}
          </p>
          <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
            {t(
              "Open any PDF, EPUB, or lecture video in Immersive Reading to start tracking progress.",
            )}
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4">
              <span className="block text-xs text-[var(--muted-foreground)]">
                {t("Materials")}
              </span>
              <strong className="mt-1 block text-2xl font-semibold tabular-nums">
                {progress.length}
              </strong>
            </div>
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4">
              <span className="block text-xs text-[var(--muted-foreground)]">
                {t("Recent learning actions")}
              </span>
              <strong className="mt-1 block text-2xl font-semibold tabular-nums">
                {activities.length}
              </strong>
            </div>
          </div>

          <section className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5">
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("Reading progress")}
            </h2>
            {progress.length === 0 ? (
              <p className="mt-3 text-sm text-[var(--muted-foreground)]">
                {t("No reading progress yet")}
              </p>
            ) : (
              <ul className="mt-3 grid gap-2.5">
                {progress.map((record) => (
                  <li
                    key={record.material_id}
                    className="rounded-xl border border-border/75 bg-secondary/30 p-3.5"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <span className="min-w-0 truncate text-sm font-medium">
                        {materialTitles[record.material_id] ||
                          record.material_id}
                      </span>
                      <span className="text-xs font-medium tabular-nums text-[var(--muted-foreground)]">
                        {percent(record.furthest_percentage)}%
                      </span>
                    </div>
                    <div
                      className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-[var(--muted)]"
                      role="progressbar"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={percent(record.furthest_percentage)}
                      aria-label={t("Furthest reading progress")}
                    >
                      <div
                        className="h-full rounded-full bg-[var(--primary)]"
                        style={{
                          width: `${Math.min(100, Math.max(0, percent(record.furthest_percentage)))}%`,
                        }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5">
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("Recent learning actions")}
            </h2>
            {activities.length === 0 ? (
              <p className="mt-3 text-sm text-[var(--muted-foreground)]">
                {t("No learning actions yet")}
              </p>
            ) : (
              <ul className="mt-3 grid gap-2.5">
                {activities.map((record) => {
                  const readableAction = ACTION_LABELS[record.action]
                    ? t(ACTION_LABELS[record.action])
                    : record.action;
                  return (
                    <li
                      key={record.activity_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/75 bg-secondary/30 px-3.5 py-2.5"
                    >
                      <span className="min-w-0 truncate text-sm font-medium">
                        {materialTitles[record.material_id] ||
                          record.material_id}
                      </span>
                      <span className="text-xs text-[var(--muted-foreground)]">
                        {readableAction}
                        {record.locator
                          ? ` · ${t("Locator")} ${record.locator}`
                          : ""}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      )}
    </FeaturePage>
  );
}
