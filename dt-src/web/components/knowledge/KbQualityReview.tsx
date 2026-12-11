"use client";

/**
 * Import-quality spot check for one knowledge-base document (task T10).
 *
 * The question this answers: "did the parser actually keep this page, or did
 * it only report success?" `KbVisualCoverage` already answers a neighbouring
 * question (were the figures retained); this panel reviews the *text* against
 * the page, one page at a time, with the reader's own seam.
 *
 * Flow: catalog → sample (seeded random N + a page the reviewer names) →
 * compare (the shared `ParseCompareSlider`) → mark one of four defect types
 * (or "no problem") → the verdict is appended to
 * `<data>/quality-review/<kb>/<date>.jsonl` and the problem rate updates.
 *
 * Rule candidates are shown next to the page but are never counted: the
 * reviewer's verdict is the only thing the rate uses. Page-level re-parsing
 * does not exist yet, so that entry states why and points at the whole-document
 * rebuild that does.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiFetch } from "@/shared/api/client";
import Tooltip from "@/shared/ui/Tooltip";
import { ParseCompareSlider } from "@/components/reading/ParseCompareSlider";
import {
  QUALITY_ISSUE_TYPES,
  fetchQualityCatalog,
  fetchQualityPage,
  fetchQualitySample,
  fetchQualitySummary,
  saveQualityRecord,
  sourcePageImagePath,
  type QualityCatalog,
  type QualityFlag,
  type QualityIssueType,
  type QualityPageDetail,
  type QualitySample,
  type QualitySeverity,
  type QualitySummary,
  type QualityVerdict,
} from "@/features/knowledge/api/quality";

/** English keys (i18n uses English keys, zh values live in locales/zh). */
const ISSUE_LABEL: Record<QualityIssueType, string> = {
  formula_lost: "Formula lost",
  table_broken: "Table columns broken",
  caption_missing: "Figure caption missing",
  page_offset: "Page offset",
  other: "Other",
};

/**
 * Default severity per defect type, so the log's severity distribution means
 * something without a third form control: a lost formula changes what the
 * tutor can quote, a missing figure caption costs a label, everything the
 * reviewer can see and not classify is "other".
 */
const ISSUE_SEVERITY: Record<QualityIssueType, QualitySeverity> = {
  formula_lost: "high",
  table_broken: "high",
  caption_missing: "low",
  page_offset: "high",
  other: "low",
};

const SAMPLE_SIZE = 5;

function verdictLabel(verdict: QualityVerdict | undefined, t: (key: string) => string) {
  if (verdict === "ok") return t("No problem");
  if (verdict === "issue") return t("Issue recorded");
  if (verdict === "skipped") return t("Skipped");
  return t("Not reviewed");
}

export default function KbQualityReview({
  kbName,
  sourcePath,
  revision,
}: {
  kbName: string;
  sourcePath: string;
  revision: number;
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const [catalog, setCatalog] = useState<QualityCatalog | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [summary, setSummary] = useState<QualitySummary | null>(null);
  const [sample, setSample] = useState<QualitySample | null>(null);
  const [sampleError, setSampleError] = useState("");
  const [manualPage, setManualPage] = useState("");

  const [openPage, setOpenPage] = useState<number | null>(null);
  const [detail, setDetail] = useState<QualityPageDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageError, setImageError] = useState("");

  const [picks, setPicks] = useState<QualityIssueType[]>([]);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [flash, setFlash] = useState("");

  // The catalog is the page picker's source of truth; refetch when the KB's
  // file list says the document changed (revision) so a reindex is visible.
  useEffect(() => {
    if (!expanded) return;
    let alive = true;
    setCatalogError("");
    setCatalog((current) => (current && current.source_path === sourcePath ? current : null));
    fetchQualityCatalog(kbName, sourcePath)
      .then((next) => {
        if (!alive) return;
        setCatalog(next);
      })
      .catch((error: unknown) => {
        if (alive) {
          setCatalog(null);
          setCatalogError(error instanceof Error ? error.message : String(error));
        }
      });
    return () => {
      alive = false;
    };
  }, [expanded, kbName, sourcePath, revision]);

  const refreshSummary = useCallback(() => {
    fetchQualitySummary(kbName, sourcePath)
      .then(setSummary)
      .catch(() => setSummary(null));
  }, [kbName, sourcePath]);

  useEffect(() => {
    if (!expanded) return;
    refreshSummary();
  }, [expanded, refreshSummary, revision]);

  // Page payload: text from the review API, pixels from the KB's raw copy.
  useEffect(() => {
    if (openPage === null) return;
    let alive = true;
    let objectUrl: string | null = null;
    setDetail(null);
    setDetailError("");
    setImageUrl(null);
    setImageError("");
    setPicks([]);
    setNote("");
    setSaveError("");
    fetchQualityPage(kbName, sourcePath, openPage)
      .then((next) => {
        if (alive) setDetail(next);
      })
      .catch((error: unknown) => {
        if (alive) setDetailError(error instanceof Error ? error.message : String(error));
      });
    apiFetch(sourcePageImagePath(kbName, sourcePath, openPage), { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) {
          const body = await response.text().catch(() => "");
          throw new Error(body || `HTTP ${response.status}`);
        }
        return response.blob();
      })
      .then((blob) => {
        if (!alive) return;
        objectUrl = URL.createObjectURL(blob);
        setImageUrl(objectUrl);
      })
      .catch((error: unknown) => {
        if (alive) setImageError(error instanceof Error ? error.message : String(error));
      });
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [kbName, sourcePath, openPage]);

  const verdictByPage = useMemo(() => {
    const map = new Map<number, QualityVerdict>();
    for (const row of summary?.pages ?? []) {
      if (row.source_path === sourcePath) map.set(row.page, row.verdict);
    }
    return map;
  }, [summary, sourcePath]);

  const drawSample = () => {
    setSampleError("");
    // A page the reviewer already typed is the "user-specified" part of the
    // sample: it is included *inside* the {{count}}-page budget rather than
    // added on top, so "抽查 5 页" always means five pages.
    const explicit = Number.parseInt(manualPage, 10);
    const hasExplicit = Number.isFinite(explicit) && explicit >= 1;
    const requested = hasExplicit ? Math.max(1, SAMPLE_SIZE - 1) : SAMPLE_SIZE;
    fetchQualitySample(kbName, sourcePath, {
      count: requested,
      pages: hasExplicit ? String(explicit) : "",
    })
      .then((next) => {
        setSample(next);
        const first = next.pages.find((page) => !verdictByPage.has(page)) ?? next.pages[0];
        if (first) setOpenPage(first);
      })
      .catch((error: unknown) =>
        setSampleError(error instanceof Error ? error.message : String(error)),
      );
  };

  const openManual = () => {
    const parsed = Number.parseInt(manualPage, 10);
    if (!Number.isFinite(parsed) || parsed < 1) return;
    const bounded = catalog ? Math.min(catalog.page_count, parsed) : parsed;
    setManualPage("");
    setOpenPage(bounded);
  };

  const togglePick = (kind: QualityIssueType) => {
    setPicks((current) =>
      current.includes(kind) ? current.filter((item) => item !== kind) : [...current, kind],
    );
  };

  const save = async (verdict: QualityVerdict) => {
    if (openPage === null || !detail) return;
    setSaving(true);
    setSaveError("");
    try {
      const result = await saveQualityRecord(kbName, {
        source_path: sourcePath,
        page: openPage,
        verdict,
        issues: verdict === "issue"
          ? picks.map((type) => ({ type, severity: ISSUE_SEVERITY[type] }))
          : [],
        rule_flags: detail.flags,
        note: note.trim(),
        reviewer: "review-panel",
        parser_signature: detail.parser_signature,
      });
      setSummary(result.summary);
      setFlash(
        t("Saved page {{page}}", { page: openPage }) +
          ` · ${verdictLabel(verdict, t)}`,
      );
      // Continue with the next unreviewed page in the sample, so a five-page
      // spot check is one linear pass instead of five round trips through the
      // page list.
      const queue = sample?.pages ?? [];
      const next = queue.find((page) => page !== openPage && !verdictByPage.has(page));
      setOpenPage(next ?? null);
      if (!next) refreshSummary();
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  };

  const flagCount = detail?.flags.length ?? 0;

  return (
    <details
      open={expanded}
      data-quality-review="true"
      className="shrink-0 border-b border-[var(--border)] p-3 text-sm"
    >
      <summary
        className="cursor-pointer font-medium"
        onClick={(event) => {
          event.preventDefault();
          setExpanded((value) => !value);
        }}
      >
        {t("Import quality spot check")}
        {summary && summary.pages_reviewed > 0 ? (
          <span className="ml-2 text-[11px] font-normal text-[var(--muted-foreground)]">
            {t("{{count}} pages reviewed today", { count: summary.pages_reviewed })} ·{" "}
            {t("{{count}} with issues", { count: summary.pages_issue })}
          </span>
        ) : null}
      </summary>

      <div className="mt-3 space-y-3">
        {catalogError ? (
          <p role="alert" className="text-[var(--muted-foreground)]">
            {t("The parse for this document could not be read.")} {catalogError}
          </p>
        ) : !catalog ? (
          <p role="status" className="text-[var(--muted-foreground)]">
            {t("Loading…")}
          </p>
        ) : (
          <>
            <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
              {t("Parsed by {{engine}}", { engine: catalog.parse_engine || "?" })} ·{" "}
              {catalog.page_count} {t("pages")} ·{" "}
              {t("printed page offset {{offset}}", { offset: catalog.page_offset })} ·{" "}
              {t("text source: {{source}}", { source: catalog.text_source })}
            </p>
            <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
              {t(
                "Rule candidates point at what to look for; they never count toward the problem rate.",
              )}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={drawSample}
                data-action="sample"
                className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[12px]"
              >
                {t("Sample {{count}} pages", { count: SAMPLE_SIZE })}
              </button>
              <label className="flex items-center gap-1 text-[12px] text-[var(--muted-foreground)]">
                {t("Page")}
                <input
                  type="number"
                  min={1}
                  max={catalog.page_count}
                  value={manualPage}
                  onChange={(event) => setManualPage(event.currentTarget.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      openManual();
                    }
                  }}
                  className="h-6 w-14 rounded border border-[var(--border)] bg-transparent px-1 text-center"
                />
              </label>
              <button
                type="button"
                onClick={openManual}
                data-action="open-page"
                disabled={!manualPage.trim()}
                className="rounded-md border border-[var(--border)] px-2.5 py-1 text-[12px] disabled:opacity-50"
              >
                {t("Open")}
              </button>
            </div>

            {sampleError ? (
              <p role="alert" className="text-[12px]">
                {sampleError}
              </p>
            ) : null}
            {sample ? (
              <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("Sampled pages")}>
                {sample.pages.map((page) => {
                  const verdict = verdictByPage.get(page);
                  return (
                    <Tooltip key={page} label={verdictLabel(verdict, t)}>
                      <button
                        type="button"
                        onClick={() => setOpenPage(page)}
                        aria-label={`${t("Page")} ${page} · ${verdictLabel(verdict, t)}`}
                        className={`rounded-md border px-2 py-0.5 text-[11.5px] ${
                          verdict === "issue"
                            ? "border-[var(--border)] bg-[color-mix(in_srgb,currentColor_8%,transparent)]"
                            : "border-[var(--border)]"
                        }`}
                      >
                        {page}
                        {verdict ? ` · ${verdictLabel(verdict, t)}` : ""}
                      </button>
                    </Tooltip>
                  );
                })}
              </div>
            ) : null}

            {flash ? (
              <p role="status" className="text-[12px]">
                {flash}
              </p>
            ) : null}

            {summary ? (
              <div className="space-y-1 text-[12px] text-[var(--muted-foreground)]">
                <p>
                  {t("Problem rate")}: {Math.round(summary.issue_rate * 100)}% (
                  {summary.pages_issue}/{summary.pages_judged}) ·{" "}
                  {summary.pages_skipped > 0
                    ? `${t("skipped")} ${summary.pages_skipped} · `
                    : ""}
                  {t("log")} {summary.path}
                </p>
                {Object.keys(summary.by_type).length ? (
                  <ul className="flex flex-wrap gap-x-3 gap-y-1">
                    {Object.entries(summary.by_type).map(([kind, count]) => (
                      <li key={kind}>
                        {t(ISSUE_LABEL[kind as QualityIssueType] ?? kind)}: {count}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p>{t("No confirmed issues yet.")}</p>
                )}
                {summary.unreadable_rows > 0 ? (
                  <p role="alert">
                    {t("{{count}} unreadable log lines were skipped.", {
                      count: summary.unreadable_rows,
                    })}
                  </p>
                ) : null}
              </div>
            ) : null}

            <div className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
              <p className="font-medium text-[var(--foreground)]">
                {t("Re-parse this page")}:{" "}
                {catalog.reparse.available ? t("available") : t("not available yet")}
              </p>
              <p>{catalog.reparse.reason}</p>
              <p>
                {t("Whole-document rebuild")}: {catalog.reparse.whole_document.method}{" "}
                {catalog.reparse.whole_document.path} —{" "}
                {catalog.reparse.whole_document.note}
              </p>
            </div>
          </>
        )}
      </div>

      {openPage !== null ? (
        <ParseCompareSlider
          className="fixed inset-0 z-[70]"
          locator={openPage}
          pageCount={detail?.page_count ?? catalog?.page_count ?? 1}
          extractor={detail?.parse_engine || catalog?.parse_engine}
          text={detail?.text ?? (detailError ? "" : null)}
          textError={detailError}
          imageUrl={imageUrl}
          imageError={imageError}
          onNavigate={(page) => setOpenPage(page)}
          onClose={() => setOpenPage(null)}
          headerStart={
            flagCount ? (
              <span className="shrink-0 rounded bg-dt-line/40 px-1.5 py-0.5 text-[11px] text-[var(--dt-color-ink-2)]">
                {t("{{count}} rule hints", { count: flagCount })}
              </span>
            ) : null
          }
          footer={
            <div className="shrink-0 space-y-2 border-t border-[var(--dt-color-line)] px-3 py-2">
              <RuleHints flags={detail?.flags ?? []} t={t} />
              <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("Defect type")}>
                {QUALITY_ISSUE_TYPES.map((kind) => (
                  <button
                    key={kind}
                    type="button"
                    data-issue-type={kind}
                    aria-pressed={picks.includes(kind)}
                    onClick={() => togglePick(kind)}
                    className={`rounded-md border px-2 py-0.5 text-[11.5px] ${
                      picks.includes(kind)
                        ? "border-[var(--dt-color-primary)] text-[var(--dt-color-ink)]"
                        : "border-[var(--dt-color-line)] text-[var(--dt-color-ink-3)]"
                    }`}
                  >
                    {t(ISSUE_LABEL[kind])}
                  </button>
                ))}
              </div>
              <input
                type="text"
                value={note}
                maxLength={500}
                onChange={(event) => setNote(event.currentTarget.value)}
                placeholder={t("What exactly is wrong on this page? (optional)")}
                aria-label={t("Reviewer note")}
                className="h-7 w-full rounded border border-[var(--dt-color-line)] bg-transparent px-2 text-[12px] text-[var(--dt-color-ink)]"
              />
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  data-verdict="ok"
                  disabled={saving}
                  onClick={() => void save("ok")}
                  className="rounded-md border border-[var(--dt-color-line)] px-2.5 py-1 text-[12px] disabled:opacity-50"
                >
                  {t("No problem")}
                </button>
                <button
                  type="button"
                  data-verdict="issue"
                  disabled={saving || picks.length === 0}
                  onClick={() => void save("issue")}
                  className="rounded-md border border-[var(--dt-color-primary)] px-2.5 py-1 text-[12px] text-[var(--dt-color-ink)] disabled:opacity-50"
                >
                  {t("Record issue")}
                </button>
                <button
                  type="button"
                  data-verdict="skipped"
                  disabled={saving}
                  onClick={() => void save("skipped")}
                  className="rounded-md border border-[var(--dt-color-line)] px-2.5 py-1 text-[12px] disabled:opacity-50"
                >
                  {t("Skip this page")}
                </button>
                {saving ? (
                  <span role="status" className="text-[11px] text-[var(--dt-color-ink-3)]">
                    {t("Saving…")}
                  </span>
                ) : null}
                {saveError ? (
                  <span role="alert" className="text-[11px] text-[var(--dt-color-danger)]">
                    {saveError}
                  </span>
                ) : null}
              </div>
            </div>
          }
        />
      ) : null}
    </details>
  );
}

function RuleHints({
  flags,
  t,
}: {
  flags: QualityFlag[];
  t: (key: string, options?: Record<string, unknown>) => string;
}) {
  if (!flags.length) {
    return (
      <p className="text-[11px] text-[var(--dt-color-ink-3)]">
        {t("No rule candidates on this page — check it by eye.")}
      </p>
    );
  }
  return (
    <ul className="max-h-24 space-y-0.5 overflow-auto text-[11px] text-[var(--dt-color-ink-2)]">
      {flags.slice(0, 6).map((flag, index) => (
        <li key={`${flag.type}-${index}`} className="break-words">
          <span className="font-medium">{t(ISSUE_LABEL[flag.type])}</span>
          {" · "}
          {flag.severity}
          {" · "}
          {flag.detail}
        </li>
      ))}
      {flags.length > 6 ? (
        <li className="text-[var(--dt-color-ink-3)]">
          {t("{{count}} more hints collapsed", { count: flags.length - 6 })}
        </li>
      ) : null}
    </ul>
  );
}
