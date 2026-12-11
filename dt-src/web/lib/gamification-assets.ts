/**
 * Canonical TARN Gamification Visual Asset Resolver (Modules M01–M08 · 241 files).
 *
 * Ultra-lean pure TypeScript module (no React/DOM imports, <1KB minified).
 * Returns `/assets/gamification/<relPath>` ONLY when that file is registered in
 * `INSTALLED_GAMIFICATION_ASSETS` (or an explicit `installed` map in tests),
 * guaranteeing zero 404 requests when 0 or partial assets exist.
 */

import {
  ALL_GAMIFICATION_ASSETS_INSTALLED,
  INSTALLED_GAMIFICATION_ASSETS,
} from '@/lib/gamification-assets.generated'

export type InstalledAssetMap = Readonly<Record<string, boolean | undefined>>

const PREFIX = '/assets/gamification/'

const FRAME_MAP: Record<string, string> = {
  'cobalt-ring': 'cobalt_ring',
  'amber-wreath': 'amber_wreath',
  'frost-prism': 'frost_prism',
  'gold-laurel': 'gold_laurel',
  'starlight-crown': 'starlight_crown',
}

const PARTNER_SLUGS: Record<string, string> = {
  linyu: 'linyu',
  'lin yu': 'linyu',
  林屿: 'linyu',
  suhe: 'suhe',
  'su he': 'suhe',
  苏禾: 'suhe',
  vesper: 'vesper',
  aqi: 'aqi',
  阿奇: 'aqi',
  qiling: 'qiling',
  mozhan: 'qiling',
  artifact: 'qiling',
  墨盏: 'qiling',
}

const RANK_SLUGS = [
  'spark',
  'compass',
  'shield',
  'crown',
  'gem',
  'flame',
  'orbit',
  'star',
] as const

export function resolveInstalledGamificationUrl(
  relPath: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  if (!relPath) return null
  const key = relPath.replace(/^\/+/, '').replace(/\\/g, '/')
  const webpKey = key.endsWith('.png') ? `${key.slice(0, -4)}.webp` : key
  if (installed) {
    if (installed[webpKey]) return `${PREFIX}${webpKey}`
    if (installed[key]) return `${PREFIX}${key}`
    return null
  }
  if (INSTALLED_GAMIFICATION_ASSETS[webpKey]) return `${PREFIX}${webpKey}`
  if (INSTALLED_GAMIFICATION_ASSETS[key]) return `${PREFIX}${key}`
  if (ALL_GAMIFICATION_ASSETS_INSTALLED) return `${PREFIX}${webpKey}`
  return null
}

function pickFirst(
  rels: Array<string | null | undefined>,
  installed?: InstalledAssetMap
): string | null {
  for (const r of rels) {
    const url = resolveInstalledGamificationUrl(r, installed)
    if (url) return url
  }
  return null
}

export function brandCrestAsset(installed?: InstalledAssetMap): string | null {
  return resolveInstalledGamificationUrl('brand/tarn_master_crest.png', installed)
}

export function assistantAvatarAsset(
  kind: 'dito' | 'whisper',
  installed?: InstalledAssetMap
): string | null {
  return resolveInstalledGamificationUrl(
    kind === 'dito' ? 'assistants/dito_tutor_avatar.png' : 'assistants/whisper_counselor_avatar.png',
    installed
  )
}

export function adminShieldAsset(installed?: InstalledAssetMap): string | null {
  return resolveInstalledGamificationUrl('avatars/admin_guardian_shield.png', installed)
}

export function userPresetAvatarAsset(
  iconName: string,
  installed?: InstalledAssetMap
): string | null {
  return iconName ? resolveInstalledGamificationUrl(`avatars/presets/${iconName}.png`, installed) : null
}

export function avatarFrameAsset(
  frameId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  const slug = frameId ? FRAME_MAP[frameId] : undefined
  return slug ? resolveInstalledGamificationUrl(`frames/frame_${slug}.png`, installed) : null
}

export function normalizePartnerSlug(nameOrVariant: string | null | undefined): string | null {
  const raw = (nameOrVariant || '').trim().toLowerCase()
  if (!raw) return null
  return PARTNER_SLUGS[raw] ?? PARTNER_SLUGS[raw.split(/[·\s]/)[0] || ''] ?? null
}

export function partnerPortraitAsset(
  nameOrVariant: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  const slug = normalizePartnerSlug(nameOrVariant)
  return slug ? resolveInstalledGamificationUrl(`partners/${slug}/portrait_card.png`, installed) : null
}

export function partnerMoodAvatarAsset(
  variant: string | null | undefined,
  mood: 'idle' | 'delight' | 'alert' | 'sigh' = 'idle',
  installed?: InstalledAssetMap
): string | null {
  if (variant === 'classic') {
    return resolveInstalledGamificationUrl('partners/personas/persona_classic_custom.png', installed)
  }
  const slug = normalizePartnerSlug(variant)
  if (!slug) return null
  return pickFirst(
    [`partners/${slug}/avatar_${mood}.png`, mood !== 'idle' ? `partners/${slug}/avatar_idle.png` : null],
    installed
  )
}

export function partnerPactTokenAsset(
  nameOrVariant: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  const slug = normalizePartnerSlug(nameOrVariant)
  return slug ? resolveInstalledGamificationUrl(`partners/${slug}/pact_token.png`, installed) : null
}

export function partnerRoleAsset(
  roleId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return roleId ? resolveInstalledGamificationUrl(`partners/roles/role_${roleId}.png`, installed) : null
}

export function personaAvatarAsset(
  personaName: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  const clean = (personaName || '').trim().toLowerCase().replace(/-/g, '_')
  if (!clean) return null
  const slug = clean === 'classic' ? 'classic_custom' : clean
  return resolveInstalledGamificationUrl(`partners/personas/persona_${slug}.png`, installed)
}

export function rankEmblemAsset(
  levelOrBadge: number | string,
  installed?: InstalledAssetMap
): string | null {
  const idx =
    typeof levelOrBadge === 'number'
      ? Math.min(8, Math.max(1, Math.floor(levelOrBadge))) - 1
      : Math.max(0, RANK_SLUGS.indexOf(levelOrBadge as (typeof RANK_SLUGS)[number]))
  return resolveInstalledGamificationUrl(`ranks/rank_lv${idx + 1}_${RANK_SLUGS[idx]}.png`, installed)
}

export function subtierPipAsset(installed?: InstalledAssetMap): string | null {
  return resolveInstalledGamificationUrl('ranks/rank_subtier_pip.png', installed)
}

export function prestigeSealAsset(installed?: InstalledAssetMap): string | null {
  return resolveInstalledGamificationUrl('ranks/rank_prestige_seal.png', installed)
}

export function chronicleOriginAsset(installed?: InstalledAssetMap): string | null {
  return resolveInstalledGamificationUrl('ranks/chronicle_origin_crest.png', installed)
}

export function domainCrestAsset(
  domainId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return domainId ? resolveInstalledGamificationUrl(`domains/domain_${domainId}.png`, installed) : null
}

export function eurekaEmblemAsset(
  eurekaIdOrLevel: string | number | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  if (eurekaIdOrLevel === null || eurekaIdOrLevel === undefined) return null
  const m = typeof eurekaIdOrLevel === 'number' ? eurekaIdOrLevel : Number(/(\d+)/.exec(eurekaIdOrLevel)?.[1] || 1)
  const lv = Math.min(7, Math.max(1, Math.floor(m)))
  return resolveInstalledGamificationUrl(`eurekas/eureka_lv${lv}.png`, installed)
}

export function archetypeCardAsset(
  archetypeId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return archetypeId
    ? resolveInstalledGamificationUrl(`archetypes/archetype_${archetypeId}.png`, installed)
    : null
}

export function radarCenterAsset(installed?: InstalledAssetMap): string | null {
  return resolveInstalledGamificationUrl('archetypes/radar_center_astrolabe.png', installed)
}

export function visibleAchievementAsset(
  achievementId: string,
  tier: number,
  installed?: InstalledAssetMap
): string | null {
  if (!achievementId) return null
  const suffix = tier >= 3 ? 't3_gold' : tier === 2 ? 't2_silver' : 't1_bronze'
  return pickFirst(
    [`achievements/visible/${achievementId}_${suffix}.png`, `achievements/visible/${achievementId}_t3_gold.png`],
    installed
  )
}

export function hiddenAchievementAsset(
  achievementId: string,
  opts: { unlocked: boolean; unclaimed?: boolean; rarity?: string },
  installed?: InstalledAssetMap
): string | null {
  if (!opts.unlocked || opts.unclaimed) {
    return resolveInstalledGamificationUrl(
      opts.rarity === 'mythic'
        ? 'achievements/hidden/locked_mythic_monolith.png'
        : 'achievements/hidden/locked_secret_envelope.png',
      installed
    )
  }
  return resolveInstalledGamificationUrl(`achievements/hidden/${achievementId}.png`, installed)
}

export function masterSealAsset(
  seal: { id: string; isGrand?: boolean; gilded?: boolean },
  installed?: InstalledAssetMap
): string | null {
  if (seal.isGrand || seal.id === 'seal_grand') {
    return pickFirst(
      [seal.gilded ? 'seals/seal_grand_platinum.png' : 'seals/seal_grand_forged.png', 'seals/seal_grand_forged.png'],
      installed
    )
  }
  return pickFirst(
    [seal.gilded ? `seals/${seal.id}_gilded.png` : `seals/${seal.id}_forged.png`, `seals/${seal.id}_forged.png`],
    installed
  )
}

export function showcaseBadgeAsset(
  badgeId: string,
  opts?: { tier?: number; isGrand?: boolean; gilded?: boolean },
  installed?: InstalledAssetMap
): string | null {
  if (!badgeId) return null
  if (badgeId.startsWith('seal_')) {
    return masterSealAsset(
      { id: badgeId, isGrand: opts?.isGrand || badgeId === 'seal_grand', gilded: opts?.gilded },
      installed
    )
  }
  return (
    resolveInstalledGamificationUrl(`achievements/hidden/${badgeId}.png`, installed) ??
    visibleAchievementAsset(badgeId, opts?.tier ?? 3, installed)
  )
}

export function studyRelicAsset(
  relicId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return relicId ? resolveInstalledGamificationUrl(`relics/relic_${relicId}.png`, installed) : null
}

export function cardThemeBannerAsset(
  themeId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return resolveInstalledGamificationUrl(`themes/theme_${(themeId || 'porcelain').replace(/-/g, '_')}.png`, installed)
}

export function soundPackCoverAsset(
  soundId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return soundId ? resolveInstalledGamificationUrl(`sounds/sound_${soundId.replace(/-/g, '_')}.png`, installed) : null
}

export function keepsakeAsset(
  keepsake: { id: string; kind: string } | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  if (!keepsake) return null
  const id = keepsake.id || ''
  if (keepsake.kind === 'bookmark' || id.startsWith('bm-')) {
    return resolveInstalledGamificationUrl(`keepsakes/bookmarks/${id.replace(/-/g, '_')}.png`, installed)
  }
  if (keepsake.kind === 'partner_letter' || id.startsWith('letter:')) {
    return resolveInstalledGamificationUrl('keepsakes/letters/partner_letter_stationery.png', installed)
  }
  if (keepsake.kind === 'seal_scroll' || id.startsWith('seal:')) {
    return resolveInstalledGamificationUrl('keepsakes/scrolls/daily_seal_scroll.png', installed)
  }
  if (id.startsWith('postcard:week')) {
    return resolveInstalledGamificationUrl('keepsakes/postcards/postcard_weekly_rhythm.png', installed)
  }
  if (keepsake.kind === 'postcard' || id.startsWith('postcard:')) {
    return pickFirst(
      ['keepsakes/postcards/postcard_levelup_milestone.png', 'keepsakes/postcards/postcard_weekly_rhythm.png'],
      installed
    )
  }
  return null
}

export function specimenVialAsset(
  domainId: string | null | undefined,
  installed?: InstalledAssetMap
): string | null {
  return pickFirst(
    [`keepsakes/specimens/specimen_${domainId || 'humanities'}.png`, 'keepsakes/specimens/specimen_humanities.png'],
    installed
  )
}

export type RitualAssetKey =
  | 'quest_slot_start'
  | 'quest_slot_think'
  | 'quest_slot_close'
  | 'quest_reroll_lots'
  | 'chest_daily_closed'
  | 'chest_daily_open'
  | 'chest_weekly_closed'
  | 'chest_weekly_open'
  | 'shield_focus_intact'
  | 'shield_focus_cracked'
  | 'token_rest_day_tea'
  | 'synergy_golden_window'
  | 'synergy_skylight_attunement'
  | 'ceremony_daily_seal_stamp'

export function ritualIconAsset(
  key: RitualAssetKey,
  installed?: InstalledAssetMap
): string | null {
  return resolveInstalledGamificationUrl(`rituals/${key}.png`, installed)
}

export function questSlotAsset(
  slotOrCategory: number | string,
  installed?: InstalledAssetMap
): string | null {
  if (slotOrCategory === 1 || slotOrCategory === 'start') return ritualIconAsset('quest_slot_start', installed)
  if (slotOrCategory === 2 || slotOrCategory === 'think') return ritualIconAsset('quest_slot_think', installed)
  if (slotOrCategory === 3 || slotOrCategory === 'close') return ritualIconAsset('quest_slot_close', installed)
  return null
}

export function pondPanoramaAsset(
  season: 'spring' | 'summer' | 'autumn' | 'winter',
  installed?: InstalledAssetMap
): string | null {
  const suffix =
    season === 'spring'
      ? 'spring_dawn'
      : season === 'summer'
        ? 'summer_night'
        : season === 'autumn'
          ? 'autumn_dusk'
          : 'winter_noon'
  return resolveInstalledGamificationUrl(`pond/pond_pano_${suffix}.png`, installed)
}

export function pondSpriteAsset(
  sprite: 'origami_skiff' | 'lantern_tea_table' | 'twin_armillary',
  installed?: InstalledAssetMap
): string | null {
  return resolveInstalledGamificationUrl(`pond/sprites/sprite_${sprite}.png`, installed)
}
