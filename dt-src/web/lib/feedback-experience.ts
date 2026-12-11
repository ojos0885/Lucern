'use client'

import { useEffect, useState } from 'react'
import { browserStorage } from '@/shared/storage'

export type FeedbackExperienceMode = 'pure' | 'minimal' | 'partner'
export type FeedbackTone =
  | 'hit'
  | 'hint'
  | 'miss'
  | 'bounty'
  | 'insight'
  | 'gate_clear'
  | 'secret_reveal'
export type PartnerMood = 'idle' | 'alert' | 'delight' | 'sigh'
export type AvatarVariant = 'linyu' | 'suhe' | 'vesper' | 'aqi' | 'artifact' | 'classic'

export type PartnerReaction = {
  partnerId: string
  tone: string
  message: string
  streak: number
} | {

  partner_id: string
  partner_name?: string
  avatar_variant?: AvatarVariant
  mood: PartnerMood
  hook_key: string
  utterance: string
}

export interface RewardPulse {
  eventId: string
  tone: FeedbackTone
  momentumDelta: number
  comboCount: number
  shieldAvailable: boolean
  shieldConsumed: boolean
  bountyRedeemed: boolean
  insight?: {
    kind: string
    label: string
    evidenceQuote?: string
  } | null
  partnerReaction?: PartnerReaction | null
  gateCleared?: boolean
}

export interface ProgressionReward {
  level: number
  minXp?: number
  title: string
  titleEn: string
  desc: string
  descEn: string
}

export interface ProgressionTier {
  level: number
  minXp: number
  badge: string
  title: string
  titleEn: string
  rewardTitle: string
  rewardTitleEn: string
  rewardDesc: string
  rewardDescEn: string
  unlocked: boolean
  current: boolean
}

export interface ProgressionSummary {
  level: number
  title: string
  titleEn: string
  badge: string
  currentXp: number
  levelMinXp: number
  nextLevelXp: number
  progressRatio: number
  xpToNext: number
  isMaxLevel: boolean
  bondLevel: number
  bondTitle: string
  bondTitleEn: string
  bondInteractions: number
  comboCount: number
  redeemedBounties: number
  tiers: ProgressionTier[]
  nextReward: ProgressionReward | null
}

export interface MomentumState {
  comboCount: number
  shieldAvailable: boolean
  momentumTotal: number
  redeemedBounties: number
  progression?: ProgressionSummary
}

export interface XpEventResult {
  eventId: string
  xpDelta: number
  leveledUp: boolean
  previousLevel: number
  newLevel: number
  newlyUnlockedReward: ProgressionReward | null
  momentum: MomentumState
}

export interface FieldNoteItem {
  id: string
  partner_id: string
  topic: string
  observation: string
  evidence_quote?: string
  status: 'pending' | 'confirmed' | 'dismissed'
  created_at: number
  updated_at: number
}

export interface StepAuditChallenge {
  entry_id: number
  title: string
  prompt: string
  steps: string[]
  claim: string
  expected_verdict: 'green' | 'red'
  rationale: string
}

export interface TriadLockItem {
  id: string
  tag: string
  statement: string
  expected: boolean
}

export interface TriadLockChallenge {
  entry_id: number
  title: string
  items: TriadLockItem[]
}

export interface FeynmanDefuseResult {
  entry_id: number
  defused: boolean
  feedback: string
  insight?: {
    kind: string
    label: string
    evidenceQuote?: string
  } | null
  partnerReaction?: PartnerReaction | null
}

export interface ChronicleItem {
  id: string
  partner_id: string
  entry_id: number
  topic: string
  mistake_sentence: string
  counterexample?: string
  fixed_at: number | null
  created_at: number
}

export interface AlchemySandbox {
  entry_id: number
  title: string
  ingredients: Array<{ id: string; label: string; role: string }>
  valid_pair: string[]
  synthesis_result: string
  timeline_steps: Array<{ id: string; text: string }>
}

export interface RoundtableRecap {
  topic: string
  beats: Array<{
    partner_id: string
    partner_name: string
    avatar_variant: AvatarVariant
    line: string
  }>
  cheatsheetMarkdown: string
  pinnedToGroup?: boolean
}

export interface RoundRecapItem {
  id: number
  question: string
  section_title?: string
  material_title?: string
  due_at: number
  interval_days: number
  is_mistake: number
  streak: number
  review_count: number
}

export interface RoundRecap {
  total: number
  clearedCount: number
  againCount: number
  durationSec: number
  items: RoundRecapItem[]
  momentum: MomentumState
  partnerReaction?: PartnerReaction | null
  fieldNoteDraft?: FieldNoteItem | null
}

const MODE_KEY = 'dt_feedback_mode'
const SOUND_KEY = 'dt_feedback_sound'
const SFX_VOLUME_KEY = 'dt_feedback_sfx_volume'
const SUBTLE_FOLEY_KEY = 'dt_feedback_subtle_foley'
const KEYCAP_ECHO_KEY = 'dt_feedback_keycap_echo'
const PARTNER_KEY = 'dt_feedback_partner_id'
const PREFS_EVENT = 'dt-feedback-prefs-changed'
const MOMENTUM_EVENT = 'dt-momentum-updated'

const CLIENT_LEVEL_TIERS = [
  {
    level: 1,
    minXp: 0,
    badge: 'spark',
    title: '启程学徒',
    titleEn: 'Spark Seeker',
    rewardTitle: '通识热身台 & 1 槽展柜',
    rewardTitleEn: 'Warmup Deck & 1 Showcase Slot',
    rewardDesc: '随时开启 3 题人文通识快问快答，零门槛攒下第一桶经验值，开启澄灯研习之旅。',
    rewardDescEn: 'Launch a 3-question humanities warmup anytime and open your first showcase slot.',
  },
  {
    level: 2,
    minXp: 75,
    badge: 'compass',
    title: '思辨行者',
    titleEn: 'Curious Explorer',
    rewardTitle: '自建 AI 热身 · 钴蓝星环 · 雅器席 I',
    rewardTitleEn: 'Custom AI Warmup · Cobalt Halo · Curio Slot I',
    rewardDesc: '解锁自定义主题 AI 热身、青瓷轻鸣音色、2 槽精选展柜与第 1 件书房雅器席位。',
    rewardDescEn: 'Unlocks custom AI warmup decks, Celadon Bell audio, 2 showcase slots, and Curio Slot I.',
  },
  {
    level: 3,
    minXp: 280,
    badge: 'shield',
    title: '洞见学者',
    titleEn: 'Insight Scholar',
    rewardTitle: '委托重掷 2 次 · 琥珀麦穗 · 满编 3 槽展柜',
    rewardTitleEn: '2× Quest Rerolls · Amber Wreath · 3 Showcase Slots',
    rewardDesc: '每日委托重掷上限升至 2 次，解锁琥珀书案底纹、钢笔落纸音色与完整 3 槽展柜。',
    rewardDescEn: 'Raises daily quest rerolls to 2, unlocks Amber Study card theme, Studio Soft audio, and 3 showcase slots.',
  },
  {
    level: 4,
    minXp: 720,
    badge: 'crown',
    title: '博雅策士',
    titleEn: 'Liberal Strategist',
    rewardTitle: '黄金倍率 1.35× · 银霜极光 · 雅器席 II',
    rewardTitleEn: '1.35× Golden Window · Frost Aurora · Curio Slot II',
    rewardDesc: '黄金时段加成跃升至 1.35×，解锁银霜棱镜头像框、银霜极光名片、冰晶风铃与第 2 件雅器席位。',
    rewardDescEn: 'Upgrades golden window multiplier to 1.35× and unlocks Frost Aurora card, Frost Chime audio, and Curio Slot II.',
  },
  {
    level: 5,
    minXp: 1600,
    badge: 'gem',
    title: '格物智者',
    titleEn: 'Deep Synthesist',
    rewardTitle: '青玉微光底纹 · 深度变式热身 · 伙伴长信',
    rewardTitleEn: 'Celadon Silk Card · Deep Warmup · Partner Letter',
    rewardDesc: '迈入高阶研习分水岭，解锁青玉微光名片底纹、进阶思辨题型与伙伴深度手写长信。',
    rewardDescEn: 'Unlocks the Celadon Silk passport theme, deeper reasoning warmups, and handwritten partner letters.',
  },
  {
    level: 6,
    minXp: 3000,
    badge: 'flame',
    title: '研习导师',
    titleEn: 'Studio Mentor',
    rewardTitle: '护盾上限 3 枚 · 鎏金书房 · 竹林古琴 · 雅器席 III',
    rewardTitleEn: '3 Focus Shields · Gilded Study · Guqin · Curio Slot III',
    rewardDesc: '心流护盾上限升至 3 枚，解锁研习金桂光环、鎏金书房名片、竹林古琴、第 3 件雅器席位与年鉴卡导出。',
    rewardDescEn: 'Raises shield cap to 3 and unlocks Gold Laurel, Gilded Study card, Guqin sound, Curio Slot III, and Chronicle poster export.',
  },
  {
    level: 7,
    minXp: 5200,
    badge: 'orbit',
    title: '澄灯宗师',
    titleEn: 'Lucern Grandmaster',
    rewardTitle: '苍穹星轨名片 · 宝箱加赠典藏书签',
    rewardTitleEn: 'Celestial Orbit Card · Bonus Keepsake Drop',
    rewardDesc: '解锁苍穹星轨动态名片底纹与启动页宗师徽记，每日全清宝箱额外沉淀人文典藏。',
    rewardDescEn: 'Unlocks Celestial Orbit card theme, splash grandmaster crest, and enhanced daily chest keepsakes.',
  },
  {
    level: 8,
    minXp: 8600,
    badge: 'star',
    title: '天光典藏',
    titleEn: 'Celestial Polymath',
    rewardTitle: '星耀双轨星晷 · 深海星穹 · 星海编钟 · 威望循环',
    rewardTitleEn: 'Starlight Astrolabe · Deep Cosmos · Prestige Loop',
    rewardDesc: '登顶最高荣誉阶位，解锁星耀典藏自转星晷、深海星穹名片、星海编钟与季候威望无限进阶。',
    rewardDescEn: 'Peak mastery rank unlocking Starlight Astrolabe frame, Deep Cosmos card, Starlight Bell audio, and Seasonal Prestige.',
  },
] as const

const CLIENT_BOND_TIERS = [
  { level: 1, minScore: 0, title: '初识同行', titleEn: 'New Companion' },
  { level: 2, minScore: 45, title: '渐入佳境', titleEn: 'In Sync' },
  { level: 3, minScore: 160, title: '心有灵犀', titleEn: 'Kindred Minds' },
  { level: 4, minScore: 380, title: '知己共研', titleEn: 'Trusted Co-Scholar' },
] as const

export function resolveProgressionSummary(momentum: MomentumState): ProgressionSummary {
  if (momentum.progression && Array.isArray(momentum.progression.tiers) && momentum.progression.tiers.length > 0) {
    return momentum.progression
  }
  const xp = Math.max(0, Math.floor(momentum.momentumTotal || 0))
  let idx = 0
  for (let i = 0; i < CLIENT_LEVEL_TIERS.length; i += 1) {
    if (xp >= CLIENT_LEVEL_TIERS[i].minXp) idx = i
  }
  const current = CLIENT_LEVEL_TIERS[idx]
  const next = CLIENT_LEVEL_TIERS[idx + 1] ?? null
  const progressRatio = next
    ? Math.min(1, Math.max(0, (xp - current.minXp) / Math.max(1, next.minXp - current.minXp)))
    : 1
  let bond: (typeof CLIENT_BOND_TIERS)[number] = CLIENT_BOND_TIERS[0]
  for (const candidate of CLIENT_BOND_TIERS) {
    if (xp >= candidate.minScore) bond = candidate
  }
  return {
    level: current.level,
    title: current.title,
    titleEn: current.titleEn,
    badge: current.badge,
    currentXp: xp,
    levelMinXp: current.minXp,
    nextLevelXp: next ? next.minXp : current.minXp,
    progressRatio,
    xpToNext: next ? Math.max(0, next.minXp - xp) : 0,
    isMaxLevel: !next,
    bondLevel: bond.level,
    bondTitle: bond.title,
    bondTitleEn: bond.titleEn,
    bondInteractions: 0,
    comboCount: momentum.comboCount,
    redeemedBounties: momentum.redeemedBounties,
    tiers: CLIENT_LEVEL_TIERS.map((tier) => ({
      ...tier,
      unlocked: xp >= tier.minXp,
      current: tier.level === current.level,
    })),
    nextReward: next
      ? {
          level: next.level,
          minXp: next.minXp,
          title: next.rewardTitle,
          titleEn: next.rewardTitleEn,
          desc: next.rewardDesc,
          descEn: next.rewardDescEn,
        }
      : null,
  }
}

export function publishMomentumUpdate(momentum: MomentumState): void {
  if (typeof window === 'undefined') return
  try {
    window.dispatchEvent(new CustomEvent<MomentumState>(MOMENTUM_EVENT, { detail: momentum }))
  } catch {
    // Ignore dispatch errors in restricted environments
  }
}

export function subscribeMomentumUpdates(listener: (momentum: MomentumState) => void): () => void {
  if (typeof window === 'undefined') return () => {}
  const handler = (event: Event) => {
    const detail = (event as CustomEvent<MomentumState>).detail
    if (detail && typeof detail.momentumTotal === 'number') {
      listener(detail)
    }
  }
  window.addEventListener(MOMENTUM_EVENT, handler)
  return () => window.removeEventListener(MOMENTUM_EVENT, handler)
}

function safeStorageGet(key: string): string | null {
  return browserStorage.readRaw('local', key)
}

function safeStorageSet(key: string, value: string): void {
  if (typeof window === 'undefined') return
  browserStorage.writeRaw('local', key, value)
  try {
    window.dispatchEvent(new Event(PREFS_EVENT))
  } catch {
    // Ignore storage quota or sandbox restrictions
  }
}

export function getFeedbackMode(): FeedbackExperienceMode {
  const raw = safeStorageGet(MODE_KEY)
  if (raw === 'minimal' || raw === 'partner' || raw === 'pure') return raw
  return 'pure'
}

export function setFeedbackMode(mode: FeedbackExperienceMode): void {
  safeStorageSet(MODE_KEY, mode)
}

export function getFeedbackSoundEnabled(): boolean {
  const raw = safeStorageGet(SOUND_KEY)
  if (raw === 'false') return false
  return true
}

export function setFeedbackSoundEnabled(enabled: boolean): void {
  if (enabled) {
    // R73 P0-6: If the user unmutes sound while equipped pack was 'silent', auto-switch to 'crisp'
    // so enabling sound actually plays audible feedback instead of staying silently muted.
    const pack = safeStorageGet('dt_equipped_sound_pack')
    if (pack === 'silent') {
      safeStorageSet('dt_equipped_sound_pack', 'crisp')
    }
  }
  safeStorageSet(SOUND_KEY, enabled ? 'true' : 'false')
}

export function getFeedbackSfxVolume(): number {
  const raw = safeStorageGet(SFX_VOLUME_KEY)
  if (raw === null || raw === '') return 0.8
  const parsed = Number(raw)
  if (!Number.isFinite(parsed)) return 0.8
  return Math.min(1, Math.max(0, Math.round(parsed * 100) / 100))
}

export function setFeedbackSfxVolume(volume: number): void {
  const clamped = Number.isFinite(volume)
    ? Math.min(1, Math.max(0, Math.round(volume * 100) / 100))
    : 0.8
  safeStorageSet(SFX_VOLUME_KEY, String(clamped))
}

export function getSubtleFoleyEnabled(): boolean {
  const raw = safeStorageGet(SUBTLE_FOLEY_KEY)
  if (raw === 'false' || raw === '0') return false
  return true
}

export function setSubtleFoleyEnabled(enabled: boolean): void {
  safeStorageSet(SUBTLE_FOLEY_KEY, enabled ? 'true' : 'false')
}

export function getKeycapEchoEnabled(): boolean {
  const raw = safeStorageGet(KEYCAP_ECHO_KEY)
  if (raw === 'false' || raw === '0') return false
  return true
}

export function setKeycapEchoEnabled(enabled: boolean): void {
  safeStorageSet(KEYCAP_ECHO_KEY, enabled ? 'true' : 'false')
}

export function getSelectedPartnerId(): string {
  return safeStorageGet(PARTNER_KEY) || 'linyu'
}

export function setSelectedPartnerId(partnerId: string): void {
  safeStorageSet(PARTNER_KEY, partnerId || 'linyu')
}

export function useFeedbackPrefs() {
  const [mode, setModeState] = useState<FeedbackExperienceMode>(() => getFeedbackMode())
  const [soundEnabled, setSoundState] = useState<boolean>(() => getFeedbackSoundEnabled())
  const [sfxVolume, setSfxVolumeState] = useState<number>(() => getFeedbackSfxVolume())
  const [subtleFoleyEnabled, setSubtleFoleyState] = useState<boolean>(() =>
    getSubtleFoleyEnabled(),
  )
  const [keycapEchoEnabled, setKeycapEchoState] = useState<boolean>(() =>
    getKeycapEchoEnabled(),
  )
  const [partnerId, setPartnerState] = useState<string>(() => getSelectedPartnerId())

  useEffect(() => {
    const sync = () => {
      setModeState(getFeedbackMode())
      setSoundState(getFeedbackSoundEnabled())
      setSfxVolumeState(getFeedbackSfxVolume())
      setSubtleFoleyState(getSubtleFoleyEnabled())
      setKeycapEchoState(getKeycapEchoEnabled())
      setPartnerState(getSelectedPartnerId())
    }
    window.addEventListener(PREFS_EVENT, sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener(PREFS_EVENT, sync)
      window.removeEventListener('storage', sync)
    }
  }, [])

  return {
    mode,
    soundEnabled,
    sfxVolume,
    subtleFoleyEnabled,
    keycapEchoEnabled,
    partnerId,
    setMode: (next: FeedbackExperienceMode) => {
      setFeedbackMode(next)
      setModeState(next)
    },
    setSoundEnabled: (next: boolean) => {
      setFeedbackSoundEnabled(next)
      setSoundState(next)
    },
    setSfxVolume: (next: number) => {
      setFeedbackSfxVolume(next)
      setSfxVolumeState(getFeedbackSfxVolume())
    },
    setSubtleFoleyEnabled: (next: boolean) => {
      setSubtleFoleyEnabled(next)
      setSubtleFoleyState(next)
    },
    setKeycapEchoEnabled: (next: boolean) => {
      setKeycapEchoEnabled(next)
      setKeycapEchoState(next)
    },
    setPartnerId: (next: string) => {
      setSelectedPartnerId(next)
      setPartnerState(next)
    },
  }
}
