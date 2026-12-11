import i18n, { type Resource } from "i18next";
import { initReactI18next } from "react-i18next";

import { normalizeLanguage, type AppLanguage } from "./languages";

export { APP_LANGUAGES, isAppLanguage, normalizeLanguage } from "./languages";
export type { AppLanguage } from "./languages";

let _initialized = false;

export function initI18n(language?: unknown) {
  if (_initialized) {
    if (language !== undefined) {
      const next = normalizeLanguage(language);
      if (i18n.language !== next) {
        void i18n.changeLanguage(next);
      }
    }
    return i18n;
  }

  // R72-1.3: Keep the root app shell lean by loading even the English
  // catalog asynchronously on demand via `ensureLanguage("en")`.
  const resources: Resource = {};

  i18n.use(initReactI18next).init({
    resources,
    lng: normalizeLanguage(language),
    fallbackLng: "en",
    // Use a single default namespace to keep lookups simple.
    // We intentionally keep keySeparator disabled so keys like "Generating..." remain valid.
    // nsSeparator too: keys like "Query:" or "http://localhost:8080" would otherwise split as ns:key.
    defaultNS: "app",
    ns: ["app"],
    keySeparator: false,
    nsSeparator: false,
    interpolation: {
      escapeValue: false,
    },
    returnEmptyString: false,
    returnNull: false,
  });

  _initialized = true;
  return i18n;
}

export async function ensureLanguage(language: AppLanguage) {
  if (i18n.hasResourceBundle(language, "app")) return;

  if (language === "en") {
    const enApp = (await import("@/locales/en/app.json")).default;
    i18n.addResourceBundle("en", "app", enApp, true, true);
  }

  if (language === "zh") {
    const zhApp = (await import("@/locales/zh/app.json")).default;
    i18n.addResourceBundle("zh", "app", zhApp, true, true);
  }
}
