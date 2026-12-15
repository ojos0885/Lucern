"use client";

import { useId, useMemo, useRef, useState } from "react";
import {
  Camera,
  Check,
  Cpu,
  Gamepad2,
  Music,
  PenLine,
  Sparkles,
  TrendingUp,
  Trophy,
  UtensilsCrossed,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  ANALOGY_DOMAIN_PRESETS,
  ANALOGY_PRESET_BY_ID,
  ANALOGY_STRENGTH_OPTIONS,
  LEGACY_WORLDVIEW_LABEL_KEYS,
  MAX_ANALOGY_DOMAINS,
  MAX_CUSTOM_DOMAIN_LENGTH,
  buildWorldviewPayload,
  isLegacyWorldviewPreset,
  isPrimaryWorldviewPreset,
  normalizeSelectedPresets,
  toggleDomainPreset,
  type AnalogyDomainIconId,
} from "../model/analogy-bridge-presets";
import type {
  AnalogyStrength,
  LearningWorldviewPrefs,
  PrimaryWorldviewPreset,
  WorldviewPreset,
} from "../model/types";

const ICON_MAP: Readonly<Record<AnalogyDomainIconId, LucideIcon>> = {
  gamepad: Gamepad2,
  music: Music,
  trophy: Trophy,
  camera: Camera,
  cpu: Cpu,
  utensils: UtensilsCrossed,
  trending: TrendingUp,
  pen: PenLine,
};

export interface AnalogyDomainWorkbenchProps {
  /** Persisted worldview prefs from backend/store */
  worldview?: LearningWorldviewPrefs | null;
  /** Disable interactions while saving or loading */
  disabled?: boolean;
  /** Compact layout for narrower sidebars / settings rows */
  compact?: boolean;
  /** Show the 3-tier analogy frequency control (default true) */
  showStrengthControl?: boolean;
  /** Show 0-API local structural analogy preview card (default true) */
  showLivePreview?: boolean;
  /** Optional custom testid prefix */
  testIdPrefix?: string;
  /** Called whenever domains, custom domain, or strength change */
  onChangeWorldview?: (next: LearningWorldviewPrefs) => void;
}

export function AnalogyDomainWorkbench({
  worldview,
  disabled = false,
  compact = false,
  showStrengthControl = true,
  showLivePreview = true,
  testIdPrefix = "analogy",
  onChangeWorldview,
}: AnalogyDomainWorkbenchProps) {
  const { t } = useTranslation();
  const baseId = useId();

  const persistedPresets = useMemo(
    () => normalizeSelectedPresets(worldview),
    [worldview],
  );
  const persistedPresetKey = persistedPresets.join(",");
  const persistedCustom = (worldview?.custom_domain ?? "").trim();
  const persistedStrength: AnalogyStrength =
    worldview?.analogy_strength === "off" ||
    worldview?.analogy_strength === "frequent"
      ? worldview.analogy_strength
      : "auto";

  const [selectedPresets, setSelectedPresets] =
    useState<WorldviewPreset[]>(persistedPresets);
  const [prevPresetKey, setPrevPresetKey] = useState(persistedPresetKey);
  const [customDraft, setCustomDraft] = useState(persistedCustom);
  const [prevCustom, setPrevCustom] = useState(persistedCustom);
  const [lastSubmittedCustom, setLastSubmittedCustom] =
    useState(persistedCustom);
  const [strength, setStrength] = useState<AnalogyStrength>(persistedStrength);
  const [prevStrength, setPrevStrength] =
    useState<AnalogyStrength>(persistedStrength);
  const [limitReached, setLimitReached] = useState(false);
  const [previewPreset, setPreviewPreset] =
    useState<PrimaryWorldviewPreset | null>(() => {
      const firstPrimary = persistedPresets.find(isPrimaryWorldviewPreset);
      return firstPrimary ?? null;
    });
  const strengthRadioRefs = useRef<Array<HTMLButtonElement | null>>([]);

  if (persistedPresetKey !== prevPresetKey) {
    setPrevPresetKey(persistedPresetKey);
    const next = persistedPresetKey
      ? (persistedPresetKey.split(",") as WorldviewPreset[])
      : [];
    setSelectedPresets(next);
    if (!previewPreset || !next.includes(previewPreset)) {
      const nextPrimary = next.find(isPrimaryWorldviewPreset) ?? null;
      if (nextPrimary) {
        setPreviewPreset(nextPrimary);
      }
    }
  }

  if (persistedCustom !== prevCustom) {
    setPrevCustom(persistedCustom);
    setCustomDraft(persistedCustom);
    setLastSubmittedCustom(persistedCustom);
  }

  if (persistedStrength !== prevStrength) {
    setPrevStrength(persistedStrength);
    setStrength(persistedStrength);
  }

  const legacyActivePresets = useMemo(
    () => selectedPresets.filter(isLegacyWorldviewPreset),
    [selectedPresets],
  );

  const hasCustomSelected = selectedPresets.includes("custom");

  const handleTogglePreset = (target: WorldviewPreset) => {
    if (disabled) return;
    if (isPrimaryWorldviewPreset(target)) {
      // Zero-latency local preview switch regardless of limit state
      setPreviewPreset(target);
    }
    const result = toggleDomainPreset(selectedPresets, target);
    setLimitReached(result.limitReached);
    if (result.limitReached) {
      return;
    }
    setSelectedPresets(result.next);
    if (!result.added) {
      const fallbackPrimary = result.next.find(isPrimaryWorldviewPreset) ?? null;
      if (previewPreset === target) {
        setPreviewPreset(fallbackPrimary);
      }
    }
    onChangeWorldview?.(
      buildWorldviewPayload(result.next, customDraft, strength),
    );
  };

  const commitCustomDomain = (raw: string) => {
    const trimmed = raw.trim().slice(0, MAX_CUSTOM_DOMAIN_LENGTH);
    setCustomDraft(trimmed);
    if (!hasCustomSelected) return;
    if (trimmed === persistedCustom && trimmed === lastSubmittedCustom) return;
    setLastSubmittedCustom(trimmed);
    onChangeWorldview?.(
      buildWorldviewPayload(selectedPresets, trimmed, strength),
    );
  };

  const handleStrengthChange = (nextStrength: AnalogyStrength) => {
    if (disabled || nextStrength === strength) return;
    setStrength(nextStrength);
    onChangeWorldview?.(
      buildWorldviewPayload(selectedPresets, customDraft, nextStrength),
    );
  };

  const handleStrengthKeyDown = (
    event: React.KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    if (disabled) return;
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      nextIndex = (index + 1) % ANALOGY_STRENGTH_OPTIONS.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      nextIndex =
        (index - 1 + ANALOGY_STRENGTH_OPTIONS.length) %
        ANALOGY_STRENGTH_OPTIONS.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = ANALOGY_STRENGTH_OPTIONS.length - 1;
    }
    if (nextIndex === null) return;
    event.preventDefault();
    const targetOption = ANALOGY_STRENGTH_OPTIONS[nextIndex];
    strengthRadioRefs.current[nextIndex]?.focus();
    handleStrengthChange(targetOption.value);
  };

  const activePreviewSpec = previewPreset
    ? ANALOGY_PRESET_BY_ID[previewPreset]
    : null;
  const activeStrengthOption =
    ANALOGY_STRENGTH_OPTIONS.find((item) => item.value === strength) ??
    ANALOGY_STRENGTH_OPTIONS[1];

  return (
    <div
      data-testid={`${testIdPrefix}-domain-workbench`}
      className={compact ? "space-y-2.5" : "space-y-3"}
    >
      {/* Header + 0/2 counter */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-medium text-[var(--foreground)]">
          {t("analogyBridge.workbench.title")}
        </p>
        <span
          data-testid={`${testIdPrefix}-domain-count`}
          className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-xs font-medium tabular-nums text-[var(--muted-foreground)]"
        >
          {t("analogyBridge.workbench.countBadge", {
            count: selectedPresets.length,
            max: MAX_ANALOGY_DOMAINS,
          })}
        </span>
      </div>

      <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
        {t("analogyBridge.workbench.desc")}
      </p>

      {/* Legacy preset badges if migrated from older profile */}
      {legacyActivePresets.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5">
          {legacyActivePresets.map((legacyId) => (
            <button
              key={legacyId}
              type="button"
              disabled={disabled}
              aria-pressed="true"
              data-testid={`${testIdPrefix}-domain-pill-${legacyId}`}
              onClick={() => handleTogglePreset(legacyId)}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2.5 py-1 text-xs font-medium text-[var(--accent-foreground)] transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
            >
              <Check size={12} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
              <span>{t(LEGACY_WORLDVIEW_LABEL_KEYS[legacyId])}</span>
              <span className="rounded-full bg-[var(--card)] px-1.5 py-0.5 text-xs text-[var(--muted-foreground)]">
                {t("analogyBridge.workbench.legacyBadge")}
              </span>
            </button>
          ))}
        </div>
      ) : null}

      {/* 8 primary college-frequency domain capsules */}
      <div
        role="group"
        aria-label={t("analogyBridge.workbench.groupAria")}
        className="flex flex-wrap gap-1.5"
      >
        {ANALOGY_DOMAIN_PRESETS.map((spec) => {
          const Icon = ICON_MAP[spec.icon];
          const active = selectedPresets.includes(spec.id);
          const atLimit =
            !active && selectedPresets.length >= MAX_ANALOGY_DOMAINS;
          return (
            <button
              key={spec.id}
              type="button"
              disabled={disabled}
              aria-pressed={active}
              data-testid={`${testIdPrefix}-domain-pill-${spec.id}`}
              onClick={() => handleTogglePreset(spec.id)}
              className={`inline-flex min-h-8 items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[38px] ${
                active
                  ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                  : atLimit
                    ? "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:border-[var(--ring)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--ring)] hover:text-[var(--foreground)]"
              }`}
            >
              {active ? (
                <Check
                  size={12}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--primary)]"
                />
              ) : (
                <Icon
                  size={13}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--muted-foreground)]"
                />
              )}
              <span className="whitespace-nowrap">{t(spec.labelKey)}</span>
            </button>
          );
        })}
      </div>

      {/* Calm max-2 limit hint */}
      {limitReached ? (
        <p
          role="status"
          data-testid={`${testIdPrefix}-domain-limit-hint`}
          className="text-xs text-[var(--warning-foreground)]"
        >
          {t("analogyBridge.onboarding.limitHint")}
        </p>
      ) : null}

      {/* Custom domain 60-char input */}
      {hasCustomSelected ? (
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor={`${baseId}-custom-domain`}
              className="text-xs font-medium text-[var(--foreground)]"
            >
              {t("analogyBridge.custom.label")}
            </label>
            <span className="text-xs tabular-nums text-[var(--muted-foreground)]">
              {t("analogyBridge.custom.counter", {
                count: customDraft.length,
                max: MAX_CUSTOM_DOMAIN_LENGTH,
              })}
            </span>
          </div>
          <input
            id={`${baseId}-custom-domain`}
            type="text"
            maxLength={MAX_CUSTOM_DOMAIN_LENGTH}
            disabled={disabled}
            data-testid={`${testIdPrefix}-custom-domain-input`}
            value={customDraft}
            onChange={(event) => setCustomDraft(event.target.value)}
            onBlur={() => commitCustomDomain(customDraft)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                event.preventDefault();
                commitCustomDomain(customDraft);
              }
            }}
            placeholder={t("analogyBridge.custom.placeholder")}
            className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs text-[var(--foreground)] outline-none placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)] disabled:opacity-50"
          />
        </div>
      ) : null}

      {/* 0-API local structural analogy preview card */}
      {showLivePreview && activePreviewSpec ? (
        <div
          data-testid={`${testIdPrefix}-live-preview-card`}
          className="rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2.5 transition-[border-color,background-color] duration-150 motion-reduce:transition-none"
        >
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
              <span className="text-[var(--primary)]">
                {t(activePreviewSpec.previewConceptKey)}
              </span>
            </span>
            <span className="text-xs text-[var(--muted-foreground)]">
              {t("analogyBridge.onboarding.previewBadge")}
            </span>
          </div>
          <p
            data-testid={`${testIdPrefix}-live-preview-text`}
            className="mt-1.5 text-xs leading-relaxed text-[var(--foreground)]"
          >
            {t(activePreviewSpec.previewAnalogyKey)}
          </p>
          <p
            data-testid={`${testIdPrefix}-live-preview-boundary`}
            className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]"
          >
            <span className="font-medium text-[var(--foreground-secondary)]">
              {t("analogyBridge.onboarding.previewBoundaryPrefix")}{" "}
            </span>
            <span>{t(activePreviewSpec.previewBoundaryKey)}</span>
          </p>
        </div>
      ) : null}

      {/* 3-tier analogy frequency control */}
      {showStrengthControl ? (
        <div className="space-y-1.5 border-t border-[var(--border)] pt-3">
          <p className="text-xs font-medium text-[var(--foreground)]">
            {t("analogyBridge.strength.label")}
          </p>
          <div
            role="radiogroup"
            aria-label={t("analogyBridge.strength.label")}
            data-testid={`${testIdPrefix}-strength-group`}
            className="inline-flex flex-wrap gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-1"
          >
            {ANALOGY_STRENGTH_OPTIONS.map((opt, index) => {
              const active = strength === opt.value;
              return (
                <button
                  key={opt.value}
                  ref={(el) => {
                    strengthRadioRefs.current[index] = el;
                  }}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  tabIndex={active ? 0 : -1}
                  disabled={disabled}
                  data-testid={`${testIdPrefix}-strength-${opt.value}`}
                  onClick={() => handleStrengthChange(opt.value)}
                  onKeyDown={(event) => handleStrengthKeyDown(event, index)}
                  className={`inline-flex min-h-7 items-center whitespace-nowrap rounded-lg px-2.5 py-1 text-xs transition-[background-color,color,border-color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[36px] ${
                    active
                      ? "bg-[var(--card)] font-medium text-[var(--foreground)] shadow-sm"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {t(opt.labelKey)}
                </button>
              );
            })}
          </div>
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            {t(activeStrengthOption.hintKey)}
          </p>
        </div>
      ) : null}
    </div>
  );
}
