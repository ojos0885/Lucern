/**
 * Pure parser and LaTeX-safe sanitizer for Lucern v1.2.0 inline teaching microcards.
 *
 * Protocol: optional fenced blocks using ```lucern-card\n{...}\n``` embedded directly
 * in assistant markdown so cards persist naturally in SQLite session history and survive
 * reloads with zero extra schema or wire changes.
 */

export interface MisconceptionMicrocard {
  type: "misconception";
  title?: string;
  trap: string;
  truth: string;
  example?: string;
}

export interface StopThinkMicrocard {
  type: "stop_think";
  title?: string;
  prompt: string;
  hint?: string;
  reveal: string;
}

export interface QuickCheckOption {
  id: string;
  label: string;
  correct: boolean;
  feedback: string;
}

export interface QuickCheckMicrocard {
  type: "quick_check";
  title?: string;
  question: string;
  options: QuickCheckOption[];
}

export type TeachingMicrocard =
  | MisconceptionMicrocard
  | StopThinkMicrocard
  | QuickCheckMicrocard;

export type MicrocardContentSegment =
  | { kind: "markdown"; content: string; key: string }
  | { kind: "microcard"; card: TeachingMicrocard; key: string }
  | { kind: "microcard_loading"; key: string };

const CLOSED_CARD_FENCE_RE = /```lucern-card[ \t]*\r?\n([\s\S]*?)\r?\n?```/gi;
const OPEN_TAIL_CARD_FENCE_RE = /```lucern-card(?:[ \t]*\r?\n[\s\S]*)?$/i;

const LATEX_FBR_COMMANDS = new Set([
  "frac",
  "forall",
  "flat",
  "fbox",
  "frown",
  "beta",
  "begin",
  "binom",
  "bar",
  "big",
  "bigg",
  "bigl",
  "bigr",
  "Big",
  "Bigg",
  "bigcup",
  "bigcap",
  "bigoplus",
  "bigotimes",
  "bigvee",
  "bigwedge",
  "bigsqcup",
  "bigodot",
  "biguplus",
  "boxed",
  "bold",
  "boldsymbol",
  "bmatrix",
  "bot",
  "bullet",
  "bmod",
  "right",
  "rightarrow",
  "Rightarrow",
  "rightharpoonup",
  "rightharpoondown",
  "rightleftharpoons",
  "rho",
  "rangle",
  "rbrace",
  "rbrack",
  "rceil",
  "rfloor",
  "rvert",
  "rVert",
  "rm",
  "mathrm",
]);

const LATEX_NT_COMMANDS = new Set([
  "text",
  "textbf",
  "textit",
  "textrm",
  "texttt",
  "textsf",
  "textnormal",
  "textstyle",
  "therefore",
  "thickapprox",
  "thinspace",
  "times",
  "theta",
  "tau",
  "tan",
  "tanh",
  "tfrac",
  "tilde",
  "triangle",
  "top",
  "to",
  "neq",
  "nabla",
  "neg",
  "notin",
  "not",
  "nless",
  "ngtr",
  "nleq",
  "ngeq",
  "nrightarrow",
  "newline",
  "noindent",
  "normalsize",
  "nu",
  "ni",
  "natural",
]);

const MANGLED_CONTROL_LATEX_REPAIRS: ReadonlyArray<readonly [RegExp, string]> = [
  [/\x0c(rac|orall|lat|box|rown)\b/g, "\\f$1"],
  [
    /\x08(eta|egin|inom|ar|ig(?:g|l|r|cup|cap|oplus|otimes|vee|wedge|sqcup|odot|uplus)?|oxed|old(?:symbol)?|matrix|ot|ullet|mod)\b/g,
    "\\b$1",
  ],
  [
    /\r(ight(?:arrow|harpoonup|harpoondown|leftharpoons)?|ho|angle|brace|brack|ceil|floor|vert|Vert|m|athrm)\b/g,
    "\\r$1",
  ],
];

const MATH_SPAN_RE =
  /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:\\.|[^$\n])+?(?<!\s)\$)/g;

/**
 * Escape literal `%` inside TeX math spans so KaTeX never interprets `%` as a
 * comment that eats the rest of the formula (e.g. `$16.42%$` -> `$16.42\%$`).
 */
export function escapeLiteralPercentsInMath(text: string): string {
  if (!text || !text.includes("%")) return text;
  return text.replace(MATH_SPAN_RE, (span) =>
    span.replace(/(?<!\\)%/g, "\\%"),
  );
}

/**
 * Clean microcard string fields so KaTeX renders cleanly with zero bare `$`
 * or mangled JSON/LaTeX escape leaks.
 */
export function sanitizeMicrocardMathText(raw: string): string {
  let out = String(raw ?? "").trim();
  if (!out) return "";
  for (const [pattern, replacement] of MANGLED_CONTROL_LATEX_REPAIRS) {
    out = out.replace(pattern, replacement);
  }
  out = escapeLiteralPercentsInMath(out);
  return out;
}

function repairJsonLatexEscapes(raw: string): string {
  const validEscapes = new Set(['"', "\\", "/", "b", "f", "n", "r", "t", "u"]);
  let out = "";
  let inString = false;
  let mathDelim: "$" | "$$" | "\\(" | "\\[" | null = null;
  let i = 0;
  const n = raw.length;

  while (i < n) {
    const ch = raw[i];
    if (!inString) {
      if (ch === '"') {
        inString = true;
        mathDelim = null;
      }
      out += ch;
      i += 1;
      continue;
    }
    if (ch === '"') {
      inString = false;
      mathDelim = null;
      out += ch;
      i += 1;
      continue;
    }
    if (ch === "$") {
      if (raw[i + 1] === "$") {
        if (mathDelim === "$$") mathDelim = null;
        else if (mathDelim === null) mathDelim = "$$";
        out += "$$";
        i += 2;
        continue;
      }
      if (mathDelim === "$") mathDelim = null;
      else if (mathDelim === null) mathDelim = "$";
      out += "$";
      i += 1;
      continue;
    }
    if (ch === "\\" && i + 1 < n) {
      const next = raw[i + 1];
      if (next === "\\") {
        // Already-escaped backslash: preserve literal \\$ without toggling math mode
        if (i + 2 < n && raw[i + 2] === "$") {
          out += "\\\\$";
          i += 3;
          continue;
        }
        const bracket = i + 2 < n ? raw[i + 2] : "";
        if (bracket === "(" && mathDelim === null) mathDelim = "\\(";
        else if (bracket === ")" && mathDelim === "\\(") mathDelim = null;
        else if (bracket === "[" && mathDelim === null) mathDelim = "\\[";
        else if (bracket === "]" && mathDelim === "\\[") mathDelim = null;
        out += "\\\\";
        i += 2;
        continue;
      }
      if (next === "(" || next === ")" || next === "[" || next === "]") {
        if (next === "(" && mathDelim === null) mathDelim = "\\(";
        else if (next === ")" && mathDelim === "\\(") mathDelim = null;
        else if (next === "[" && mathDelim === null) mathDelim = "\\[";
        else if (next === "]" && mathDelim === "\\[") mathDelim = null;
        out += "\\\\" + next;
        i += 2;
        continue;
      }
      if (next === "u") {
        const hex = raw.slice(i + 2, i + 6);
        if (/^[0-9a-fA-F]{4}$/.test(hex)) {
          out += raw.slice(i, i + 6);
          i += 6;
          continue;
        }
        out += "\\\\u";
        i += 2;
        continue;
      }
      if (next === "b" || next === "f" || next === "n" || next === "r" || next === "t") {
        let j = i + 2;
        while (j < n && /[A-Za-z]/.test(raw[j])) j += 1;
        const cmd = raw.slice(i + 1, j);
        const isLatex =
          ((next === "b" || next === "f" || next === "r") && LATEX_FBR_COMMANDS.has(cmd)) ||
          (mathDelim !== null &&
            (next === "n" || next === "t") &&
            LATEX_NT_COMMANDS.has(cmd));
        if (isLatex) {
          out += "\\\\" + next;
          i += 2;
          continue;
        }
      }
      if (validEscapes.has(next)) {
        out += ch + next;
        i += 2;
        continue;
      }
      out += "\\\\" + next;
      i += 2;
      continue;
    }
    out += ch;
    i += 1;
  }

  return out.replace(/,(\s*[}\]])/g, "$1");
}

function parseRawCardObject(raw: string): Record<string, unknown> | null {
  const trimmed = raw.trim();
  if (!trimmed || !trimmed.startsWith("{")) return null;
  const repairedText = repairJsonLatexEscapes(trimmed);
  try {
    const parsed = JSON.parse(repairedText);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
  } catch {
    try {
      const parsed = JSON.parse(trimmed);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return null;
    }
  }
  return null;
}

function readCleanString(obj: Record<string, unknown>, ...keys: string[]): string {
  for (const key of keys) {
    const value = obj[key];
    if (typeof value === "string" && value.trim()) {
      return sanitizeMicrocardMathText(value);
    }
  }
  return "";
}

export function normalizeTeachingMicrocard(raw: unknown): TeachingMicrocard | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const obj = raw as Record<string, unknown>;
  const rawType = String(obj.type ?? "").trim().toLowerCase();
  const type =
    rawType === "common_misconception"
      ? "misconception"
      : rawType === "stop_and_think"
        ? "stop_think"
        : rawType;
  const title = readCleanString(obj, "title");

  if (type === "misconception") {
    const trap = readCleanString(obj, "trap", "misconception", "myth");
    const truth = readCleanString(obj, "truth", "correction", "fact");
    if (!trap || !truth) return null;
    const example = readCleanString(obj, "example", "counterexample");
    return {
      type: "misconception",
      ...(title ? { title } : {}),
      trap,
      truth,
      ...(example ? { example } : {}),
    };
  }

  if (type === "stop_think") {
    const prompt = readCleanString(obj, "prompt", "question");
    const reveal = readCleanString(obj, "reveal", "answer", "explanation");
    if (!prompt || !reveal) return null;
    const hint = readCleanString(obj, "hint");
    return {
      type: "stop_think",
      ...(title ? { title } : {}),
      prompt,
      ...(hint ? { hint } : {}),
      reveal,
    };
  }

  if (type === "quick_check") {
    const question = readCleanString(obj, "question", "prompt");
    const rawOptions = Array.isArray(obj.options) ? obj.options : [];
    const fallbackCorrectId = String(obj.correct_id ?? obj.answer_id ?? "")
      .trim()
      .toUpperCase();
    if (!question || rawOptions.length < 2) return null;
    const options: QuickCheckOption[] = [];
    const seenIds = new Set<string>();
    for (let i = 0; i < Math.min(4, rawOptions.length); i += 1) {
      const entry = rawOptions[i];
      if (!entry || typeof entry !== "object" || Array.isArray(entry)) continue;
      const opt = entry as Record<string, unknown>;
      const label = readCleanString(opt, "label", "text");
      if (!label) continue;
      const rawId = typeof opt.id === "string" ? opt.id.trim().slice(0, 8) : "";
      let id = rawId && !seenIds.has(rawId.toUpperCase()) ? rawId : "";
      if (!id) {
        for (let k = options.length; k < 8; k += 1) {
          const candidateId = String.fromCharCode(65 + k);
          if (!seenIds.has(candidateId)) {
            id = candidateId;
            break;
          }
        }
      }
      seenIds.add(id.toUpperCase());
      options.push({
        id,
        label,
        correct:
          Boolean(opt.correct) ||
          (Boolean(fallbackCorrectId) && id.toUpperCase() === fallbackCorrectId),
        feedback: readCleanString(opt, "feedback", "explanation", "rationale"),
      });
    }
    if (options.length < 2 || !options.some((opt) => opt.correct)) return null;
    return {
      type: "quick_check",
      ...(title ? { title } : {}),
      question,
      options,
    };
  }

  return null;
}

function degradeInvalidCardToMarkdown(rawBody: string): string {
  const parsed = parseRawCardObject(rawBody);
  if (!parsed) return "";
  const lines: string[] = [];
  for (const key of ["title", "trap", "truth", "prompt", "question", "reveal", "example"]) {
    const val = parsed[key];
    if (typeof val === "string" && val.trim()) {
      lines.push(sanitizeMicrocardMathText(val));
    }
  }
  return lines.join("\n\n");
}

/**
 * Split assistant markdown into ordered markdown + interactive microcard segments.
 * Fast-paths when the input does not mention `lucern-card`.
 */
export function parseTeachingMicrocards(
  markdown: string,
  options: { isStreaming?: boolean } = {},
): MicrocardContentSegment[] {
  const source = String(markdown ?? "");
  if (!source) return [];
  if (!/```lucern-card/i.test(source)) {
    return [{ kind: "markdown", content: source, key: "md-0" }];
  }

  const segments: MicrocardContentSegment[] = [];
  let cursor = 0;
  let seq = 0;
  CLOSED_CARD_FENCE_RE.lastIndex = 0;
  let match: RegExpExecArray | null;

  const pushMarkdown = (chunk: string) => {
    if (!chunk.trim()) return;
    const prev = segments[segments.length - 1];
    if (prev && prev.kind === "markdown") {
      prev.content = `${prev.content}\n\n${chunk.trim()}`;
      return;
    }
    segments.push({ kind: "markdown", content: chunk, key: `md-${seq++}` });
  };

  while ((match = CLOSED_CARD_FENCE_RE.exec(source)) !== null) {
    if (match.index > cursor) {
      pushMarkdown(source.slice(cursor, match.index));
    }
    const rawJson = match[1] ?? "";
    const parsed = parseRawCardObject(rawJson);
    const card = parsed ? normalizeTeachingMicrocard(parsed) : null;
    if (card) {
      segments.push({ kind: "microcard", card, key: `mc-${seq++}` });
    } else {
      const degraded = degradeInvalidCardToMarkdown(rawJson);
      if (degraded) pushMarkdown(degraded);
    }
    cursor = match.index + match[0].length;
  }

  const tail = source.slice(cursor);
  if (tail) {
    const openTailMatch = OPEN_TAIL_CARD_FENCE_RE.exec(tail);
    if (openTailMatch) {
      const beforeOpen = tail.slice(0, openTailMatch.index);
      if (beforeOpen.trim()) pushMarkdown(beforeOpen);
      if (options.isStreaming) {
        segments.push({ kind: "microcard_loading", key: `mc-load-${seq++}` });
      } else {
        // Completed message with an unclosed ```lucern-card fence (e.g. token truncation):
        // rescue a complete JSON payload or degrade cleanly instead of leaking raw JSON.
        const rawBody = openTailMatch[0].replace(/^```lucern-card[ \t]*\r?\n?/i, "");
        const parsed = parseRawCardObject(rawBody);
        const rescued = parsed ? normalizeTeachingMicrocard(parsed) : null;
        if (rescued) {
          segments.push({ kind: "microcard", card: rescued, key: `mc-${seq++}` });
        } else {
          const degraded = degradeInvalidCardToMarkdown(rawBody);
          if (degraded) pushMarkdown(degraded);
        }
      }
    } else {
      pushMarkdown(tail);
    }
  }

  return segments;
}
