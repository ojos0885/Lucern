/** UI locales supported by TARN (strictly converged to English & Simplified Chinese). */
export const APP_LANGUAGES = [
  { code: "en", labelKey: "language.english" },
  { code: "zh", labelKey: "language.chinese" },
] as const;

export type AppLanguage = (typeof APP_LANGUAGES)[number]["code"];

const SUPPORTED_CODES: ReadonlySet<string> = new Set(
  APP_LANGUAGES.map(({ code }) => code),
);

export function isAppLanguage(value: unknown): value is AppLanguage {
  return typeof value === "string" && SUPPORTED_CODES.has(value);
}

export function normalizeLanguage(value: unknown): AppLanguage {
  if (typeof value !== "string") return "en";
  const code = value.trim().toLowerCase().replaceAll("_", "-");
  const base = code.split("-", 1)[0];
  if (
    base === "zh" ||
    base === "cn" ||
    code === "chinese" ||
    code === "simplified chinese" ||
    code === "traditional chinese"
  ) {
    return "zh";
  }
  return "en";
}

/** Supported model output languages (converged to English & Simplified Chinese). */
export type ResponseLanguage = "en" | "zh";
