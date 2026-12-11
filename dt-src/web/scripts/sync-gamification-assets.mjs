#!/usr/bin/env node
/**
 * TARN Gamification Visual Asset Ingestion, Auto-Matting & Registry Sync Tool
 *
 * Usage:
 *   1) Fast registry refresh (scans public/assets/gamification -> updates lib/gamification-assets.generated.ts):
 *      npm --prefix dt-src/web run sync:gamification
 *
 *   2) Auto-import, normalize, flood-fill matte & mount raw AI-generated images from any folder:
 *      npm --prefix dt-src/web run sync:gamification -- --source "D:/GeneratedImages"
 *
 *   Optional flags:
 *      --no-matte     Disable automatic flat-white border/center flood-fill alpha matting
 *      --init-dirs    Pre-create all target subdirectories under public/assets/gamification/
 *      --status       Print detailed per-module completion & missing-file report
 */

import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WEB_ROOT = path.resolve(__dirname, "..");
const PUBLIC_GAMIFICATION_DIR = path.join(WEB_ROOT, "public", "assets", "gamification");
const GENERATED_TS_PATH = path.join(WEB_ROOT, "lib", "gamification-assets.generated.ts");

const PRESET_ICONS = [
  "sparkles", "sprout", "leaf", "feather", "cloud", "droplet", "sun", "moon",
  "flame", "star", "heart", "lightbulb", "compass", "cherry", "cookie", "music",
];

const VISIBLE_ACHIEVEMENTS = [
  "on_time_scholar", "weekly_rhythm", "daily_closer", "steady_days", "rhythm_domain_master",
  "fallacy_hunter", "xp_milestone", "streak_artisan", "review_refiner", "reasoning_domain_master",
  "humanities_wanderer", "deep_reader", "note_collector", "domain_explorer", "keepsake_curator",
  "pact_companion", "bond_circle", "deep_kindred", "quest_executor", "expression_domain_master",
];

const HIDDEN_ACHIEVEMENTS = [
  "early_ink", "midnight_lamp", "dawn_dusk_echo", "steady_shield",
  "deep_diver", "gentle_return", "polymath_resonance", "flawless_trilogy",
  "fate_rewriter", "weekend_oasis", "council_of_three", "golden_resonance",
  "silent_monk", "aesthetic_collector", "century_day", "three_paths",
];

/** Build the complete 241-file canonical asset specification table (M01–M08). */
export function buildGamificationCatalog() {
  /** @type {Array<{code: string, module: string, assetId: string, relPath: string, width: number, height: number, mode: 'transparent' | 'hollow_frame' | 'cover', aliases?: string[]}>} */
  const items = [];
  const pad = (n) => String(n).padStart(2, "0");

  // M01 (20 items)
  items.push(
    { code: "M01-01", module: "M01", assetId: "brand_tarn_crest", relPath: "brand/tarn_master_crest.png", width: 1024, height: 1024, mode: "transparent" },
    { code: "M01-02", module: "M01", assetId: "assistant_dito_tutor", relPath: "assistants/dito_tutor_avatar.png", width: 1024, height: 1024, mode: "cover" },
    { code: "M01-03", module: "M01", assetId: "assistant_whisper_counselor", relPath: "assistants/whisper_counselor_avatar.png", width: 1024, height: 1024, mode: "cover" },
    { code: "M01-04", module: "M01", assetId: "scholar_admin_shield", relPath: "avatars/admin_guardian_shield.png", width: 512, height: 512, mode: "transparent" },
  );
  PRESET_ICONS.forEach((icon, idx) => {
    items.push({
      code: `M01-${pad(5 + idx)}`,
      module: "M01",
      assetId: `user_avatar_${icon}`,
      relPath: `avatars/presets/${icon}.png`,
      width: 1024,
      height: 1024,
      mode: "cover",
    });
  });

  // M02 (6 hollow-center frames)
  const frames = [
    ["M02-01", "frame_none", "frames/frame_none_porcelain.png"],
    ["M02-02", "frame_cobalt_ring", "frames/frame_cobalt_ring.png"],
    ["M02-03", "frame_amber_wreath", "frames/frame_amber_wreath.png"],
    ["M02-04", "frame_frost_prism", "frames/frame_frost_prism.png"],
    ["M02-05", "frame_gold_laurel", "frames/frame_gold_laurel.png"],
    ["M02-06", "frame_starlight_crown", "frames/frame_starlight_crown.png"],
  ];
  for (const [code, assetId, relPath] of frames) {
    items.push({ code, module: "M02", assetId, relPath, width: 1024, height: 1024, mode: "hollow_frame" });
  }

  // M03 (5 partners × 6 + 7 roles + 4 personas = 41 items)
  const partners = ["linyu", "suhe", "vesper", "aqi", "qiling"];
  let m03Idx = 1;
  for (const slug of partners) {
    items.push(
      { code: `M03-${pad(m03Idx++)}`, module: "M03", assetId: `partner_${slug}_portrait`, relPath: `partners/${slug}/portrait_card.png`, width: 1024, height: 1365, mode: "cover" },
      { code: `M03-${pad(m03Idx++)}`, module: "M03", assetId: `partner_${slug}_avatar_idle`, relPath: `partners/${slug}/avatar_idle.png`, width: 1024, height: 1024, mode: "cover", aliases: [`partner_${slug}_avatar`] },
      { code: `M03-${pad(m03Idx++)}`, module: "M03", assetId: `partner_${slug}_avatar_delight`, relPath: `partners/${slug}/avatar_delight.png`, width: 1024, height: 1024, mode: "cover" },
      { code: `M03-${pad(m03Idx++)}`, module: "M03", assetId: `partner_${slug}_avatar_alert`, relPath: `partners/${slug}/avatar_alert.png`, width: 1024, height: 1024, mode: "cover" },
      { code: `M03-${pad(m03Idx++)}`, module: "M03", assetId: `partner_${slug}_avatar_sigh`, relPath: `partners/${slug}/avatar_sigh.png`, width: 1024, height: 1024, mode: "cover" },
      { code: `M03-${pad(m03Idx++)}`, module: "M03", assetId: `partner_${slug}_token`, relPath: `partners/${slug}/pact_token.png`, width: 512, height: 512, mode: "transparent" },
    );
  }
  for (const role of ["guided", "direct", "review", "diagnostic", "teachback", "planner", "examiner"]) {
    items.push({
      code: `M03-${pad(m03Idx++)}`,
      module: "M03",
      assetId: `role_${role}`,
      relPath: `partners/roles/role_${role}.png`,
      width: 1024,
      height: 1024,
      mode: "cover",
    });
  }
  for (const persona of ["teacher", "peer", "research_assistant", "classic_custom"]) {
    items.push({
      code: `M03-${pad(m03Idx++)}`,
      module: "M03",
      assetId: `persona_${persona}`,
      relPath: `partners/personas/persona_${persona}.png`,
      width: persona === "classic_custom" ? 1024 : 512,
      height: persona === "classic_custom" ? 1024 : 512,
      mode: "cover",
    });
  }

  // M04 (31 items)
  const ranks = [
    ["M04-01", "rank_lv1_spark"],
    ["M04-02", "rank_lv2_compass"],
    ["M04-03", "rank_lv3_shield"],
    ["M04-04", "rank_lv4_crown"],
    ["M04-05", "rank_lv5_gem"],
    ["M04-06", "rank_lv6_flame"],
    ["M04-07", "rank_lv7_orbit"],
    ["M04-08", "rank_lv8_star"],
  ];
  for (const [code, id] of ranks) {
    items.push({ code, module: "M04", assetId: id, relPath: `ranks/${id}.png`, width: 1024, height: 1024, mode: "transparent" });
  }
  items.push(
    { code: "M04-09", module: "M04", assetId: "rank_subtier_pip", relPath: "ranks/rank_subtier_pip.png", width: 512, height: 512, mode: "transparent" },
    { code: "M04-10", module: "M04", assetId: "rank_prestige_seal", relPath: "ranks/rank_prestige_seal.png", width: 1024, height: 1024, mode: "transparent" },
    { code: "M04-11", module: "M04", assetId: "chronicle_origin_crest", relPath: "ranks/chronicle_origin_crest.png", width: 1024, height: 1024, mode: "transparent" },
  );
  const domains = ["humanities", "reasoning", "reading", "expression", "rhythm"];
  domains.forEach((dom, i) => {
    items.push({ code: `M04-${pad(12 + i)}`, module: "M04", assetId: `domain_${dom}`, relPath: `domains/domain_${dom}.png`, width: 1024, height: 1024, mode: "transparent" });
  });
  for (let lv = 1; lv <= 7; lv++) {
    items.push({ code: `M04-${pad(16 + lv)}`, module: "M04", assetId: `eureka_lv${lv}`, relPath: `eurekas/eureka_lv${lv}.png`, width: 512, height: 512, mode: "transparent" });
  }
  const archetypes = ["fresh_ink", "polymath", "chronokeeper", "annotator", "dialectician", "night_archivist", "seeker"];
  archetypes.forEach((arch, i) => {
    items.push({ code: `M04-${pad(24 + i)}`, module: "M04", assetId: `archetype_${arch}`, relPath: `archetypes/archetype_${arch}.png`, width: 1024, height: 1536, mode: "cover" });
  });
  items.push({ code: "M04-31", module: "M04", assetId: "archetype_radar_core", relPath: "archetypes/radar_center_astrolabe.png", width: 1024, height: 1024, mode: "transparent" });

  // M05 (20 × 3 = 60 items)
  VISIBLE_ACHIEVEMENTS.forEach((ach, idx) => {
    const code = `M05-${pad(1 + idx)}`;
    items.push(
      {
        code: `${code}-T1`,
        module: "M05",
        assetId: `ach_vis_${ach}_t1_bronze`,
        relPath: `achievements/visible/${ach}_t1_bronze.png`,
        width: 1024,
        height: 1024,
        mode: "transparent",
        aliases: [`${ach}_bronze`, `${code.toLowerCase()}_bronze`, `${code.toLowerCase()}_t1`],
      },
      {
        code: `${code}-T2`,
        module: "M05",
        assetId: `ach_vis_${ach}_t2_silver`,
        relPath: `achievements/visible/${ach}_t2_silver.png`,
        width: 1024,
        height: 1024,
        mode: "transparent",
        aliases: [`${ach}_silver`, `${code.toLowerCase()}_silver`, `${code.toLowerCase()}_t2`],
      },
      {
        code: `${code}-T3`,
        module: "M05",
        assetId: `ach_vis_${ach}_t3_gold`,
        relPath: `achievements/visible/${ach}_t3_gold.png`,
        width: 1024,
        height: 1024,
        mode: "transparent",
        aliases: [`ach_vis_${ach}`, ach, `${ach}_gold`, code.toLowerCase(), `${code.toLowerCase()}_gold`, `${code.toLowerCase()}_t3`],
      },
    );
  });

  // M06 (28 items)
  items.push(
    { code: "M06-01", module: "M06", assetId: "ach_hid_locked_secret", relPath: "achievements/hidden/locked_secret_envelope.png", width: 1024, height: 1024, mode: "transparent" },
    { code: "M06-02", module: "M06", assetId: "ach_hid_locked_mythic", relPath: "achievements/hidden/locked_mythic_monolith.png", width: 1024, height: 1024, mode: "transparent" },
  );
  HIDDEN_ACHIEVEMENTS.forEach((hid, idx) => {
    items.push({
      code: `M06-${pad(3 + idx)}`,
      module: "M06",
      assetId: `ach_hid_${hid}`,
      relPath: `achievements/hidden/${hid}.png`,
      width: 1024,
      height: 1024,
      mode: "transparent",
    });
  });
  const seals = [
    ["M06-19", "seal_rhythm_forged"],
    ["M06-20", "seal_rhythm_gilded"],
    ["M06-21", "seal_mastery_forged"],
    ["M06-22", "seal_mastery_gilded"],
    ["M06-23", "seal_exploration_forged"],
    ["M06-24", "seal_exploration_gilded"],
    ["M06-25", "seal_partner_forged"],
    ["M06-26", "seal_partner_gilded"],
    ["M06-27", "seal_grand_forged"],
    ["M06-28", "seal_grand_platinum"],
  ];
  for (const [code, id] of seals) {
    items.push({ code, module: "M06", assetId: id, relPath: `seals/${id}.png`, width: 1024, height: 1024, mode: "transparent" });
  }

  // M07 (21 items)
  const relics = ["feynman_ruler", "mistake_inkstone", "twin_compass", "socrates_watch", "golden_astrolabe", "scholars_seal"];
  relics.forEach((rel, idx) => {
    items.push({ code: `M07-${pad(1 + idx)}`, module: "M07", assetId: `relic_${rel}`, relPath: `relics/relic_${rel}.png`, width: 1024, height: 1024, mode: "transparent", aliases: [rel] });
  });
  const themes = ["porcelain", "cobalt_mist", "amber_study", "frost_aurora", "celadon_silk", "gilded_study", "celestial_orbit", "deep_cosmos"];
  themes.forEach((th, idx) => {
    items.push({ code: `M07-${pad(7 + idx)}`, module: "M07", assetId: `theme_${th}`, relPath: `themes/theme_${th}.png`, width: 1536, height: 512, mode: "cover", aliases: [th] });
  });
  const sounds = ["crisp", "silent", "porcelain", "pen_paper", "frost_chime", "guqin", "starlight_bell"];
  sounds.forEach((snd, idx) => {
    items.push({ code: `M07-${pad(15 + idx)}`, module: "M07", assetId: `sound_${snd}`, relPath: `sounds/sound_${snd}.png`, width: 512, height: 512, mode: "cover" });
  });

  // M08 (34 items)
  const bookmarks = ["bm_socrates", "bm_silk", "bm_feynman", "bm_ink"];
  bookmarks.forEach((bm, idx) => {
    items.push({ code: `M08-${pad(1 + idx)}`, module: "M08", assetId: `keepsake_${bm}`, relPath: `keepsakes/bookmarks/${bm}.png`, width: 512, height: 1536, mode: "transparent", aliases: [bm] });
  });
  items.push(
    { code: "M08-05", module: "M08", assetId: "keepsake_postcard_weekly", relPath: "keepsakes/postcards/postcard_weekly_rhythm.png", width: 1536, height: 1024, mode: "cover" },
    { code: "M08-06", module: "M08", assetId: "keepsake_postcard_levelup", relPath: "keepsakes/postcards/postcard_levelup_milestone.png", width: 1536, height: 1024, mode: "cover" },
    { code: "M08-07", module: "M08", assetId: "keepsake_partner_letter", relPath: "keepsakes/letters/partner_letter_stationery.png", width: 1536, height: 1152, mode: "cover" },
    { code: "M08-08", module: "M08", assetId: "keepsake_seal_scroll", relPath: "keepsakes/scrolls/daily_seal_scroll.png", width: 1536, height: 1024, mode: "transparent" },
  );
  domains.forEach((dom, idx) => {
    items.push({ code: `M08-${pad(9 + idx)}`, module: "M08", assetId: `specimen_${dom}`, relPath: `keepsakes/specimens/specimen_${dom}.png`, width: 1024, height: 1024, mode: "transparent" });
  });
  const rituals = [
    "quest_slot_start", "quest_slot_think", "quest_slot_close", "quest_reroll_lots",
    "chest_daily_closed", "chest_daily_open", "chest_weekly_closed", "chest_weekly_open",
    "shield_focus_intact", "shield_focus_cracked", "token_rest_day_tea",
    "synergy_golden_window", "synergy_skylight_attunement", "ceremony_daily_seal_stamp",
  ];
  rituals.forEach((rit, idx) => {
    const size = rit.startsWith("chest_") ? 1024 : 512;
    items.push({ code: `M08-${pad(14 + idx)}`, module: "M08", assetId: rit, relPath: `rituals/${rit}.png`, width: size, height: size, mode: "transparent" });
  });
  const panos = ["spring_dawn", "summer_night", "autumn_dusk", "winter_noon"];
  panos.forEach((p, idx) => {
    items.push({ code: `M08-${pad(28 + idx)}`, module: "M08", assetId: `pond_pano_${p}`, relPath: `pond/pond_pano_${p}.png`, width: 1920, height: 820, mode: "cover" });
  });
  const sprites = ["origami_skiff", "lantern_tea_table", "twin_armillary"];
  sprites.forEach((sp, idx) => {
    items.push({ code: `M08-${pad(32 + idx)}`, module: "M08", assetId: `pond_sprite_${sp}`, relPath: `pond/sprites/sprite_${sp}.png`, width: 1024, height: 1024, mode: "transparent" });
  });

  return items;
}

export const GAMIFICATION_CATALOG = buildGamificationCatalog();

function normalizeKey(str) {
  return String(str || "")
    .trim()
    .toLowerCase()
    .replace(/\\/g, "/")
    .replace(/\.[a-z0-9]+$/i, "")
    .replace(/^[\[\(\s]+|[\]\)\s]+$/g, "")
    .replace(/[-\s]+/g, "_");
}

/**
 * Match a candidate source file path against the 241-item catalog.
 * Supports relative target paths, basenames, assetIds, and [M0X-XX] prefixes.
 */
export function matchCatalogItem(sourceFilePath, sourceRoot = "") {
  const rel = sourceRoot
    ? path.relative(sourceRoot, sourceFilePath).replace(/\\/g, "/")
    : path.basename(sourceFilePath);
  const relNoExt = rel.replace(/\.[a-z0-9]+$/i, "").toLowerCase();
  const baseNoExt = normalizeKey(path.basename(sourceFilePath));

  // 1. Exact relative path match (e.g. "partners/linyu/avatar_idle")
  for (const item of GAMIFICATION_CATALOG) {
    const itemRelNoExt = item.relPath.replace(/\.[a-z0-9]+$/i, "").toLowerCase();
    if (relNoExt === itemRelNoExt || relNoExt.endsWith(`/${itemRelNoExt}`)) {
      return item;
    }
  }

  // 2. Exact assetId, unique basename, or explicit alias match
  const basenameCounts = new Map();
  for (const item of GAMIFICATION_CATALOG) {
    const stem = normalizeKey(path.basename(item.relPath));
    basenameCounts.set(stem, (basenameCounts.get(stem) ?? 0) + 1);
  }
  for (const item of GAMIFICATION_CATALOG) {
    const idNorm = normalizeKey(item.assetId);
    const codeNorm = normalizeKey(item.code);
    const stemNorm = normalizeKey(path.basename(item.relPath));
    const aliasNorms = (item.aliases || []).map(normalizeKey);
    if (
      baseNoExt === idNorm ||
      baseNoExt === codeNorm ||
      aliasNorms.includes(baseNoExt) ||
      (basenameCounts.get(stemNorm) === 1 && baseNoExt === stemNorm)
    ) {
      return item;
    }
  }

  // 3. Prefix code match (e.g. "[M03-02]_linyu_idle.png" or "M05-01_silver.png")
  const codeMatch = /^(?:\[)?(m0[1-8])[_-](\d{2})(?:[_-](t[123]|bronze|silver|gold))?/i.exec(
    path.basename(sourceFilePath).trim(),
  );
  if (codeMatch) {
    const baseCode = `${codeMatch[1].toUpperCase()}-${codeMatch[2]}`;
    const tierHint = (codeMatch[3] || "").toLowerCase();
    if (baseCode.startsWith("M05-")) {
      const suffix =
        tierHint === "t1" || tierHint === "bronze"
          ? "T1"
          : tierHint === "t2" || tierHint === "silver"
            ? "T2"
            : "T3";
      return GAMIFICATION_CATALOG.find((it) => it.code === `${baseCode}-${suffix}`) ?? null;
    }
    return GAMIFICATION_CATALOG.find((it) => it.code === baseCode) ?? null;
  }

  return null;
}

/**
 * Flood-fill flat white / light neutral studio background from outer borders
 * (and inner center circle when `hollowCenter === true`), preserving interior
 * white jade/paper highlights that are not connected to the background.
 */
export function floodFillMatteWhiteRgba(rgbaBuffer, width, height, { hollowCenter = false } = {}) {
  const buf = Buffer.from(rgbaBuffer);
  const total = width * height;

  // Sample outer border pixels to detect whether background is already transparent or opaque light neutral
  let borderCount = 0;
  let transparentBorder = 0;
  let lightNeutralBorder = 0;
  let sumR = 0, sumG = 0, sumB = 0;

  const inspectBorderPixel = (x, y) => {
    const idx = (y * width + x) * 4;
    const r = buf[idx], g = buf[idx + 1], b = buf[idx + 2], a = buf[idx + 3];
    borderCount++;
    if (a < 32) {
      transparentBorder++;
      return;
    }
    const maxC = Math.max(r, g, b);
    const minC = Math.min(r, g, b);
    if (a >= 240 && minC >= 225 && maxC - minC <= 24) {
      lightNeutralBorder++;
      sumR += r;
      sumG += g;
      sumB += b;
    }
  };

  for (let x = 0; x < width; x++) {
    inspectBorderPixel(x, 0);
    inspectBorderPixel(x, height - 1);
  }
  for (let y = 1; y < height - 1; y++) {
    inspectBorderPixel(0, y);
    inspectBorderPixel(width - 1, y);
  }

  const alreadyTransparent = transparentBorder / Math.max(1, borderCount) >= 0.45;
  const shouldMatteOuter = !alreadyTransparent && lightNeutralBorder / Math.max(1, borderCount) >= 0.65;

  const bgR = lightNeutralBorder > 0 ? Math.round(sumR / lightNeutralBorder) : 255;
  const bgG = lightNeutralBorder > 0 ? Math.round(sumG / lightNeutralBorder) : 255;
  const bgB = lightNeutralBorder > 0 ? Math.round(sumB / lightNeutralBorder) : 255;

  const colorDist = (idx, refR, refG, refB) => {
    const dr = buf[idx] - refR;
    const dg = buf[idx + 1] - refG;
    const db = buf[idx + 2] - refB;
    return Math.sqrt(dr * dr + dg * dg + db * db);
  };

  const visited = new Uint8Array(total);
  const queue = new Int32Array(total);

  const runFlood = (seedCoords, refR, refG, refB, maxRadiusSq = Infinity, cx = 0, cy = 0) => {
    let head = 0;
    let tail = 0;
    for (const [sx, sy] of seedCoords) {
      if (sx < 0 || sx >= width || sy < 0 || sy >= height) continue;
      const p = sy * width + sx;
      if (visited[p]) continue;
      const idx = p * 4;
      if (buf[idx + 3] >= 200 && colorDist(idx, refR, refG, refB) <= 30) {
        visited[p] = 1;
        queue[tail++] = p;
      }
    }

    while (head < tail) {
      const p = queue[head++];
      const idx = p * 4;
      const d = colorDist(idx, refR, refG, refB);
      if (d <= 22) {
        buf[idx + 3] = 0;
      } else {
        // Soft anti-aliased feathering ramp between dist 22..38
        const ratio = Math.min(1, Math.max(0, (d - 22) / 16));
        buf[idx + 3] = Math.min(buf[idx + 3], Math.round(ratio * 255));
      }

      if (d > 32) continue;

      const x = p % width;
      const y = (p - x) / width;
      const neighbors = [
        [x - 1, y],
        [x + 1, y],
        [x, y - 1],
        [x, y + 1],
      ];
      for (const [nx, ny] of neighbors) {
        if (nx < 0 || nx >= width || ny < 0 || ny >= height) continue;
        if (maxRadiusSq < Infinity) {
          const dx = nx - cx;
          const dy = ny - cy;
          if (dx * dx + dy * dy > maxRadiusSq) continue;
        }
        const np = ny * width + nx;
        if (visited[np]) continue;
        const nIdx = np * 4;
        if (buf[nIdx + 3] > 0 && colorDist(nIdx, refR, refG, refB) <= 38) {
          visited[np] = 1;
          queue[tail++] = np;
        }
      }
    }
  };

  if (shouldMatteOuter) {
    const borderSeeds = [];
    for (let x = 0; x < width; x++) {
      borderSeeds.push([x, 0], [x, height - 1]);
    }
    for (let y = 1; y < height - 1; y++) {
      borderSeeds.push([0, y], [width - 1, y]);
    }
    runFlood(borderSeeds, bgR, bgG, bgB);
  }

  if (hollowCenter) {
    const cx = Math.floor(width / 2);
    const cy = Math.floor(height / 2);
    const cIdx = (cy * width + cx) * 4;
    const cAlpha = buf[cIdx + 3];
    const cMin = Math.min(buf[cIdx], buf[cIdx + 1], buf[cIdx + 2]);
    const cMax = Math.max(buf[cIdx], buf[cIdx + 1], buf[cIdx + 2]);
    if (cAlpha >= 220 && cMin >= 220 && cMax - cMin <= 24) {
      const maxR = Math.min(width, height) * 0.39;
      runFlood([[cx, cy]], buf[cIdx], buf[cIdx + 1], buf[cIdx + 2], maxR * maxR, cx, cy);
    }
  }

  return buf;
}

/**
 * Find the non-transparent optical bounding box of an RGBA buffer (alpha >= 14),
 * preserving a 4% shadow skirt around the subject so soft drop shadows never clip.
 */
function computeOpticalCropBox(rgba, width, height) {
  let minX = width;
  let minY = height;
  let maxX = -1;
  let maxY = -1;
  for (let y = 0; y < height; y++) {
    const row = y * width;
    for (let x = 0; x < width; x++) {
      if (rgba[(row + x) * 4 + 3] >= 14) {
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (maxX < minX || maxY < minY) return null;
  const bw = maxX - minX + 1;
  const bh = maxY - minY + 1;
  const skirt = Math.max(4, Math.round(Math.max(bw, bh) * 0.04));
  const left = Math.max(0, minX - skirt);
  const top = Math.max(0, minY - skirt);
  const right = Math.min(width - 1, maxX + skirt);
  const bottom = Math.min(height - 1, maxY + skirt);
  return {
    left,
    top,
    width: right - left + 1,
    height: bottom - top + 1,
  };
}

function collectSourceFiles(dir) {
  /** @type {string[]} */
  const out = [];
  if (!existsSync(dir)) return out;
  for (const entry of readdirSync(dir)) {
    const full = path.join(dir, entry);
    const st = statSync(full);
    if (st.isDirectory()) {
      out.push(...collectSourceFiles(full));
    } else if (/\.(png|webp|jpe?g|avif)$/i.test(entry)) {
      out.push(full);
    }
  }
  return out;
}

function collectInstalledRelPaths(rootDir) {
  /** @type {string[]} */
  const found = [];
  if (!existsSync(rootDir)) return found;
  const walk = (cur) => {
    for (const entry of readdirSync(cur)) {
      const full = path.join(cur, entry);
      const st = statSync(full);
      if (st.isDirectory()) {
        walk(full);
      } else if (/\.(png|webp|jpe?g|svg)$/i.test(entry) && st.size > 0) {
        found.push(path.relative(rootDir, full).replace(/\\/g, "/"));
      }
    }
  };
  walk(rootDir);
  return found.sort((a, b) => a.localeCompare(b));
}

/**
 * Scan `public/assets/gamification` and update `lib/gamification-assets.generated.ts`
 * only if the installed set changed. Safe and fast (<10ms) to call on dev/build start.
 */
export function syncGamificationRegistry({
  publicGamificationDir = PUBLIC_GAMIFICATION_DIR,
  generatedTsPath = GENERATED_TS_PATH,
} = {}) {
  const installedList = collectInstalledRelPaths(publicGamificationDir);
  const installedSet = new Set(installedList);
  const hasItem = (relPath) =>
    installedSet.has(relPath) ||
    (relPath.endsWith(".png") && installedSet.has(`${relPath.slice(0, -4)}.webp`));
  const allComplete =
    GAMIFICATION_CATALOG.length > 0 &&
    GAMIFICATION_CATALOG.every((item) => hasItem(item.relPath));
  const lines = [
    "// AUTO-GENERATED by scripts/sync-gamification-assets.mjs — DO NOT EDIT MANUALLY.",
    "// Run `npm --prefix dt-src/web run sync:gamification` (or `-- --zip <archive.zip>`) to refresh.",
    "",
    `export const ALL_GAMIFICATION_ASSETS_INSTALLED = ${allComplete};`,
    "",
    "export const INSTALLED_GAMIFICATION_ASSETS: Readonly<Record<string, true>> = {",
    ...(allComplete ? [] : installedList.map((rel) => `  ${JSON.stringify(rel)}: true,`)),
    "};",
    "",
  ];
  const nextContent = lines.join("\n");
  const prevContent = existsSync(generatedTsPath)
    ? readFileSync(generatedTsPath, "utf8")
    : "";
  const updated = nextContent !== prevContent;
  if (updated) {
    mkdirSync(path.dirname(generatedTsPath), { recursive: true });
    writeFileSync(generatedTsPath, nextContent, "utf8");
  }
  return { installedList, allComplete, updated };
}

function locateGamificationRootInArchive(extractedDir) {
  const queue = [extractedDir];
  while (queue.length > 0) {
    const cur = queue.shift();
    const candidate = path.join(cur, "assets", "gamification");
    if (existsSync(candidate) && statSync(candidate).isDirectory()) {
      return candidate;
    }
    for (const entry of readdirSync(cur)) {
      const full = path.join(cur, entry);
      if (statSync(full).isDirectory() && entry !== "previews") {
        queue.push(full);
      }
    }
  }
  return extractedDir;
}

function extractZipArchiveToTemp(zipFilePath) {
  const tempDir = mkdtempSync(path.join(os.tmpdir(), "tarn-gamif-zip-"));
  if (process.platform === "win32") {
    const psCmd = `Expand-Archive -LiteralPath '${zipFilePath.replace(/'/g, "''")}' -DestinationPath '${tempDir.replace(/'/g, "''")}' -Force`;
    const res = spawnSync("powershell", ["-NoProfile", "-Command", psCmd], { stdio: "inherit" });
    if (res.status !== 0) {
      rmSync(tempDir, { recursive: true, force: true });
      throw new Error(`Failed to extract zip archive: ${zipFilePath}`);
    }
  } else {
    const res = spawnSync("unzip", ["-oq", zipFilePath, "-d", tempDir], { stdio: "inherit" });
    if (res.status !== 0) {
      rmSync(tempDir, { recursive: true, force: true });
      throw new Error(`Failed to extract zip archive: ${zipFilePath}`);
    }
  }
  return tempDir;
}

export async function ingestGamificationAssetsFromSource(
  sourceDir,
  {
    targetRoot = PUBLIC_GAMIFICATION_DIR,
    generatedTsPath = GENERATED_TS_PATH,
    autoMatte = true,
    opticalTrim = true,
    onlyTransparent = false,
    quantize = false,
    log = console.log,
  } = {},
) {
  const sharpMod = await import("sharp");
  const sharp = sharpMod.default ?? sharpMod;

  const files = collectSourceFiles(sourceDir);
  let importedCount = 0;
  const unmatched = [];
  const pngOpts = quantize
    ? { palette: true, quality: 95, effort: 7, compressionLevel: 9 }
    : { compressionLevel: 9 };

  for (const srcFile of files) {
    const spec = matchCatalogItem(srcFile, sourceDir);
    if (!spec) {
      unmatched.push(path.relative(sourceDir, srcFile));
      continue;
    }
    if (onlyTransparent && spec.mode !== "transparent") {
      continue;
    }

    const destPath = path.join(targetRoot, spec.relPath);
    mkdirSync(path.dirname(destPath), { recursive: true });

    if (spec.mode === "transparent" || spec.mode === "hollow_frame") {
      let pipeline = sharp(srcFile).ensureAlpha();
      const { data, info } = await pipeline.raw().toBuffer({ resolveWithObject: true });
      const rgba = autoMatte
        ? floodFillMatteWhiteRgba(data, info.width, info.height, {
            hollowCenter: spec.mode === "hollow_frame",
          })
        : data;
      const crop =
        opticalTrim && spec.mode === "transparent"
          ? computeOpticalCropBox(rgba, info.width, info.height)
          : null;

      pipeline = sharp(rgba, {
        raw: { width: info.width, height: info.height, channels: 4 },
      });

      if (crop) {
        const fillRatio = spec.relPath.startsWith("keepsakes/bookmarks/") ? 0.9 : 0.86;
        const innerW = Math.max(1, Math.round(spec.width * fillRatio));
        const innerH = Math.max(1, Math.round(spec.height * fillRatio));
        const padLeft = Math.floor((spec.width - innerW) / 2);
        const padRight = spec.width - innerW - padLeft;
        const padTop = Math.floor((spec.height - innerH) / 2);
        const padBottom = spec.height - innerH - padTop;
        pipeline = pipeline
          .extract(crop)
          .resize(innerW, innerH, {
            fit: "contain",
            background: { r: 0, g: 0, b: 0, alpha: 0 },
          })
          .extend({
            top: padTop,
            bottom: padBottom,
            left: padLeft,
            right: padRight,
            background: { r: 0, g: 0, b: 0, alpha: 0 },
          });
      } else if (info.width !== spec.width || info.height !== spec.height) {
        pipeline = pipeline.resize(spec.width, spec.height, {
          fit: "contain",
          background: { r: 0, g: 0, b: 0, alpha: 0 },
        });
      }
      await pipeline.png(pngOpts).toFile(destPath);
    } else {
      let pipeline = sharp(srcFile);
      const meta = await pipeline.metadata();
      if (meta.width !== spec.width || meta.height !== spec.height) {
        pipeline = pipeline.resize(spec.width, spec.height, {
          fit: "cover",
          position: "centre",
        });
      }
      await pipeline.png(pngOpts).toFile(destPath);
    }

    importedCount++;
    log(`  [OK] ${spec.code} -> ${spec.relPath} (${spec.width}x${spec.height}, ${spec.mode})`);
  }

  const syncRes = syncGamificationRegistry({
    publicGamificationDir: targetRoot,
    generatedTsPath,
  });

  return {
    scannedCount: files.length,
    importedCount,
    unmatched,
    totalInstalled: syncRes.installedList.length,
  };
}

function initTargetDirectories(targetRoot = PUBLIC_GAMIFICATION_DIR) {
  const dirs = new Set(GAMIFICATION_CATALOG.map((it) => path.dirname(path.join(targetRoot, it.relPath))));
  for (const d of dirs) {
    mkdirSync(d, { recursive: true });
  }
  return dirs.size;
}

function printStatusReport(installedList) {
  const set = new Set(installedList);
  const byMod = new Map();
  for (const item of GAMIFICATION_CATALOG) {
    const stat = byMod.get(item.module) ?? { total: 0, done: 0 };
    stat.total++;
    if (
      set.has(item.relPath) ||
      (item.relPath.endsWith(".png") && set.has(`${item.relPath.slice(0, -4)}.webp`))
    ) {
      stat.done++;
    }
    byMod.set(item.module, stat);
  }
  console.log(`\nTARN Gamification Visual Assets: ${set.size} / ${GAMIFICATION_CATALOG.length} installed`);
  for (const [mod, stat] of byMod.entries()) {
    console.log(`  ${mod}: ${stat.done} / ${stat.total}`);
  }
}

const isEntry =
  process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;

if (isEntry) {
  const args = process.argv.slice(2);
  const zipIdx = args.indexOf("--zip");
  const sourceIdx = args.indexOf("--source");
  const rawInput = zipIdx >= 0 ? args[zipIdx + 1] : sourceIdx >= 0 ? args[sourceIdx + 1] : "";
  const autoMatte = !args.includes("--no-matte");
  const opticalTrim = !args.includes("--no-trim");
  const onlyTransparent = args.includes("--only-transparent");
  const quantize = !args.includes("--no-quantize");
  const wantInitDirs = args.includes("--init-dirs");
  const wantStatus = args.includes("--status");

  if (wantInitDirs) {
    const count = initTargetDirectories();
    console.log(`Initialized ${count} asset subdirectories under ${PUBLIC_GAMIFICATION_DIR}`);
  }

  if (rawInput) {
    const resolvedInput = path.resolve(rawInput);
    if (!existsSync(resolvedInput)) {
      console.error(`Source path does not exist: ${resolvedInput}`);
      process.exit(1);
    }
    let tempExtractDir = "";
    let effectiveSource = resolvedInput;
    try {
      if (resolvedInput.toLowerCase().endsWith(".zip")) {
        console.log(`Extracting gamification archive ${resolvedInput}...`);
        tempExtractDir = extractZipArchiveToTemp(resolvedInput);
        effectiveSource = locateGamificationRootInArchive(tempExtractDir);
      } else {
        const nested = path.join(resolvedInput, "assets", "gamification");
        if (existsSync(nested) && statSync(nested).isDirectory()) {
          effectiveSource = nested;
        }
      }
      console.log(
        `Ingesting gamification assets from ${effectiveSource} (autoMatte=${autoMatte}, opticalTrim=${opticalTrim}, onlyTransparent=${onlyTransparent}, quantize=${quantize})...`,
      );
      const result = await ingestGamificationAssetsFromSource(effectiveSource, {
        autoMatte,
        opticalTrim,
        onlyTransparent,
        quantize,
      });
      console.log(
        `\nImported ${result.importedCount}/${result.scannedCount} files. Total active assets: ${result.totalInstalled}/${GAMIFICATION_CATALOG.length}.`,
      );
      if (result.unmatched.length > 0) {
        console.log(`Unmatched files (${result.unmatched.length}):`);
        for (const u of result.unmatched.slice(0, 20)) {
          console.log(`  - ${u}`);
        }
      }
      if (wantStatus) {
        printStatusReport(collectInstalledRelPaths(PUBLIC_GAMIFICATION_DIR));
      }
    } finally {
      if (tempExtractDir) {
        rmSync(tempExtractDir, { recursive: true, force: true });
      }
    }
  } else {
    const res = syncGamificationRegistry();
    console.log(
      `Synced gamification asset registry (${res.installedList.length}/${GAMIFICATION_CATALOG.length} active${res.updated ? ", updated" : ", unchanged"}).`,
    );
    if (wantStatus) {
      printStatusReport(res.installedList);
    }
  }
}
