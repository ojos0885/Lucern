import type { CognitiveBand, UiSurfacePreset } from "./types";

export type SurfaceVisibility = "visible" | "folded" | "hidden";

export type CapabilitySurfaceId =
  | "reading_core"
  | "review_home"
  | "math_lab"
  | "bib_import"
  | "paper_library"
  | "paper_workbench"
  | "co_writer"
  | "turn_micro_check"
  | "sidebar_due_badge";

export interface SurfaceContextSignals {
  hasPapers?: boolean;
  materialKind?: "general" | "paper";
  formulaSelected?: boolean;
  isPaperDoc?: boolean;
  explicitCoach?: boolean;
}

export interface SurfaceVisibilityOptions {
  uiSurfacePreset?: UiSurfacePreset | null;
  includeSurfaceFolded?: boolean;
  context?: SurfaceContextSignals;
}

export function resolveEffectiveUiPreset(
  profile?: {
    cognitive_band?: CognitiveBand | null;
    ui_surface_preset?: UiSurfacePreset | null;
  } | null,
): UiSurfacePreset {
  if (
    profile?.ui_surface_preset === "focused_study" ||
    profile?.ui_surface_preset === "exam_prep"
  ) {
    return profile.ui_surface_preset;
  }
  if (profile?.ui_surface_preset === "research_studio") {
    return "exam_prep";
  }
  if (profile?.cognitive_band === "foundational") {
    return "focused_study";
  }
  if (profile?.cognitive_band === "research_pro") {
    return "exam_prep";
  }
  return "exam_prep";
}

const V: Record<string, SurfaceVisibility> = { V: "visible", F: "folded", H: "hidden" };
const row = (code: string): Readonly<Record<UiSurfacePreset, SurfaceVisibility>> => ({
  focused_study: V[code[0]],
  exam_prep: V[code[1]],
  research_studio: V[code[2]],
});

export const CAPABILITY_VISIBILITY_MAP: Readonly<
  Record<CapabilitySurfaceId, Readonly<Record<UiSurfacePreset, SurfaceVisibility>>>
> = {
  reading_core: row("VVV"),
  review_home: row("VVV"),
  math_lab: row("VFF"),
  bib_import: row("HHH"),
  paper_library: row("HHH"),
  paper_workbench: row("HHH"),
  co_writer: row("HHH"),
  turn_micro_check: row("VVF"),
  sidebar_due_badge: row("HVH"),
} as const;

export function isSurfaceVisible(
  id: CapabilitySurfaceId,
  options?: SurfaceVisibilityOptions,
): SurfaceVisibility {
  const rawPreset = options?.uiSurfacePreset;
  const preset: UiSurfacePreset =
    rawPreset === "research_studio" ? "exam_prep" : (rawPreset ?? "exam_prep");
  let visibility: SurfaceVisibility = CAPABILITY_VISIBILITY_MAP[id][preset];
  const ctx = options?.context;

  if (ctx) {
    if (id === "math_lab" && ctx.formulaSelected) {
      visibility = "visible";
    } else if (id === "turn_micro_check" && ctx.explicitCoach) {
      visibility = "visible";
    }
  }

  // `sidebar_due_badge` is intentionally `hidden` in focused_study/research_studio and
  // never force-enabled by `includeSurfaceFolded`.
  if (visibility === "folded" && options?.includeSurfaceFolded) {
    return "visible";
  }

  return visibility;
}

const STUDIO_ROUTE_TO_SURFACE: Readonly<Record<string, CapabilitySurfaceId>> = {
  "/learning/lab": "math_lab",
  lab: "math_lab",
  "/co-writer": "co_writer",
  "/learning/practice": "review_home",
  practice: "review_home",
  "/learning/reading/materials": "reading_core",
  reading: "reading_core",
  "/chat": "reading_core",
  "/notebooks": "reading_core",
};

export const RETIRED_PRIMARY_NAV_PREFIXES = [
  "/learning/lab",
  "/co-writer",
  "/learning/outcomes",
  "/space",
  "/memory",
  "/personalization",
] as const;

export function isHiddenInPrimaryNav(href: string): boolean {
  const clean = href.split(/[?#]/, 1)[0].trim();
  return RETIRED_PRIMARY_NAV_PREFIXES.some(
    (prefix) => clean === prefix || clean.startsWith(`${prefix}/`),
  );
}

export function isEntryVisibleInStudio(
  domainId: string,
  options?: SurfaceVisibilityOptions,
): boolean {
  const k = domainId.trim();
  const surface =
    k in CAPABILITY_VISIBILITY_MAP
      ? (k as CapabilitySurfaceId)
      : STUDIO_ROUTE_TO_SURFACE[k];
  if (
    surface === "co_writer" ||
    surface === "paper_workbench" ||
    surface === "bib_import" ||
    surface === "paper_library"
  ) {
    return false;
  }
  if (!options?.includeSurfaceFolded && isHiddenInPrimaryNav(k)) {
    return false;
  }
  if (!options?.uiSurfacePreset) return true;
  return surface ? isSurfaceVisible(surface, options) === "visible" : true;
}
