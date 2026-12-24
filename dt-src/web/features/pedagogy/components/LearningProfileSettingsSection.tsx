"use client";

import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineAlert } from "@/shared/ui";
import {
  SettingRow,
  SettingSection,
  selectClass,
  selectOptionClass,
} from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { AnalogyDomainWorkbench } from "@/features/pedagogy/components/AnalogyDomainWorkbench";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import type {
  CognitiveBand,
  CognitiveSubBand,
  FeynmanRhythm,
  OneBiteRhythm,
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

export function LearningProfileSettingsSection({
  compact = false,
}: {
  compact?: boolean;
} = {}) {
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
  const worldview =
    account?.learning_worldview ?? data?.effective?.learning_worldview ?? null;
  const feynmanFirst: FeynmanRhythm =
    account?.pedagogy_rhythm?.feynman_first ??
    data?.effective?.pedagogy_rhythm?.feynman_first ??
    "gentle";
  const oneBite: OneBiteRhythm =
    account?.pedagogy_rhythm?.one_bite ??
    data?.effective?.pedagogy_rhythm?.one_bite ??
    "auto";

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

        {compact ? (
          <details
            data-testid="settings-pedagogy-advanced-drawer"
            className="group border-t border-[var(--border)] py-3"
          >
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 py-1 text-[13px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]">
              <span>
                {t("cognitive.settingsAdvancedToggle", {
                  defaultValue: "展开进阶教学节奏、直觉类比与防剧透设置",
                })}
              </span>
              <ChevronDown
                size={15}
                aria-hidden="true"
                className="shrink-0 transition-transform group-open:rotate-180"
              />
            </summary>
            <div className="pt-2">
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

              <div className="border-t border-[var(--border)] py-4">
                <AnalogyDomainWorkbench
                  worldview={worldview}
                  disabled={loading || saving}
                  testIdPrefix="settings-analogy"
                  onChangeWorldview={(nextWorldview) =>
                    void updateAccount({
                      initialized: true,
                      learning_worldview: nextWorldview,
                    })
                  }
                />
              </div>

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
            </div>
          </details>
        ) : (
          <>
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

            <div className="border-t border-[var(--border)] py-4">
              <AnalogyDomainWorkbench
                worldview={worldview}
                disabled={loading || saving}
                testIdPrefix="settings-analogy"
                onChangeWorldview={(nextWorldview) =>
                  void updateAccount({
                    initialized: true,
                    learning_worldview: nextWorldview,
                  })
                }
              />
            </div>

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
          </>
        )}

        {error ? (
          <InlineAlert tone="danger" className="mb-4">
            {error}
          </InlineAlert>
        ) : null}
      </SettingSection>
    </div>
  );
}
