import { browserStorage } from "@/shared/storage";
import { WARMUP_TRACK_BANKS, type WarmupQuestion } from "./warmup-question-bank";

export type { WarmupQuestion };

export interface WarmupDeck {
  id: string;
  trackId?: string;
  title: string;
  subtitle: string;
  questions: [WarmupQuestion, WarmupQuestion, WarmupQuestion];
}

export interface WarmupTrackMeta {
  id: string;
  label: string;
  title: string;
  subtitle: string;
  totalQuestions: number;
  exploredQuestions: number;
}

export interface WarmupPoolProgress {
  exploredTotal: number;
  poolTotal: number;
  trackExplored: number;
  trackTotal: number;
}

interface WarmupHistoryState {
  seenIds: string[];
  missedIds: string[];
  lastTrackId: string;
  roundCounter: number;
}

export const SMART_MIX_TRACK_ID = "smart-mix";
const WARMUP_HISTORY_KEY = "dt_warmup_history_v2";
const SMART_MIX_META = {
  labelZh: "综合漫游",
  labelEn: "Smart Mix",
  titleZh: "综合漫游 · 六域博雅混排",
  titleEn: "Smart Mix · Six-Domain Polymath",
  subtitleZh: "跨认知、历史、文学、科学、经济、哲思六大领域智能抽取未见新题",
  subtitleEn:
    "Draws unseen questions across thinking, history, expression, science, economics, and philosophy",
} as const;

function isZhLanguage(language: string): boolean {
  return String(language || "en").toLowerCase().startsWith("zh");
}

function hashSeed(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

const FOUR_PERMUTATIONS: readonly (readonly [0 | 1 | 2 | 3, 0 | 1 | 2 | 3, 0 | 1 | 2 | 3, 0 | 1 | 2 | 3])[] = [
  [0, 1, 2, 3],
  [1, 0, 3, 2],
  [2, 3, 0, 1],
  [3, 2, 1, 0],
  [1, 2, 0, 3],
  [2, 0, 3, 1],
  [3, 1, 2, 0],
  [0, 3, 1, 2],
  [1, 3, 2, 0],
  [2, 1, 3, 0],
  [3, 0, 1, 2],
  [2, 3, 1, 0],
];

export function shuffleWarmupQuestion(
  question: WarmupQuestion,
  seedSalt = 0,
): WarmupQuestion {
  const perm =
    FOUR_PERMUTATIONS[hashSeed(`${question.id}:${seedSalt}`) % FOUR_PERMUTATIONS.length];
  const nextOptions: [string, string, string, string] = [
    question.options[perm[0]],
    question.options[perm[1]],
    question.options[perm[2]],
    question.options[perm[3]],
  ];
  const nextCorrect = perm.indexOf(question.correctIndex) as 0 | 1 | 2 | 3;
  return {
    ...question,
    options: nextOptions,
    correctIndex: nextCorrect >= 0 ? nextCorrect : 0,
  };
}

function readHistory(): WarmupHistoryState {
  if (typeof window === "undefined") {
    return { seenIds: [], missedIds: [], lastTrackId: "", roundCounter: 0 };
  }
  try {
    const raw = browserStorage.readRaw("local", WARMUP_HISTORY_KEY);
    if (!raw) return { seenIds: [], missedIds: [], lastTrackId: "", roundCounter: 0 };
    const parsed = JSON.parse(raw) as Partial<WarmupHistoryState>;
    return {
      seenIds: Array.isArray(parsed.seenIds)
        ? parsed.seenIds.filter((x): x is string => typeof x === "string")
        : [],
      missedIds: Array.isArray(parsed.missedIds)
        ? parsed.missedIds.filter((x): x is string => typeof x === "string")
        : [],
      lastTrackId: typeof parsed.lastTrackId === "string" ? parsed.lastTrackId : "",
      roundCounter:
        typeof parsed.roundCounter === "number" && Number.isFinite(parsed.roundCounter)
          ? Math.max(0, Math.floor(parsed.roundCounter))
          : 0,
    };
  } catch {
    return { seenIds: [], missedIds: [], lastTrackId: "", roundCounter: 0 };
  }
}

function writeHistory(state: WarmupHistoryState): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("local", WARMUP_HISTORY_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage quota errors
  }
}

function allQuestionsForLanguage(language: string): WarmupQuestion[] {
  const zh = isZhLanguage(language);
  return WARMUP_TRACK_BANKS.flatMap((b) => (zh ? b.zhQuestions : b.enQuestions));
}

function poolForTrack(language: string, trackId: string): WarmupQuestion[] {
  const zh = isZhLanguage(language);
  if (trackId === SMART_MIX_TRACK_ID) {
    // Interleave across tracks so sequential slices naturally span diverse disciplines
    const maxLen = Math.max(
      ...WARMUP_TRACK_BANKS.map((b) => (zh ? b.zhQuestions.length : b.enQuestions.length)),
    );
    const interleaved: WarmupQuestion[] = [];
    for (let i = 0; i < maxLen; i += 1) {
      for (const bank of WARMUP_TRACK_BANKS) {
        const list = zh ? bank.zhQuestions : bank.enQuestions;
        if (i < list.length) interleaved.push(list[i]);
      }
    }
    return interleaved;
  }
  const found =
    WARMUP_TRACK_BANKS.find((b) => b.id === trackId) ?? WARMUP_TRACK_BANKS[0];
  return [...(zh ? found.zhQuestions : found.enQuestions)];
}

export function getWarmupTracks(language: string): WarmupTrackMeta[] {
  const zh = isZhLanguage(language);
  const history = readHistory();
  const seenSet = new Set(history.seenIds);
  const allPool = allQuestionsForLanguage(language);

  const domainTracks: WarmupTrackMeta[] = WARMUP_TRACK_BANKS.map((bank) => {
    const list = zh ? bank.zhQuestions : bank.enQuestions;
    const explored = list.filter((q) => seenSet.has(q.id)).length;
    return {
      id: bank.id,
      label: zh ? bank.labelZh : bank.labelEn,
      title: zh ? bank.titleZh : bank.titleEn,
      subtitle: zh ? bank.subtitleZh : bank.subtitleEn,
      totalQuestions: list.length,
      exploredQuestions: explored,
    };
  });

  const mixTrack: WarmupTrackMeta = {
    id: SMART_MIX_TRACK_ID,
    label: zh ? SMART_MIX_META.labelZh : SMART_MIX_META.labelEn,
    title: zh ? SMART_MIX_META.titleZh : SMART_MIX_META.titleEn,
    subtitle: zh ? SMART_MIX_META.subtitleZh : SMART_MIX_META.subtitleEn,
    totalQuestions: allPool.length,
    exploredQuestions: allPool.filter((q) => seenSet.has(q.id)).length,
  };

  return [...domainTracks, mixTrack];
}

export function getWarmupPoolProgress(
  language: string,
  trackId: string,
): WarmupPoolProgress {
  const history = readHistory();
  const seenSet = new Set(history.seenIds);
  const allPool = allQuestionsForLanguage(language);
  const trackPool = poolForTrack(language, trackId);
  return {
    exploredTotal: allPool.filter((q) => seenSet.has(q.id)).length,
    poolTotal: allPool.length,
    trackExplored: trackPool.filter((q) => seenSet.has(q.id)).length,
    trackTotal: trackPool.length,
  };
}

export function resolveInitialWarmupTrack(language: string): string {
  const history = readHistory();
  // Brand-new learner starts on humanities-thinking; returning learners automatically rotate or resume unseen pools
  if (history.seenIds.length === 0 && !history.lastTrackId) {
    return WARMUP_TRACK_BANKS[0].id;
  }
  const seenSet = new Set(history.seenIds);
  if (history.lastTrackId === SMART_MIX_TRACK_ID) {
    return SMART_MIX_TRACK_ID;
  }
  const lastIdx = WARMUP_TRACK_BANKS.findIndex((b) => b.id === history.lastTrackId);
  if (lastIdx >= 0) {
    const nextIdx = (lastIdx + 1) % WARMUP_TRACK_BANKS.length;
    const candidate = WARMUP_TRACK_BANKS[nextIdx];
    const pool = poolForTrack(language, candidate.id);
    if (pool.some((q) => !seenSet.has(q.id))) {
      return candidate.id;
    }
  }
  return SMART_MIX_TRACK_ID;
}

export function recordWarmupQuestionOutcome(
  questionId: string,
  isCorrect: boolean,
  trackId?: string,
): void {
  const history = readHistory();
  const seenFiltered = history.seenIds.filter((id) => id !== questionId);
  seenFiltered.push(questionId);

  let nextMissed = history.missedIds.filter((id) => id !== questionId);
  if (!isCorrect) {
    nextMissed = [...nextMissed, questionId];
  }

  writeHistory({
    seenIds: seenFiltered,
    missedIds: nextMissed,
    lastTrackId: trackId || history.lastTrackId,
    roundCounter: history.roundCounter,
  });
}

export function advanceWarmupRoundCounter(trackId?: string): number {
  const history = readHistory();
  const nextCounter = history.roundCounter + 1;
  writeHistory({
    ...history,
    lastTrackId: trackId || history.lastTrackId,
    roundCounter: nextCounter,
  });
  return nextCounter;
}

export function drawWarmupRound(
  language: string,
  options?: {
    trackId?: string;
    excludeQuestionIds?: readonly string[];
    variationOffset?: number;
  },
): WarmupDeck {
  const zh = isZhLanguage(language);
  const trackId = options?.trackId || WARMUP_TRACK_BANKS[0].id;
  const excludeSet = new Set(options?.excludeQuestionIds || []);
  const variationOffset = options?.variationOffset ?? 0;

  const history = readHistory();
  let seenSet = new Set(history.seenIds);
  const missedSet = new Set(history.missedIds);
  const pool = poolForTrack(language, trackId);
  const recentTail = new Set(history.seenIds.slice(-3));

  const chosen: WarmupQuestion[] = [];

  // 1. After >= 2 rounds, optionally resurface at most 1 due missed question (not in immediate exclusion/recent tail)
  if (history.roundCounter + variationOffset >= 2 && missedSet.size > 0) {
    const dueMissed = pool.find(
      (q) => missedSet.has(q.id) && !excludeSet.has(q.id) && !recentTail.has(q.id),
    );
    if (dueMissed) {
      chosen.push(dueMissed);
    }
  }

  // 2. Fill from unseen questions in this track (rotated by variationOffset when swapping batches)
  const unseenAvailable = pool.filter(
    (q) => !seenSet.has(q.id) && !excludeSet.has(q.id) && !chosen.some((c) => c.id === q.id),
  );
  if (unseenAvailable.length > 0) {
    const shift =
      variationOffset > 0
        ? (variationOffset * 3) % unseenAvailable.length
        : 0;
    for (let i = 0; i < unseenAvailable.length && chosen.length < 3; i += 1) {
      chosen.push(unseenAvailable[(i + shift) % unseenAvailable.length]);
    }
  }

  // 3. If fewer than 3 unseen remain in this track, reset seen state for ONLY this track's pool
  //    (while still avoiding excludeSet & already chosen cards so back-to-back rounds NEVER collide!)
  if (chosen.length < 3) {
    const trackIds = new Set(pool.map((q) => q.id));
    const chosenIds = new Set(chosen.map((c) => c.id));
    const prunedSeen = history.seenIds.filter(
      (id) => !trackIds.has(id) || excludeSet.has(id) || chosenIds.has(id),
    );
    if (prunedSeen.length !== history.seenIds.length) {
      writeHistory({
        ...history,
        seenIds: prunedSeen,
      });
      seenSet = new Set(prunedSeen);
    }
    const freshAfterCycle = pool.filter(
      (q) => !excludeSet.has(q.id) && !chosen.some((c) => c.id === q.id),
    );
    const shift =
      freshAfterCycle.length > 0
        ? ((history.roundCounter + variationOffset) * 3) % freshAfterCycle.length
        : 0;
    for (let i = 0; i < freshAfterCycle.length && chosen.length < 3; i += 1) {
      chosen.push(freshAfterCycle[(i + shift) % freshAfterCycle.length]);
    }
  }

  // 4. Final safety fallback if pool itself has <= 3 items
  for (const fallbackQ of pool) {
    if (chosen.length >= 3) break;
    if (!chosen.some((c) => c.id === fallbackQ.id)) {
      chosen.push(fallbackQ);
    }
  }

  const salt = history.roundCounter + variationOffset;
  const shuffledTriplet: [WarmupQuestion, WarmupQuestion, WarmupQuestion] = [
    shuffleWarmupQuestion(chosen[0], salt),
    shuffleWarmupQuestion(chosen[1], salt + 1),
    shuffleWarmupQuestion(chosen[2], salt + 2),
  ];

  if (trackId === SMART_MIX_TRACK_ID) {
    return {
      id: SMART_MIX_TRACK_ID,
      trackId: SMART_MIX_TRACK_ID,
      title: zh ? SMART_MIX_META.titleZh : SMART_MIX_META.titleEn,
      subtitle: zh ? SMART_MIX_META.subtitleZh : SMART_MIX_META.subtitleEn,
      questions: shuffledTriplet,
    };
  }

  const bank =
    WARMUP_TRACK_BANKS.find((b) => b.id === trackId) ?? WARMUP_TRACK_BANKS[0];
  return {
    id: bank.id,
    trackId: bank.id,
    title: zh ? bank.titleZh : bank.titleEn,
    subtitle: zh ? bank.subtitleZh : bank.subtitleEn,
    questions: shuffledTriplet,
  };
}

/**
 * Legacy helper returning one representative 3-question deck per track
 * (draws unseen questions dynamically via drawWarmupRound).
 */
export function getWarmupDecks(language: string): readonly WarmupDeck[] {
  return WARMUP_TRACK_BANKS.map((bank) =>
    drawWarmupRound(language, { trackId: bank.id }),
  );
}
