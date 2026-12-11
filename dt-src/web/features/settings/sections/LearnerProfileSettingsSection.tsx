"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  SettingSection,
  SettingsPageHeader,
  inputClass,
} from "@/components/settings/shared";
import { LearningProfileSettingsSection } from "@/features/pedagogy/components/LearningProfileSettingsSection";
import {
  getOwnLearnerProfile,
  setOwnLearnerProfile,
  type LearnerProfile,
} from "@/lib/profile-api";

const fields: Array<[keyof LearnerProfile, string]> = [
  ["age", "Age"],
  ["grade_level", "Grade level"],
  ["curriculum", "Curriculum"],
  ["language", "Preferred language"],
  ["reading_level", "Reading level"],
  ["explanation_style", "Explanation style"],
];

export default function LearnerProfileSettingsPage() {
  const { t } = useTranslation();
  const [profile, setProfile] = useState<LearnerProfile>({});
  const [status, setStatus] = useState<"idle" | "loading" | "saved" | "error">(
    "loading",
  );

  useEffect(() => {
    let active = true;
    void getOwnLearnerProfile()
      .then((value) => {
        if (!active) return;
        setProfile(value ?? {});
        setStatus("idle");
      })
      .catch(() => {
        if (active) setStatus("error");
      });
    return () => {
      active = false;
    };
  }, []);

  const persistProfile = async (next: LearnerProfile) => {
    try {
      const saved = await setOwnLearnerProfile(next);
      setProfile(saved ?? {});
      setStatus("saved");
    } catch {
      setStatus("error");
    }
  };

  const update = (key: keyof LearnerProfile, value: string) => {
    setProfile((current) => ({
      ...current,
      [key]:
        key === "age"
          ? value
            ? Number(value)
            : undefined
          : value || undefined,
    }));
  };

  return (
    <div>
      <SettingsPageHeader
        title={t("Learner profile")}
        description={t(
          "Personalize explanations and reading support for your account.",
        )}
      />

      <LearningProfileSettingsSection />

      <SettingSection title={t("Learner profile")}>
        <details className="my-4 rounded-xl border border-[var(--border)] px-4 py-3">
          <summary className="cursor-pointer select-none text-[13px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
            {t("cognitive.legacyProfileSummary")}
          </summary>
          <p className="mt-2 text-xs text-[var(--muted-foreground)]">
            {t("cognitive.legacyLocalOnlyNote")}
          </p>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            {fields.map(([key, label]) => (
              <label
                key={key}
                className="grid gap-1.5 text-[13px] font-medium text-[var(--foreground)]"
              >
                <span>{t(label)}</span>
                <input
                  disabled={status === "loading"}
                  type={key === "age" ? "number" : "text"}
                  min={key === "age" ? 3 : undefined}
                  max={key === "age" ? 120 : undefined}
                  value={profile[key] ?? ""}
                  onChange={(event) => update(key, event.target.value)}
                  onBlur={() => void persistProfile(profile)}
                  onKeyDown={(event) => {
                    if (
                      event.key === "Enter" &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault();
                      void persistProfile(profile);
                    }
                  }}
                  className={inputClass}
                />
              </label>
            ))}
          </div>
          {status === "saved" && (
            <p role="status" className="mt-2 text-xs text-[var(--muted-foreground)]">
              {t("Saved")}
            </p>
          )}
          {status === "error" && (
            <p role="alert" className="mt-2 text-sm text-[var(--danger-text)]">
              {t("Unable to save profile")}
            </p>
          )}
        </details>
      </SettingSection>
    </div>
  );
}
