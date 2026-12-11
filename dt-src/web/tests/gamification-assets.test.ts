import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { pathToFileURL } from "node:url";

import {
  archetypeCardAsset,
  assistantAvatarAsset,
  avatarFrameAsset,
  brandCrestAsset,
  cardThemeBannerAsset,
  domainCrestAsset,
  eurekaEmblemAsset,
  hiddenAchievementAsset,
  keepsakeAsset,
  masterSealAsset,
  partnerMoodAvatarAsset,
  partnerPactTokenAsset,
  partnerPortraitAsset,
  partnerRoleAsset,
  personaAvatarAsset,
  pondPanoramaAsset,
  pondSpriteAsset,
  questSlotAsset,
  rankEmblemAsset,
  ritualIconAsset,
  showcaseBadgeAsset,
  soundPackCoverAsset,
  specimenVialAsset,
  studyRelicAsset,
  userPresetAvatarAsset,
  visibleAchievementAsset,
} from "../lib/gamification-assets";

const importEsm = new Function("specifier", "return import(specifier)") as (
  specifier: string,
) => Promise<Record<string, unknown>>;

test("gamification asset resolvers return null when uninstalled and resolve exact URLs when installed", () => {
  const empty = {};
  assert.equal(brandCrestAsset(empty), null);
  assert.equal(userPresetAvatarAsset("sparkles", empty), null);
  assert.equal(avatarFrameAsset("starlight-crown", empty), null);
  assert.equal(partnerMoodAvatarAsset("linyu", "delight", empty), null);
  assert.equal(visibleAchievementAsset("on_time_scholar", 2, empty), null);
  assert.equal(hiddenAchievementAsset("silent_monk", { unlocked: false, rarity: "mythic" }, empty), null);

  const populated = {
    "brand/tarn_master_crest.png": true,
    "assistants/whisper_counselor_avatar.png": true,
    "avatars/presets/sparkles.png": true,
    "frames/frame_starlight_crown.png": true,
    "partners/linyu/avatar_idle.png": true,
    "partners/qiling/portrait_card.png": true,
    "partners/aqi/pact_token.png": true,
    "partners/roles/role_guided.png": true,
    "partners/personas/persona_research_assistant.png": true,
    "ranks/rank_lv8_star.png": true,
    "domains/domain_reasoning.png": true,
    "eurekas/eureka_lv4.png": true,
    "archetypes/archetype_polymath.png": true,
    "achievements/visible/on_time_scholar_t2_silver.png": true,
    "achievements/visible/fallacy_hunter_t3_gold.png": true,
    "achievements/hidden/locked_secret_envelope.png": true,
    "achievements/hidden/locked_mythic_monolith.png": true,
    "achievements/hidden/silent_monk.png": true,
    "seals/seal_rhythm_gilded.png": true,
    "seals/seal_grand_platinum.png": true,
    "relics/relic_feynman_ruler.png": true,
    "themes/theme_deep_cosmos.png": true,
    "sounds/sound_guqin.png": true,
    "keepsakes/bookmarks/bm_socrates.png": true,
    "keepsakes/postcards/postcard_weekly_rhythm.png": true,
    "keepsakes/letters/partner_letter_stationery.png": true,
    "keepsakes/scrolls/daily_seal_scroll.png": true,
    "keepsakes/specimens/specimen_reading.png": true,
    "rituals/quest_slot_think.png": true,
    "rituals/ceremony_daily_seal_stamp.png": true,
    "pond/pond_pano_autumn_dusk.png": true,
    "pond/sprites/sprite_twin_armillary.png": true,
  } as const;

  assert.equal(brandCrestAsset(populated), "/assets/gamification/brand/tarn_master_crest.png");
  assert.equal(
    assistantAvatarAsset("whisper", populated),
    "/assets/gamification/assistants/whisper_counselor_avatar.png",
  );
  assert.equal(
    userPresetAvatarAsset("sparkles", populated),
    "/assets/gamification/avatars/presets/sparkles.png",
  );
  assert.equal(
    avatarFrameAsset("starlight-crown", populated),
    "/assets/gamification/frames/frame_starlight_crown.png",
  );
  // Mood falls back cleanly to avatar_idle.png when only idle exists
  assert.equal(
    partnerMoodAvatarAsset("林屿", "alert", populated),
    "/assets/gamification/partners/linyu/avatar_idle.png",
  );
  assert.equal(
    partnerPortraitAsset("墨盏", populated),
    "/assets/gamification/partners/qiling/portrait_card.png",
  );
  assert.equal(
    partnerPactTokenAsset("阿奇", populated),
    "/assets/gamification/partners/aqi/pact_token.png",
  );
  assert.equal(
    partnerRoleAsset("guided", populated),
    "/assets/gamification/partners/roles/role_guided.png",
  );
  assert.equal(
    personaAvatarAsset("research-assistant", populated),
    "/assets/gamification/partners/personas/persona_research_assistant.png",
  );
  assert.equal(rankEmblemAsset(8, populated), "/assets/gamification/ranks/rank_lv8_star.png");
  assert.equal(rankEmblemAsset("star", populated), "/assets/gamification/ranks/rank_lv8_star.png");
  assert.equal(
    domainCrestAsset("reasoning", populated),
    "/assets/gamification/domains/domain_reasoning.png",
  );
  assert.equal(
    eurekaEmblemAsset("eureka_lv4", populated),
    "/assets/gamification/eurekas/eureka_lv4.png",
  );
  assert.equal(
    archetypeCardAsset("polymath", populated),
    "/assets/gamification/archetypes/archetype_polymath.png",
  );
  assert.equal(
    visibleAchievementAsset("on_time_scholar", 2, populated),
    "/assets/gamification/achievements/visible/on_time_scholar_t2_silver.png",
  );
  // Visible tier falls back to _t3_gold.png when only gold master badge was generated
  assert.equal(
    visibleAchievementAsset("fallacy_hunter", 1, populated),
    "/assets/gamification/achievements/visible/fallacy_hunter_t3_gold.png",
  );
  assert.equal(
    hiddenAchievementAsset("early_ink", { unlocked: false, rarity: "secret" }, populated),
    "/assets/gamification/achievements/hidden/locked_secret_envelope.png",
  );
  assert.equal(
    hiddenAchievementAsset(
      "silent_monk",
      { unlocked: true, unclaimed: true, rarity: "mythic" },
      populated,
    ),
    "/assets/gamification/achievements/hidden/locked_mythic_monolith.png",
  );
  assert.equal(
    hiddenAchievementAsset(
      "silent_monk",
      { unlocked: true, unclaimed: false, rarity: "mythic" },
      populated,
    ),
    "/assets/gamification/achievements/hidden/silent_monk.png",
  );
  assert.equal(
    masterSealAsset({ id: "seal_rhythm", gilded: true }, populated),
    "/assets/gamification/seals/seal_rhythm_gilded.png",
  );
  assert.equal(
    showcaseBadgeAsset("seal_grand", { isGrand: true, gilded: true }, populated),
    "/assets/gamification/seals/seal_grand_platinum.png",
  );
  assert.equal(
    studyRelicAsset("feynman_ruler", populated),
    "/assets/gamification/relics/relic_feynman_ruler.png",
  );
  assert.equal(
    cardThemeBannerAsset("deep-cosmos", populated),
    "/assets/gamification/themes/theme_deep_cosmos.png",
  );
  assert.equal(
    soundPackCoverAsset("guqin", populated),
    "/assets/gamification/sounds/sound_guqin.png",
  );
  assert.equal(
    keepsakeAsset({ id: "bm-socrates", kind: "bookmark" }, populated),
    "/assets/gamification/keepsakes/bookmarks/bm_socrates.png",
  );
  assert.equal(
    keepsakeAsset({ id: "postcard:week:2026-W47", kind: "postcard" }, populated),
    "/assets/gamification/keepsakes/postcards/postcard_weekly_rhythm.png",
  );
  assert.equal(
    keepsakeAsset({ id: "letter:linyu", kind: "partner_letter" }, populated),
    "/assets/gamification/keepsakes/letters/partner_letter_stationery.png",
  );
  assert.equal(
    keepsakeAsset({ id: "seal:2026-11-19", kind: "seal_scroll" }, populated),
    "/assets/gamification/keepsakes/scrolls/daily_seal_scroll.png",
  );
  assert.equal(
    specimenVialAsset("reading", populated),
    "/assets/gamification/keepsakes/specimens/specimen_reading.png",
  );
  assert.equal(questSlotAsset("think", populated), "/assets/gamification/rituals/quest_slot_think.png");
  assert.equal(
    ritualIconAsset("ceremony_daily_seal_stamp", populated),
    "/assets/gamification/rituals/ceremony_daily_seal_stamp.png",
  );
  assert.equal(
    pondPanoramaAsset("autumn", populated),
    "/assets/gamification/pond/pond_pano_autumn_dusk.png",
  );
  assert.equal(
    pondSpriteAsset("twin_armillary", populated),
    "/assets/gamification/pond/sprites/sprite_twin_armillary.png",
  );

  // WebP takes precedence over PNG when installed (R74 P1.3: 276MB PNG -> 6.9MB WebP)
  const webpPopulated = {
    "brand/tarn_master_crest.webp": true,
    "partners/linyu/avatar_idle.webp": true,
    "partners/linyu/avatar_idle.png": true,
    "pond/pond_pano_autumn_dusk.webp": true,
  } as const;
  assert.equal(brandCrestAsset(webpPopulated), "/assets/gamification/brand/tarn_master_crest.webp");
  assert.equal(
    partnerMoodAvatarAsset("林屿", "alert", webpPopulated),
    "/assets/gamification/partners/linyu/avatar_idle.webp",
  );
  assert.equal(
    pondPanoramaAsset("autumn", webpPopulated),
    "/assets/gamification/pond/pond_pano_autumn_dusk.webp",
  );
  // Retired gamification WebP sprites were purged (R6-LOW-03), so default live registry safely resolves to null (SVG fallback, zero 404s)
  assert.equal(brandCrestAsset(), null);
});

test("sync-gamification-assets catalog covers all 241 outputs and auto-mattes white borders + hollow frame centers", async () => {
  const scriptUrl = pathToFileURL(
    path.resolve(process.cwd(), "scripts/sync-gamification-assets.mjs"),
  ).href;
  const mod = await importEsm(scriptUrl);
  const catalog = mod.GAMIFICATION_CATALOG as Array<{
    code: string;
    assetId: string;
    relPath: string;
  }>;
  assert.equal(catalog.length, 241);

  const uniquePaths = new Set(catalog.map((c) => c.relPath));
  const uniqueIds = new Set(catalog.map((c) => c.assetId));
  assert.equal(uniquePaths.size, 241);
  assert.equal(uniqueIds.size, 241);

  const sharpMod = await importEsm("sharp");
  const sharp = (sharpMod.default ?? sharpMod) as (
    input?: Buffer | string,
    opts?: Record<string, unknown>,
  ) => {
    png: () => { toBuffer: () => Promise<Buffer> };
    ensureAlpha: () => { raw: () => { toBuffer: (o: { resolveWithObject: true }) => Promise<{ data: Buffer; info: { width: number; height: number } }> } };
  };

  const tmpRoot = mkdtempSync(path.join(os.tmpdir(), "tarn-gamif-test-"));
  const srcDir = path.join(tmpRoot, "raw");
  const outDir = path.join(tmpRoot, "public");
  const genTs = path.join(tmpRoot, "generated.ts");

  try {
    rmSync(srcDir, { recursive: true, force: true });
    const { mkdirSync } = await import("node:fs");
    mkdirSync(srcDir, { recursive: true });

    // Create a 120x120 synthetic opaque white image with a dark cobalt ring (r=32..48)
    // and an interior white circle (r < 32).
    // For a regular badge (`M06-15`), outer border should become alpha=0 while interior white stays alpha=255!
    // For a hollow frame (`M02-06`), BOTH outer border AND center pixel should become alpha=0!
    const w = 120;
    const h = 120;
    const raw = Buffer.alloc(w * h * 4, 255);
    const cx = 60;
    const cy = 60;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const dist = Math.hypot(x - cx, y - cy);
        if (dist >= 32 && dist <= 46) {
          const idx = (y * w + x) * 4;
          raw[idx] = 20;
          raw[idx + 1] = 60;
          raw[idx + 2] = 140;
          raw[idx + 3] = 255;
        }
      }
    }
    const pngBuf = await sharp(raw, { raw: { width: w, height: h, channels: 4 } })
      .png()
      .toBuffer();

    writeFileSync(path.join(srcDir, "[M06-15]_silent_monk.png"), pngBuf);
    writeFileSync(path.join(srcDir, "frame_starlight_crown.png"), pngBuf);
    writeFileSync(path.join(srcDir, "M05-01_silver.png"), pngBuf);

    const ingest = mod.ingestGamificationAssetsFromSource as (
      source: string,
      opts: Record<string, unknown>,
    ) => Promise<{ importedCount: number; totalInstalled: number }>;

    const res = await ingest(srcDir, {
      targetRoot: outDir,
      generatedTsPath: genTs,
      autoMatte: true,
      log: () => {},
    });

    assert.equal(res.importedCount, 3);
    assert.equal(res.totalInstalled, 3);

    // Check badge: outer corner (2,2) transparent, center (512,512) preserved opaque white!
    const badgeImg = await sharp(path.join(outDir, "achievements/hidden/silent_monk.png"))
      .ensureAlpha()
      .raw()
      .toBuffer({ resolveWithObject: true });
    assert.equal(badgeImg.info.width, 1024);
    assert.equal(badgeImg.data[(2 * 1024 + 2) * 4 + 3], 0);
    assert.equal(badgeImg.data[(512 * 1024 + 512) * 4 + 3], 255);

    // Check hollow frame: BOTH outer corner (2,2) AND center (512,512) hollowed out to alpha=0!
    const frameImg = await sharp(path.join(outDir, "frames/frame_starlight_crown.png"))
      .ensureAlpha()
      .raw()
      .toBuffer({ resolveWithObject: true });
    assert.equal(frameImg.data[(2 * 1024 + 2) * 4 + 3], 0);
    assert.equal(frameImg.data[(512 * 1024 + 512) * 4 + 3], 0);

    // Check registry output
    const generatedText = readFileSync(genTs, "utf8");
    assert.ok(generatedText.includes('"achievements/hidden/silent_monk.png": true'));
    assert.ok(generatedText.includes('"achievements/visible/on_time_scholar_t2_silver.png": true'));
    assert.ok(generatedText.includes('"frames/frame_starlight_crown.png": true'));
  } finally {
    rmSync(tmpRoot, { recursive: true, force: true });
  }
});
