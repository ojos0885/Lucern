import type { Attempt, Experiment, GuideTab } from './attempts'
import { selection } from './core'
import type { QuestionContext } from './useQuestions'

export type { Experiment, GuideTab } from './attempts'

// Earlier lesson snapshots have spaces after commas. Keep the general prose
// and currency rules intact and normalize numeric tuples only in our guides.
export function lessonMath(text: string) {
  return text.replace(/\$-?\d+(?:,\s*-?\d+)+\$/g, numbers => numbers.replace(/\s/g, ''))
}

export function mappingExpression(offset: number, factor: number) {
  const term = factor === 1 ? '' : factor === -1 ? '-' : String(factor)
  return `$g(t)=f(${offset}${factor > 0 ? '+' : ''}${term}t)$`
}

export function practiceContext(
  view: Attempt,
  tab: GuideTab,
  index: number,
  experiment: Experiment | undefined,
  tabLabel: string
): QuestionContext {
  const { source, variant, guide, question } = view
  const current = guide?.steps[index]
  const drawing = tab === 'figure' && guide?.diagram
  const offset = drawing ? (experiment?.offset ?? drawing.offset) : undefined
  const frame = drawing ? (experiment?.frame ?? 0) : undefined
  const step =
    drawing && offset != null
      ? `${tabLabel} · ${mappingExpression(offset, drawing.factor)}`
      : tab === 'short'
        ? `${tabLabel} · ${guide?.method ?? ''}`
        : current?.prompt
  return {
    location: {
      id: view.attempt_id,
      number: question.number,
      focus: index,
      tab,
      trial: drawing ? (experiment ?? { offset: drawing.offset, frame: 0 }) : undefined,
    },
    key: JSON.stringify([
      view.attempt_id,
      source.material_id,
      source.revision,
      source.version,
      source.item_id,
      variant,
      tab,
      tab === 'steps' ? current?.step_id : undefined,
      offset,
      frame,
    ]),
    initial: selection(source, question.page),
    questionId: source.item_id,
    step: step?.slice(0, 400),
  }
}
