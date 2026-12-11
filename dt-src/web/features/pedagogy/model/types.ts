import type {
  SchemaEffectiveLearningProfile,
  SchemaLearningProfileResponse,
  SchemaLearningProfileSummary,
  SchemaLearningProfileUpdate,
  SchemaLearningWorldviewPrefs,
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
export type WorldviewPreset = NonNullable<SchemaLearningWorldviewPrefs["preset"]>;
export type FeynmanRhythm = NonNullable<SchemaPedagogyRhythmPrefs["feynman_first"]>;
export type OneBiteRhythm = NonNullable<SchemaPedagogyRhythmPrefs["one_bite"]>;

export type UnifiedLearningProfile = SchemaUnifiedLearningProfile;
export type WorkspaceLearningOverride = SchemaWorkspaceLearningOverride;
export type EffectiveLearningProfile = SchemaEffectiveLearningProfile;
export type LearningProfileSummary = SchemaLearningProfileSummary;
export type LearningProfileResponse = SchemaLearningProfileResponse;
export type LearningProfileUpdate = SchemaLearningProfileUpdate;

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
