import type {
  AnalogyStrength,
  LearningWorldviewPrefs,
  LegacyWorldviewPreset,
  PrimaryWorldviewPreset,
  WorldviewPreset,
} from "./types";

export const MAX_ANALOGY_DOMAINS = 2;
export const MAX_CUSTOM_DOMAIN_LENGTH = 60;

export type AnalogyDomainIconId =
  | "gamepad"
  | "music"
  | "trophy"
  | "camera"
  | "cpu"
  | "utensils"
  | "trending"
  | "pen";

export interface AnalogyDomainPresetSpec {
  id: PrimaryWorldviewPreset;
  icon: AnalogyDomainIconId;
  labelKey: string;
  previewConceptKey: string;
  previewAnalogyKey: string;
  previewBoundaryKey: string;
}

export const ANALOGY_DOMAIN_PRESETS: readonly AnalogyDomainPresetSpec[] = [
  {
    id: "game_systems",
    icon: "gamepad",
    labelKey: "analogyBridge.domains.game_systems",
    previewConceptKey: "analogyBridge.preview.game_systems.concept",
    previewAnalogyKey: "analogyBridge.preview.game_systems.analogy",
    previewBoundaryKey: "analogyBridge.preview.game_systems.boundary",
  },
  {
    id: "music_acoustics",
    icon: "music",
    labelKey: "analogyBridge.domains.music_acoustics",
    previewConceptKey: "analogyBridge.preview.music_acoustics.concept",
    previewAnalogyKey: "analogyBridge.preview.music_acoustics.analogy",
    previewBoundaryKey: "analogyBridge.preview.music_acoustics.boundary",
  },
  {
    id: "sports_tactics",
    icon: "trophy",
    labelKey: "analogyBridge.domains.sports_tactics",
    previewConceptKey: "analogyBridge.preview.sports_tactics.concept",
    previewAnalogyKey: "analogyBridge.preview.sports_tactics.analogy",
    previewBoundaryKey: "analogyBridge.preview.sports_tactics.boundary",
  },
  {
    id: "photography_visual",
    icon: "camera",
    labelKey: "analogyBridge.domains.photography_visual",
    previewConceptKey: "analogyBridge.preview.photography_visual.concept",
    previewAnalogyKey: "analogyBridge.preview.photography_visual.analogy",
    previewBoundaryKey: "analogyBridge.preview.photography_visual.boundary",
  },
  {
    id: "software_architecture",
    icon: "cpu",
    labelKey: "analogyBridge.domains.software_architecture",
    previewConceptKey: "analogyBridge.preview.software_architecture.concept",
    previewAnalogyKey: "analogyBridge.preview.software_architecture.analogy",
    previewBoundaryKey: "analogyBridge.preview.software_architecture.boundary",
  },
  {
    id: "cooking_everyday",
    icon: "utensils",
    labelKey: "analogyBridge.domains.cooking_everyday",
    previewConceptKey: "analogyBridge.preview.cooking_everyday.concept",
    previewAnalogyKey: "analogyBridge.preview.cooking_everyday.analogy",
    previewBoundaryKey: "analogyBridge.preview.cooking_everyday.boundary",
  },
  {
    id: "finance_strategy",
    icon: "trending",
    labelKey: "analogyBridge.domains.finance_strategy",
    previewConceptKey: "analogyBridge.preview.finance_strategy.concept",
    previewAnalogyKey: "analogyBridge.preview.finance_strategy.analogy",
    previewBoundaryKey: "analogyBridge.preview.finance_strategy.boundary",
  },
  {
    id: "custom",
    icon: "pen",
    labelKey: "analogyBridge.domains.custom",
    previewConceptKey: "analogyBridge.preview.custom.concept",
    previewAnalogyKey: "analogyBridge.preview.custom.analogy",
    previewBoundaryKey: "analogyBridge.preview.custom.boundary",
  },
];

export const ANALOGY_PRESET_BY_ID: Readonly<
  Record<PrimaryWorldviewPreset, AnalogyDomainPresetSpec>
> = Object.fromEntries(
  ANALOGY_DOMAIN_PRESETS.map((spec) => [spec.id, spec]),
) as Record<PrimaryWorldviewPreset, AnalogyDomainPresetSpec>;

export const LEGACY_WORLDVIEW_LABEL_KEYS: Readonly<
  Record<LegacyWorldviewPreset, string>
> = {
  cafe_ops: "analogyBridge.domains.cafe_ops",
  clinical_triage: "analogyBridge.domains.clinical_triage",
  logistics_supply: "analogyBridge.domains.logistics_supply",
};

export const ANALOGY_STRENGTH_OPTIONS: ReadonlyArray<{
  value: AnalogyStrength;
  labelKey: string;
  hintKey: string;
}> = [
  {
    value: "off",
    labelKey: "analogyBridge.strength.off",
    hintKey: "analogyBridge.strength.hintOff",
  },
  {
    value: "auto",
    labelKey: "analogyBridge.strength.auto",
    hintKey: "analogyBridge.strength.hintAuto",
  },
  {
    value: "frequent",
    labelKey: "analogyBridge.strength.frequent",
    hintKey: "analogyBridge.strength.hintFrequent",
  },
];

export function isLegacyWorldviewPreset(
  value: WorldviewPreset,
): value is LegacyWorldviewPreset {
  return (
    value === "cafe_ops" ||
    value === "clinical_triage" ||
    value === "logistics_supply"
  );
}

export function isPrimaryWorldviewPreset(
  value: WorldviewPreset,
): value is PrimaryWorldviewPreset {
  return Object.prototype.hasOwnProperty.call(ANALOGY_PRESET_BY_ID, value);
}

export function normalizeSelectedPresets(
  worldview?: LearningWorldviewPrefs | null,
): WorldviewPreset[] {
  if (!worldview) return [];
  const rawList =
    Array.isArray(worldview.presets) && worldview.presets.length > 0
      ? worldview.presets
      : worldview.preset && worldview.preset !== "none"
        ? [worldview.preset]
        : [];
  const seen = new Set<WorldviewPreset>();
  const out: WorldviewPreset[] = [];
  for (const item of rawList) {
    if (!item || item === "none" || seen.has(item)) continue;
    seen.add(item);
    out.push(item);
    if (out.length >= MAX_ANALOGY_DOMAINS) break;
  }
  return out;
}

export function toggleDomainPreset(
  current: readonly WorldviewPreset[],
  target: WorldviewPreset,
): { next: WorldviewPreset[]; limitReached: boolean; added: boolean } {
  if (target === "none") {
    return { next: [], limitReached: false, added: false };
  }
  if (current.includes(target)) {
    return {
      next: current.filter((item) => item !== target),
      limitReached: false,
      added: false,
    };
  }
  if (current.length >= MAX_ANALOGY_DOMAINS) {
    return {
      next: [...current],
      limitReached: true,
      added: false,
    };
  }
  return {
    next: [...current, target],
    limitReached: false,
    added: true,
  };
}

export function buildWorldviewPayload(
  selected: readonly WorldviewPreset[],
  customDomain: string,
  analogyStrength: AnalogyStrength,
): LearningWorldviewPrefs {
  const cleaned = normalizeSelectedPresets({ presets: [...selected] });
  const hasCustom = cleaned.includes("custom");
  return {
    preset: cleaned[0] ?? "none",
    presets: cleaned,
    custom_domain: hasCustom
      ? customDomain.trim().slice(0, MAX_CUSTOM_DOMAIN_LENGTH)
      : "",
    analogy_strength: analogyStrength,
  };
}
