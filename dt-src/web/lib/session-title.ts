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
  return plainMathLabel((title ?? "").trim());
}

/** Use a compact preview inside buttons. Do not change the stored Markdown. */
export function plainMathLabel(text: string): string {
  return text.replace(
    /(?<!\\)(?:\$\$[^$\n]+\$\$|\$(?!\s)[^$\n]+?(?<![\s\\])\$(?!\d)|\\\([^\n]*?\\\)|\\\[[^\n]*?\\\])/g,
    (formula) => {
      // Only the escaped delimiters are special. Keep parentheses in f(x).
      const body = formula.startsWith("\\") ? formula.slice(2, -2) : formula;
      return stripMathDelimitersToPlainText(body) || formula;
    },
  );
}
