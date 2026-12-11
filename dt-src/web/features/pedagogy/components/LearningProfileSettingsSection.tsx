"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { InlineAlert } from "@/shared/ui";
import {
  SettingRow,
  SettingSection,
  inputClass,
  selectClass,
  selectOptionClass,
} from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import type {
  CognitiveBand,
  CognitiveSubBand,
  FeynmanRhythm,
  OneBiteRhythm,
  WorldviewPreset,
} from "@/features/pedagogy/model/types";

type BandChoiceValue =
  | "foundational:junior_high"
  | "foundational:senior_high"
  | "undergrad_exam"
  | "research_pro";

function encodeBandChoice(
  band: CognitiveBand,
  subBand: CognitiveSubBand,
): BandChoiceValue {
  if (band === "foundational") {
    return subBand === "senior_high"
      ? "foundational:senior_high"
      : "foundational:junior_high";
  }
  return band;
}

function decodeBandChoice(value: BandChoiceValue): {
  cognitive_band: CognitiveBand;
  sub_band: CognitiveSubBand;
} {
  if (value === "foundational:junior_high") {
    return { cognitive_band: "foundational", sub_band: "junior_high" };
  }
  if (value === "foundational:senior_high") {
    return { cognitive_band: "foundational", sub_band: "senior_high" };
  }
  return { cognitive_band: value, sub_band: "default" };
}

const WORLDVIEW_OPTIONS: ReadonlyArray<{
  value: WorldviewPreset;
  labelKey: string;
}> = [
  { value: "none", labelKey: "cognitive.worldview.none" },
  { value: "cafe_ops", labelKey: "cognitive.worldview.cafe_ops" },
  { value: "game_systems", labelKey: "cognitive.worldview.game_systems" },
  { value: "clinical_triage", labelKey: "cognitive.worldview.clinical_triage" },
  { value: "logistics_supply", labelKey: "cognitive.worldview.logistics_supply" },
  {
    value: "software_architecture",
    labelKey: "cognitive.worldview.software_architecture",
  },
  { value: "custom", labelKey: "cognitive.worldview.custom" },
];

export function LearningProfileSettingsSection() {
  const { t } = useTranslation();
  const {
    data,
    loading,
    saving,
    error,
    effectiveBand,
    effectiveSubBand,
    focusSpoilerLock,
    autoAdaptMastery,
    updateAccount,
  } = useCognitiveProfile();

  const account = data?.account;
  const bandValue = encodeBandChoice(
    account?.cognitive_band ?? effectiveBand,
    account?.cognitive_band === "foundational"
      ? (account.sub_band ?? effectiveSubBand)
      : effectiveSubBand,
  );
  const worldviewPreset: WorldviewPreset =
    account?.learning_worldview?.preset ??
    data?.effective?.learning_worldview?.preset ??
    "none";
  const persistedCustomDomain =
    account?.learning_worldview?.custom_domain ??
    data?.effective?.learning_worldview?.custom_domain ??
    "";
  const feynmanFirst: FeynmanRhythm =
    account?.pedagogy_rhythm?.feynman_first ??
    data?.effective?.pedagogy_rhythm?.feynman_first ??
    "gentle";
  const oneBite: OneBiteRhythm =
    account?.pedagogy_rhythm?.one_bite ??
    data?.effective?.pedagogy_rhythm?.one_bite ??
    "auto";

  const [customDomain, setCustomDomain] = useState(persistedCustomDomain);

  useEffect(() => {
    setCustomDomain(persistedCustomDomain);
  }, [persistedCustomDomain]);

  const commitCustomDomain = (raw: string) => {
    const trimmed = raw.trim().slice(0, 60);
    if (trimmed === persistedCustomDomain && worldviewPreset === "custom") return;
    void updateAccount({
      initialized: true,
      learning_worldview: {
        preset: "custom",
        custom_domain: trimmed,
      },
    });
  };

  return (
    <div data-testid="settings-learning-profile-section">
      <SettingSection
        title={t("cognitive.settingsSectionTitle")}
        description={t("cognitive.settingsSectionDesc")}
      >
        <SettingRow
          title={t("cognitive.settingsBandLabel")}
          description={t("cognitive.settingsBandDesc")}
          control={
            <select
              aria-label={t("cognitive.settingsBandLabel")}
              data-testid="settings-cognitive-band-select"
              disabled={loading || saving}
              value={bandValue}
              onChange={(event) => {
                const decoded = decodeBandChoice(
                  event.currentTarget.value as BandChoiceValue,
                );
                void updateAccount({
                  initialized: true,
                  cognitive_band: decoded.cognitive_band,
                  sub_band: decoded.sub_band,
                });
              }}
              className={`${selectClass} min-w-[220px]`}
            >
              <option value="undergrad_exam" className={selectOptionClass}>
                {t("cognitive.band.undergradExam.title")}
              </option>
              <option
                value="foundational:junior_high"
                className={selectOptionClass}
              >
                {`${t("cognitive.band.foundational.title")} (${t("cognitive.band.foundationalJunior.label")})`}
              </option>
              <option
                value="foundational:senior_high"
                className={selectOptionClass}
              >
                {`${t("cognitive.band.foundational.title")} (${t("cognitive.band.foundationalSenior.label")})`}
              </option>
              <option value="research_pro" className={selectOptionClass}>
                {t("cognitive.band.researchPro.title")}
              </option>
            </select>
          }
        />

        <SettingRow
          title={t("cognitive.settingsFocusLockLabel")}
          description={t("cognitive.settingsFocusLockDesc")}
          control={
            <Toggle
              checked={focusSpoilerLock}
              disabled={loading || saving}
              aria-label={t("cognitive.settingsFocusLockLabel")}
              onChange={(next) =>
                void updateAccount({
                  initialized: true,
                  focus_spoiler_lock: next,
                })
              }
            />
          }
        />

        <SettingRow
          title={t("cognitive.settingsAutoAdaptLabel")}
          description={t("cognitive.settingsAutoAdaptDesc")}
          control={
            <Toggle
              checked={autoAdaptMastery}
              disabled={loading || saving}
              aria-label={t("cognitive.settingsAutoAdaptLabel")}
              onChange={(next) =>
                void updateAccount({
                  initialized: true,
                  auto_adapt_mastery: next,
                })
              }
            />
          }
        />

        <SettingRow
          title={t("cognitive.settingsWorldviewLabel")}
          description={t("cognitive.settingsWorldviewDesc")}
          control={
            <div className="flex flex-col items-stretch gap-2 sm:items-end">
              <select
                aria-label={t("cognitive.settingsWorldviewLabel")}
                data-testid="settings-worldview-select"
                disabled={loading || saving}
                value={worldviewPreset}
                onChange={(event) => {
                  const nextPreset = event.currentTarget.value as WorldviewPreset;
                  void updateAccount({
                    initialized: true,
                    learning_worldview: {
                      preset: nextPreset,
                      custom_domain:
                        nextPreset === "custom" ? customDomain.trim() : "",
                    },
                  });
                }}
                className={`${selectClass} min-w-[220px]`}
              >
                {WORLDVIEW_OPTIONS.map((opt) => (
                  <option
                    key={opt.value}
                    value={opt.value}
                    className={selectOptionClass}
                  >
                    {t(opt.labelKey)}
                  </option>
                ))}
              </select>
              {worldviewPreset === "custom" ? (
                <input
                  type="text"
                  maxLength={60}
                  disabled={loading || saving}
                  aria-label={t("cognitive.settingsCustomDomainLabel")}
                  placeholder={t("cognitive.settingsCustomDomainPlaceholder")}
                  value={customDomain}
                  onChange={(event) => setCustomDomain(event.currentTarget.value)}
                  onBlur={() => commitCustomDomain(customDomain)}
                  onKeyDown={(event) => {
                    if (
                      event.key === "Enter" &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault();
                      commitCustomDomain(customDomain);
                    }
                  }}
                  className={`${inputClass} min-w-[220px]`}
                />
              ) : null}
            </div>
          }
        />

        <SettingRow
          title={t("cognitive.settingsFeynmanLabel")}
          description={t("cognitive.settingsFeynmanDesc")}
          control={
            <select
              aria-label={t("cognitive.settingsFeynmanLabel")}
              data-testid="settings-feynman-rhythm-select"
              disabled={loading || saving}
              value={feynmanFirst}
              onChange={(event) =>
                void updateAccount({
                  initialized: true,
                  pedagogy_rhythm: {
                    feynman_first: event.currentTarget.value as FeynmanRhythm,
                    one_bite: oneBite,
                  },
                })
              }
              className={`${selectClass} min-w-[220px]`}
            >
              <option value="off" className={selectOptionClass}>
                {t("cognitive.rhythm.feynman.off")}
              </option>
              <option value="gentle" className={selectOptionClass}>
                {t("cognitive.rhythm.feynman.gentle")}
              </option>
              <option value="strict" className={selectOptionClass}>
                {t("cognitive.rhythm.feynman.strict")}
              </option>
            </select>
          }
        />

        <SettingRow
          title={t("cognitive.settingsOneBiteLabel")}
          description={t("cognitive.settingsOneBiteDesc")}
          control={
            <select
              aria-label={t("cognitive.settingsOneBiteLabel")}
              data-testid="settings-one-bite-rhythm-select"
              disabled={loading || saving}
              value={oneBite}
              onChange={(event) =>
                void updateAccount({
                  initialized: true,
                  pedagogy_rhythm: {
                    feynman_first: feynmanFirst,
                    one_bite: event.currentTarget.value as OneBiteRhythm,
                  },
                })
              }
              className={`${selectClass} min-w-[220px]`}
            >
              <option value="off" className={selectOptionClass}>
                {t("cognitive.rhythm.oneBite.off")}
              </option>
              <option value="auto" className={selectOptionClass}>
                {t("cognitive.rhythm.oneBite.auto")}
              </option>
              <option value="always" className={selectOptionClass}>
                {t("cognitive.rhythm.oneBite.always")}
              </option>
            </select>
          }
        />

        {error ? (
          <InlineAlert tone="danger" className="mb-4">
            {error}
          </InlineAlert>
        ) : null}
      </SettingSection>
    </div>
  );
}
