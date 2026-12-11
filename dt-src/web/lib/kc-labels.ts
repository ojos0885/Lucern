import { findStemAtlasSubject } from "@/features/pedagogy/data/stem-atlas-catalog";

const SAMPLE_KC_LABELS = new Set([
  "sample.prob.base_rate_intuition",
  "sample.prob.bayes_denominator",
  "sample.prob.bayesian_updating",
  "sample.causal.confounder",
  "sample.causal.confounder_term",
  "sample.causal.do_operator",
  "sample.econ.marginal_cost",
  "sample.econ.marginal_profit",
  "sample.econ.delta_fc",
  "sample.econ.sunk_cost",
]);

const PAPER_ASPECT_KEYS: Record<string, string> = {
  contribution: "kc.paperAspect.contribution",
  critique: "kc.paperAspect.critique",
  context: "kc.paperAspect.context",
  figure: "kc.paperAspect.figure",
  method: "kc.paperAspect.method",
  methods: "kc.paperAspect.method",
  experiment: "kc.paperAspect.experiment",
  results: "kc.paperAspect.experiment",
};

function detectZhLocale(t: (key: string) => string): boolean {
  const probe = t("kc.lecturePoint");
  if (/[\u4e00-\u9fff]/.test(probe)) return true;
  if (probe && probe !== "kc.lecturePoint") return false;
  if (typeof document !== "undefined") {
    const lang = (document.documentElement?.lang || "").toLowerCase();
    if (lang.startsWith("en")) return false;
  }
  return true;
}

function formatUnitPart(unitNum: number, zh: boolean, t: (key: string) => string): string {
  const tpl = t("kc.unitLabel");
  if (tpl && tpl !== "kc.unitLabel" && tpl.includes("{{unit}}")) {
    return tpl.replace("{{unit}}", String(unitNum));
  }
  if (zh) return `第${unitNum}单元`;
  return `Unit ${unitNum}`;
}

function formatSubjectName(subjectId: string, zh: boolean): string {
  const meta = findStemAtlasSubject(subjectId.toLowerCase());
  if (!meta) return humanizeSlug(subjectId);
  return zh ? meta.nameZh : meta.nameEn;
}

function humanizeSlug(token: string): string {
  return token
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatReadableKcLabel(raw: string, t: (key: string) => string): string {
  const key = (raw || "").trim();
  if (!key) return "";
  if (SAMPLE_KC_LABELS.has(key)) return t(key);

  // Guard against legacy or internal colon-delimited machine keys such as
  // `paper:<material_id>:contribution` or `video:<id>:<aspect>` ever leaking
  // raw hex hashes into learner-facing pills.
  const paperMatch = /^paper:[^:\s]+:([a-z0-9_.-]+)$/i.exec(key);
  if (paperMatch) {
    const aspect = paperMatch[1].toLowerCase();
    const i18nKey = PAPER_ASPECT_KEYS[aspect];
    return i18nKey ? t(i18nKey) : `${t("kc.paperAspect.generic")} · ${humanizeSlug(aspect)}`;
  }

  const mediaMatch = /^(?:video|reading|material):[^:\s]+:([a-z0-9_.-]+)$/i.exec(key);
  if (mediaMatch) {
    const aspect = mediaMatch[1].toLowerCase();
    const i18nKey = PAPER_ASPECT_KEYS[aspect];
    return i18nKey ? t(i18nKey) : humanizeSlug(aspect);
  }

  const lectureMatch = /^lecture\.llm\.(\d+)$/i.exec(key);
  if (lectureMatch) {
    const num = Number.parseInt(lectureMatch[1], 10) + 1;
    return `${t("kc.lecturePoint")} ${num}`;
  }

  // Match v2 Sub-KC IDs (e.g. `j_math.u06.t04.s2`), unit/module IDs, and bare subject IDs
  // before falling back to `.split(".").pop()`, which would truncate them to `"S2"`.
  const v2SubMatch = /^((?:j|h|u)_[a-z]+)\.u(\d+)\.t(\d+)\.s(\d+)$/i.exec(key);
  if (v2SubMatch) {
    const zh = detectZhLocale(t);
    const unitNum = Number.parseInt(v2SubMatch[2], 10);
    return `${formatSubjectName(v2SubMatch[1], zh)} · ${formatUnitPart(unitNum, zh, t)}`;
  }

  const v2UnitMatch = /^((?:j|h|u)_[a-z]+)\.(?:u|m)(\d+)(?:\.[a-z0-9_.-]+)?$/i.exec(key);
  if (v2UnitMatch) {
    const zh = detectZhLocale(t);
    const unitNum = Number.parseInt(v2UnitMatch[2], 10);
    return `${formatSubjectName(v2UnitMatch[1], zh)} · ${formatUnitPart(unitNum, zh, t)}`;
  }

  const subjectMatch = /^((?:j|h|u)_[a-z]+)$/i.exec(key);
  if (subjectMatch) {
    const meta = findStemAtlasSubject(subjectMatch[1].toLowerCase());
    if (meta) {
      const zh = detectZhLocale(t);
      return zh ? meta.nameZh : meta.nameEn;
    }
  }

  if (/^[a-z0-9_]+\.[a-z0-9_.-]+$/i.test(key)) {
    const tail = key.split(".").pop() || key;
    return humanizeSlug(tail);
  }
  return key;
}
