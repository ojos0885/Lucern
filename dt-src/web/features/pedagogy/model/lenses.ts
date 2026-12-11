import type { CognitiveLensId } from "./types";

export type ComposerSlashCommand =
  | "persona"
  | "language"
  | "analogy"
  | "steelman"
  | "stakes"
  | "diagram"
  | "side";

export interface CognitiveLensDescriptor {
  id: CognitiveLensId;
  slashCommand: "analogy" | "steelman" | "stakes" | "diagram";
  slashToken: string;
  labelKey: string;
  descriptionKey: string;
  promptKey: string;
}

export const COGNITIVE_LENS_DESCRIPTORS: Record<CognitiveLensId, CognitiveLensDescriptor> = {
  analogy: {
    id: "analogy",
    slashCommand: "analogy",
    slashToken: "/analogy",
    labelKey: "pedagogy.lens.analogy.label",
    descriptionKey: "pedagogy.lens.analogy.desc",
    promptKey: "pedagogy.lens.analogy.prompt",
  },
  steelman: {
    id: "steelman",
    slashCommand: "steelman",
    slashToken: "/steelman",
    labelKey: "pedagogy.lens.steelman.label",
    descriptionKey: "pedagogy.lens.steelman.desc",
    promptKey: "pedagogy.lens.steelman.prompt",
  },
  stakes: {
    id: "stakes",
    slashCommand: "stakes",
    slashToken: "/stakes",
    labelKey: "pedagogy.lens.stakes.label",
    descriptionKey: "pedagogy.lens.stakes.desc",
    promptKey: "pedagogy.lens.stakes.prompt",
  },
  visual_sketch: {
    id: "visual_sketch",
    slashCommand: "diagram",
    slashToken: "/diagram",
    labelKey: "pedagogy.lens.diagram.label",
    descriptionKey: "pedagogy.lens.diagram.desc",
    promptKey: "pedagogy.lens.diagram.prompt",
  },
};

export function getOrderedCognitiveLenses(
  materialKind?: "general" | "paper",
): CognitiveLensDescriptor[] {
  if (materialKind === "paper") {
    return [
      COGNITIVE_LENS_DESCRIPTORS.steelman,
      COGNITIVE_LENS_DESCRIPTORS.analogy,
      COGNITIVE_LENS_DESCRIPTORS.stakes,
      COGNITIVE_LENS_DESCRIPTORS.visual_sketch,
    ];
  }
  return [
    COGNITIVE_LENS_DESCRIPTORS.analogy,
    COGNITIVE_LENS_DESCRIPTORS.steelman,
    COGNITIVE_LENS_DESCRIPTORS.stakes,
    COGNITIVE_LENS_DESCRIPTORS.visual_sketch,
  ];
}

export function slashCommandToLensId(command: ComposerSlashCommand): CognitiveLensId | null {
  switch (command) {
    case "analogy":
      return "analogy";
    case "steelman":
      return "steelman";
    case "stakes":
      return "stakes";
    case "diagram":
      return "visual_sketch";
    default:
      return null;
  }
}
