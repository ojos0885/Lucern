"use client";

import { useEffect, useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  getLearnerProfile,
  setLearnerProfile,
  type LearnerProfile,
} from "@/lib/admin-api";

const fields: Array<keyof LearnerProfile> = [
  "age",
  "grade_level",
  "curriculum",
  "language",
  "reading_level",
  "explanation_style",
];

const fieldLabels: Record<keyof LearnerProfile, string> = {
  age: "Age",
  grade_level: "Grade level",
  curriculum: "Curriculum",
  language: "Preferred language",
  reading_level: "Reading level",
  explanation_style: "Explanation style",
};

type BandChoice =
  | "foundational:junior_high"
  | "foundational:senior_high"
  | "undergrad_exam"
  | "research_pro";

function inferBandChoice(profile: LearnerProfile): BandChoice {
  const grade = String(profile.grade_level ?? "").toLowerCase();
  if (
    grade.includes("junior") ||
    grade.includes("middle") ||
    grade.includes("primary") ||
    grade.includes("初中") ||
    grade.includes("小学")
  ) {
    return "foundational:junior_high";
  }
  if (
    grade.includes("high") ||
    grade.includes("senior") ||
    grade.includes("高中")
  ) {
    return "foundational:senior_high";
  }
  if (
    grade.includes("research") ||
    grade.includes("phd") ||
    grade.includes("master") ||
    grade.includes("grad") ||
    grade.includes("硕士") ||
    grade.includes("博士")
  ) {
    return "research_pro";
  }
  if (typeof profile.age === "number") {
    if (profile.age <= 15) return "foundational:junior_high";
    if (profile.age <= 18) return "foundational:senior_high";
  }
  return "undergrad_exam";
}

function gradeTokenForChoice(choice: BandChoice): string {
  if (choice === "foundational:junior_high") return "junior_high";
  if (choice === "foundational:senior_high") return "senior_high";
  return choice;
}

const BAND_CHOICES: ReadonlyArray<{ choice: BandChoice; labelKey: string }> = [
  {
    choice: "foundational:junior_high",
    labelKey: "cognitive.band.foundationalJunior.label",
  },
  {
    choice: "foundational:senior_high",
    labelKey: "cognitive.band.foundationalSenior.label",
  },
  {
    choice: "undergrad_exam",
    labelKey: "cognitive.band.undergradExam.title",
  },
  {
    choice: "research_pro",
    labelKey: "cognitive.band.researchPro.title",
  },
];

export function LearnerProfileEditor({ username }: { username: string }) {
  const { t } = useTranslation();
  const [profile, setProfile] = useState<LearnerProfile>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    void getLearnerProfile(username)
      .then((value) => {
        if (active) setProfile(value ?? {});
      })
      .catch(() => {
        if (active) setMessage(t("Failed to load learner profile"));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [t, username]);

  async function save(nextProfile: LearnerProfile = profile) {
    setSaving(true);
    setMessage("");
    try {
      const updated = await setLearnerProfile(username, nextProfile);
      setProfile(updated ?? {});
      setMessage(t("Saved"));
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : t("Failed to save learner profile"),
      );
    } finally {
      setSaving(false);
    }
  }

  const activeBand = inferBandChoice(profile);

  return (
    <div className="border-t border-[var(--border)] bg-background/40 px-5 py-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-medium text-[var(--foreground)]">
            {t("Learner Profile")}
          </h3>
          <p className="text-xs text-[var(--muted-foreground)]">
            {t("Adapt explanations to this learner")}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void save()}
          disabled={loading || saving}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-[var(--foreground)] disabled:opacity-50"
        >
          {saving ? (
            <Loader2 size={13} className="animate-spin" />
          ) : (
            <Check size={13} />
          )}
          {t("Save")}
        </button>
      </div>

      <div
        role="radiogroup"
        aria-label={t("cognitive.settingsBandLabel")}
        className="mb-3 flex flex-wrap gap-2"
      >
        {BAND_CHOICES.map((item) => {
          const selected = activeBand === item.choice;
          return (
            <button
              key={item.choice}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={loading || saving}
              onClick={() => {
                const nextProfile: LearnerProfile = {
                  ...profile,
                  grade_level: gradeTokenForChoice(item.choice),
                };
                setProfile(nextProfile);
                void save(nextProfile);
              }}
              className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 ${
                selected
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--ring)]"
              }`}
            >
              {selected ? <Check size={13} aria-hidden="true" /> : null}
              <span>{t(item.labelKey)}</span>
            </button>
          );
        })}
      </div>

      <details className="rounded-lg border border-[var(--border)] px-3 py-2.5">
        <summary className="cursor-pointer select-none text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
          {t("cognitive.legacyProfileSummary")}
        </summary>
        <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
          {t("cognitive.legacyLocalOnlyNote")}
        </p>
        <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {fields.map((field) => (
            <label key={field} className="text-xs text-[var(--muted-foreground)]">
              {t(fieldLabels[field])}
              <input
                value={profile[field] ?? ""}
                onChange={(event) =>
                  setProfile((current) => ({
                    ...current,
                    [field]:
                      field === "age"
                        ? event.target.value
                          ? Number(event.target.value)
                          : undefined
                        : event.target.value || undefined,
                  }))
                }
                type={field === "age" ? "number" : "text"}
                min={field === "age" ? 3 : undefined}
                max={field === "age" ? 120 : undefined}
                className="mt-1 w-full rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1.5 text-sm text-[var(--foreground)]"
              />
            </label>
          ))}
        </div>
      </details>

      {message && (
        <p className="mt-2 text-xs text-[var(--muted-foreground)]">{message}</p>
      )}
    </div>
  );
}
