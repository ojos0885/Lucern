export type IntuitionHookKind = "predict_choice" | "predict_slider";

export interface IntuitionHookChoiceOption {
  id: string;
  labelKey: string;
}

export interface IntuitionHookPreset {
  id: string;
  kind: IntuitionHookKind;
  promptKey: string;
  /** For `predict_choice` */
  options?: readonly IntuitionHookChoiceOption[];
  expectedOptionId?: string;
  /** For `predict_slider` */
  min?: number;
  max?: number;
  step?: number;
  defaultValue?: number;
  actualValue?: number;
  tolerance?: number;
  unit?: string;
  revealMatchKey: string;
  revealSurpriseKey: string;
}

export const SAMPLE_PACK_HOOK_PRESETS: Readonly<Record<string, IntuitionHookPreset>> = {
  stem_math: {
    id: "hook_sample_bayes",
    kind: "predict_slider",
    promptKey: "p1Hook.sampleBayes.prompt",
    min: 0,
    max: 100,
    step: 1,
    defaultValue: 50,
    actualValue: 9,
    tolerance: 6,
    unit: "%",
    revealMatchKey: "p1Hook.sampleBayes.match",
    revealSurpriseKey: "p1Hook.sampleBayes.surprise",
  },
  humanities_reading: {
    id: "hook_sample_causal",
    kind: "predict_choice",
    promptKey: "p1Hook.sampleCausal.prompt",
    options: [
      { id: "drop", labelKey: "p1Hook.sampleCausal.optDrop" },
      { id: "same", labelKey: "p1Hook.sampleCausal.optSame" },
      { id: "rise", labelKey: "p1Hook.sampleCausal.optRise" },
    ],
    expectedOptionId: "same",
    revealMatchKey: "p1Hook.sampleCausal.match",
    revealSurpriseKey: "p1Hook.sampleCausal.surprise",
  },
  exam_cert: {
    id: "hook_sample_marginal",
    kind: "predict_choice",
    promptKey: "p1Hook.sampleMarginal.prompt",
    options: [
      { id: "lose", labelKey: "p1Hook.sampleMarginal.optLose" },
      { id: "gain", labelKey: "p1Hook.sampleMarginal.optGain" },
      { id: "even", labelKey: "p1Hook.sampleMarginal.optEven" },
    ],
    expectedOptionId: "gain",
    revealMatchKey: "p1Hook.sampleMarginal.match",
    revealSurpriseKey: "p1Hook.sampleMarginal.surprise",
  },
};

const SUBJECT_HOOK_PRESETS: Readonly<Record<string, IntuitionHookPreset>> = {
  u_prob: SAMPLE_PACK_HOOK_PRESETS.stem_math,
  u_linalg: {
    id: "hook_linalg_ortho",
    kind: "predict_choice",
    promptKey: "p1Hook.linalg.prompt",
    options: [
      { id: "same", labelKey: "p1Hook.linalg.optSame" },
      { id: "zero", labelKey: "p1Hook.linalg.optZero" },
      { id: "grow", labelKey: "p1Hook.linalg.optGrow" },
    ],
    expectedOptionId: "same",
    revealMatchKey: "p1Hook.linalg.match",
    revealSurpriseKey: "p1Hook.linalg.surprise",
  },
  u_calc: {
    id: "hook_calc_tangent",
    kind: "predict_choice",
    promptKey: "p1Hook.calc.prompt",
    options: [
      { id: "zero", labelKey: "p1Hook.calc.optZero" },
      { id: "positive", labelKey: "p1Hook.calc.optPositive" },
      { id: "undefined", labelKey: "p1Hook.calc.optUndefined" },
    ],
    expectedOptionId: "zero",
    revealMatchKey: "p1Hook.calc.match",
    revealSurpriseKey: "p1Hook.calc.surprise",
  },
  default: {
    id: "hook_general_predict",
    kind: "predict_choice",
    promptKey: "p1Hook.general.prompt",
    options: [
      { id: "scale", labelKey: "p1Hook.general.optScale" },
      { id: "boundary", labelKey: "p1Hook.general.optBoundary" },
      { id: "invariant", labelKey: "p1Hook.general.optInvariant" },
    ],
    expectedOptionId: "invariant",
    revealMatchKey: "p1Hook.general.match",
    revealSurpriseKey: "p1Hook.general.surprise",
  },
};

export function resolveIntuitionHookPreset(input: {
  samplePackId?: string | null;
  subjectId?: string | null;
}): IntuitionHookPreset {
  if (input.samplePackId && SAMPLE_PACK_HOOK_PRESETS[input.samplePackId]) {
    return SAMPLE_PACK_HOOK_PRESETS[input.samplePackId];
  }
  const subj = (input.subjectId || "").trim().toLowerCase();
  if (subj && SUBJECT_HOOK_PRESETS[subj]) {
    return SUBJECT_HOOK_PRESETS[subj];
  }
  return SUBJECT_HOOK_PRESETS.default;
}

export function evaluateIntuitionHook(
  preset: IntuitionHookPreset,
  selection: string | number,
): { matched: boolean; delta?: number } {
  if (preset.kind === "predict_slider") {
    const guess = Number(selection);
    const actual = preset.actualValue ?? 0;
    const tol = preset.tolerance ?? 5;
    const delta = Math.round(Math.abs(guess - actual));
    return { matched: delta <= tol, delta };
  }
  return { matched: String(selection) === String(preset.expectedOptionId ?? "") };
}
