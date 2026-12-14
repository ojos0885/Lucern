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

/**
 * Parse a compact math template like `"D = {{b1}} + {{b2}}"` into a FormulaBlankScaffoldSpec.
 */
export function parseFormulaBlankTemplate(
  template: string,
  slotsById: Readonly<Record<string, Omit<MathBlankSlot, "id"> | MathBlankSlot>>,
  options?: { id?: string; prompt?: string },
): FormulaBlankScaffoldSpec {
  const safeTemplate = typeof template === "string" ? template : "";
  const safeMap = slotsById && typeof slotsById === "object" ? slotsById : {};
  const segments: FormulaSegment[] = [];
  const tokenRe = /\{\{\s*([\w-]+)\s*\}\}/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(safeTemplate)) !== null) {
    const before = safeTemplate.slice(lastIdx, match.index).trim();
    if (before) {
      segments.push({ type: "math", latex: before });
    }
    const slotId = match[1];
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
  const tail = safeTemplate.slice(lastIdx).trim();
  if (tail) {
    segments.push({ type: "math", latex: tail });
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
