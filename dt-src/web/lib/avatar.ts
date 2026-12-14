/**
 * Pure avatar logic — marker parsing and the deterministic fallback.
 *
 * The marker format (persisted in the user record) is:
 *   ""                    — deterministic icon+color derived from the username
 *   "icon:<name>:<color>" — an explicitly picked icon and color (keys below)
 *   "img:<version>"       — an uploaded image served from /api/auth/avatar
 *
 * Kept free of React/lucide imports so node unit tests can pin the behavior;
 * the UserAvatar component maps icon names to lucide components on top.
 */

// Same curated icon set as SessionAvatar, so the app keeps one visual voice.
// Order matters: the fallback hash indexes into this list, so reordering or
// removing entries silently reassigns every user's fallback avatar.
export const AVATAR_ICON_NAMES: readonly string[] = [
  "sparkles",
  "sprout",
  "leaf",
  "feather",
  "cloud",
  "droplet",
  "sun",
  "moon",
  "flame",
  "star",
  "heart",
  "lightbulb",
  "compass",
  "cherry",
  "cookie",
  "music",
];

// Fixed hexes (not theme variables) so a user's chosen color reads the same
// across Light/Dark/Snow/Glass themes; all carry white icons at 4.5:1+.
export const AVATAR_COLORS: Record<string, string> = {
  violet: "#7c5fd3",
  blue: "#3f7cc8",
  teal: "#2a9d8f",
  green: "#4f9d4f",
  amber: "#c98a2d",
  rose: "#d05c7c",
  slate: "#6b7a8c",
  pink: "#bb5fb2",
};

export const AVATAR_COLOR_NAMES = Object.keys(AVATAR_COLORS);

export const WATERCOLOR_AVATAR_IDS = [
  "owl",
  "cat",
  "fox",
  "shiba",
  "lantern",
  "compass",
  "fern",
  "quill",
] as const;

export type WatercolorAvatarId = (typeof WATERCOLOR_AVATAR_IDS)[number];

/** Traditional mineral paper-ink tones for monogram bookplate seals (>= 4.5:1 with white ink). */
export const SEAL_COLORS: Record<string, string> = {
  cinnabar: "#b33b2e",
  ink: "#2c2a29",
  ochre: "#a84b18",
  cobalt: "#275279",
  bamboo: "#25684d",
  indigo: "#3b4b72",
};

export const SEAL_COLOR_NAMES = Object.keys(SEAL_COLORS);

export function watercolorAvatarSrc(id: WatercolorAvatarId): string {
  return `/avatars/watercolor/${id}.webp`;
}

export function extractSealMonogram(name: string): string {
  const cleaned = (name || "").trim();
  if (!cleaned) return "澄";
  const first = Array.from(cleaned)[0] || "澄";
  return /[a-z]/i.test(first) ? first.toUpperCase() : first;
}

export const STORYBOOK_PRESET_NAMES: readonly string[] = [
  ...AVATAR_ICON_NAMES,
];

// Cheap, stable FNV-1a hash (same as SessionAvatar) so a username always maps
// to the same fallback icon/color without anything persisted.
function hashString(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export function fallbackAvatarFor(username: string): {
  icon: string;
  color: string;
} {
  const hash = hashString(username || "user");
  return {
    icon: AVATAR_ICON_NAMES[hash % AVATAR_ICON_NAMES.length],
    // ">>>" not ">>": a signed shift of a hash >= 2^31 yields a negative
    // index, which would silently drop the background color entirely.
    color: AVATAR_COLOR_NAMES[(hash >>> 4) % AVATAR_COLOR_NAMES.length],
  };
}

export type AvatarDescriptor =
  | { kind: "image"; version: string }
  | { kind: "local-image"; version: string }
  | { kind: "watercolor"; preset: WatercolorAvatarId }
  | { kind: "seal"; color: string }
  | { kind: "storybook"; preset: string }
  | { kind: "icon"; icon: string; color: string }
  | { kind: "fallback" };

const ICON_MARKER_RE = /^icon:([a-z0-9-]+):([a-z0-9-]+)$/;
const PRESET_MARKER_RE = /^preset:([a-z0-9-]+)$/;
const WATERCOLOR_MARKER_RE = /^watercolor:([a-z0-9-]+)$/;
const SEAL_MARKER_RE = /^seal:([a-z0-9-]+)$/;
const LOCAL_IMG_MARKER_RE = /^local-img:([a-zA-Z0-9_-]{1,32})$/;

/**
 * Classify an avatar marker. Unknown icon/color names (e.g. from a stale or
 * hand-edited user record) degrade to the deterministic fallback instead of
 * rendering a broken avatar.
 */
export function parseAvatarMarker(
  marker: string | null | undefined,
): AvatarDescriptor {
  const value = (marker ?? "").trim();
  if (value.startsWith("img:")) {
    return { kind: "image", version: value.slice(4) };
  }
  const localImgMatch = LOCAL_IMG_MARKER_RE.exec(value);
  if (localImgMatch) {
    return { kind: "local-image", version: localImgMatch[1] };
  }
  const wcMatch = WATERCOLOR_MARKER_RE.exec(value);
  if (
    wcMatch &&
    (WATERCOLOR_AVATAR_IDS as readonly string[]).includes(wcMatch[1])
  ) {
    return {
      kind: "watercolor",
      preset: wcMatch[1] as WatercolorAvatarId,
    };
  }
  const sealMatch = SEAL_MARKER_RE.exec(value);
  if (sealMatch && SEAL_COLORS[sealMatch[1]]) {
    return { kind: "seal", color: sealMatch[1] };
  }
  const presetMatch = PRESET_MARKER_RE.exec(value);
  if (presetMatch && STORYBOOK_PRESET_NAMES.includes(presetMatch[1])) {
    return { kind: "storybook", preset: presetMatch[1] };
  }
  const match = ICON_MARKER_RE.exec(value);
  if (match) {
    if (match[2] === "storybook" && STORYBOOK_PRESET_NAMES.includes(match[1])) {
      return { kind: "storybook", preset: match[1] };
    }
    if (AVATAR_ICON_NAMES.includes(match[1]) && AVATAR_COLORS[match[2]]) {
      return { kind: "icon", icon: match[1], color: match[2] };
    }
  }
  return { kind: "fallback" };
}
