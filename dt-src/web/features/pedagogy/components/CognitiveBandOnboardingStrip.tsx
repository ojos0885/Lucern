"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Camera,
  Check,
  Cpu,
  Gamepad2,
  Loader2,
  Music,
  PenLine,
  Sparkles,
  TrendingUp,
  Trophy,
  UtensilsCrossed,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button, InlineAlert } from "@/shared/ui";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import { setLocalScholarName } from "@/lib/scholar-avatar-marker";
import { useAtlasPackInstaller } from "@/features/pedagogy/hooks/useAtlasPackInstaller";
import {
  ANALOGY_DOMAIN_PRESETS,
  ANALOGY_PRESET_BY_ID,
  MAX_ANALOGY_DOMAINS,
  MAX_CUSTOM_DOMAIN_LENGTH,
  buildWorldviewPayload,
  isPrimaryWorldviewPreset,
  normalizeSelectedPresets,
  toggleDomainPreset,
  type AnalogyDomainIconId,
} from "@/features/pedagogy/model/analogy-bridge-presets";
import {
  fetchAtlasPackCatalog,
  isAtlasPackTaskTerminal,
  recommendedPacksForBand,
} from "@/features/pedagogy/transport/atlas-packs-api";
import type {
  AnalogyStrength,
  CognitiveBand,
  CognitiveSubBand,
  LearningProfileSummary,
  PrimaryWorldviewPreset,
  WorldviewPreset,
} from "@/features/pedagogy/model/types";

const ONBOARDING_DOMAIN_ICONS: Readonly<Record<AnalogyDomainIconId, LucideIcon>> = {
  gamepad: Gamepad2,
  music: Music,
  trophy: Trophy,
  camera: Camera,
  cpu: Cpu,
  utensils: UtensilsCrossed,
  trending: TrendingUp,
  pen: PenLine,
};

export interface CognitiveBandOnboardingStripProps {
  compact?: boolean;
  lightweight?: boolean;
  initialSummary?: LearningProfileSummary | null;
  collapseOnComplete?: boolean;
  hideSkip?: boolean;
  onComplete?: (
    outcome: "selected" | "skipped",
    band: CognitiveBand | null,
  ) => void;
}

interface BandOption {
  band: CognitiveBand;
  titleKey: string;
  descKey: string;
}

const BAND_OPTIONS: readonly BandOption[] = [
  {
    band: "foundational",
    titleKey: "cognitive.band.foundational.title",
    descKey: "cognitive.band.foundational.desc",
  },
  {
    band: "undergrad_exam",
    titleKey: "cognitive.band.undergradExam.title",
    descKey: "cognitive.band.undergradExam.desc",
  },
  {
    band: "research_pro",
    titleKey: "cognitive.band.researchPro.title",
    descKey: "cognitive.band.researchPro.desc",
  },
];

const SUB_BAND_OPTIONS: ReadonlyArray<{
  subBand: Exclude<CognitiveSubBand, "default">;
  labelKey: string;
}> = [
  {
    subBand: "junior_high",
    labelKey: "cognitive.band.foundationalJunior.label",
  },
  {
    subBand: "senior_high",
    labelKey: "cognitive.band.foundationalSenior.label",
  },
];

export function CognitiveBandOnboardingStrip({
  compact = false,
  lightweight = false,
  initialSummary,
  collapseOnComplete = false,
  hideSkip = false,
  onComplete,
}: CognitiveBandOnboardingStripProps) {
  const { t } = useTranslation();
  const headingId = useId();
  const {
    data,
    saving,
    error,
    initialized,
    effectiveBand,
    effectiveSubBand,
    hydrateFromSummary,
    updateAccount,
  } = useCognitiveProfile();

  const radioRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const collapseTimerRef = useRef<number | null>(null);

  const [pendingBand, setPendingBand] = useState<CognitiveBand | null>(null);
  const [pendingSubBand, setPendingSubBand] = useState<CognitiveSubBand>("default");
  const [nameDraft, setNameDraft] = useState("");
  const [rovingIndex, setRovingIndex] = useState(0);
  const [collapsed, setCollapsed] = useState(false);
  const [completedOutcome, setCompletedOutcome] = useState<
    "selected" | "skipped" | null
  >(null);
  const [prefetchSubjects, setPrefetchSubjects] = useState<string[]>([]);
  const [prefetchFailedIds, setPrefetchFailedIds] = useState<Record<string, boolean>>({});
  const { tasksBySubject, startInstall } = useAtlasPackInstaller();

  const persistedWorldview =
    data?.account?.learning_worldview ?? data?.effective?.learning_worldview ?? null;
  const persistedDomainList = useMemo(
    () => normalizeSelectedPresets(persistedWorldview),
    [persistedWorldview],
  );
  const persistedDomainKey = persistedDomainList.join(",");
  const persistedCustomDomain = (persistedWorldview?.custom_domain ?? "").trim();
  const persistedAnalogyStrength: AnalogyStrength =
    persistedWorldview?.analogy_strength === "off" ||
    persistedWorldview?.analogy_strength === "frequent"
      ? persistedWorldview.analogy_strength
      : "auto";

  const [selectedDomains, setSelectedDomains] =
    useState<WorldviewPreset[]>(persistedDomainList);
  const [prevPersistedDomainKey, setPrevPersistedDomainKey] =
    useState(persistedDomainKey);
  const [previewDomain, setPreviewDomain] =
    useState<PrimaryWorldviewPreset | null>(() => {
      const firstPrimary = persistedDomainList.find(isPrimaryWorldviewPreset);
      return firstPrimary ?? null;
    });
  const [customDomainDraft, setCustomDomainDraft] = useState(persistedCustomDomain);
  const [prevPersistedCustomDomain, setPrevPersistedCustomDomain] = useState(
    persistedCustomDomain,
  );
  const [domainLimitHit, setDomainLimitHit] = useState(false);
  const [analogyStepSkipped, setAnalogyStepSkipped] = useState(false);

  if (persistedDomainKey !== prevPersistedDomainKey) {
    setPrevPersistedDomainKey(persistedDomainKey);
    const synced = persistedDomainKey
      ? (persistedDomainKey.split(",") as WorldviewPreset[])
      : [];
    setSelectedDomains(synced);
    if (previewDomain === null && synced.length > 0) {
      setPreviewDomain(synced.find(isPrimaryWorldviewPreset) ?? null);
    }
  }

  if (persistedCustomDomain !== prevPersistedCustomDomain) {
    setPrevPersistedCustomDomain(persistedCustomDomain);
    setCustomDomainDraft(persistedCustomDomain);
  }

  const handleToggleOnboardingDomain = useCallback(
    (target: PrimaryWorldviewPreset) => {
      // Zero-latency, zero-API local preview update (<150ms, 0 tokens)
      setPreviewDomain(target);
      const { next, limitReached } = toggleDomainPreset(selectedDomains, target);
      setDomainLimitHit(limitReached);
      if (limitReached) return;
      setSelectedDomains(next);
      void updateAccount({
        learning_worldview: buildWorldviewPayload(
          next,
          customDomainDraft,
          persistedAnalogyStrength,
        ),
      });
    },
    [customDomainDraft, persistedAnalogyStrength, selectedDomains, updateAccount],
  );

  const commitOnboardingCustomDomain = useCallback(
    (raw: string) => {
      const trimmed = raw.trim().slice(0, MAX_CUSTOM_DOMAIN_LENGTH);
      setCustomDomainDraft(trimmed);
      if (!selectedDomains.includes("custom")) return;
      void updateAccount({
        learning_worldview: buildWorldviewPayload(
          selectedDomains,
          trimmed,
          persistedAnalogyStrength,
        ),
      });
    },
    [persistedAnalogyStrength, selectedDomains, updateAccount],
  );

  const activePreviewSpec = previewDomain
    ? ANALOGY_PRESET_BY_ID[previewDomain]
    : null;

  const renderAnalogyBridgeStep = (isCompactSurface: boolean) => {
    if (analogyStepSkipped) return null;
    return (
      <div
        data-testid="onboarding-analogy-bridge-step"
        className={
          isCompactSurface
            ? "w-full border-t border-[var(--border)] pt-2.5 space-y-2"
            : "mt-3.5 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--secondary)] p-3.5 space-y-2.5"
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs font-medium text-[var(--foreground)]">
                {t("analogyBridge.onboarding.heading")}
              </p>
              <span
                data-testid="onboarding-analogy-count"
                className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs tabular-nums text-[var(--muted-foreground)]"
              >
                {t("analogyBridge.onboarding.countBadge", {
                  count: selectedDomains.length,
                  max: MAX_ANALOGY_DOMAINS,
                })}
              </span>
            </div>
            {!isCompactSurface ? (
              <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                {t("analogyBridge.onboarding.subheading")}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            data-testid="onboarding-analogy-skip"
            onClick={() => setAnalogyStepSkipped(true)}
            className="inline-flex min-h-7 items-center rounded-md px-2 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            {t("analogyBridge.onboarding.skip")}
          </button>
        </div>

        <div
          role="group"
          aria-label={t("analogyBridge.workbench.groupAria")}
          className="flex flex-wrap gap-1.5"
        >
          {ANALOGY_DOMAIN_PRESETS.map((spec) => {
            const Icon = ONBOARDING_DOMAIN_ICONS[spec.icon];
            const selected = selectedDomains.includes(spec.id);
            return (
              <button
                key={spec.id}
                type="button"
                aria-pressed={selected}
                data-testid={`onboarding-analogy-domain-${spec.id}`}
                onClick={() => handleToggleOnboardingDomain(spec.id)}
                className={`inline-flex min-h-8 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                  selected
                    ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                    : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--ring)] hover:text-[var(--foreground)]"
                }`}
              >
                {selected ? (
                  <Check
                    size={12}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--primary)]"
                  />
                ) : (
                  <Icon
                    size={12}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--muted-foreground)]"
                  />
                )}
                <span className="whitespace-nowrap">{t(spec.labelKey)}</span>
              </button>
            );
          })}
        </div>

        {domainLimitHit ? (
          <p
            role="status"
            data-testid="onboarding-analogy-limit-hint"
            className="text-xs text-[var(--warning-foreground)]"
          >
            {t("analogyBridge.onboarding.limitHint")}
          </p>
        ) : null}

        {selectedDomains.includes("custom") ? (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              maxLength={MAX_CUSTOM_DOMAIN_LENGTH}
              value={customDomainDraft}
              onChange={(event) => setCustomDomainDraft(event.target.value)}
              onBlur={() => commitOnboardingCustomDomain(customDomainDraft)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  commitOnboardingCustomDomain(customDomainDraft);
                }
              }}
              data-testid="onboarding-analogy-custom-input"
              aria-label={t("analogyBridge.custom.label")}
              placeholder={t("analogyBridge.custom.placeholder")}
              className="h-8 min-w-[200px] flex-1 max-w-md rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)]"
            />
            <span className="text-xs tabular-nums text-[var(--muted-foreground)]">
              {t("analogyBridge.custom.counter", {
                count: customDomainDraft.length,
                max: MAX_CUSTOM_DOMAIN_LENGTH,
              })}
            </span>
          </div>
        ) : null}

        {/* 0-API, 0-Token instant local structural analogy preview card */}
        <div
          data-testid="onboarding-analogy-preview-card"
          data-preview-domain={previewDomain ?? "idle"}
          className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2.5 transition-[border-color,background-color] duration-150 motion-reduce:transition-none"
        >
          {activePreviewSpec ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--foreground)]">
                  <Sparkles
                    size={12}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--primary)]"
                  />
                  <span>{t(activePreviewSpec.labelKey)}</span>
                  <span aria-hidden="true" className="text-[var(--muted-foreground)]">
                    ·
                  </span>
                  <span
                    data-testid="onboarding-analogy-preview-concept"
                    className="text-[var(--primary)]"
                  >
                    {t(activePreviewSpec.previewConceptKey)}
                  </span>
                </span>
                <span className="text-xs text-[var(--muted-foreground)]">
                  {t("analogyBridge.onboarding.previewBadge")}
                </span>
              </div>
              <p
                data-testid="onboarding-analogy-preview-text"
                className="mt-1 text-xs leading-relaxed text-[var(--foreground)]"
              >
                {t(activePreviewSpec.previewAnalogyKey)}
              </p>
              <p
                data-testid="onboarding-analogy-preview-boundary"
                className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]"
              >
                <span className="font-medium text-[var(--foreground-secondary)]">
                  {t("analogyBridge.onboarding.previewBoundaryPrefix")}{" "}
                </span>
                <span>{t(activePreviewSpec.previewBoundaryKey)}</span>
              </p>
            </>
          ) : (
            <p
              data-testid="onboarding-analogy-preview-idle"
              className="text-xs leading-relaxed text-[var(--muted-foreground)]"
            >
              {t("analogyBridge.onboarding.previewIdle")}
            </p>
          )}
        </div>
      </div>
    );
  };

  const prefetchBandPacks = useCallback(
    async (band: CognitiveBand, subBand: CognitiveSubBand) => {
      const targets = recommendedPacksForBand(band, subBand);
      if (targets.length === 0) return;
      try {
        const catalog = await fetchAtlasPackCatalog(false);
        const packs = catalog?.packs ?? [];
        if (packs.length === 0) return;
        const missing = targets.filter((sid) => {
          const item = packs.find((p) => p.subject_id === sid);
          return Boolean(item && !item.installed && item.compatible);
        });
        if (missing.length === 0) {
          setPrefetchSubjects([]);
          setPrefetchFailedIds({});
          return;
        }
        setPrefetchFailedIds({});
        setPrefetchSubjects(missing);
        const results = await Promise.allSettled(
          missing.map((sid) => startInstall(sid, false)),
        );
        const rejected: Record<string, boolean> = {};
        results.forEach((res, idx) => {
          if (res.status === "rejected") {
            rejected[missing[idx]] = true;
          }
        });
        if (Object.keys(rejected).length > 0) {
          setPrefetchFailedIds((prev) => ({ ...prev, ...rejected }));
        }
      } catch {
        // Fail-soft when backend/offline pack catalog is unavailable.
      }
    },
    [startInstall],
  );

  const prefetchSummary = useMemo(() => {
    if (prefetchSubjects.length === 0) return null;
    let done = 0;
    let failed = 0;
    let pctSum = 0;
    let active = 0;
    for (const sid of prefetchSubjects) {
      const task = tasksBySubject[sid];
      if (!task) {
        if (prefetchFailedIds[sid]) {
          failed += 1;
        } else {
          active += 1;
        }
        continue;
      }
      if (task.status === "completed") {
        done += 1;
        pctSum += 100;
      } else if (task.status === "failed" || task.status === "cancelled") {
        failed += 1;
      } else if (!isAtlasPackTaskTerminal(task.status)) {
        active += 1;
        pctSum += Math.min(99, Math.max(0, task.progress_pct ?? 0));
      }
    }
    const total = prefetchSubjects.length;
    const avgPct = Math.round(pctSum / total);
    return { done, failed, active, total, avgPct };
  }, [prefetchFailedIds, prefetchSubjects, tasksBySubject]);

  useEffect(() => {
    if (initialSummary) {
      hydrateFromSummary(initialSummary);
    }
  }, [initialSummary, hydrateFromSummary]);

  useEffect(() => {
    return () => {
      if (collapseTimerRef.current !== null) {
        window.clearTimeout(collapseTimerRef.current);
      }
    };
  }, []);

  const persistedBand = data?.account?.cognitive_band ?? null;
  const activeBand: CognitiveBand | null =
    pendingBand ?? (initialized ? (persistedBand ?? effectiveBand) : null);
  const activeSubBand: CognitiveSubBand =
    activeBand === "foundational"
      ? pendingBand === "foundational"
        ? pendingSubBand
        : data?.account?.sub_band && data.account.sub_band !== "default"
          ? data.account.sub_band
          : effectiveSubBand
      : "default";

  const scheduleCollapse = useCallback(
    (outcome: "selected" | "skipped", band: CognitiveBand | null) => {
      setCompletedOutcome(outcome);
      setCollapsed(true);
      if (collapseTimerRef.current !== null) {
        window.clearTimeout(collapseTimerRef.current);
      }
      collapseTimerRef.current = window.setTimeout(() => {
        onComplete?.(outcome, band);
      }, 200);
    },
    [onComplete],
  );

  const persistPreferredNameIfSet = useCallback(() => {
    const trimmed = nameDraft.trim().slice(0, 48);
    if (trimmed) {
      setLocalScholarName(trimmed);
      return trimmed;
    }
    return undefined;
  }, [nameDraft]);

  const pendingWorldviewIfDirty = useCallback(() => {
    if (!selectedDomains.includes("custom")) return undefined;
    const trimmed = customDomainDraft.trim().slice(0, MAX_CUSTOM_DOMAIN_LENGTH);
    if (trimmed === persistedCustomDomain) return undefined;
    return buildWorldviewPayload(
      selectedDomains,
      trimmed,
      persistedAnalogyStrength,
    );
  }, [
    customDomainDraft,
    persistedAnalogyStrength,
    persistedCustomDomain,
    selectedDomains,
  ]);

  const handleSelectBand = useCallback(
    async (band: CognitiveBand) => {
      const idx = BAND_OPTIONS.findIndex((item) => item.band === band);
      if (idx >= 0) setRovingIndex(idx);
      const preferredNamePatch = persistPreferredNameIfSet();
      const worldviewPatch = pendingWorldviewIfDirty();

      if (band === "foundational") {
        const nextSub: CognitiveSubBand =
          activeSubBand === "junior_high" || activeSubBand === "senior_high"
            ? activeSubBand
            : "junior_high";
        setPendingBand("foundational");
        setPendingSubBand(nextSub);
        try {
          await updateAccount({
            initialized: true,
            cognitive_band: "foundational",
            sub_band: nextSub,
            ...(preferredNamePatch ? { preferred_name: preferredNamePatch } : {}),
            ...(worldviewPatch ? { learning_worldview: worldviewPatch } : {}),
          });
          void prefetchBandPacks("foundational", nextSub);
        } catch {
          // Error is surfaced through store error state.
        }
        return;
      }

      setPendingBand(band);
      setPendingSubBand("default");
      const res = await updateAccount({
        initialized: true,
        cognitive_band: band,
        sub_band: "default",
        ...(preferredNamePatch ? { preferred_name: preferredNamePatch } : {}),
        ...(worldviewPatch ? { learning_worldview: worldviewPatch } : {}),
      });
      if (!res) return;
      void prefetchBandPacks(band, "default");
      if (collapseOnComplete || compact) {
        scheduleCollapse("selected", band);
      } else {
        setCompletedOutcome("selected");
      }
    },
    [
      activeSubBand,
      collapseOnComplete,
      compact,
      pendingWorldviewIfDirty,
      persistPreferredNameIfSet,
      prefetchBandPacks,
      scheduleCollapse,
      updateAccount,
    ],
  );

  const handleSelectSubBand = useCallback(
    async (subBand: Exclude<CognitiveSubBand, "default">) => {
      setPendingBand("foundational");
      setPendingSubBand(subBand);
      const preferredNamePatch = persistPreferredNameIfSet();
      const worldviewPatch = pendingWorldviewIfDirty();
      const res = await updateAccount({
        initialized: true,
        cognitive_band: "foundational",
        sub_band: subBand,
        ...(preferredNamePatch ? { preferred_name: preferredNamePatch } : {}),
        ...(worldviewPatch ? { learning_worldview: worldviewPatch } : {}),
      });
      if (!res) return;
      void prefetchBandPacks("foundational", subBand);
      if (collapseOnComplete || compact) {
        scheduleCollapse("selected", "foundational");
      } else {
        setCompletedOutcome("selected");
      }
    },
    [
      collapseOnComplete,
      compact,
      pendingWorldviewIfDirty,
      persistPreferredNameIfSet,
      prefetchBandPacks,
      scheduleCollapse,
      updateAccount,
    ],
  );

  const handleSkip = useCallback(async () => {
    setPendingBand(null);
    setPendingSubBand("default");
    const preferredNamePatch = persistPreferredNameIfSet();
    const worldviewPatch = pendingWorldviewIfDirty();
    const res = await updateAccount({
      initialized: true,
      cognitive_band: null,
      sub_band: "default",
      ...(preferredNamePatch ? { preferred_name: preferredNamePatch } : {}),
      ...(worldviewPatch ? { learning_worldview: worldviewPatch } : {}),
    });
    if (!res) return;
    scheduleCollapse("skipped", null);
  }, [
    pendingWorldviewIfDirty,
    persistPreferredNameIfSet,
    scheduleCollapse,
    updateAccount,
  ]);

  const handleRadioKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
      let nextIndex: number | null = null;
      if (event.key === "ArrowRight" || event.key === "ArrowDown") {
        nextIndex = (index + 1) % BAND_OPTIONS.length;
      } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
        nextIndex = (index - 1 + BAND_OPTIONS.length) % BAND_OPTIONS.length;
      } else if (event.key === "Home") {
        nextIndex = 0;
      } else if (event.key === "End") {
        nextIndex = BAND_OPTIONS.length - 1;
      }
      if (nextIndex === null) return;
      event.preventDefault();
      setRovingIndex(nextIndex);
      radioRefs.current[nextIndex]?.focus();
    },
    [],
  );

  const selectedTabIndex = activeBand
    ? Math.max(
        0,
        BAND_OPTIONS.findIndex((item) => item.band === activeBand),
      )
    : rovingIndex;

  if (collapsed && !compact && completedOutcome === "selected") {
    return (
      <div
        data-testid="cognitive-band-onboarding-strip"
        className="border-b border-[var(--border)] pb-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-[var(--muted-foreground)]">
          <span>{t("cognitive.savedNotice")}</span>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setCollapsed(false);
              setCompletedOutcome(null);
            }}
          >
            {t("cognitive.changePaceBtn")}
          </Button>
        </div>
      </div>
    );
  }

  if (lightweight) {
    return (
      <div
        data-testid="cognitive-band-onboarding-strip"
        data-density="lightweight"
        className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2"
      >
        <h2
          id={headingId}
          className="text-[13px] font-medium text-[var(--foreground-secondary)]"
        >
          {t("cognitive.onboardingHeading")}
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            maxLength={48}
            value={nameDraft}
            onChange={(event) => setNameDraft(event.target.value)}
            onBlur={() => {
              const saved = persistPreferredNameIfSet();
              if (saved) void updateAccount({ preferred_name: saved });
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                event.preventDefault();
                const saved = persistPreferredNameIfSet();
                if (saved) void updateAccount({ preferred_name: saved });
              }
            }}
            data-testid="onboarding-preferred-name-input"
            aria-label={t("greeting.askHowToCallYou", {
              defaultValue: "What should Lucern call you?",
            })}
            placeholder={t("greeting.onboardingNamePlaceholder", {
              defaultValue: "What should I call you? (optional)",
            })}
            className="h-9 w-48 rounded-full border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)]"
          />
          <div
            role="radiogroup"
            aria-labelledby={headingId}
            className="inline-flex flex-wrap items-center gap-1.5"
          >
            {BAND_OPTIONS.map((option, index) => {
              const selected = activeBand === option.band;
              const isTabStop = index === selectedTabIndex;
              return (
                <button
                  key={option.band}
                  ref={(el) => {
                    radioRefs.current[index] = el;
                  }}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  tabIndex={isTabStop ? 0 : -1}
                  disabled={saving}
                  data-liquid-control="button"
                  data-testid={`cognitive-band-card-${option.band}`}
                  onClick={() => void handleSelectBand(option.band)}
                  onKeyDown={(event) => handleRadioKeyDown(event, index)}
                  className={`inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] font-medium transition-[border-color,background-color,color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--ring)]"
                  }`}
                >
                  {selected ? (
                    <Check size={13} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                  ) : null}
                  <span>{t(option.titleKey)}</span>
                </button>
              );
            })}
          </div>
          {activeBand === "foundational" ? (
            <div
              role="radiogroup"
              aria-label={t("cognitive.subBandAria")}
              data-testid="cognitive-subband-toggle"
              className="inline-flex items-center gap-1 border-l border-[var(--border)] pl-2"
            >
              {SUB_BAND_OPTIONS.map((subOption) => {
                const subSelected = activeSubBand === subOption.subBand;
                return (
                  <button
                    key={subOption.subBand}
                    type="button"
                    role="radio"
                    aria-checked={subSelected}
                    disabled={saving}
                    data-testid={`cognitive-subband-${subOption.subBand}`}
                    onClick={() => void handleSelectSubBand(subOption.subBand)}
                    className={`inline-flex min-h-8 items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                      subSelected
                        ? "border-[var(--primary)] bg-[var(--card)] text-[var(--accent-foreground)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--ring)]"
                    }`}
                  >
                    <span>{t(subOption.labelKey)}</span>
                  </button>
                );
              })}
            </div>
          ) : null}
        </div>
        {renderAnalogyBridgeStep(true)}
        {prefetchSummary ? (
          <div
            role="status"
            data-testid="onboarding-pack-prefetch-bar"
            className="flex w-full flex-col gap-1 border-t border-[var(--border)] pt-2 text-[12px] text-[var(--muted-foreground)]"
          >
            <div className="flex items-center justify-between gap-2 tabular-nums">
              <span className="inline-flex items-center gap-1.5">
                {prefetchSummary.active > 0 ? (
                  <Loader2
                    size={12}
                    aria-hidden="true"
                    className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                  />
                ) : (
                  <Check
                    size={12}
                    aria-hidden="true"
                    className="text-[var(--primary)]"
                  />
                )}
                <span>
                  {prefetchSummary.active > 0
                    ? t("atlasPacks.onboarding.fetching", {
                        done: prefetchSummary.done,
                        total: prefetchSummary.total,
                        pct: prefetchSummary.avgPct,
                      })
                    : prefetchSummary.failed > 0
                      ? t("atlasPacks.onboarding.partialFailed", {
                          done: prefetchSummary.done,
                          total: prefetchSummary.total,
                        })
                      : t("atlasPacks.onboarding.ready", {
                          count: prefetchSummary.done,
                        })}
                </span>
              </span>
              {prefetchSummary.active > 0 ? (
                <span>{prefetchSummary.avgPct}%</span>
              ) : null}
            </div>
            {prefetchSummary.active > 0 ? (
              <div className="h-1 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                <div
                  className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-150"
                  style={{ width: `${prefetchSummary.avgPct}%` }}
                />
              </div>
            ) : null}
          </div>
        ) : null}
        {error ? (
          <InlineAlert tone="danger" className="w-full">
            {error}
          </InlineAlert>
        ) : null}
      </div>
    );
  }

  return (
    <div
      data-testid="cognitive-band-onboarding-strip"
      className={`grid transition-[grid-template-rows,opacity] duration-200 motion-reduce:transition-none ${
        collapsed ? "grid-rows-[0fr] opacity-0 pointer-events-none" : "grid-rows-[1fr] opacity-100"
      }`}
    >
      <div className="overflow-hidden">
        <section
          aria-labelledby={headingId}
          className={`border-b border-[var(--border)] ${compact ? "mb-4 pb-3.5" : "pb-4"}`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              id={headingId}
              className="text-[15px] font-semibold leading-snug text-[var(--foreground)]"
            >
              {t("cognitive.onboardingHeading")}
            </h2>
            {!hideSkip ? (
              <Button
                variant="ghost"
                size="sm"
                disabled={saving}
                data-testid="cognitive-onboarding-skip"
                onClick={() => void handleSkip()}
              >
                {t("cognitive.onboardingSkip")}
              </Button>
            ) : null}
          </div>

          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <label
              htmlFor={`${headingId}-name`}
              className="text-xs font-medium text-[var(--muted-foreground)]"
            >
              {t("greeting.askHowToCallYou", {
                defaultValue: "What should Lucern call you?",
              })}
            </label>
            <input
              id={`${headingId}-name`}
              type="text"
              maxLength={48}
              value={nameDraft}
              onChange={(event) => setNameDraft(event.target.value)}
              onBlur={() => {
                const saved = persistPreferredNameIfSet();
                if (saved) void updateAccount({ preferred_name: saved });
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  const saved = persistPreferredNameIfSet();
                  if (saved) void updateAccount({ preferred_name: saved });
                }
              }}
              data-testid="onboarding-preferred-name-input"
              placeholder={t("greeting.onboardingNamePlaceholder", {
                defaultValue: "What should I call you? (optional)",
              })}
              className="h-9 min-w-[200px] flex-1 max-w-xs rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)]"
            />
          </div>

          <div
            role="radiogroup"
            aria-labelledby={headingId}
            className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3"
          >
            {BAND_OPTIONS.map((option, index) => {
              const selected = activeBand === option.band;
              const isTabStop = index === selectedTabIndex;
              return (
                <div
                  key={option.band}
                  className={`flex flex-col rounded-[var(--dt-radius-xl)] border transition-[border-color,background-color] duration-200 motion-reduce:transition-none ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--accent)]"
                      : "border-[var(--border)] bg-[var(--card)] hover:border-[var(--ring)]"
                  }`}
                >
                  <button
                    ref={(el) => {
                      radioRefs.current[index] = el;
                    }}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    tabIndex={isTabStop ? 0 : -1}
                    disabled={saving}
                    data-testid={`cognitive-band-card-${option.band}`}
                    onClick={() => void handleSelectBand(option.band)}
                    onKeyDown={(event) => handleRadioKeyDown(event, index)}
                    className="flex min-h-11 w-full flex-1 flex-col items-start justify-start rounded-[var(--dt-radius-xl)] px-4 py-3.5 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    <span className="flex w-full items-center justify-between gap-2 text-sm font-semibold leading-5 text-[var(--foreground)]">
                      <span>{t(option.titleKey)}</span>
                      {selected ? (
                        <Check
                          size={15}
                          aria-hidden="true"
                          className="shrink-0 text-[var(--primary)]"
                        />
                      ) : null}
                    </span>
                    <span className="mt-1 text-[13px] leading-5 text-[var(--muted-foreground)]">
                      {t(option.descKey)}
                    </span>
                  </button>

                  {option.band === "foundational" && selected ? (
                    <div
                      role="radiogroup"
                      aria-label={t("cognitive.subBandAria")}
                      data-testid="cognitive-subband-toggle"
                      className="mx-4 mb-3 flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-2.5"
                    >
                      {SUB_BAND_OPTIONS.map((subOption) => {
                        const subSelected = activeSubBand === subOption.subBand;
                        return (
                          <button
                            key={subOption.subBand}
                            type="button"
                            role="radio"
                            aria-checked={subSelected}
                            disabled={saving}
                            data-testid={`cognitive-subband-${subOption.subBand}`}
                            onClick={() => void handleSelectSubBand(subOption.subBand)}
                            className={`inline-flex min-h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 py-1 text-[13px] font-medium transition-[border-color,background-color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                              subSelected
                                ? "border-[var(--primary)] bg-[var(--card)] text-[var(--accent-foreground)]"
                                : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--ring)]"
                            }`}
                          >
                            {subSelected ? (
                              <Check
                                size={13}
                                aria-hidden="true"
                                className="shrink-0 text-[var(--primary)]"
                              />
                            ) : null}
                            <span>{t(subOption.labelKey)}</span>
                          </button>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>

          {renderAnalogyBridgeStep(false)}

          {prefetchSummary ? (
            <div
              role="status"
              data-testid="onboarding-pack-prefetch-bar"
              className="mt-2.5 flex flex-col gap-1 rounded-xl border border-[var(--border)] bg-secondary/50 px-3 py-2 text-[12px] text-[var(--muted-foreground)]"
            >
              <div className="flex items-center justify-between gap-2 tabular-nums">
                <span className="inline-flex items-center gap-1.5">
                  {prefetchSummary.active > 0 ? (
                    <Loader2
                      size={12}
                      aria-hidden="true"
                      className="animate-spin motion-reduce:animate-none text-[var(--primary)]"
                    />
                  ) : (
                    <Check
                      size={12}
                      aria-hidden="true"
                      className="text-[var(--primary)]"
                    />
                  )}
                  <span>
                    {prefetchSummary.active > 0
                      ? t("atlasPacks.onboarding.fetching", {
                          done: prefetchSummary.done,
                          total: prefetchSummary.total,
                          pct: prefetchSummary.avgPct,
                        })
                      : prefetchSummary.failed > 0
                        ? t("atlasPacks.onboarding.partialFailed", {
                            done: prefetchSummary.done,
                            total: prefetchSummary.total,
                          })
                        : t("atlasPacks.onboarding.ready", {
                            count: prefetchSummary.done,
                          })}
                  </span>
                </span>
                {prefetchSummary.active > 0 ? (
                  <span>{prefetchSummary.avgPct}%</span>
                ) : null}
              </div>
              {prefetchSummary.active > 0 ? (
                <div className="h-1 w-full overflow-hidden rounded-full bg-[var(--muted)]">
                  <div
                    className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-150"
                    style={{ width: `${prefetchSummary.avgPct}%` }}
                  />
                </div>
              ) : null}
            </div>
          ) : null}

          {!compact && completedOutcome === "selected" ? (
            <p
              role="status"
              className="mt-2.5 text-[13px] text-[var(--muted-foreground)]"
            >
              {t("cognitive.savedNotice")}
            </p>
          ) : null}

          {error ? (
            <InlineAlert tone="danger" className="mt-3">
              {error}
            </InlineAlert>
          ) : null}
        </section>
      </div>
    </div>
  );
}
