'use client'

import {
  publishMomentumUpdate,
  type MomentumState,
  type ProgressionReward,
} from '@/lib/feedback-experience'
import { prefetchSwr, setSwrData, swrQuery } from '@/shared/api/swr-cache'
import { browserStorage } from '@/shared/storage'

export type GrowthXpEventKind =
  | 'warmup_answer'
  | 'warmup_complete'
  | 'partner_pact'
  | 'partner_trial'
  | 'partner_chat'
  | 'chat_choice'
  | 'reading_section'
  | 'reading_note'
  | 'task_done'
  | 'practice_review'
  | 'milestone_bonus'

export interface ExtendedLevelSummary {
  majorLevel: number
  subRank: number
  subRankRoman: string
  overallStep: number
  totalSteps: number
  subMinXp: number
  subNextXp: number
  subProgressRatio: number
  prestigeLevel: number
  seasonLabelZh: string
  seasonLabelEn: string
}

export interface DomainMasteryItem {
  id: string
  title: string
  titleEn: string
  accent: string
  xp: number
  rankLevel: number
  rankZh: string
  rankEn: string
  nextXp: number
  progressRatio: number
}

export interface HeatmapDay {
  date: string
  xp: number
  events: number
  inWindow: boolean
  isRestDay: boolean
}

export interface RhythmSummary {
  windowStartHour: number
  windowStartMinute: number
  windowDurationMin: number
  inGoldenWindow: boolean
  goldenMultiplier?: number
  todayWindowBonusXp: number
  dailyWindowBonusCap: number
  dailyPaceTier?: 'flow' | 'deep' | 'calm' | string
  dailyPaceMultiplier?: number
  weeklyGoalDays: number
  weeklyActiveDays: number
  weeklyChestReady: boolean
  weeklyChestClaimed: boolean
  weeklyChestXp?: number
  freezeTokens: number
  maxFreezeTokens: number
  isRestDayToday: boolean
  resonanceAwardedToday: boolean
  dailySealReady?: boolean
  dailySealClaimed?: boolean
  todayXp: number
  dailyGoalXp: number
  heatmap: HeatmapDay[]
}

export interface DailyQuestItem {
  slot: number
  key: string
  category: string
  titleZh: string
  titleEn: string
  target: number
  current: number
  xpReward: number
  completed: boolean
  rerolledCount: number
}

export interface DailyQuestsState {
  items: DailyQuestItem[]
  completedCount: number
  totalCount: number
  allCompleted: boolean
  chestClaimed: boolean
  chestXp: number
  rerollsRemaining: number
  maxRerolls: number
}

export interface VisibleAchievementItem {
  id: string
  track: string
  trackZh: string
  trackEn: string
  titleZh: string
  titleEn: string
  descZh: string
  descEn: string
  tier: number
  maxTier: number
  tiers: number[]
  progress: number
  nextTarget: number
  unlocked: boolean
  claimed?: boolean
  unclaimed?: boolean
  unlockedAt: number | null
}

export interface HiddenAchievementItem {
  id: string
  codexCodeZh?: string
  codexCodeEn?: string
  rarity?: 'secret' | 'mythic' | string
  unlocked: boolean
  claimed?: boolean
  unclaimed?: boolean
  titleZh: string
  titleEn: string
  hintZh: string
  hintEn: string
  descZh: string
  descEn: string
  partnerLineZh: string
  partnerLineEn: string
  unlockedAt: number | null
}

export interface SealItem {
  id: string
  track: string
  titleZh: string
  titleEn: string
  subtitleZh: string
  subtitleEn: string
  accent: string
  isGrand: boolean
  completedCount: number
  requiredCount: number
  totalCount: number
  goldCount: number
  forged: boolean
  gilded: boolean
  progressRatio: number
}

export interface ArchetypeCodexEntry {
  id: string
  titleZh: string
  titleEn: string
  mottoZh: string
  mottoEn: string
  conditionZh: string
  conditionEn: string
  perkZh: string
  perkEn: string
  bonusRate: number
  accent: string
  active: boolean
}

export interface ScholarArchetype {
  id: string
  titleZh: string
  titleEn: string
  mottoZh: string
  mottoEn: string
  perkZh?: string
  perkEn?: string
  bonusRate?: number
  accent: string
  codex?: ArchetypeCodexEntry[]
}

export interface DailyAttunement {
  date: string
  domainId: string
  titleZh: string
  titleEn: string
  accent: string
  promptZh: string
  promptEn: string
  bonusRate: number
  chargesTotal: number
  chargesUsed: number
  chargesRemaining: number
}

export interface EurekaOpportunity {
  id: string
  level: number
  titleZh: string
  titleEn: string
  descZh: string
  descEn: string
  bonusXp: number
  progress: number
  target: number
  unlockedForClaim?: boolean
  ready: boolean
  claimed: boolean
}

export interface ChronicleEntry {
  id: string
  kind: string
  titleZh: string
  titleEn: string
  detailZh: string
  detailEn: string
  timestamp: number
}

export interface PartnerBondItem {
  partnerId: string
  bondXp: number
  interactions: number
  notesCount: number
  bondLevel: number
  bondTitle: string
  bondTitleEn: string
}

export interface GrowthKeepsake {
  id: string
  kind: 'postcard' | 'bookmark' | 'specimen' | 'seal_scroll' | 'book_spine' | 'milestone' | string
  titleZh: string
  titleEn: string
  bodyZh: string
  bodyEn: string
  partnerId: string
  meta?: {
    topic?: string
    domain?: string
    domainZh?: string
    domainEn?: string
    resparkCount?: number
    lastResparkDate?: string
    stabilityDays?: number
    retrievability?: number
    needsWarmth?: boolean
  }
  createdAt: number
}

export interface WardrobeOption {
  id: string
  unlockLevel: number
  name: string
  nameEn: string
  unlocked: boolean
}

export interface StudyRelicOption {
  id: string
  unlockLevel: number
  name: string
  nameEn: string
  effectZh: string
  effectEn: string
  loreZh: string
  loreEn: string
  icon: string
  unlocked: boolean
}

export interface WardrobeState {
  equippedFrameId: string
  equippedBadgeId: string
  equippedSoundPack: string
  equippedCardTheme?: string
  showcaseBadges?: string[]
  maxShowcaseSlots?: number
  equippedRelics?: string[]
  maxRelicSlots?: number
  frames: WardrobeOption[]
  cardThemes?: WardrobeOption[]
  sounds: WardrobeOption[]
  relics?: StudyRelicOption[]
  customWarmupUnlocked: boolean
  stipulationsUnlocked?: boolean
}

export interface GrowthOverview {
  date: string
  momentum: MomentumState
  extendedLevel: ExtendedLevelSummary
  domains: DomainMasteryItem[]
  archetype?: ScholarArchetype
  dailyAttunement?: DailyAttunement
  eureka?: EurekaOpportunity | null
  eurekas?: EurekaOpportunity[]
  chronicle?: ChronicleEntry[]
  specimens?: GrowthKeepsake[]
  rhythm: RhythmSummary
  dailyQuests: DailyQuestsState
  achievements: {
    visible: VisibleAchievementItem[]
    hidden: HiddenAchievementItem[]
    seals?: SealItem[]
    unlockedVisibleCount: number
    unlockedHiddenCount: number
    unclaimedVisibleCount?: number
    unclaimedHiddenCount?: number
  }
  partnerBonds: PartnerBondItem[]
  keepsakes: GrowthKeepsake[]
  wardrobe: WardrobeState
}

export interface UnlockedAchievementNotice {
  id: string
  titleZh: string
  titleEn: string
  tier: number
  isHidden: boolean
  rarity?: 'standard' | 'secret' | 'mythic' | string
  partnerLineZh?: string
  partnerLineEn?: string
}

export interface GrowthPulseNotice {
  id: string
  xpDelta: number
  inGoldenWindow?: boolean
  resonanceBonusXp?: number
  triggeredRelics?: string[]
  attunementBonusXp?: number
  archetypeBonusXp?: number
  stipulationBonusXp?: number
  leveledUp?: boolean
  newLevel?: number
  newlyUnlockedReward?: ProgressionReward | null
  newlyUnlockedAchievements?: UnlockedAchievementNotice[]
  newlyDroppedKeepsake?: GrowthKeepsake | null
  label?: string
  overview?: GrowthOverview
}

const PULSE_EVENT = 'dt-growth-pulse'
const OVERVIEW_EVENT = 'dt-growth-overview-updated'
const FRAME_STORAGE_KEY = 'dt_equipped_frame_id'
const SOUND_PACK_STORAGE_KEY = 'dt_equipped_sound_pack'

let cachedOverview: { data: GrowthOverview; expiresAt: number } | null = null

export function currentClientClock(): {
  local_date: string
  local_hour: number
  local_minute: number
} {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return {
    local_date: `${y}-${m}-${d}`,
    local_hour: now.getHours(),
    local_minute: now.getMinutes(),
  }
}

export function getCachedEquippedFrame(): string {
  return browserStorage.readRaw('local', FRAME_STORAGE_KEY) || 'none'
}

export function getCachedSoundPack(): string {
  return browserStorage.readRaw('local', SOUND_PACK_STORAGE_KEY) || 'crisp'
}

export function cacheWardrobePrefs(wardrobe?: WardrobeState): void {
  if (!wardrobe || typeof window === 'undefined') return
  browserStorage.writeRaw('local', FRAME_STORAGE_KEY, wardrobe.equippedFrameId || 'none')
  browserStorage.writeRaw('local', SOUND_PACK_STORAGE_KEY, wardrobe.equippedSoundPack || 'crisp')
}

export function frameRingClass(frameId: string): string {
  switch (frameId) {
    case 'cobalt-ring':
      return 'dt-frame-cobalt'
    case 'amber-wreath':
      return 'dt-frame-amber'
    case 'frost-prism':
      return 'dt-frame-frost'
    case 'gold-laurel':
      return 'dt-frame-gold'
    case 'starlight-crown':
      return 'dt-frame-starlight'
    default:
      return ''
  }
}

export function cardThemeSurfaceStyle(themeId: string): {
  wrapperClass: string
  accentTextClass: string
  isDarkSurface: boolean
} {
  switch (themeId) {
    case 'cobalt-mist':
      return {
        wrapperClass: 'dt-passport-cobalt',
        accentTextClass: 'text-primary',
        isDarkSurface: false,
      }
    case 'amber-study':
      return {
        wrapperClass: 'dt-passport-amber',
        accentTextClass: 'text-warning-foreground',
        isDarkSurface: false,
      }
    case 'frost-aurora':
      return {
        wrapperClass: 'dt-passport-frost',
        accentTextClass: 'text-info-foreground',
        isDarkSurface: false,
      }
    case 'celadon-silk':
      return {
        wrapperClass: 'dt-passport-celadon',
        accentTextClass: 'text-success-foreground',
        isDarkSurface: false,
      }
    case 'gilded-study':
      return {
        wrapperClass: 'dt-passport-gilded',
        accentTextClass: 'text-warning-foreground',
        isDarkSurface: false,
      }
    case 'celestial-orbit':
      return {
        wrapperClass: 'dt-passport-celestial',
        accentTextClass: 'text-sky-300',
        isDarkSurface: true,
      }
    case 'deep-cosmos':
      return {
        wrapperClass: 'dt-passport-cosmos',
        accentTextClass: 'text-cyan-300',
        isDarkSurface: true,
      }
    default:
      return {
        wrapperClass: 'dt-passport-porcelain',
        accentTextClass: 'text-primary',
        isDarkSurface: false,
      }
  }
}

export function publishGrowthPulse(notice: GrowthPulseNotice): void {
  if (typeof window === 'undefined') return
  try {
    if (notice.overview) {
      cachedOverview = { data: notice.overview, expiresAt: Date.now() + 4000 }
      cacheWardrobePrefs(notice.overview.wardrobe)
      publishMomentumUpdate(notice.overview.momentum)
      window.dispatchEvent(new CustomEvent<GrowthOverview>(OVERVIEW_EVENT, { detail: notice.overview }))
    }
    window.dispatchEvent(new CustomEvent<GrowthPulseNotice>(PULSE_EVENT, { detail: notice }))
  } catch {
    // Ignore dispatch errors in restricted contexts
  }
}

export function publishGrowthOverview(overview: GrowthOverview): void {
  if (typeof window === 'undefined') return
  try {
    cachedOverview = { data: overview, expiresAt: Date.now() + 4000 }
    cacheWardrobePrefs(overview.wardrobe)
    publishMomentumUpdate(overview.momentum)
    window.dispatchEvent(new CustomEvent<GrowthOverview>(OVERVIEW_EVENT, { detail: overview }))
  } catch {
    // Ignore
  }
}

export function subscribeGrowthPulses(listener: (notice: GrowthPulseNotice) => void): () => void {
  if (typeof window === 'undefined') return () => {}
  const handler = (event: Event) => {
    const detail = (event as CustomEvent<GrowthPulseNotice>).detail
    if (detail) listener(detail)
  }
  window.addEventListener(PULSE_EVENT, handler)
  return () => window.removeEventListener(PULSE_EVENT, handler)
}

export function subscribeGrowthOverview(listener: (overview: GrowthOverview) => void): () => void {
  if (typeof window === 'undefined') return () => {}
  const handler = (event: Event) => {
    const detail = (event as CustomEvent<GrowthOverview>).detail
    if (detail) listener(detail)
  }
  window.addEventListener(OVERVIEW_EVENT, handler)
  return () => window.removeEventListener(OVERVIEW_EVENT, handler)
}

function emptyGrowthOverview(): GrowthOverview {
  const clock = currentClientClock()
  return {
    date: clock.local_date,
    momentum: {
      comboCount: 0,
      shieldAvailable: false,
      momentumTotal: 0,
      redeemedBounties: 0,
    },
    extendedLevel: {
      majorLevel: 1,
      subRank: 1,
      subRankRoman: 'I',
      overallStep: 1,
      totalSteps: 1,
      subMinXp: 0,
      subNextXp: 100,
      subProgressRatio: 0,
      prestigeLevel: 0,
      seasonLabelZh: '',
      seasonLabelEn: '',
    },
    domains: [],
    rhythm: {
      windowStartHour: 20,
      windowStartMinute: 0,
      windowDurationMin: 60,
      inGoldenWindow: false,
      todayWindowBonusXp: 0,
      dailyWindowBonusCap: 0,
      weeklyGoalDays: 5,
      weeklyActiveDays: 0,
      weeklyChestReady: false,
      weeklyChestClaimed: false,
      freezeTokens: 0,
      maxFreezeTokens: 0,
      isRestDayToday: false,
      resonanceAwardedToday: false,
      todayXp: 0,
      dailyGoalXp: 100,
      heatmap: [],
    },
    dailyQuests: {
      items: [],
      completedCount: 0,
      totalCount: 0,
      allCompleted: false,
      chestClaimed: false,
      chestXp: 0,
      rerollsRemaining: 0,
      maxRerolls: 0,
    },
    achievements: {
      visible: [],
      hidden: [],
      unlockedVisibleCount: 0,
      unlockedHiddenCount: 0,
    },
    partnerBonds: [],
    keepsakes: [],
    wardrobe: {
      equippedFrameId: getCachedEquippedFrame(),
      equippedBadgeId: 'none',
      equippedSoundPack: getCachedSoundPack(),
      frames: [],
      sounds: [],
      customWarmupUnlocked: false,
    },
  }
}

export async function getGrowthOverview(workspaceId?: string): Promise<GrowthOverview> {
  // Gamified growth engine was stripped to side/exam-rails-and-gamification.
  const overview = emptyGrowthOverview()
  if (workspaceId === undefined) {
    cachedOverview = { data: overview, expiresAt: Date.now() + 4000 }
    setSwrData('growth:overview:default', overview)
  }
  return overview
}

export async function getCachedGrowthOverview(): Promise<GrowthOverview> {
  if (cachedOverview && cachedOverview.expiresAt > Date.now()) {
    return cachedOverview.data
  }
  return swrQuery(
    'growth:overview:default',
    () => getGrowthOverview(),
    { staleTimeMs: 4000 },
  )
}

/** Hover/focus prefetch helper for 0ms navigation into Growth Passport & Profile. */
export function prefetchGrowthOverview(): void {
  prefetchSwr('growth:overview:default', () => getGrowthOverview(), 12_000)
}
