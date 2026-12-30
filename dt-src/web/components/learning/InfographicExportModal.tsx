"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, Download, Image as ImageIcon, Loader2, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  SUBJECT_COVER_IDS,
  SUBJECT_COVER_TOKEN_MAP,
  normalizeSubjectCoverId,
  type SubjectCoverId,
} from "@/components/courses/SubjectCoverSvg";
import {
  exportSvgMarkupAsPng2x,
  exportSvgMarkupAsSvg,
  formatSvgMathLabel,
  resolveCssVarsInSvgMarkup,
} from "@/features/whiteboard/lib/exportSvgAsset";
import {
  fetchClosedLoopStats,
  generateExamCheatsheet,
} from "@/lib/closed-loop-api";
import { SUBJECT_META } from "@/lib/material-subjects";

export interface InfographicExportModalProps {
  open: boolean;
  onClose: () => void;
  defaultTitle?: string;
  defaultSubjectId?: string;
  defaultFormulas?: string[];
  defaultTraps?: string[];
  defaultMasteryPct?: number | null;
  pathId?: string;
  disableAutoHydrate?: boolean;
}

export interface ReviewInfographicSpec {
  subjectId: SubjectCoverId;
  subjectLabel: string;
  courseTitle: string;
  formulasHeading: string;
  formulas: string[];
  trapsHeading: string;
  traps: string[];
  masteryLabel: string;
  masteryTone: "verified" | "practicing" | "familiar";
  footerNote: string;
}

function escapeXml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function cleanSvgText(raw: string): string {
  const expanded = (raw || "").replace(
    /\$\$([^$]+)\$\$|\$([^$]+)\$|\\\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\]/g,
    (_m, d1?: string, d2?: string, d3?: string, d4?: string) =>
      formatSvgMathLabel(d1 ?? d2 ?? d3 ?? d4 ?? ""),
  );
  return formatSvgMathLabel(expanded)
    .replace(/\$\$|\\[()[\]]|\$/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function wrapPosterText(raw: string, maxUnits = 34, maxLines = 2): string[] {
  const clean = cleanSvgText(raw);
  if (!clean) return [];
  const lines: string[] = [];
  let current = "";
  let units = 0;
  for (const ch of clean) {
    const chUnits = /[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(ch) ? 1.8 : 1;
    if (units + chUnits > maxUnits && current.length > 0) {
      lines.push(current.trim());
      if (lines.length >= maxLines) break;
      current = ch;
      units = chUnits;
    } else {
      current += ch;
      units += chUnits;
    }
  }
  if (lines.length < maxLines && current.trim()) {
    lines.push(current.trim());
  }
  if (lines.length === maxLines && clean.length > lines.join("").length + 2) {
    const last = lines[maxLines - 1];
    lines[maxLines - 1] = last.length > 3 ? `${last.slice(0, -1)}…` : last;
  }
  return lines;
}

export function buildReviewInfographicSvg(spec: ReviewInfographicSpec): {
  markup: string;
  width: number;
  height: number;
} {
  const width = 720;
  const height = 960;
  const palette = SUBJECT_COVER_TOKEN_MAP[spec.subjectId] ?? SUBJECT_COVER_TOKEN_MAP.general;

  const stampTokens =
    spec.masteryTone === "verified"
      ? {
          ink: "var(--dt-state-verified)",
          wash: "var(--dt-state-verified-wash)",
        }
      : spec.masteryTone === "practicing"
        ? {
            ink: "var(--dt-state-practicing)",
            wash: "var(--dt-state-practicing-wash)",
          }
        : {
            ink: "var(--dt-state-familiar)",
            wash: "var(--dt-state-familiar-wash)",
          };

  const titleLines = wrapPosterText(spec.courseTitle, 28, 2);
  const formulaItems = spec.formulas.slice(0, 4);
  const trapItems = spec.traps.slice(0, 4);

  const resolveFont = (token: string, fallback: string) => {
    const resolved = resolveCssVarsInSvgMarkup(token)
      .replace(/var\([^)]+\),?\s*/g, "")
      .replace(/"/g, "'")
      .replace(/^[\s,]+|[\s,]+$/g, "");
    return escapeXml(resolved || fallback);
  };
  const fontUi = resolveFont(
    "var(--dt-font-ui)",
    "Geist, 'PingFang SC', 'Noto Sans CJK SC', sans-serif",
  );
  const fontSerif = resolveFont(
    "var(--dt-font-serif)",
    "Lora, 'Source Han Serif SC', 'Noto Serif CJK SC', serif",
  );

  const titleSvg = (titleLines.length ? titleLines : [cleanSvgText("Lucern Review Sheet")])
    .map(
      (line, idx) =>
        `<text x="36" y="${106 + idx * 32}" font-family="${fontSerif}" font-size="24" font-weight="600" fill="var(--foreground)">${escapeXml(cleanSvgText(line))}</text>`,
    )
    .join("");

  const formulaRowsSvg = formulaItems
    .map((formula, idx) => {
      const y = 224 + idx * 66;
      // Standalone SVG/PNG cannot rely on KaTeX web fonts. Keep searchable TeX.
      const lines = [formula];
      return `
        <rect x="52" y="${y}" width="616" height="54" rx="10" fill="var(--background)" stroke="var(--border)" stroke-width="1"/>
        <circle cx="72" cy="${y + 27}" r="4.5" fill="${palette.ink}"/>
        ${lines
          .map(
            (ln) =>
              `<text data-poster-tex="" x="88" y="${y + 32}" ${ln.length > 56 ? 'textLength="556" lengthAdjust="spacingAndGlyphs"' : ""} font-family="${fontSerif}" font-size="14" fill="var(--foreground)">${escapeXml(ln)}</text>`,
          )
          .join("")}
      `;
    })
    .join("");

  const trapRowsSvg = trapItems
    .map((trap, idx) => {
      const y = 576 + idx * 66;
      const lines = wrapPosterText(trap, 48, 2);
      return `
        <rect x="52" y="${y}" width="616" height="54" rx="10" fill="var(--dt-state-decaying-wash)" stroke="var(--border)" stroke-width="1"/>
        <rect x="66" y="${y + 18}" width="18" height="18" rx="9" fill="var(--destructive)"/>
        <text x="75" y="${y + 31}" text-anchor="middle" font-family="${fontUi}" font-size="12" font-weight="700" fill="var(--destructive-foreground)">!</text>
        ${lines
          .map(
            (ln, li) =>
              `<text x="96" y="${y + (lines.length === 1 ? 32 : 23 + li * 18)}" font-family="${fontUi}" font-size="13.5" font-weight="500" fill="var(--foreground)">${escapeXml(ln)}</text>`,
          )
          .join("")}
      `;
    })
    .join("");

  const rawMarkup = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" fill="none">
    <rect x="1" y="1" width="${width - 2}" height="${height - 2}" rx="18" fill="var(--background)" stroke="var(--border)" stroke-width="1.5"/>
    <path d="M28 164 H692" stroke="var(--border)" stroke-width="1"/>
    <rect x="36" y="30" width="176" height="30" rx="15" fill="${palette.wash}" stroke="${palette.ink}" stroke-width="1.2"/>
    <text x="124" y="50" text-anchor="middle" font-family="${fontUi}" font-size="12.5" font-weight="600" fill="${palette.ink}">${escapeXml(cleanSvgText(spec.subjectLabel).slice(0, 22))}</text>
    <rect x="492" y="26" width="192" height="42" rx="10" fill="${stampTokens.wash}" stroke="${stampTokens.ink}" stroke-width="1.25" stroke-dasharray="4 2"/>
    <text x="588" y="52" text-anchor="middle" font-family="${fontUi}" font-size="13" font-weight="700" fill="${stampTokens.ink}">${escapeXml(cleanSvgText(spec.masteryLabel).slice(0, 24))}</text>
    ${titleSvg}
    <rect x="36" y="180" width="648" height="320" rx="14" fill="var(--card)" stroke="${palette.ink}" stroke-width="1.25"/>
    <text x="54" y="208" font-family="${fontUi}" font-size="13.5" font-weight="700" fill="${palette.ink}">${escapeXml(cleanSvgText(spec.formulasHeading).slice(0, 36))}</text>
    ${formulaRowsSvg}
    <rect x="36" y="520" width="648" height="332" rx="14" fill="var(--card)" stroke="var(--border)" stroke-width="1.25"/>
    <text x="54" y="552" font-family="${fontUi}" font-size="13.5" font-weight="700" fill="var(--destructive)">${escapeXml(cleanSvgText(spec.trapsHeading).slice(0, 36))}</text>
    ${trapRowsSvg}
    <rect x="36" y="874" width="648" height="54" rx="12" fill="var(--card)" stroke="var(--border)" stroke-width="1"/>
    <text x="54" y="906" font-family="${fontSerif}" font-size="13.5" font-weight="600" fill="var(--foreground)">Lucern</text>
    <text x="666" y="906" text-anchor="end" font-family="${fontUi}" font-size="12.5" fill="var(--foreground-secondary)">${escapeXml(cleanSvgText(spec.footerNote).slice(0, 48))}</text>
  </svg>`;

  return {
    markup: resolveCssVarsInSvgMarkup(rawMarkup),
    width,
    height,
  };
}

function extractLinesFromCheatsheetMarkdown(markdown: string): {
  formulas: string[];
  traps: string[];
} {
  const formulas: string[] = [];
  const traps: string[] = [];
  for (const rawLine of markdown.split(/\r?\n/)) {
    const line = rawLine.replace(/^[-*#>\d.)\s]+/, "").trim();
    if (!line || line.length < 4) continue;
    if (/trap|pitfall|错|陷阱|注意|误区|遗漏|边界/i.test(line)) {
      if (traps.length < 4) traps.push(line);
    } else if (/=|\$|\\frac|\\int|\\sum|定理|公式|法则|性质/i.test(line)) {
      if (formulas.length < 4) formulas.push(line);
    }
  }
  return { formulas, traps };
}

export function InfographicExportModal({
  open,
  onClose,
  defaultTitle = "",
  defaultSubjectId = "general",
  defaultFormulas,
  defaultTraps,
  defaultMasteryPct = null,
  pathId,
  disableAutoHydrate = false,
}: InfographicExportModalProps) {
  const { t, i18n } = useTranslation();
  const [subjectId, setSubjectId] = useState<SubjectCoverId>(() =>
    normalizeSubjectCoverId(defaultSubjectId),
  );
  const [courseTitle, setCourseTitle] = useState(defaultTitle);
  const [formulasText, setFormulasText] = useState("");
  const [trapsText, setTrapsText] = useState("");
  const [masteryPct, setMasteryPct] = useState<number | null>(defaultMasteryPct);
  const [hydrating, setHydrating] = useState(false);
  const [exportingPng, setExportingPng] = useState(false);
  const [exportedDone, setExportedDone] = useState(false);

  // Compare the translated values so equivalent arrays and translators preserve edits.
  const title = defaultTitle.trim();
  const initialTitle = title || t("Single-Page Unit Review");
  const hasFormulas = Boolean(defaultFormulas?.length);
  const hasTraps = Boolean(defaultTraps?.length);
  const initialFormulas = (
    defaultFormulas && (hasFormulas || disableAutoHydrate)
      ? defaultFormulas
      : [
          t("F_net = m · a (verify sign & orthogonal axes)"),
          t("∫_a^b f'(x) dx = f(b) - f(a)"),
          t("P(A|B) = P(A∩B) / P(B)"),
        ]
  ).join("\n");
  const initialTraps = (
    defaultTraps && (hasTraps || disableAutoHydrate)
      ? defaultTraps
      : [
          t("Check boundary conditions & domain restrictions first"),
          t("Do not drop constant C or reverse inequality sign"),
        ]
  ).join("\n");

  useEffect(() => {
    if (!open) return;
    setExportedDone(false);
    setSubjectId(normalizeSubjectCoverId(defaultSubjectId));
    setCourseTitle(initialTitle);
    setFormulasText(initialFormulas);
    setTrapsText(initialTraps);
    setMasteryPct(defaultMasteryPct);

    if (disableAutoHydrate || (hasFormulas && hasTraps)) return;

    let alive = true;
    setHydrating(true);
    void Promise.allSettled([
      generateExamCheatsheet({
        language: i18n.language || "zh",
        ...(pathId ? { path_id: pathId } : {}),
      }),
      fetchClosedLoopStats(),
    ])
      .then(([sheetRes, statsRes]) => {
        if (!alive) return;
        if (sheetRes.status === "fulfilled" && sheetRes.value?.markdown) {
          const parsed = extractLinesFromCheatsheetMarkdown(sheetRes.value.markdown);
          if (!title && sheetRes.value.title) {
            setCourseTitle(sheetRes.value.title);
          }
          if (!hasFormulas && parsed.formulas.length > 0) {
            setFormulasText(parsed.formulas.join("\n"));
          }
          if (!hasTraps && parsed.traps.length > 0) {
            setTrapsText(parsed.traps.join("\n"));
          }
        }
        if (
          defaultMasteryPct === null &&
          statsRes.status === "fulfilled" &&
          typeof statsRes.value?.verified_mastered_count === "number"
        ) {
          const mastered = statsRes.value.verified_mastered_count;
          const rawWeak = statsRes.value.active_blindspots_count;
          const activeWeak = typeof rawWeak === "number" ? rawWeak : 0;
          const total = mastered + activeWeak;
          if (total > 0) {
            setMasteryPct(Math.round((mastered / total) * 100));
          }
        }
      })
      .finally(() => {
        if (alive) setHydrating(false);
      });

    return () => {
      alive = false;
    };
  }, [
    open,
    title,
    initialTitle,
    initialFormulas,
    initialTraps,
    hasFormulas,
    hasTraps,
    defaultSubjectId,
    defaultMasteryPct,
    pathId,
    disableAutoHydrate,
    i18n.language,
  ]);

  const spec = useMemo<ReviewInfographicSpec>(() => {
    const meta = SUBJECT_META[subjectId];
    const subjectLabel = meta
      ? t(meta.labelKey, { defaultValue: meta.defaultLabel })
      : t("materialsLibrary.subject.general", { defaultValue: "General" });
    const formulas = formulasText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    const traps = trapsText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    const pct = masteryPct !== null ? Math.max(0, Math.min(100, Math.round(masteryPct))) : null;
    const masteryTone: ReviewInfographicSpec["masteryTone"] =
      pct !== null && pct >= 80 ? "verified" : pct !== null && pct >= 40 ? "practicing" : "familiar";
    const masteryLabel =
      pct !== null
        ? t("Verified Mastery · {{pct}}%", { pct })
        : t("Active Review · In Progress");
    const today = new Date().toLocaleDateString();
    return {
      subjectId,
      subjectLabel,
      courseTitle: courseTitle.trim() || t("Single-Page Unit Review"),
      formulasHeading: t("Core Formulas & Keypoints"),
      formulas: formulas.length
        ? formulas
        : disableAutoHydrate
          ? []
          : [t("F_net = m · a (verify sign & orthogonal axes)")],
      trapsHeading: t("High-Frequency Traps"),
      traps: traps.length
        ? traps
        : disableAutoHydrate
          ? [t("knowledgeSheet.infographicNoTraps", { defaultValue: "暂无前提红线" })]
          : [t("Check boundary conditions & domain restrictions first")],
      masteryLabel,
      masteryTone,
      footerNote: `${t("Warm-Paper Review Sheet")} · ${today}`,
    };
  }, [subjectId, courseTitle, formulasText, trapsText, masteryPct, disableAutoHydrate, t]);

  const svgAsset = useMemo(() => buildReviewInfographicSvg(spec), [spec]);
  const previewMarkup = useMemo(
    () =>
      svgAsset.markup.replace(
        /<svg\b/,
        '<svg data-testid="infographic-preview-svg"',
      ),
    [svgAsset.markup],
  );

  const handleExportPng = useCallback(async () => {
    if (exportingPng) return;
    setExportingPng(true);
    try {
      const ok = await exportSvgMarkupAsPng2x(
        svgAsset.markup,
        svgAsset.width,
        svgAsset.height,
        spec.courseTitle,
      );
      if (ok) setExportedDone(true);
    } finally {
      setExportingPng(false);
    }
  }, [exportingPng, spec.courseTitle, svgAsset]);

  const handleExportSvg = useCallback(() => {
    exportSvgMarkupAsSvg(svgAsset.markup, spec.courseTitle);
  }, [spec.courseTitle, svgAsset.markup]);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="xl"
      closeLabel={t("Close")}
      title={t("Export 2x Review Infographic")}
      description={t("Single-page 2x PNG review poster via offscreen canvas.")}
    >
      <div data-testid="infographic-export-modal" className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="min-w-0 space-y-3.5 lg:col-span-5">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
              <Sparkles size={13} className="text-[var(--primary)]" aria-hidden="true" />
              <span>{t("Review Card Content")}</span>
            </span>
            {hydrating && (
              <Loader2 size={13} className="animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" aria-hidden="true" />
            )}
          </div>

          <div className="space-y-1.5">
            <span className="block text-xs font-medium text-[var(--muted-foreground)]">
              {t("Subject pen-wash badge")}
            </span>
            <div className="flex flex-wrap gap-1.5">
              {SUBJECT_COVER_IDS.map((sid) => {
                const meta = SUBJECT_META[sid];
                const active = subjectId === sid;
                return (
                  <button
                    key={sid}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setSubjectId(sid)}
                    className={`rounded-full border px-2.5 py-1 text-[11.5px] font-medium transition-colors ${
                      active
                        ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:bg-[var(--muted)]"
                    }`}
                  >
                    {meta
                      ? t(meta.labelKey, { defaultValue: meta.defaultLabel })
                      : sid}
                  </button>
                );
              })}
            </div>
          </div>

          <label className="block space-y-1 text-xs">
            <span className="font-medium text-[var(--muted-foreground)]">
              {t("Course / unit title")}
            </span>
            <input
              type="text"
              data-testid="infographic-title-input"
              value={courseTitle}
              onChange={(e) => setCourseTitle(e.target.value)}
              maxLength={80}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
          </label>

          <label className="block space-y-1 text-xs">
            <span className="font-medium text-[var(--muted-foreground)]">
              {t("Core formula summary (one per line)")}
            </span>
            <textarea
              rows={4}
              data-testid="infographic-formulas-input"
              value={formulasText}
              onChange={(e) => setFormulasText(e.target.value)}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
          </label>

          <label className="block space-y-1 text-xs">
            <span className="font-medium text-[var(--muted-foreground)]">
              {t("High-frequency traps (one per line)")}
            </span>
            <textarea
              rows={4}
              data-testid="infographic-traps-input"
              value={trapsText}
              onChange={(e) => setTrapsText(e.target.value)}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
          </label>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button
              type="button"
              data-testid="infographic-export-png-btn"
              disabled={exportingPng}
              onClick={() => void handleExportPng()}
              className="inline-flex min-h-[38px] flex-1 items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-2 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {exportingPng ? (
                <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
              ) : exportedDone ? (
                <Check size={14} aria-hidden="true" />
              ) : (
                <ImageIcon size={14} aria-hidden="true" />
              )}
              <span>
                {exportedDone ? t("2x PNG Exported") : t("Export 2x PNG")}
              </span>
            </button>
            <button
              type="button"
              data-testid="infographic-export-svg-btn"
              onClick={handleExportSvg}
              className="inline-flex min-h-[38px] items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              <Download size={14} aria-hidden="true" />
              <span>{t("↓ SVG")}</span>
            </button>
          </div>
        </div>

        <div className="min-w-0 rounded-2xl border border-[var(--border)] bg-[var(--muted)] p-3 lg:col-span-7">
          <div className="relative mx-auto max-w-[420px] overflow-hidden rounded-xl shadow-sm">
            <div className="[&_svg]:block [&_svg]:h-auto [&_svg]:w-full [&_[data-poster-tex]]:hidden"
              dangerouslySetInnerHTML={{ __html: previewMarkup }}
            />
            {spec.formulas.slice(0, 4).map((line, index) => (
              <div key={index} data-testid="poster-math-preview"
                className="absolute left-[12%] flex h-[5.6%] w-[79%] items-center overflow-auto text-xs"
                style={{ top: `${100 * (224 + index * 66) / svgAsset.height}%` }}>
                <InlineMathText text={line} inlineDisplayMath />
              </div>
            ))}
          </div>
          {spec.formulas.length > 0 && (
            <p className="mt-2 text-xs text-[var(--muted-foreground)]">
              {t("knowledgeSheet.posterTex", { defaultValue: "海报最多展示四条公式，导出文件保留 TeX 原式供核对。" })}
            </p>
          )}
        </div>
      </div>
    </Dialog>
  );
}
