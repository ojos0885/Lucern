export interface MathBlankOption {
  value: string;
  /** Optional display label; falls back to `latex` or `value`. */
  label?: string;
  /** Optional LaTeX expression rendered inline via KaTeX. */
  latex?: string;
}

export interface MathBlankSlot {
  id: string;
  /** Accessible label for screen readers (e.g. "Row 1, Column 2"). */
  ariaLabel?: string;
  placeholder?: string;
  /** Optional dropdown choices; empty/missing degrades cleanly to a text input. */
  options?: readonly MathBlankOption[];
  /** Optional expected value for local deterministic verification. */
  expected?: string;
}

/**
 * Filter malformed or empty option items emitted by weaker models so the UI
 * never crashes or presents broken blank rows.
 */
export function sanitizeBlankOptions(options: unknown): MathBlankOption[] {
  if (!Array.isArray(options)) return [];
  const cleaned: MathBlankOption[] = [];
  const seen = new Set<string>();
  for (const raw of options) {
    if (!raw || typeof raw !== "object") continue;
    const item = raw as Partial<MathBlankOption>;
    const value = typeof item.value === "string" ? item.value.trim() : "";
    if (!value || seen.has(value)) continue;
    seen.add(value);
    cleaned.push({
      value,
      ...(typeof item.label === "string" && item.label.trim()
        ? { label: item.label.trim() }
        : {}),
      ...(typeof item.latex === "string" && item.latex.trim()
        ? { latex: item.latex.trim() }
        : {}),
    });
  }
  return cleaned;
}

export type FormulaSegment =
  | { type: "math"; latex: string }
  | { type: "text"; text: string }
  | { type: "blank"; slot: MathBlankSlot };

export interface FormulaBlankScaffoldSpec {
  kind: "formula";
  id?: string;
  prompt?: string;
  segments: readonly FormulaSegment[];
}

export type MatrixCell =
  | { type: "fixed"; latex: string }
  | { type: "blank"; slot: MathBlankSlot };

export interface MatrixBlankScaffoldSpec {
  kind: "matrix";
  id?: string;
  prompt?: string;
  bracket?: "pmatrix" | "bmatrix" | "vmatrix";
  prefixLatex?: string;
  suffixLatex?: string;
  rows: readonly (readonly MatrixCell[])[];
}

export type EmbeddedMathBlankSpec =
  | FormulaBlankScaffoldSpec
  | MatrixBlankScaffoldSpec;

export type BlankCellStatus = "idle" | "correct" | "incorrect";

/**
 * Collect every blank slot in reading order (left-to-right, row-major for matrices).
 * Tolerates incomplete or malformed weak-model payloads without throwing.
 */
export function collectBlankSlots(
  spec: EmbeddedMathBlankSpec | null | undefined,
): MathBlankSlot[] {
  if (!spec || typeof spec !== "object") return [];
  if (spec.kind === "formula") {
    if (!Array.isArray(spec.segments)) return [];
    const slots: MathBlankSlot[] = [];
    for (const seg of spec.segments) {
      if (seg && seg.type === "blank" && seg.slot && typeof seg.slot.id === "string" && seg.slot.id.trim()) {
        slots.push(seg.slot);
      }
    }
    return slots;
  }
  if (spec.kind === "matrix") {
    if (!Array.isArray(spec.rows)) return [];
    const slots: MathBlankSlot[] = [];
    for (const row of spec.rows) {
      if (!Array.isArray(row)) continue;
      for (const cell of row) {
        if (cell && cell.type === "blank" && cell.slot && typeof cell.slot.id === "string" && cell.slot.id.trim()) {
          slots.push(cell.slot);
        }
      }
    }
    return slots;
  }
  return [];
}

const KNOWN_MATH_WORDS = new Set([
  "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
  "sinh", "cosh", "tanh", "log", "ln", "exp", "det", "dim", "ker", "tr",
  "rank", "nullity", "diag", "min", "max", "sup", "inf", "lim", "gcd",
  "lcm", "mod", "deg", "arg", "re", "im", "sgn", "span", "proj", "var",
  "cov", "dx", "dy", "dz", "dt", "du", "dv", "dr", "df",
]);

function stripLatexSyntaxForProseCheck(text: string): string {
  let cleaned = text;
  // Strip \begin{env} / \end{env} environment markers.
  cleaned = cleaned.replace(/\\(?:begin|end)\s*\{[^{}]*\}/g, " ");
  // Iteratively strip LaTeX commands and their immediate braced arguments (e.g. \frac{ab}{cd}, \ce{H2O}, \mathbf{Ax}, \mathrm{SO}).
  for (let pass = 0; pass < 3; pass += 1) {
    const next = cleaned
      .replace(/\\[A-Za-z]+(?:\s*\{[^{}]*\})+/g, " ")
      .replace(/[_^]\s*\{[^{}]*\}/g, " ");
    if (next === cleaned) break;
    cleaned = next;
  }
  // Strip remaining bare LaTeX commands (\lambda, \to, \det, etc.).
  cleaned = cleaned.replace(/\\[A-Za-z]+/g, " ");
  return cleaned;
}

function hasNaturalEnglishProse(text: string): boolean {
  const withoutLatex = stripLatexSyntaxForProseCheck(text);
  const words = withoutLatex.match(/[A-Za-z]{2,}/g);
  if (!words || words.length === 0) return false;
  return words.some((word) => !KNOWN_MATH_WORDS.has(word.toLowerCase()));
}

function hasRawLatexOrBracedScript(text: string): boolean {
  return /\\[A-Za-z]+|[_^]\s*\{[^{}]+\}/.test(text);
}

function appendPlainChunkSegments(raw: string, segments: FormulaSegment[]): void {
  const chunk = raw.trim();
  if (!chunk) return;

  // 1) Natural-language prefix terminated by colon + trailing math (e.g. "选择矩阵特征值：\det(A)=" or "Fill eigenvalues: x +")
  const colonSplit = chunk.match(/^([^\\$^_=]+[:：])\s*(.+)$/);
  if (colonSplit) {
    const prefix = colonSplit[1].trim();
    const rest = colonSplit[2].trim();
    if (/[\u4e00-\u9fff]/.test(prefix) || hasNaturalEnglishProse(prefix)) {
      if (prefix) segments.push({ type: "text", text: prefix });
      appendPlainChunkSegments(rest, segments);
      return;
    }
  }

  // 2) CJK prose optionally followed by a math opener or expression (e.g. "解得特征值 (")
  if (/[\u4e00-\u9fff]/.test(chunk)) {
    const cjkLeadMath = chunk.match(
      /^(.*[\u4e00-\u9fff][\u4e00-\u9fff\s，。、；：！？（）]*?)\s*(\\[A-Za-z].*|[(\[{]+(?:[^(\[{]*)$|[A-Za-z0-9][A-Za-z0-9\s^_=+\-*/<>()[\]{}|\\]*[=^_+\-*/<>\\][A-Za-z0-9\s^_=+\-*/<>()[\]{}|\\]*)$/,
    );
    if (cjkLeadMath) {
      const prosePart = cjkLeadMath[1].trim();
      const mathPart = cjkLeadMath[2].trim();
      if (prosePart) segments.push({ type: "text", text: prosePart });
      if (mathPart && !/[\u4e00-\u9fff]/.test(mathPart)) {
        appendPlainChunkSegments(mathPart, segments);
        return;
      }
    }
    segments.push({ type: "text", text: chunk });
    return;
  }

  // 3) English prose leading into a LaTeX command (e.g. "Compute \det(A - \lambda I) = (" or "Find \frac{ab}{cd} +")
  const enLeadLatex = chunk.match(/^([A-Za-z][A-Za-z\s,'"-]*?[A-Za-z:,])\s+(\\[A-Za-z].*)$/);
  if (enLeadLatex && hasNaturalEnglishProse(enLeadLatex[1])) {
    segments.push({ type: "text", text: enLeadLatex[1].trim() });
    appendPlainChunkSegments(enLeadLatex[2], segments);
    return;
  }

  // 4) English prose leading into a symbolic math expression with script/operator syntax (e.g. "Compute A^T A =" or "Find F_{net} =")
  const enLeadSymbolic = chunk.match(
    /^([A-Za-z][A-Za-z\s,'"-]*?[A-Za-z:,])\s+([A-Za-z0-9(\[{][A-Za-z0-9\s^_=+\-*/<>()[\]{}|\\]*[\^_][A-Za-z0-9\s^_=+\-*/<>()[\]{}|\\]*)$/,
  );
  if (
    enLeadSymbolic &&
    hasNaturalEnglishProse(enLeadSymbolic[1]) &&
    !hasNaturalEnglishProse(enLeadSymbolic[2])
  ) {
    segments.push({ type: "text", text: enLeadSymbolic[1].trim() });
    appendPlainChunkSegments(enLeadSymbolic[2], segments);
    return;
  }

  // 5) English prose immediately followed by an opening math bracket (e.g. "Find eigenvalues (")
  const enLeadBracket = chunk.match(/^([A-Za-z][A-Za-z\s,'"-]*?[A-Za-z])\s+([(\[{]+)$/);
  if (enLeadBracket && hasNaturalEnglishProse(enLeadBracket[1])) {
    segments.push({ type: "text", text: enLeadBracket[1].trim() });
    segments.push({ type: "math", latex: enLeadBracket[2].trim() });
    return;
  }

  // 6) Preserve regular English prose as `{ type: "text" }` instead of forcing it into KaTeX math italics,
  //    while NEVER dumping raw LaTeX commands (\frac, \ce, \mathbf, \begin) or braced scripts (F_{net}) into text.
  if (hasNaturalEnglishProse(chunk) && !hasRawLatexOrBracedScript(chunk)) {
    segments.push({ type: "text", text: chunk });
    return;
  }

  segments.push({ type: "math", latex: chunk });
}

interface TopLevelRegion {
  kind: "plain" | "math";
  content: string;
}

/**
 * Split a raw template into balanced explicit math spans (`$$...$$`, `$...$`,
 * `\(...\)`, `\[...\]`) vs outside regions BEFORE substituting `{{slotId}}`,
 * so blanks enclosed inside math delimiters (e.g. `$D = {{b1}} + {{b2}}$`)
 * never leave stray literal `$` signs behind.
 */
function splitTopLevelMathRegions(input: string): TopLevelRegion[] {
  const regions: TopLevelRegion[] = [];
  const len = input.length;
  let plainStart = 0;
  let i = 0;

  const flushPlain = (endIdx: number) => {
    if (endIdx > plainStart) {
      regions.push({ kind: "plain", content: input.slice(plainStart, endIdx) });
    }
  };

  while (i < len) {
    // Skip escaped delimiters like \$ or \\
    if (input[i] === "\\" && i + 1 < len) {
      const next = input[i + 1];
      if (next === "(" || next === "[") {
        const closeToken = next === "(" ? "\\)" : "\\]";
        const closeIdx = input.indexOf(closeToken, i + 2);
        if (closeIdx !== -1) {
          flushPlain(i);
          regions.push({ kind: "math", content: input.slice(i + 2, closeIdx) });
          i = closeIdx + 2;
          plainStart = i;
          continue;
        }
      }
      i += 2;
      continue;
    }

    if (input[i] === "$") {
      const isDouble = i + 1 < len && input[i + 1] === "$";
      const delim = isDouble ? "$$" : "$";
      let searchFrom = i + delim.length;
      let closeIdx = -1;
      while (searchFrom < len) {
        const idx = input.indexOf(delim, searchFrom);
        if (idx === -1) break;
        // Ensure closing delimiter is not escaped by an odd run of backslashes.
        let bs = 0;
        for (let k = idx - 1; k >= i + delim.length && input[k] === "\\"; k -= 1) {
          bs += 1;
        }
        if (bs % 2 === 1) {
          searchFrom = idx + 1;
          continue;
        }
        // Single `$` inline math should not cross newlines.
        if (!isDouble && input.slice(i + 1, idx).includes("\n")) {
          break;
        }
        closeIdx = idx;
        break;
      }
      if (closeIdx !== -1 && closeIdx > i + delim.length) {
        flushPlain(i);
        regions.push({
          kind: "math",
          content: input.slice(i + delim.length, closeIdx),
        });
        i = closeIdx + delim.length;
        plainStart = i;
        continue;
      }
      i += delim.length;
      continue;
    }

    i += 1;
  }

  flushPlain(len);
  return regions;
}

function appendRegionWithBlanks(
  region: TopLevelRegion,
  safeMap: Readonly<Record<string, Omit<MathBlankSlot, "id"> | MathBlankSlot>>,
  segments: FormulaSegment[],
): void {
  const tokenRe = /\{\{\s*([\w-]+)\s*\}\}/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;

  const pushChunk = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) return;
    if (region.kind === "math") {
      segments.push({ type: "math", latex: trimmed });
    } else {
      appendPlainChunkSegments(trimmed, segments);
    }
  };

  while ((match = tokenRe.exec(region.content)) !== null) {
    const before = region.content.slice(lastIdx, match.index);
    if (before.trim()) {
      pushChunk(before);
    }
    const slotId = match[1].trim();
    const slotDef = safeMap[slotId];
    if (slotDef) {
      segments.push({
        type: "blank",
        slot: {
          ...slotDef,
          id: slotId,
          options: sanitizeBlankOptions(slotDef.options),
        },
      });
    } else {
      segments.push({ type: "text", text: match[0] });
    }
    lastIdx = match.index + match[0].length;
  }
  const tail = region.content.slice(lastIdx);
  if (tail.trim()) {
    pushChunk(tail);
  }
}

/**
 * Parse a compact math template like `"D = {{b1}} + {{b2}}"` into a FormulaBlankScaffoldSpec.
 * Preserves regular English/CJK prose segments as `{ type: "text" }` while routing mathematical
 * expressions (including blanks wrapped inside `$...$` / `$$...$$` / `\(...\)` / `\[...\]`
 * and LaTeX commands/chemistry like `\frac{ab}{cd}`, `\ce{H2O}`, `\mathbf{Ax}`) cleanly to
 * `{ type: "math" }`, and tolerates whitespace-padded `{{ slotId }}` tags.
 */
export function parseFormulaBlankTemplate(
  template: string,
  slotsById: Readonly<Record<string, Omit<MathBlankSlot, "id"> | MathBlankSlot>>,
  options?: { id?: string; prompt?: string },
): FormulaBlankScaffoldSpec {
  const safeTemplate = typeof template === "string" ? template : "";
  const safeMap = slotsById && typeof slotsById === "object" ? slotsById : {};
  const segments: FormulaSegment[] = [];
  const regions = splitTopLevelMathRegions(safeTemplate);
  for (const region of regions) {
    appendRegionWithBlanks(region, safeMap, segments);
  }
  return {
    kind: "formula",
    id: options?.id,
    prompt: options?.prompt,
    segments,
  };
}

/**
 * Serialize filled blank values into a deterministic canonical answer string
 * suitable for single-field step submission endpoints or LaTeX preview.
 */
export function serializeBlankScaffoldAnswer(
  spec: EmbeddedMathBlankSpec | null | undefined,
  values: Readonly<Record<string, string>>,
): string {
  const safeValues = values && typeof values === "object" ? values : {};
  if (!spec || typeof spec !== "object") {
    return (safeValues.answer ?? Object.values(safeValues)[0] ?? "").trim();
  }
  if (spec.kind === "formula") {
    if (!Array.isArray(spec.segments) || spec.segments.length === 0) {
      return (safeValues.answer ?? Object.values(safeValues)[0] ?? "").trim();
    }
    return spec.segments
      .map((seg) => {
        if (!seg || typeof seg !== "object") return "";
        if (seg.type === "math") return typeof seg.latex === "string" ? seg.latex : "";
        if (seg.type === "text") return typeof seg.text === "string" ? seg.text : "";
        if (seg.type === "blank" && seg.slot?.id) {
          return (safeValues[seg.slot.id] ?? "").trim();
        }
        return "";
      })
      .join(" ")
      .replace(/\s+/g, " ")
      .trim();
  }
  if (spec.kind === "matrix") {
    if (!Array.isArray(spec.rows) || spec.rows.length === 0) {
      return (safeValues.answer ?? Object.values(safeValues)[0] ?? "").trim();
    }
    const env = spec.bracket ?? "bmatrix";
    const body = spec.rows
      .filter((row): row is readonly MatrixCell[] => Array.isArray(row) && row.length > 0)
      .map((row) =>
        row
          .map((cell) => {
            if (!cell || typeof cell !== "object") return "?";
            if (cell.type === "fixed") return typeof cell.latex === "string" ? cell.latex : "";
            return cell.slot?.id ? (safeValues[cell.slot.id] ?? "").trim() || "?" : "?";
          })
          .join(" & "),
      )
      .join(" \\\\ ");
    if (!body) {
      return (safeValues.answer ?? Object.values(safeValues)[0] ?? "").trim();
    }
    const matrix = `\\begin{${env}}${body}\\end{${env}}`;
    const parts = [spec.prefixLatex?.trim(), matrix, spec.suffixLatex?.trim()].filter(
      Boolean,
    );
    return parts.join(" ");
  }
  return (safeValues.answer ?? Object.values(safeValues)[0] ?? "").trim();
}

/**
 * Local <1ms deterministic evaluation for blanks that carry an `expected` answer.
 */
export function evaluateBlankScaffoldLocally(
  spec: EmbeddedMathBlankSpec | null | undefined,
  values: Readonly<Record<string, string>>,
): {
  canEvaluate: boolean;
  allCorrect: boolean;
  correctCount: number;
  totalBlanks: number;
  statuses: Record<string, BlankCellStatus>;
} {
  const slots = collectBlankSlots(spec);
  const safeValues = values && typeof values === "object" ? values : {};
  const statuses: Record<string, BlankCellStatus> = {};
  if (slots.length === 0 || slots.some((slot) => slot.expected === undefined)) {
    for (const slot of slots) statuses[slot.id] = "idle";
    return {
      canEvaluate: false,
      allCorrect: false,
      correctCount: 0,
      totalBlanks: slots.length,
      statuses,
    };
  }
  let correctCount = 0;
  for (const slot of slots) {
    const actual = (safeValues[slot.id] ?? "").trim();
    const expected = (slot.expected ?? "").trim();
    const ok = actual.length > 0 && actual === expected;
    statuses[slot.id] = ok ? "correct" : "incorrect";
    if (ok) correctCount += 1;
  }
  return {
    canEvaluate: true,
    allCorrect: correctCount === slots.length,
    correctCount,
    totalBlanks: slots.length,
    statuses,
  };
}

/**
 * Detect whether a step prompt encodes embedded blanks using `{{slotId}}`
 * alongside a JSON-compatible option dictionary in `options`.
 * Tolerates partial weak-model outputs where some slots lack choices (those
 * slots smoothly degrade to inline text inputs while valid slots stay dropdowns).
 */
export function detectEmbeddedScaffoldFromStep(
  step: {
    prompt_zh: string;
    prompt_en?: string;
    options?: string[] | Record<string, string>;
  },
  language: "zh" | "en" = "zh",
): EmbeddedMathBlankSpec | null {
  const prompt =
    language === "en"
      ? step.prompt_en || step.prompt_zh || ""
      : step.prompt_zh || step.prompt_en || "";
  if (!/\{\{\s*[\w-]+\s*\}\}/.test(prompt)) return null;
  if (!step.options || Array.isArray(step.options)) return null;
  const entries = Object.entries(step.options);
  if (entries.length === 0) return null;

  const slotsById: Record<string, Omit<MathBlankSlot, "id">> = {};
  const tokenRe = /\{\{\s*([\w-]+)\s*\}\}/g;
  const ids = new Set<string>();
  let m: RegExpExecArray | null;
  while ((m = tokenRe.exec(prompt)) !== null) {
    ids.add(m[1]);
  }
  if (ids.size < 2) return null;

  let slotsWithDropdownCount = 0;
  for (const slotId of ids) {
    const raw = step.options[slotId];
    const choices =
      typeof raw === "string"
        ? raw
            .split("|")
            .map((item) => item.trim())
            .filter(Boolean)
        : [];
    if (choices.length >= 2) {
      slotsWithDropdownCount += 1;
      slotsById[slotId] = {
        options: choices.map((value) => ({
          value,
          latex: value,
        })),
      };
    } else {
      // Weak-model degradation: missing or single-option slot degrades into an inline input.
      slotsById[slotId] = { options: [] };
    }
  }

  if (slotsWithDropdownCount === 0) return null;

  return parseFormulaBlankTemplate(prompt, slotsById);
}
