import { stripMathDelimitersToPlainText } from "./math-plain-text";

const DEFAULT_SESSION_TITLE = "New conversation";

export function isPlaceholderSessionTitle(
  title: string | null | undefined,
): boolean {
  const value = (title ?? "").trim();
  return value === "" || value === DEFAULT_SESSION_TITLE;
}

/**
 * Swap the backend sentinel (or empty title) for a localized sidebar label.
 * Flatten formula markup only for display. Editing uses the original title.
 */
export function displaySessionTitle(
  title: string | null | undefined,
  placeholderLabel: string,
): string {
  if (isPlaceholderSessionTitle(title)) return placeholderLabel;
  const label = plainMathLabel((title ?? "").trim());
  // Old local titles were sometimes cut mid-formula. Never rewrite their source.
  const clipped = /(?<!\\)(?:\${1,2}|\\[([])([^$\n]+?)(?:\.{3}|…)$/u.exec(label);
  if (clipped && /\\(?:lim|int|[dt]?frac|sum|sqrt|prod|sin|cos)(?![A-Za-z])|[_^]\{/.test(clipped[1])) {
    return label.slice(0, clipped.index) + formulaLabel(clipped[1]) + "…";
  }
  return label;
}

// Retain the meaning of bounds after removing TeX layout in a plain label.
function formulaLabel(body: string): string {
  const bounded = body
    .replace(/\be\^\{([^{}]+)\}/g, "exp($1)")
    .replace(/\\lim\s*_\{([^{}]+)\}/g, "lim($1) ")
    .replace(
      /\\int\s*_\s*(?:\{([^{}]+)\}|([a-zA-Z0-9]))\s*\^\s*(?:\{([^{}]+)\}|([a-zA-Z0-9]))/g,
      "∫[$1$2, $3$4] ",
    );
  return stripMathDelimitersToPlainText(bounded);
}

/** Use a compact preview inside buttons. Do not change the stored Markdown. */
export function plainMathLabel(text: string): string {
  return text.replace(
    /(?<!\\)(?:\$\$[^$\n]+\$\$|\$(?!\s)[^$\n]+?(?<![\s\\])\$(?!\d)|\\\([^\n]*?\\\)|\\\[[^\n]*?\\\])/g,
    (formula) => {
      // Only the escaped delimiters are special. Keep parentheses in f(x).
      const body = formula.startsWith("\\") ? formula.slice(2, -2) : formula;
      return formulaLabel(body) || formula;
    },
  );
}
