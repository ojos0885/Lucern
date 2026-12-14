/**
 * Shared practice display hygiene, inline choice option parsing, and client-side
 * assessment modality fallback helpers.
 */

export type AssessmentModality =
  | "stem_symbolic"
  | "verbal_reasoning"
  | "exam_mcq"
  | "concept_written";

const INTERNAL_DATASET_TOKEN_RE =
  /(?:\bgongkaonaoku(?:\.json)?\b|\bkaogong[-_]?shuati(?:\.json)?\b|\bnaoku[-_]?bank\b)/gi;

const QID_SUFFIX_RE =
  /(?:\s*[·•|｜\-–—]\s*|\s+)(?:qid|question_id|item_id)\s*[:：#]?\s*\d+\b/gi;

const SOURCE_FOOTER_RE = /(?:^|\n{1,2})\s*(?:来源|出处|source)\s*[:：]?\s*([^\n]+)\s*$/i;

const INTERNAL_SLUG_CATEGORY_RE = /^[A-Za-z0-9_.-]+$/;
const KNOWN_TECH_CATEGORIES = new Set([
  "python",
  "javascript",
  "typescript",
  "golang",
  "rust",
  "java",
  "c++",
  "sql",
  "sqlite",
  "linux",
  "git",
  "react",
  "pytorch",
  "numpy",
  "sympy",
  "cpa",
  "tcp",
  "http",
]);

/**
 * Strip internal dataset slugs (e.g., `GongkaoNaoku`, `kaogong-shuati`, `*.json`)
 * and engineering identifiers (`· qid 19526255`) from user-facing source strings.
 */
export function sanitizePracticeSourceLabel(raw?: string | null): string {
  const collapsed = String(raw ?? "")
    .replace(/\s+/g, " ")
    .trim();
  if (!collapsed) return "";
  const withoutQid = collapsed.replace(QID_SUFFIX_RE, "");
  const parts = withoutQid
    .split(/\s*[·•|｜]\s*/)
    .map((p) => p.trim())
    .filter(Boolean);
  const cleanParts: string[] = [];
  for (const part of parts) {
    const cleaned = part
      .replace(INTERNAL_DATASET_TOKEN_RE, "")
      .replace(/^[\s\-_·•:：]+|[\s\-_·•:：]+$/g, "");
    if (!cleaned) continue;
    if (/^[A-Za-z0-9_-]+\.(?:json|jsonl|csv|tsv|apkg)$/i.test(cleaned)) continue;
    cleanParts.push(cleaned);
  }
  return cleanParts.join(" · ");
}

/**
 * Separate a trailing `来源 ...` footer from explanation markdown and sanitize it so
 * internal dataset identifiers and `qid` values never leak to learners.
 */
export function sanitizePracticeExplanation(raw?: string | null): {
  body: string;
  sourceLabel: string;
} {
  const text = String(raw ?? "");
  const match = SOURCE_FOOTER_RE.exec(text);
  if (!match) {
    return { body: text, sourceLabel: "" };
  }
  const sourceLabel = sanitizePracticeSourceLabel(match[1]);
  const body = text.slice(0, match.index).trimEnd();
  return { body, sourceLabel };
}

/**
 * Hide internal import-file slug chips (`GongkaoNaoku`, `kaogong-shuati`, `*.json`)
 * while preserving genuine subject tags (e.g., `判断推理`, `高等数学`, `CPA`).
 */
export function filterDisplayCategories<T extends { id: number | string; name: string }>(
  categories?: T[] | null,
): T[] {
  if (!Array.isArray(categories) || categories.length === 0) return [];
  return categories.filter((tag) => {
    const name = String(tag?.name ?? "").trim();
    if (!name) return false;
    if (INTERNAL_DATASET_TOKEN_RE.test(name)) {
      INTERNAL_DATASET_TOKEN_RE.lastIndex = 0;
      return false;
    }
    INTERNAL_DATASET_TOKEN_RE.lastIndex = 0;
    if (/\.(?:json|jsonl|csv|tsv|apkg)$/i.test(name)) return false;
    if (INTERNAL_SLUG_CATEGORY_RE.test(name)) {
      const low = name.toLowerCase();
      if (KNOWN_TECH_CATEGORIES.has(low)) return true;
      const hasCamel = /[a-z][A-Z]/.test(name);
      const hasSlugSep = /[-_\d]/.test(name);
      if (hasCamel || hasSlugSep || name.length >= 9) return false;
    }
    return true;
  });
}

/**
 * Resolve a clean material/source title for display, preferring extracted exam source
 * over raw internal filenames like `GongkaoNaoku.json`.
 */
export function displayPracticeMaterialTitle(
  materialTitle?: string | null,
  explanation?: string | null,
  fallback = "",
): string {
  const cleanTitle = sanitizePracticeSourceLabel(materialTitle);
  if (cleanTitle) return cleanTitle;
  const { sourceLabel } = sanitizePracticeExplanation(explanation);
  if (sourceLabel) return sourceLabel;
  return sanitizePracticeSourceLabel(fallback);
}

const GEOM_LABEL_GUARD_RE =
  /(?:点|顶点|角|边|直线|线段|射线|向量|矩阵|集合|point|vertex|angle|line)\s*$/i;

/**
 * Defensive client-side parser splitting glued `A. ... B. ... C. ... D. ...` choices
 * out of a question stem (mirrors backend `split_inline_choice_options`).
 */
export function splitInlineChoiceOptions(
  question?: string | null,
  existingOptions?: Record<string, string> | null,
): { stem: string; options: Record<string, string> } {
  const text = String(question ?? "").trim();
  const normalizedExisting: Record<string, string> = {};
  if (existingOptions && typeof existingOptions === "object") {
    for (const [k, v] of Object.entries(existingOptions)) {
      const key = String(k || "")
        .trim()
        .toUpperCase();
      const val = String(v || "").trim();
      if (/^[A-F]$/.test(key) && val) {
        normalizedExisting[key] = val;
      }
    }
  }
  if (!text) return { stem: "", options: normalizedExisting };

  // 1. Multiline option lines at the end of the stem
  const lines = text.split(/\r?\n/);
  const optLineRe = /^\s*(?:[（(]\s*)?([A-E])(?:\s*[）)])?\s*[.．、:：]\s*(.+?)\s*$/;
  const parsedTail: Record<string, string> = {};
  let tailStartIdx: number | null = null;
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    const line = lines[i].trim();
    if (!line) continue;
    const m = optLineRe.exec(line);
    if (!m) break;
    const key = m[1].toUpperCase();
    if (key in parsedTail) break;
    parsedTail[key] = m[2].trim();
    tailStartIdx = i;
  }
  if (
    tailStartIdx !== null &&
    "A" in parsedTail &&
    "B" in parsedTail &&
    Object.keys(parsedTail).length >= 2
  ) {
    const ordered: Record<string, string> = {};
    for (const k of ["A", "B", "C", "D", "E"]) {
      if (parsedTail[k]) ordered[k] = parsedTail[k];
    }
    const stem = lines.slice(0, tailStartIdx).join("\n").trim();
    if (stem) {
      return {
        stem,
        options: Object.keys(normalizedExisting).length >= 2 ? normalizedExisting : ordered,
      };
    }
  }

  // 2. Inline single-paragraph options:
  //    - "(A) ... (B) ... (C) ... (D) ..." or "（A）... （B）..."
  //    - "stem ... A. ... B. ... C. ... D. ..." or "A.苹果；B.香蕉；C.橘子；D.西瓜"
  const inlinePatterns = [
    /(?:^|[\s\n:：？?！!。.)）])[（(]\s*A\s*[）)]\s*[.．、:：]?\s*([\s\S]+?)\s*[;；\s]\s*[（(]\s*B\s*[）)]\s*[.．、:：]?\s*([\s\S]+?)\s*[;；\s]\s*[（(]\s*C\s*[）)]\s*[.．、:：]?\s*([\s\S]+?)\s*[;；\s]\s*[（(]\s*D\s*[）)]\s*[.．、:：]?\s*([\s\S]+?)\s*$/,
    /(?:^|[\s\n:：？?！!。.)）])A\s*[.．、:：]\s*([\s\S]+?)(?:\s+|[;；]\s*)B\s*[.．、:：]\s*([\s\S]+?)(?:\s+|[;；]\s*)C\s*[.．、:：]\s*([\s\S]+?)(?:\s+|[;；]\s*)D\s*[.．、:：]\s*([\s\S]+?)\s*$/,
  ];
  for (const inlineRe of inlinePatterns) {
    const mInline = inlineRe.exec(text);
    if (!mInline) continue;
    const prefix = text.slice(0, mInline.index);
    const leading = mInline[0][0];
    const stem = /[:：？?！!。.)）]/.test(leading)
      ? (prefix + leading).trim()
      : prefix.trim();
    if (GEOM_LABEL_GUARD_RE.test(stem)) continue;
    const parsedInline: Record<string, string> = {
      A: mInline[1].replace(/\s+/g, " ").replace(/^[\s;；]+|[\s;；]+$/g, ""),
      B: mInline[2].replace(/\s+/g, " ").replace(/^[\s;；]+|[\s;；]+$/g, ""),
      C: mInline[3].replace(/\s+/g, " ").replace(/^[\s;；]+|[\s;；]+$/g, ""),
      D: mInline[4].replace(/\s+/g, " ").replace(/^[\s;；]+|[\s;；]+$/g, ""),
    };
    if (stem && parsedInline.A && parsedInline.B && parsedInline.C && parsedInline.D) {
      return {
        stem,
        options: Object.keys(normalizedExisting).length >= 2 ? normalizedExisting : parsedInline,
      };
    }
  }

  return { stem: text, options: normalizedExisting };
}

const VERBAL_RE =
  /(?:类比推理|对于\s*[（(]\s*[）)]\s*相当于|之于\s*[（(]\s*[）)]\s*相当于|相当于\s*[（(]\s*[）)]\s*对于|依次填入括号|逻辑关系上最|论证方式最|逻辑判断|言语理解|定义判断|最能(?:削弱|加强|质疑|支持|反驳|解释)|以下哪项如果为真|由此(?:可以|不能)推出|填入画横线|这段文字(?:意在|主要)|主旨概括|意图判断|根据上述定义)/i;

const EXAM_NON_STEM_RE =
  /(?:gongkaonaoku|kaogong[-_]?shuati|行测|申论|公务员录用考试|数量关系|资料分析|常识判断|政治理论|注册会计师|\bcpa\b|主教材-会计|会计分录|资产负债表|民法典|刑法|宪法|行政法)/i;

const STEM_SYMBOLIC_RE =
  /(?:\\(?:frac|int|sum|prod|lim|sqrt|sin|cos|tan|ln|log|partial|infty)|\$\$|\b(?:sin|cos|tan|ln|log|sqrt|lim)\s*\(|[a-zA-Z]\s*\^\s*[\d(-]|∫|∑|∂|导数|求导|微分|积分|极限|矩阵|行列式|特征值|解方程|概率分布|数学期望|方差|derivative|integral|eigenvalue|matrix|equation)/i;

export function filterChoiceOptionEntries(
  options?: Record<string, unknown> | null,
): Array<[string, string]> {
  if (!options || typeof options !== "object") return [];
  return Object.entries(options).filter(
    (pair): pair is [string, string] =>
      pair[0] !== "__lucern_image_occlusion__" &&
      pair[0] !== "__tarn_image_occlusion__" &&
      typeof pair[1] === "string",
  );
}

export function inferClientAssessmentModality(entry?: {
  question?: string;
  options?: Record<string, unknown> | null;
  question_type?: string;
  material_title?: string;
  section_title?: string;
  explanation?: string;
  categories?: Array<{ name: string }> | null;
} | null): AssessmentModality {
  if (!entry) return "exam_mcq";
  const cats = (entry.categories ?? []).map((c) => c.name).join(" ");
  const choiceEntries = filterChoiceOptionEntries(entry.options);
  const optText = choiceEntries.map(([, v]) => v).join(" ");
  const probe = `${entry.material_title ?? ""} ${entry.section_title ?? ""} ${cats} ${entry.question ?? ""} ${optText} ${(entry.explanation ?? "").slice(0, 300)}`;
  const hasChoices =
    choiceEntries.length >= 2 ||
    /choice|mcq/i.test(entry.question_type ?? "");
  if (VERBAL_RE.test(probe)) return "verbal_reasoning";
  if (hasChoices && EXAM_NON_STEM_RE.test(probe)) return "exam_mcq";
  if (!EXAM_NON_STEM_RE.test(probe) && STEM_SYMBOLIC_RE.test(probe)) return "stem_symbolic";
  return hasChoices ? "exam_mcq" : "concept_written";
}
