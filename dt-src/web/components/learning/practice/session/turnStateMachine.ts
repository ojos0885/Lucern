import { type PracticeRating } from '@/lib/practice-api'

export const RATINGS: { value: PracticeRating; label: string; description: string }[] = [
  { value: 'again', label: 'Again', description: 'Practice again this round' },
  { value: 'hard', label: 'Hard', description: 'I needed a hint' },
  { value: 'good', label: 'Mastered', description: 'Review in a few days' },
  { value: 'easy', label: 'Easy', description: 'I knew it confidently' },
]

export function reviewTransition(rating: PracticeRating, fixedRound: boolean) {
  return {
    appendedAgain: rating === 'again' && !fixedRound,
    wasFixedAgain: rating === 'again' && fixedRound,
  }
}
