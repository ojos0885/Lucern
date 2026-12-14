import {
  LEARNING_HUB,
  MASTERY_HOME,
  PRACTICE_HOME,
  READING_MATERIALS,
  WATCHING_HOME,
} from "@/lib/learning-routes";
import type { Capability } from "@/lib/capability-routes";
import {
  isEntryVisibleInStudio,
  isHiddenInPrimaryNav,
  type SurfaceVisibilityOptions,
} from "@/features/pedagogy/model/surface-visibility";
import type { UiSurfacePreset } from "@/features/pedagogy/model/types";

export type StudioDomainId = "reading" | "practice" | "mastery" | "knowledge";

export interface StudioDomainEntry {
  href: string;
  labelKey: string;
  /** Surfaces allowed under learning policies; omit if unavailable under learner policy. */
  surfaces?: readonly string[];
  requires?: Capability;
  /** Module inventory route for optional exam/study modules. */
  moduleRoute?: string;
  /** Hidden when the user selects Pure Academic study style (default). */
  pureHidden?: boolean;
  /** Hidden unless the user explicitly enables Labs / Extensions (default OFF). */
  labsOnly?: boolean;
  /** Retired from the 5-item primary nav; still reachable via ⌘K and direct URL. */
  hiddenInPrimaryNav?: boolean;
  /** Hidden in desktop single-user mode unless developer extensions are explicitly enabled. */
  geekExtension?: boolean;
}

export interface StudioDomainConfig {
  id: StudioDomainId;
  labelKey: string;
  href: string;
  actionHref: string;
  actionLabelKey: string;
  /** Hidden unless Labs / Extensions toggle is enabled (default OFF). */
  labsOnly?: boolean;
  entries: readonly StudioDomainEntry[];
}

/**
 * Single-Source-of-Truth 4-Entry Converged Core IA (Stage 1 Trunk Slimming):
 * Default sidebar, header breadcrumbs, and Command Palette (⌘K) ALL derive strictly
 * from this configuration, exposing 4 clean flagship entries by default:
 *   1. Study Workbench (`reading`): Unified PDF + Course Video Reading (`/learning/reading/materials`) + Chat (`/chat`)
 *   2. Recall & Review (`practice`): Spaced Practice (`/learning/practice`)
 *   3. Notes (`knowledge`): Study Notebooks (`/notebooks`)
 * Retained power extensions (Mastery Path, Cockpit, Outcomes, Lab,
 * Learning Space / MCP / CLI, My Agents) stay strictly lazy-loaded behind the opt-in
 * Extensions switch (`labsOnly: true`, default OFF).
 * Stripped edge modules (Partners, Calendar, Kanban, Gongkao/Kaoyan/Sprint, Growth,
 * Manim/Remotion, iPad Shell) live on dedicated side/* branches.
 */
export const STUDIO_DOMAINS: readonly StudioDomainConfig[] = [
  {
    id: "reading",
    labelKey: "studio.domain.reading",
    href: READING_MATERIALS,
    actionHref: "/chat",
    actionLabelKey: "navigation.newChat",
    entries: [
      { href: "/chat", labelKey: "Chat", surfaces: ["chat"], requires: "llm" },
      { href: READING_MATERIALS, labelKey: "Immersive Reading", surfaces: ["reading"] },
      { href: WATCHING_HOME, labelKey: "Video learning", surfaces: ["reading"], moduleRoute: `${LEARNING_HUB}/reading`, labsOnly: true, hiddenInPrimaryNav: true },
    ],
  },
  {
    id: "practice",
    labelKey: "studio.domain.practice",
    href: PRACTICE_HOME,
    actionHref: PRACTICE_HOME,
    actionLabelKey: "studio.quickPractice",
    entries: [
      { href: MASTERY_HOME, labelKey: "Mastery Path", surfaces: ["chat"], moduleRoute: MASTERY_HOME },
      { href: PRACTICE_HOME, labelKey: "Practice", surfaces: ["chat"], moduleRoute: PRACTICE_HOME },
      { href: LEARNING_HUB, labelKey: "studio.cockpit", surfaces: ["reading", "chat", "books"], requires: "llm", labsOnly: true, hiddenInPrimaryNav: true },
    ],
  },
  {
    id: "knowledge",
    labelKey: "studio.domain.knowledge",
    href: "/notebooks",
    actionHref: "/notebooks",
    actionLabelKey: "studio.openNotebooks",
    entries: [
      { href: "/notebooks", labelKey: "Notebooks" },
      { href: `${LEARNING_HUB}/outcomes`, labelKey: "outputs.title", moduleRoute: `${LEARNING_HUB}/outcomes`, labsOnly: true, hiddenInPrimaryNav: true },
      { href: `${LEARNING_HUB}/lab`, labelKey: "studio.learningLab", labsOnly: true, hiddenInPrimaryNav: true },
      { href: "/space", labelKey: "studio.extensionsSpace", labsOnly: true, hiddenInPrimaryNav: true, geekExtension: true },
    ],
  },
] as const;

const under = (pathname: string, root: string) =>
  pathname === root || pathname.startsWith(`${root}/`);

const PRACTICE_ROOTS = [
  PRACTICE_HOME,
  MASTERY_HOME,
  `${LEARNING_HUB}/new`,
  `${LEARNING_HUB}/lab`,
] as const;

const KNOWLEDGE_ROOTS = [
  `${LEARNING_HUB}/outcomes`,
  "/co-writer",
  "/notebooks",
  "/space",
  "/personalization",
] as const;

const READING_ROOTS = [
  `${LEARNING_HUB}/study`,
  "/chat",
  `${LEARNING_HUB}/reading`,
  WATCHING_HOME,
  `${LEARNING_HUB}/video-browser`,
  "/knowledge-bases",
  "/memory",
] as const;

/** Maps any workspace/utility pathname to the owning Studio domain. */
export function studioDomainForPath(pathname: string): StudioDomainId {
  if (!pathname) return "reading";
  if (pathname === LEARNING_HUB || PRACTICE_ROOTS.some((root) => under(pathname, root))) {
    return "practice";
  }
  if (KNOWLEDGE_ROOTS.some((root) => under(pathname, root))) return "knowledge";
  if (READING_ROOTS.some((root) => under(pathname, root))) return "reading";
  if (under(pathname, LEARNING_HUB)) return "practice";
  return "reading";
}

export function entryVisibleInStudio(
  entry: StudioDomainEntry,
  options: {
    allowedSurfaces: readonly string[] | null;
    isModuleAvailable?: (route: string) => boolean;
    studyStyle?: "pure" | "partner";
    labsExtensions?: boolean;
    hideGeekExtensions?: boolean;
    uiSurfacePreset?: UiSurfacePreset | null;
    includeSurfaceFolded?: boolean;
  },
): boolean {
  if (options.hideGeekExtensions && entry.geekExtension) {
    return false;
  }
  const hasSurfaceOptions =
    options.uiSurfacePreset !== undefined ||
    options.includeSurfaceFolded !== undefined;
  const isSurfaceManagedEntry = entry.href === "/learning/lab";
  if (hasSurfaceOptions && isSurfaceManagedEntry) {
    if (!options.labsExtensions) {
      const surfaceOptions: SurfaceVisibilityOptions = {
        uiSurfacePreset: options.uiSurfacePreset ?? "exam_prep",
        includeSurfaceFolded: options.includeSurfaceFolded,
      };
      if (!isEntryVisibleInStudio(entry.href, surfaceOptions)) {
        return false;
      }
    }
  } else if (!options.labsExtensions && (entry.labsOnly || entry.hiddenInPrimaryNav || isHiddenInPrimaryNav(entry.href))) {
    return false;
  }
  if (options.studyStyle === "pure" && entry.pureHidden) {
    return false;
  }
  if (options.isModuleAvailable && entry.moduleRoute && !options.isModuleAvailable(entry.moduleRoute)) {
    return false;
  }
  if (options.allowedSurfaces !== null) {
    if (!entry.surfaces?.length) return false;
    return entry.surfaces.some((surface) => options.allowedSurfaces!.includes(surface));
  }
  return true;
}

export function visibleStudioDomains(options: {
  allowedSurfaces: readonly string[] | null;
  isModuleAvailable?: (route: string) => boolean;
  studyStyle?: "pure" | "partner";
  labsExtensions?: boolean;
  hideGeekExtensions?: boolean;
  uiSurfacePreset?: UiSurfacePreset | null;
  includeSurfaceFolded?: boolean;
}): Array<StudioDomainConfig & { visibleEntries: StudioDomainEntry[] }> {
  return STUDIO_DOMAINS.filter((domain) => options.labsExtensions || !domain.labsOnly)
    .map((domain) => ({
      ...domain,
      visibleEntries: domain.entries.filter((entry) => entryVisibleInStudio(entry, options)),
    }))
    .filter((domain) => domain.visibleEntries.length > 0);
}
