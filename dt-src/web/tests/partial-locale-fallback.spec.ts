import { expect, it } from "vitest";

import { ensureLanguage, initI18n } from "@/i18n/init";

it("loads English and Simplified Chinese bundles cleanly", async () => {
  const i18n = initI18n("en");
  await ensureLanguage("en");
  await ensureLanguage("zh");

  await i18n.changeLanguage("en");
  expect(i18n.t("common.save")).toBe("Save");

  await i18n.changeLanguage("zh");
  expect(i18n.t("common.save")).toBe("保存");
});

it("falls back to English for retired locales and missing partial keys", async () => {
  const i18n = initI18n("fr");
  await ensureLanguage("en");
  expect(i18n.language).toBe("en");
  expect(i18n.t("common.save")).toBe("Save");

  i18n.addResourceBundle(
    "partial",
    "app",
    { "common.cancel": "Custom Cancel" },
    true,
    true,
  );
  await i18n.changeLanguage("partial");

  expect(i18n.t("common.cancel")).toBe("Custom Cancel");
  expect(i18n.t("common.save")).toBe("Save");

  i18n.removeResourceBundle("partial", "app");
});
