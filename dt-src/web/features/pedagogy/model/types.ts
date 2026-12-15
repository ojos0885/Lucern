import type {
  SchemaEffectiveLearningProfile,
  SchemaLearningProfileSummary,
  SchemaLearningProfileUpdate,
  SchemaPedagogyRhythmPrefs,
  SchemaStructureQuestionRequest,
  SchemaStructureQuestionResponse,
  SchemaUnifiedLearningProfile,
  SchemaVoiceCapabilitiesResponse,
  SchemaWorkspaceLearningOverride,
} from "@/contracts/generated/components";
import type {
  CognitiveLens,
  EffectiveBand,
  EffectiveSubBand,
  FeynmanAction,
  OneBiteAction,
  PedagogyTurnClientConfig,
  Stage1,
  SuggestedDirection,
  TrustPostureMeta,
  TurnPedagogyMeta,
} from "@/contracts/generated/turn-protocol";

export type CognitiveBand = EffectiveBand;
export type CognitiveSubBand = EffectiveSubBand;
export type UiSurfacePreset = "focused_study" | "exam_prep" | "research_studio";
export type PrimaryWorldviewPreset =
  | "game_systems"
  | "music_acoustics"
  | "sports_tactics"
  | "photography_visual"
  | "software_architecture"
  | "cooking_everyday"
  | "finance_strategy"
  | "custom";
export type LegacyWorldviewPreset =
  | "cafe_ops"
  | "clinical_triage"
  | "logistics_supply";
export type WorldviewPreset =
  | "none"
  | PrimaryWorldviewPreset
  | LegacyWorldviewPreset;
export type AnalogyStrength = "off" | "auto" | "frequent";
export type AnalogyFeedbackAction = "helpful" | "swap" | "pure_math";

export interface AnalogyPreferenceTelemetry {
  helpful_count?: number;
  swap_count?: number;
  pure_math_count?: number;
  consecutive_pure_math?: number;
  last_feedback?: "none" | AnalogyFeedbackAction;
}

export interface LearningWorldviewPrefs {
  preset?: WorldviewPreset;
  presets?: WorldviewPreset[];
  custom_domain?: string;
  analogy_strength?: AnalogyStrength;
  analogy_telemetry?: AnalogyPreferenceTelemetry;
}

export type FeynmanRhythm = NonNullable<SchemaPedagogyRhythmPrefs["feynman_first"]>;
export type OneBiteRhythm = NonNullable<SchemaPedagogyRhythmPrefs["one_bite"]>;

export type UnifiedLearningProfile = Omit<
  SchemaUnifiedLearningProfile,
  "learning_worldview"
> & {
  learning_worldview?: LearningWorldviewPrefs;
};
export type WorkspaceLearningOverride = SchemaWorkspaceLearningOverride;
export type EffectiveLearningProfile = Omit<
  SchemaEffectiveLearningProfile,
  "learning_worldview"
> & {
  learning_worldview?: LearningWorldviewPrefs;
};
export type LearningProfileSummary = SchemaLearningProfileSummary;
export interface LearningProfileResponse {
  scope?: "account" | "workspace" | "effective";
  account: UnifiedLearningProfile;
  workspace: WorkspaceLearningOverride;
  effective: EffectiveLearningProfile;
  [key: string]: unknown;
}
export type LearningProfileUpdate = Omit<
  SchemaLearningProfileUpdate,
  "learning_worldview"
> & {
  learning_worldview?: LearningWorldviewPrefs;
  analogy_feedback?: AnalogyFeedbackAction | null;
};

export type {
  PedagogyTurnClientConfig,
  TurnPedagogyMeta,
  TrustPostureMeta,
  FeynmanAction,
  OneBiteAction,
};

export type VoiceCapabilitiesResponse = SchemaVoiceCapabilitiesResponse;
export type StructureQuestionRequest = SchemaStructureQuestionRequest;
export type StructureQuestionResponse = SchemaStructureQuestionResponse;

export type PedagogyStage = Stage1;
export type CognitiveLensId = NonNullable<CognitiveLens>;
export type PaceDirection = NonNullable<SuggestedDirection>;
