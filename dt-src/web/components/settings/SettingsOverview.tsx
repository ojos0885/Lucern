"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowRight, CheckCircle2, ChevronDown, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { APP_LANGUAGES, isAppLanguage, type AppLanguage } from "@/i18n/init";
import { Toggle } from "@/components/settings/Toggle";
import { useFeedbackPrefs } from "@/lib/feedback-experience";
import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
  selectClass,
  selectOptionClass,
} from "./shared";
import { RESPONSE_LANGUAGE_OPTIONS, useUiSettings } from "@/features/settings/store";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useEffect, useRef, useState } from "react";
import { loadDefaultTextbook, saveDefaultTextbook } from "@/lib/default-textbook";
import { listKnowledgeBases } from "@/features/knowledge/api/catalog";
import { learningLibrary } from "@/lib/learning-library";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { useStartupViewMode, type StartupViewMode } from "@/lib/startup-view";
import { themeChoices } from "@/features/settings/theme-choices";
import { SegmentedChoice } from "@/shared/ui/SegmentedChoice";
import { Slider } from "@/shared/ui/Slider";
import { LearningProfileSettingsSection } from "@/features/pedagogy/components/LearningProfileSettingsSection";

const LazyFamilyProfilesSettingsCard = dynamic(
  () =>
    import("@/features/family-profiles/components/FamilyProfilesSettingsCard").then(
      (module) => module.FamilyProfilesSettingsCard,
    ),
  { ssr: false },
);

const LazyAppearanceSettingsSection = dynamic(
  () => import("@/features/settings/sections/AppearanceSettingsSection"),
  { ssr: false },
);

function LanguageSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (next: AppLanguage) => void;
}) {
  const { t } = useTranslation();
  return (
    <select
      aria-label={label}
      className={`${selectClass} min-w-[200px]`}
      value={value}
      onChange={(event) => {
        const next = event.currentTarget.value;
        if (isAppLanguage(next)) onChange(next);
      }}
    >
      {APP_LANGUAGES.map(({ code, labelKey }) => (
        <option key={code} value={code} className={selectOptionClass}>
          {t(labelKey)}
        </option>
      ))}
    </select>
  );
}

export function DefaultTextbookSelect() {
  const { t } = useTranslation();
  const [value, setValue] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [retryValue, setRetryValue] = useState<string | null>(null);
  const saving = useRef(false);
  const [materials, setMaterials] = useState<Array<{ id: string; title: string }>>([]);
  const [names, setNames] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      setLoading(true);
      setLoadFailed(false);
      try {
        const [confirmed, bases, shelf] = await Promise.all([
          loadDefaultTextbook(),
          listKnowledgeBases(),
          learningLibrary<ReadingLibraryMaterial>("materials"),
        ]);
        if (cancelled) return;
        setValue(confirmed);
        const shelfRows = (Array.isArray(shelf?.items) ? shelf.items : [])
          .filter((item) => item.status === "ready")
          .map((item) => ({
            id: `material:${item.material_id}`,
            title: String(item.title || item.filename || item.material_id).trim(),
          }))
          .filter((item) => Boolean(item.title))
          .sort((a, b) => a.title.localeCompare(b.title));
        setMaterials(shelfRows);
        setNames(
          (Array.isArray(bases) ? bases : [])
            .map((base) => String(base?.name ?? "").trim())
            .filter(Boolean)
            .sort((a, b) => a.localeCompare(b)),
        );
      } catch {
        if (!cancelled) setLoadFailed(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [attempt]);

  const persist = async (next: string) => {
    if (saving.current) return;
    saving.current = true;
    setPending(next);
    setRetryValue(null);
    setStatus("");
    try {
      await saveDefaultTextbook(next);
      setValue(next);
      setStatus(t("Saved"));
    } catch {
      setRetryValue(next);
    } finally {
      saving.current = false;
      setPending(null);
    }
  };
  if (loading) return <span role="status">{t("Loading...")}</span>;
  if (loadFailed) return (
    <span role="alert" className="flex flex-wrap items-center gap-2 text-sm text-[var(--danger-text)]">
      {t("settings.booksLoadFailed")}
      <button type="button" className="min-h-11 underline" onClick={() => setAttempt(n => n + 1)}>
        {t("Retry")}
      </button>
    </span>
  );
  const retryName = materials.find(item => item.id === retryValue)?.title || retryValue || t("No default textbook");
  const knownValues = new Set([
    ...materials.map((m) => m.id),
    ...names,
  ]);
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-2">
      <select
        disabled={pending !== null}
        aria-busy={pending !== null}
        aria-label={t("Default textbook")}
        className={`${selectClass} min-w-[220px]`}
        value={pending ?? value}
        onChange={(event) => void persist(event.currentTarget.value)}
      >
        <option value="" className={selectOptionClass}>
          {t("No default textbook")}
        </option>
        {materials.length > 0 && (
          <optgroup label={t("My Bookshelf")}>
            {materials.map((item) => (
              <option key={item.id} value={item.id} className={selectOptionClass}>
                {item.title}
              </option>
            ))}
          </optgroup>
        )}
        {names.length > 0 && (
          <optgroup label={t("materialsLibrary.title", { defaultValue: "Materials Library" })}>
            {names.map((name) => (
              <option key={name} value={name} className={selectOptionClass}>
                {name}
              </option>
            ))}
          </optgroup>
        )}
        {value && !knownValues.has(value) ? (
          <option value={value} className={selectOptionClass}>
            {value}
          </option>
        ) : null}
      </select>
      <span role="status" className="text-xs text-muted-foreground">
        {pending !== null ? t("settings.bookSaving") : status}
      </span>
      {retryValue !== null && (
        <span role="alert" className="text-sm text-[var(--danger-text)]">
          {t("settings.bookSaveFailed", { name: retryName })}
          <button type="button" className="ms-2 min-h-11 underline" onClick={() => void persist(retryValue)}>
            {t("Retry")}
          </button>
        </span>
      )}
    </span>
  );
}

export default function SettingsOverview() {
  const { t } = useTranslation();
  const {
    language,
    responseLanguage,
    theme,
    updateTheme,
    updateLanguage,
    updateResponseLanguage,
  } = useUiSettings();
  const [startupView, setStartupView] = useStartupViewMode();
  const { soundEnabled, sfxVolume, setSoundEnabled, setSfxVolume } = useFeedbackPrefs();
  const { catalogEditable, catalog } = useSettings();
  const llmReady = Boolean(catalog?.services?.llm?.profiles?.length);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const scrollToHash = () => {
      const targetId = window.location.hash.replace(/^#/, "");
      if (!targetId) return;
      document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    scrollToHash();
    const rafId = window.requestAnimationFrame(scrollToHash);
    window.addEventListener("hashchange", scrollToHash);
    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("hashchange", scrollToHash);
    };
  }, []);

  return (
    <div data-testid="settings-general-overview">
      <SettingsPageHeader
        title={t("General & Appearance")}
        description={t(
          "Configure interface and output languages, theme, reading font, and default study start. Changes apply immediately.",
        )}
      />

      {catalogEditable && (
        <div
          data-testid="general-model-status-card"
          className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-5 py-4"
        >
          <div className="flex min-w-0 items-center gap-3">
            <span
              className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                llmReady
                  ? "bg-[var(--success-surface)] text-[var(--success)]"
                  : "bg-[var(--accent)] text-[var(--primary)]"
              }`}
            >
              {llmReady ? <CheckCircle2 size={17} /> : <Sparkles size={17} />}
            </span>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-[var(--foreground)]">
                {llmReady
                  ? t("AI model ready")
                  : t("Connect an AI model in 30 seconds")}
              </p>
              <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                {llmReady
                  ? t("Manage cloud API keys or local Ollama models in one screen.")
                  : t("Paste a cloud API key or auto-detect local Ollama to start learning.")}
              </p>
            </div>
          </div>
          <Link
            href="/settings/llm"
            data-liquid-control="button"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-2 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95"
          >
            <span>{t("settings.aiModelCenter.title", { defaultValue: "AI Models" })}</span>
            <ArrowRight size={13.5} aria-hidden="true" />
          </Link>
        </div>
      )}

      <div id="appearance" data-testid="general-inline-theme-shelf">
        <SettingSection
          title={t("Theme")}
          description={t("Switch interface theme and answer typography immediately.")}
        >
          <SettingRow
            title={t("v1_1_polish_a.trackA.appearanceThemeLinkTitle")}
            description={t("System follows the device's light or dark appearance.")}
            control={
              <SegmentedChoice
                label={t("Theme")}
                value={theme}
                includeOrigin
                options={themeChoices.map(option => ({ value: option.value, label: t(option.label) }))}
                onChange={(next, origin) => void updateTheme(next, origin)}
              />
            }
          />
        </SettingSection>
      </div>

      <SettingSection title={t("Language")}>
        <SettingRow
          title={t("Interface language")}
          description={t(
            "Controls navigation, settings, and status text only.",
          )}
          control={
            <LanguageSelect
              label={t("Interface language")}
              value={language}
              onChange={updateLanguage}
            />
          }
        />
        <SettingRow
          title={t("Model output language")}
          description={t(
            "Sets the default language for chat and capability responses.",
          )}
          control={
            <select
              aria-label={t("Model output language")}
              value={responseLanguage}
              onChange={(event) =>
                void updateResponseLanguage(
                  event.target.value as typeof responseLanguage,
                )
              }
              className={`${selectClass} min-w-[200px] pr-8`}
            >
              {RESPONSE_LANGUAGE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value} className={selectOptionClass}>
                  {t(option.label)}
                </option>
              ))}
            </select>
          }
        />
      </SettingSection>

      <SettingSection title={t("Study defaults")}>
        <SettingRow
          title={t("Startup default page")}
          description={t(
            "Choose where Lucern lands on cold launch; changes take effect immediately.",
          )}
          control={
            <select
              aria-label={t("Startup default page")}
              data-testid="settings-startup-view-select"
              value={startupView}
              onChange={(event) =>
                setStartupView(event.currentTarget.value as StartupViewMode)
              }
              className={`${selectClass} min-w-[220px]`}
            >
              <option value="chat" className={selectOptionClass}>
                {t("AI Tutor Chat (/chat)")}
              </option>
              <option value="learning" className={selectOptionClass}>
                {t("Learning Hub (/learning)")}
              </option>
              <option value="last" className={selectOptionClass}>
                {t("Resume last study page")}
              </option>
            </select>
          }
        />
        <SettingRow
          title={t("Default textbook")}
          description={t("Choose the book new conversations start from")}
          control={<DefaultTextbookSelect />}
        />
      </SettingSection>

      <LearningProfileSettingsSection compact />

      <div className="mt-4">
        <LazyAppearanceSettingsSection embedded />
      </div>

      <details
        data-testid="general-sound-section"
        className="group mt-4 rounded-2xl border border-[var(--border)] bg-[var(--card)]"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3.5 text-[13.5px] font-medium text-[var(--foreground)]">
          <span>{t("settings.sound.sectionTitle", { defaultValue: "Sound cues" })}</span>
          <ChevronDown
            size={15}
            aria-hidden="true"
            className="text-[var(--muted-foreground)] transition-transform group-open:rotate-180"
          />
        </summary>
        <div className="border-t border-[var(--border)] px-5 pb-2">
          <SettingRow
            title={t("settings.sound.toggleLabel", {
              defaultValue: "Answer & completion sound cues",
            })}
            description={t("settings.sound.toggleDesc", {
              defaultValue: "Play subtle audio feedback when checking answers or finishing background tasks.",
            })}
            control={
              <Toggle
                data-testid="general-sound-toggle"
                checked={soundEnabled}
                onChange={setSoundEnabled}
                aria-label={t("settings.sound.toggleLabel", {
                  defaultValue: "Answer & completion sound cues",
                })}
              />
            }
          />
          <SettingRow
            title={t("settings.sound.volumeLabel", { defaultValue: "Cue volume" })}
            control={
              <div className="flex items-center gap-3">
                <Slider
                  data-testid="general-sound-volume-slider"
                  min={0}
                  max={100}
                  step={5}
                  disabled={!soundEnabled}
                  value={Math.round(sfxVolume * 100)}
                  onChange={(event) =>
                    setSfxVolume(Number(event.currentTarget.value) / 100)
                  }
                  aria-label={t("settings.sound.volumeLabel", {
                    defaultValue: "Cue volume",
                  })}
                  className="max-w-36 disabled:opacity-40"
                />
                <span className="w-10 text-right text-xs tabular-nums text-[var(--muted-foreground)]">
                  {Math.round(sfxVolume * 100)}%
                </span>
              </div>
            }
          />
        </div>
      </details>

      <LazyFamilyProfilesSettingsCard />
    </div>
  );
}
