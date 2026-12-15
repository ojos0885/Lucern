/**
 * Composer pet: a small pixel scops owl ("澄鸮") with a brass lantern that
 * perches on the chat composer's top edge and mirrors what the composer is
 * doing (typing, waiting on the model, finished, idle).
 *
 * This module is pure: sprite data, the frame builder, and the browser-local
 * on/off preference. Rendering lives in `components/chat/home/ComposerPet`.
 */

import { browserStorage } from "@/shared/storage";

export type ComposerPetActivityPhase =
  | "idle"
  | "reading"
  | "thinking"
  | "drawing"
  | "verifying"
  | "interrupted";

export type ComposerPetMood =
  | "idle"
  | "curious"
  | "thinking"
  | "reading"
  | "drawing"
  | "verifying"
  | "interrupted"
  | "done"
  | "sleep"
  | "love"
  | "carried"
  | "land";

/** Native sprite canvas, in pixel-art cells. Rendered at 3x (75 x 66 CSS px). */
export const PET_GRID_W = 25;
export const PET_GRID_H = 22;
export const PET_SCALE = 3;

const OX = 3;
const OY = 7;

// 16x15 owl. o outline, b body, s wing shade, c facial disc, k pupil,
// w highlight, y beak, p blush, l belly, v belly chevron, f feet.
const BASE = [
  "...oo......oo...",
  "...obo....obo...",
  "...obboooobbo...",
  "..obbbbbbbbbbo..",
  ".obccccbbccccbo.",
  ".occwkcbbcwkcco.",
  ".occkkcyyckkcco.",
  ".obpccbyybccpbo.",
  ".osbbllllllbbso.",
  ".ossblvllvlbsso.",
  ".ossbllvvllbsso.",
  ".ossbllllllbsso.",
  "..osbllllllbso..",
  "...oooooooooo...",
  ".....ff..ff.....",
];

type EyeSet = "open" | "blink" | "happy" | "sleep" | "up" | "down" | "wide";

const EYES: Record<EyeSet, Record<number, string>> = {
  open: {},
  blink: { 5: ".occcccbbccccco.", 6: ".occkkcyyckkcco." },
  happy: { 5: ".occkccbbcckcco.", 6: ".ockckcyyckckco." },
  sleep: { 5: ".ockckcbbckckco.", 6: ".occkccyycckcco." },
  up: { 4: ".obcwkcbbcwkcbo.", 5: ".occkkcbbckkcco.", 6: ".occcccyyccccco." },
  down: { 5: ".occcccbbccccco.", 6: ".occwkcyyckwcco.", 7: ".obpkkbyybkkpbo." },
  // Startled while being carried: eyes three cells tall, glint on top.
  wide: { 4: ".obcwkcbbcwkcbo.", 5: ".occkkcbbckkcco.", 6: ".occkkcyyckkcco." },
};

const GLYPHS = {
  q: [".qq.", "q..q", "...q", "..q.", "....", "..q."],
  zs: ["zzz", ".z.", "zzz"],
  zb: ["zzzz", "..z.", ".z..", "zzzz"],
  spark: ["..a..", "..a..", "aaAaa", "..a..", "..a.."],
  sparkS: [".a.", "aAa", ".a."],
  heart: [".r.r.", "rrrrr", "rrrrr", ".rrr.", "..r.."],
  lamp: ["..L..", ".LLL.", "LghgL", "LghgL", "LgggL", ".LLL."],
  bang: ["q", "q", "q", ".", "q"],
  dust: [".z.", "z.z"],
} as const;

/** Swap single cells in a sprite row (used for wing flaps and dangling feet). */
function withCells(grid: string[], cells: ReadonlyArray<readonly [number, number, string]>): string[] {
  const out = grid.slice();
  for (const [row, col, ch] of cells) {
    const line = out[row];
    if (line === undefined || col < 0 || col >= line.length) continue;
    out[row] = line.slice(0, col) + ch + line.slice(col + 1);
  }
  return out;
}

// Wings beat outward past the body outline while carried.
const WINGS_UP = [
  [5, 0, "o"], [6, 0, "s"], [7, 0, "s"],
  [5, 15, "o"], [6, 15, "s"], [7, 15, "s"],
] as const;
const WINGS_DOWN = [
  [9, 0, "s"], [10, 0, "s"], [11, 0, "o"],
  [9, 15, "s"], [10, 15, "s"], [11, 15, "o"],
] as const;

/** Fixed palette. `z` (sleep glyph) is theme-aware and painted via CSS. */
const PALETTE: Record<string, string> = {
  o: "#6e4b33",
  b: "#c99467",
  s: "#a9744d",
  c: "#f6ead8",
  k: "#3b2a20",
  w: "#ffffff",
  y: "#e9a23b",
  p: "#f2a7a0",
  l: "#ecd6b8",
  v: "#c9a27d",
  f: "#e9a23b",
  L: "#8a5a2b",
  q: "#e0a33a",
  a: "#e8893a",
  A: "#ffd28a",
  r: "#ef8f9a",
};
const LAMP_OFF: Record<string, string> = { g: "#dccbab", h: "#ebe0cb" };
const LAMP_ON: Record<string, string> = { g: "#f6c25b", h: "#fff4cf" };

/** One horizontal run of same-coloured cells. `fill: null` = theme ink (CSS). */
export interface PetRun {
  x: number;
  y: number;
  w: number;
  fill: string | null;
  opacity: number;
}

export interface PetFrame {
  runs: PetRun[];
  /** Lantern halo strength, 0 = off. */
  glow: number;
}

function pushGrid(
  out: PetRun[],
  grid: readonly string[],
  x: number,
  y: number,
  palette: Record<string, string>,
  opacity = 1,
) {
  if (opacity <= 0) return;
  grid.forEach((row, r) => {
    let c = 0;
    while (c < row.length) {
      const ch = row[c];
      if (ch === ".") {
        c += 1;
        continue;
      }
      let end = c + 1;
      while (end < row.length && row[end] === ch) end += 1;
      if (ch === "z") {
        out.push({ x: x + c, y: y + r, w: end - c, fill: null, opacity });
      } else if (palette[ch]) {
        out.push({ x: x + c, y: y + r, w: end - c, fill: palette[ch], opacity });
      }
      c = end;
    }
  });
}

function owlGrid(eyes: EyeSet): string[] {
  const grid = BASE.slice();
  for (const [row, line] of Object.entries(EYES[eyes])) grid[Number(row)] = line;
  return grid;
}

/**
 * Build the frame for `mood` at animation tick `t` (one tick = 100 ms).
 * `moodStart` is the tick the current mood began, so one-shot effects
 * (the heart float) start from their first frame.
 */
export function buildPetFrame(
  mood: ComposerPetMood,
  t: number,
  moodStart = 0,
  options?: { lateNight?: boolean },
): PetFrame {
  const runs: PetRun[] = [];
  const fx: PetRun[] = [];
  let eyes: EyeSet = "open";
  let dy = 0;
  let lit = false;
  let glow = 0;
  // Blink for 2 of every 42 ticks; tick 0 stays open so a frozen frame looks awake.
  const blink = t % 42 >= 40;

  if (mood === "idle") {
    eyes = blink ? "blink" : "open";
    if (options?.lateNight) {
      lit = true;
      glow = 0.34 + 0.06 * Math.sin(t * 0.25);
    }
  } else if (mood === "curious") {
    eyes = blink ? "blink" : "open";
    pushGrid(fx, GLYPHS.q, 17, Math.floor(t / 5) % 2, PALETTE);
  } else if (mood === "thinking") {
    eyes = "up";
    lit = true;
    glow = 0.55 + 0.22 * Math.sin(t * 0.9) + 0.08 * Math.sin(t * 2.3);
    const dots = Math.floor(t / 4) % 4;
    for (let i = 0; i < dots; i += 1) fx.push({ x: 8 + i * 2, y: 4, w: 1, fill: null, opacity: 1 });
  } else if (mood === "reading") {
    eyes = blink ? "blink" : "down";
    lit = true;
    glow = 0.68 + 0.12 * Math.sin(t * 0.5);
    const glintX = 19 + (Math.floor(t / 6) % 2);
    fx.push({ x: glintX, y: 12, w: 1, fill: PALETTE.A, opacity: 0.85 });
    fx.push({ x: glintX + 1, y: 11, w: 1, fill: PALETTE.a, opacity: 0.6 });
  } else if (mood === "drawing") {
    eyes = blink ? "blink" : "open";
    lit = true;
    glow = 0.62 + 0.16 * Math.sin(t * 0.8);
    const leftSpark = Math.floor(t / 5) % 2 === 0;
    pushGrid(fx, GLYPHS.sparkS, leftSpark ? 1 : 19, leftSpark ? 5 : 2, PALETTE, 0.9);
  } else if (mood === "verifying") {
    eyes = blink ? "blink" : "open";
    lit = true;
    glow = 0.72;
    if (Math.floor(t / 6) % 2 === 0) {
      pushGrid(fx, GLYPHS.sparkS, 20, 4, PALETTE, 0.75);
    }
  } else if (mood === "interrupted") {
    eyes = blink ? "blink" : "open";
    lit = true;
    glow = 0.42;
    pushGrid(fx, GLYPHS.q, 17, Math.floor(t / 8) % 2, PALETTE, 0.9);
  } else if (mood === "done") {
    eyes = "happy";
    lit = true;
    glow = 0.65;
    dy = t % 16 < 2 ? -1 : 0;
    const big = Math.floor(t / 4) % 2 === 0;
    pushGrid(fx, big ? GLYPHS.spark : GLYPHS.sparkS, big ? 19 : 20, big ? 1 : 2, PALETTE);
    pushGrid(fx, big ? GLYPHS.sparkS : GLYPHS.spark, big ? 1 : 0, big ? 5 : 4, PALETTE);
  } else if (mood === "sleep") {
    eyes = "sleep";
    const p1 = (t % 36) / 36;
    const p2 = ((t + 18) % 36) / 36;
    const fade = (p: number) => (p < 0.75 ? 1 : (1 - p) * 4);
    pushGrid(fx, GLYPHS.zs, 16, 6 - Math.floor(p1 * 4), PALETTE, fade(p1));
    pushGrid(fx, GLYPHS.zb, 19, 3 - Math.floor(p2 * 4), PALETTE, fade(p2));
  } else if (mood === "love") {
    eyes = "happy";
    const q = Math.max(0, t - moodStart) % 16;
    dy = q < 3 ? -1 : 0;
    pushGrid(fx, GLYPHS.heart, 16, 4 - Math.floor(q / 4), PALETTE, q < 12 ? 1 : (16 - q) / 4);
  } else if (mood === "carried") {
    return buildCarriedFrame(t);
  } else if (mood === "land") {
    eyes = "happy";
    const q = Math.max(0, t - moodStart);
    // Puffs drift out and fade over the first few ticks after touchdown.
    const spread = Math.min(2, Math.floor(q / 2));
    const fade = q < 4 ? 1 : Math.max(0, 1 - (q - 4) / 3);
    pushGrid(fx, GLYPHS.dust, 2 - spread, 19, PALETTE, fade);
    pushGrid(fx, GLYPHS.dust, 16 + spread, 19, PALETTE, fade);
  }

  pushGrid(runs, GLYPHS.lamp, 19, 16, { ...PALETTE, ...(lit ? LAMP_ON : LAMP_OFF) });
  const grid = owlGrid(eyes);
  if (mood === "sleep" || (mood === "land" && Math.max(0, t - moodStart) < 2)) {
    // Tuck the feet: the body sinks one cell over the feet row (a sleepy
    // loaf, or the squash of a landing).
    pushGrid(runs, [grid[14]], OX, OY + 14, PALETTE);
    pushGrid(runs, grid.slice(0, 14), OX, OY + 1, PALETTE);
  } else {
    pushGrid(runs, grid, OX, OY + dy, PALETTE);
  }
  runs.push(...fx);
  return { runs, glow: Math.max(0, Math.min(1, glow)) };
}

/**
 * Carried: lifted two cells off the rim with wings beating, startled wide
 * eyes, feet dangling, a "!" and a soft shadow left on the composer edge.
 * The lantern swings in its hand as the owl is moved.
 */
function buildCarriedFrame(t: number): PetFrame {
  const runs: PetRun[] = [];
  const flapUp = Math.floor(t / 2) % 2 === 0;
  const lift = Math.floor(t / 4) % 2 === 0 ? -2 : -3; // gentle hover between wing beats
  let grid = owlGrid("wide");
  grid = withCells(grid, flapUp ? WINGS_UP : WINGS_DOWN);
  // Dangle: feet drop a cell below the body and point down.
  grid = [...grid.slice(0, 14), "................", ".....f....f....."];
  grid[14] = ".....f....f.....";

  // Shadow on the rim where the owl was sitting.
  runs.push({ x: OX + 4, y: PET_GRID_H - 1, w: 8, fill: null, opacity: 0.35 });
  // Lantern hangs one cell higher and sways side to side.
  const sway = [0, 1, 0, -1][Math.floor(t / 2) % 4];
  pushGrid(runs, GLYPHS.lamp, 19 + sway, 14, { ...PALETTE, ...LAMP_ON });
  pushGrid(runs, grid, OX, OY + lift, PALETTE);
  pushGrid(runs, GLYPHS.bang, 17, Math.floor(t / 3) % 2 === 0 ? 1 : 0, PALETTE);
  return { runs, glow: 0.45 };
}

/** Priority order: being carried beats everything, then a pat, then live model work. */
export function resolvePetMood(input: {
  carried?: boolean;
  landing?: boolean;
  petted: boolean;
  busy: boolean;
  justFinished: boolean;
  typing: boolean;
  hovered: boolean;
  sleepy: boolean;
  activityPhase?: ComposerPetActivityPhase;
}): ComposerPetMood {
  if (input.carried) return "carried";
  if (input.landing) return "land";
  if (input.petted) return "love";
  if (input.busy) {
    if (
      input.activityPhase === "reading" ||
      input.activityPhase === "drawing" ||
      input.activityPhase === "verifying"
    ) {
      return input.activityPhase;
    }
    return "thinking";
  }
  if (input.justFinished) return "done";
  if (input.typing || input.hovered) return "curious";
  if (input.activityPhase === "interrupted") return "interrupted";
  if (input.sleepy) return "sleep";
  return "idle";
}

// ---------------------------------------------------------------------------
// Perch position along the composer's top edge (browser-local)
// ---------------------------------------------------------------------------

export const COMPOSER_PET_POSITION_KEY = "lucern-composer-pet-position";
/** Keep the sprite inside the flat run of the 26px corner radius. */
export const PET_EDGE_INSET = 28;
export const PET_DEFAULT_RIGHT = 56;
export const PET_WIDTH = PET_GRID_W * PET_SCALE;

/**
 * Position is stored as a 0..1 ratio along the usable edge (0 = far right),
 * so it survives the composer changing width between window sizes.
 */
export function readComposerPetPosition(): number | null {
  try {
    const raw = browserStorage.readRaw("local", COMPOSER_PET_POSITION_KEY);
    if (raw === null || raw === "") return null;
    const value = Number(raw);
    return Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : null;
  } catch {
    return null;
  }
}

export function writeComposerPetPosition(ratio: number | null): void {
  try {
    if (ratio === null) browserStorage.removeRaw("local", COMPOSER_PET_POSITION_KEY);
    else browserStorage.writeRaw("local", COMPOSER_PET_POSITION_KEY, String(Math.min(1, Math.max(0, ratio))));
  } catch {
    // Optional persistence.
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(COMPOSER_PET_EVENT, { detail: "position" }));
  }
}

/** Usable `right` range for a host of `hostWidth` px. */
export function petRightBounds(hostWidth: number): { min: number; max: number } {
  const min = PET_EDGE_INSET;
  const max = Math.max(min, hostWidth - PET_WIDTH - PET_EDGE_INSET);
  return { min, max };
}

export function petRightFromRatio(ratio: number | null, hostWidth: number): number {
  const { min, max } = petRightBounds(hostWidth);
  if (ratio === null) return Math.min(max, Math.max(min, PET_DEFAULT_RIGHT));
  return min + ratio * (max - min);
}

export function petRatioFromRight(right: number, hostWidth: number): number {
  const { min, max } = petRightBounds(hostWidth);
  if (max <= min) return 0;
  return Math.min(1, Math.max(0, (right - min) / (max - min)));
}

// ---------------------------------------------------------------------------
// Preference (browser-local, default on)
// ---------------------------------------------------------------------------

export const COMPOSER_PET_STORAGE_KEY = "lucern-composer-pet";
const COMPOSER_PET_EVENT = "lucern:composer-pet-change";

export function readComposerPetEnabled(): boolean {
  try {
    return browserStorage.readRaw("local", COMPOSER_PET_STORAGE_KEY) !== "off";
  } catch {
    return true;
  }
}

export function writeComposerPetEnabled(enabled: boolean): void {
  try {
    browserStorage.writeRaw("local", COMPOSER_PET_STORAGE_KEY, enabled ? "on" : "off");
  } catch {
    // Storage is optional; the in-memory event below still updates open views.
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(COMPOSER_PET_EVENT, { detail: enabled }));
  }
}

export function subscribeComposerPet(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (event: StorageEvent) => {
    if (!event.key || event.key.endsWith(COMPOSER_PET_STORAGE_KEY)) listener();
  };
  window.addEventListener(COMPOSER_PET_EVENT, listener);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(COMPOSER_PET_EVENT, listener);
    window.removeEventListener("storage", onStorage);
  };
}
