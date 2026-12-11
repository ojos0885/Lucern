export type SearchableTranscriptCue = { text: string }

export interface TranscriptSearchIndex {
  lowerTexts: readonly string[]
}

/** Pre-normalize cue text once per transcript snapshot so repeated queries scan 20k cues in milliseconds. */
export function createTranscriptSearchIndex(
  cues: readonly SearchableTranscriptCue[]
): TranscriptSearchIndex {
  return {
    lowerTexts: cues.map((cue) => (cue.text ? cue.text.toLocaleLowerCase() : '')),
  }
}

/** Search against a pre-normalized transcript index, preserving source cue indexes. */
export function transcriptMatchIndexesFromIndex(
  index: TranscriptSearchIndex,
  query: string
): number[] {
  const needle = query.trim().toLocaleLowerCase()
  if (!needle) return []
  const matches: number[] = []
  const { lowerTexts } = index
  for (let i = 0; i < lowerTexts.length; i += 1) {
    if (lowerTexts[i].includes(needle)) matches.push(i)
  }
  return matches
}

/** Return source cue indexes so filtered rows retain stable identity. */
export function transcriptMatchIndexes(
  cues: readonly SearchableTranscriptCue[],
  query: string
): number[] {
  const needle = query.trim().toLocaleLowerCase()
  if (!needle) return []
  const matches: number[] = []
  cues.forEach((cue, index) => {
    if (cue.text.toLocaleLowerCase().includes(needle)) matches.push(index)
  })
  return matches
}

/** Move through a filtered match list, wrapping at either end. */
export function stepTranscriptMatch(
  current: number,
  matchCount: number,
  direction: 1 | -1
): number {
  if (matchCount <= 0) return -1
  if (current < 0 || current >= matchCount) {
    return direction === 1 ? 0 : matchCount - 1
  }
  return (current + direction + matchCount) % matchCount
}
