import test from "node:test";
import assert from "node:assert/strict";

import { resolveResponseLanguage } from "../context/app-shell-storage";
import { APP_LANGUAGES, isAppLanguage, normalizeLanguage } from "../i18n/languages";
import { formatDate, formatTime, getLocale } from "../lib/datetime";

test("the locale registry supports strictly English and Simplified Chinese", () => {
  assert.deepEqual(APP_LANGUAGES.map((l) => l.code), ["en", "zh"]);
  for (const { code } of APP_LANGUAGES) assert.equal(isAppLanguage(code), true);
  assert.equal(isAppLanguage("xx"), false);
  assert.equal(isAppLanguage("fr"), false);
  assert.equal(normalizeLanguage("zh-CN"), "zh");
  assert.equal(normalizeLanguage("zh_TW"), "zh");
  assert.equal(normalizeLanguage("Chinese"), "zh");
  assert.equal(normalizeLanguage("en-US"), "en");
  // Retired or unknown locales fall back safely to English.
  for (const raw of ["fr-FR", "de-DE", "uk-UA", "pl-PL", "pt-BR", "vi-VN", "ja-JP", "tr-TR", "ko-KR"]) {
    assert.equal(normalizeLanguage(raw), "en");
  }
  assert.equal(getLocale("zh"), "zh-CN");
  assert.equal(getLocale("en"), "en-US");
});

test("response language remains independent between English and Simplified Chinese", () => {
  assert.equal(resolveResponseLanguage("zh", "en"), "zh");
  assert.equal(resolveResponseLanguage("en", "zh"), "en");
  assert.equal(resolveResponseLanguage("zh-cn", "en"), "zh");
  assert.equal(resolveResponseLanguage("zh-tw", "en"), "zh");
  assert.equal(resolveResponseLanguage("Simplified Chinese", "en"), "zh");
  assert.equal(resolveResponseLanguage("klingon", "zh"), "zh");
  assert.equal(resolveResponseLanguage("fr", "zh"), "zh");
});

test("legacy settings inherit the interface language when response language is missing", () => {
  assert.equal(resolveResponseLanguage(null, "zh"), "zh");
  assert.equal(resolveResponseLanguage(undefined, "en"), "en");
});

test("English and Chinese dates and times format cleanly", () => {
  const date = new Date("2026-03-05T14:05:00Z");
  assert.equal(
    formatDate(date, "en", {
      year: "numeric",
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    }),
    "Mar 5, 2026",
  );
  assert.equal(
    formatTime(date, "zh", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }),
    "14:05",
  );
});
