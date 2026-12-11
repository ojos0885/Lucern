"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Sparkles } from "lucide-react";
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
import { useStudioSettingsCopy } from "@/hooks/useStudioSettingsCopy";
import { useEffect, useState } from "react";
import { apiFetch, apiUrl } from "@/lib/api";
import { listKnowledgeBases } from "@/features/knowledge/api/catalog";
import { learningLibrary } from "@/lib/learning-library";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import { useStartupViewMode, type StartupViewMode } from "@/lib/startup-view";
import type { ProseFont } from "@/lib/theme";
import { LearningProfileSettingsSection } from "@/features/pedagogy/components/LearningProfileSettingsSection";

const LazyFamilyProfilesSettingsCard = dynamic(
  () =>
    import("@/features/family-profiles/components/FamilyProfilesSettingsCard").then(
      (module) => module.FamilyProfilesSettingsCard,
    ),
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

/** L2: pick the bookshelf textbook or knowledge base new conversations start from (or none). */
function DefaultTextbookSelect() {
  const { t } = useTranslation();
  const [value, setValue] = useState("");
  const [materials, setMaterials] = useState<Array<{ id: string; title: string }>>([]);
  const [names, setNames] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [settingsResponse, bases, shelf] = await Promise.all([
          apiFetch(apiUrl("/api/settings")),
          listKnowledgeBases().catch(() => []),
          learningLibrary<ReadingLibraryMaterial>("materials").catch(() => ({ items: [] })),
        ]);
        if (cancelled) return;
        if (settingsResponse.ok) {
          const payload = (await settingsResponse.json()) as {
            ui?: { default_knowledge_base?: string };
          };
          setValue(String(payload?.ui?.default_knowledge_base ?? "").trim());
        }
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
        // Fail closed: no list, no default — the setting simply stays empty.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  const persist = async (next: string) => {
    setValue(next);
    setStatus("");
    try {
      const response = await apiFetch(apiUrl("/api/settings/default-knowledge-base"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: next }),
      });
      if (response.ok) setStatus(t("Saved"));
    } catch {
      // The select keeps the learner's choice on screen; the server re-validates.
    }
  };
  const knownValues = new Set([
    ...materials.map((m) => m.id),
    ...names,
  ]);
  return (
    <span className="flex items-center gap-2">
      <select
        aria-label={t("Default textbook")}
        className={`${selectClass} min-w-[220px]`}
        value={value}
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
      {status ? (
        <span className="text-xs text-[var(--muted-foreground)]">{status}</span>
      ) : null}
    </span>
  );
}

export default function SettingsOverview() {
  const { t } = useTranslation();
  const studioCopy = useStudioSettingsCopy();
  const {
    language,
    responseLanguage,
    proseFont,
    updateLanguage,
    updateResponseLanguage,
    updateProseFont,
  } = useUiSettings();
  const [startupView, setStartupView] = useStartupViewMode();
  const { soundEnabled, sfxVolume, setSoundEnabled, setSfxVolume } = useFeedbackPrefs();
  const { catalogEditable, catalog } = useSettings();
  const llmReady = Boolean(catalog?.services?.llm?.profiles?.length);

  return (
    <div data-testid="settings-general-overview">
      <SettingsPageHeader
        title={t("General & Appearance")}
        description={t(
          "Configure interface and output languages, theme, reading font, and default study start. Changes apply immediately.",
        )}
      />

      <SettingSection
        title={t("Theme")}
        description={t("Switch interface theme and answer typography immediately.")}
      >
        <SettingRow
          title={studioCopy("prose_font_title")}
          description={studioCopy("prose_font_desc")}
          control={
            <select
              aria-label={studioCopy("prose_font_title")}
              value={proseFont}
              onChange={(event) =>
                void updateProseFont(event.target.value as ProseFont)
              }
              className={selectClass}
            >
              <option value="sans" className={selectOptionClass}>
                {studioCopy("prose_font_sans")}
              </option>
              <option value="serif" className={selectOptionClass}>
                {studioCopy("prose_font_serif")}
              </option>
            </select>
          }
        />
        <div data-testid="general-inline-theme-shelf">
          <SettingRow
            title={t("wp08.settings.appearanceShortcutTitle")}
            description={t("wp08.settings.appearanceShortcutDesc")}
            control={
              <Link
                href="/settings/appearance"
                data-liquid-control="button"
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-secondary/45 px-3 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-muted"
              >
                <span>{t("wp08.settings.openAppearanceBtn")}</span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            }
          />
        </div>
      </SettingSection>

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
                  {option.label}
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

      <SettingSection
        title={t("settings.sound.sectionTitle", { defaultValue: "Sound cues" })}
        data-testid="general-sound-section"
      >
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
              <input
                type="range"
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
                className="w-36 accent-[var(--primary)] disabled:opacity-40"
              />
              <span className="w-10 text-right text-xs tabular-nums text-[var(--muted-foreground)]">
                {Math.round(sfxVolume * 100)}%
              </span>
            </div>
          }
        />
      </SettingSection>

      <LearningProfileSettingsSection />

      <LazyFamilyProfilesSettingsCard />

      {catalogEditable && (
        <div
          data-testid="general-model-status-card"
          className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-5 py-4"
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
    </div>
  );
}
