'use client'

import { useState } from 'react'
import { ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import { Slider } from '@/shared/ui/Slider'
import { mappingExpression, type Experiment } from './practiceContext'
import type { Schema } from './api'

type Point = readonly [number, number]
type Points = readonly Point[]
type Drawing = Schema['MappingFigure']

export function mapPoints(points: Points, a: number, b: number): Point[] {
  return points.map(([x, y]) => [a + b * x, y])
}

function coordinate([x, y]: Point) {
  return `(${x}, ${y})`
}

function Plot({
  points,
  mapped = [],
  frame = 0,
}: {
  points: Points
  mapped?: Points
  frame?: number
}) {
  const { t } = useTranslation()
  const showing = frame > 0
  const all = showing ? [...points, ...mapped] : points
  const lo = Math.min(0, ...all.map(p => p[0]))
  const hi = Math.max(0, ...all.map(p => p[0]))
  const span = Math.max(1, hi - lo)
  const top = Math.max(1, ...all.map(p => p[1]))
  const x = (u: number) => 27 + ((u - lo) * 398) / span
  const y = (v: number) => 142 - (v * 112) / top
  const path = (data: Points) => data.map(([u, v]) => `${x(u)},${y(v)}`).join(' ')
  const shown = mapped.filter((_, i) => frame >= [2, 1, 3][i])
  const visibleX = [
    ...new Set([
      0,
      ...all.filter((_, i) => i < points.length).map(p => p[0]),
      ...shown.map(p => p[0]),
    ]),
  ]
    .sort((a, b) => a - b)
    .filter((v, i, arr) => !i || x(v) - x(arr[i - 1]) > 33)
  return (
    <div className="practice-plot">
      <svg viewBox="0 0 454 183" aria-hidden="true" fill="none">
        <g stroke="var(--border)" strokeWidth="1.5">
          <path d={`M12 142H442 M${x(0)} 10V151`} />
          <path d={`M12 30H442`} strokeDasharray="3 4" />
        </g>
        <g fill="var(--muted-foreground)" textAnchor="middle">
          {visibleX.map(u => (
            <text key={u} x={x(u)} y={168}>
              {u}
            </text>
          ))}
          <text x="24" y="21">
            {top}
          </text>
        </g>
        <g stroke="var(--foreground)" strokeWidth="2.3" strokeLinejoin="round">
          <polyline points={path(points)} strokeDasharray={mapped.length ? '7 5' : undefined} />
          {points.map(([u, v], i) => (
            <circle key={i} cx={x(u)} cy={y(v)} r="4" fill="var(--card)" />
          ))}
        </g>
        {showing && (
          <g stroke="var(--primary)" strokeWidth="2.8" strokeLinejoin="round">
            {frame === 4 && <polyline points={path(mapped)} />}
            {shown.map(([u, v]) => (
              <g key={u}>
                {v !== 0 && (
                  <path d={`M${x(u)} ${y(v)}V142`} strokeWidth="1.5" strokeDasharray="3 4" />
                )}
                <rect x={x(u) - 4} y={y(v) - 4} width="8" height="8" fill="var(--primary)" />
              </g>
            ))}
          </g>
        )}
      </svg>
      <p className="study-meta flex flex-wrap gap-x-4">
        {mapped.length ? (
          <>
            {t('study.oldCurve')}
            {showing && <span className="text-primary">{t('study.newCurve')}</span>}
          </>
        ) : (
          points.map(coordinate).join('　')
        )}
      </p>
    </div>
  )
}

export function StaticGraph({ points }: { points: Points }) {
  return (
    <figure className="mt-4" aria-label={points.map(coordinate).join(' ')}>
      <Plot points={points} />
    </figure>
  )
}

export default function MappingLab({
  diagram,
  trial,
  onMove,
}: {
  diagram: Drawing
  trial?: Experiment
  onMove?: (offset: number, frame: number, guess: string) => void
}) {
  const { t } = useTranslation()
  const { points, offset: original, factor } = diagram
  const [local, setLocal] = useState<Experiment>({ offset: original, frame: 0 })
  const { offset: a, frame, guess = '' } = trial ?? local
  function setExperiment(offset: number, frame: number, guess: string) {
    if (onMove) onMove(offset, frame, guess)
    else setLocal({ offset, frame, guess })
  }
  const mapped = mapPoints(points, a, factor)
  const x = mapped[1][0]
  const value = guess.trim().replace('−', '-')
  const valid = /^[+-]?\d+(\.\d+)?$/.test(value)
  const right = Number(value) === x
  function reset(next: number) {
    setExperiment(next, 0, '')
  }
  function move(next: number) {
    setExperiment(a, next, guess)
  }
  return (
    <section data-study-lab="" aria-label={t('study.graphLab')}>
      <div className="flex flex-wrap items-center justify-between gap-x-3">
        <h3 className="study-subhead">{t('study.predictFirst')}</h3>
        <button type="button" className="study-action" onClick={() => reset(original)}>
          <RotateCcw size={15} aria-hidden />
          {t('study.resetGraph')}
        </button>
      </div>
      <label className="flex min-h-11 flex-wrap items-center gap-x-4">
        <strong className="font-medium tabular-nums">
          <InlineMathText text={mappingExpression(a, factor)} />
        </strong>
        <Slider
          min={original - 4}
          max={original + 4}
          step={1}
          value={a}
          className="min-w-32 flex-1"
          aria-label={t('study.offset')}
          onChange={e => reset(e.currentTarget.valueAsNumber)}
        />
      </label>
      <p className="study-meta">{t(a === original ? 'study.originalInput' : 'study.trialInput')}</p>
      <Plot points={points} mapped={mapped} frame={frame} />
      {!frame ? (
        <form
          className="mt-4 flex flex-wrap items-end gap-2"
          onSubmit={e => {
            e.preventDefault()
            if (valid) move(1)
          }}
        >
          <label className="flex flex-1 flex-col gap-2">
            <span>{t('study.predictPeak', { x: points[1][0] })}</span>
            <input
              className="study-field w-full"
              value={guess}
              onChange={e => setExperiment(a, frame, e.target.value)}
              maxLength={10}
              autoComplete="off"
            />
          </label>
          <button className="study-primary" type="submit" disabled={!valid}>
            {t('study.tryPeak')}
          </button>
        </form>
      ) : (
        <>
          <p role="status" className="study-prose dt-learning-prose mt-4">
            {frame === 1 ? t(right ? 'study.guessGood' : 'study.guessCheck', { n: value }) : null}
            {frame < 4 ? (
              <InlineMathText
                text={t('study.graphStep', {
                  from: points[[1, 0, 2][frame - 1]][0],
                  to: mapped[[1, 0, 2][frame - 1]][0],
                })}
              />
            ) : (
              t('study.connectPoints', { width: Math.abs(mapped[2][0] - mapped[0][0]) })
            )}
          </p>
          <table className="my-3 w-full text-left tabular-nums">
            <thead className="study-meta">
              <tr>
                <th>{t('study.oldPosition')}</th>
                <th>{t('study.newPosition')}</th>
                <th>{t('study.height')}</th>
              </tr>
            </thead>
            <tbody>
              {points.map(([u, v], idx) => (
                <tr key={u} className="border-t border-border">
                  <td className="py-2">{u}</td>
                  <td className="font-medium text-primary">
                    {frame >= [2, 1, 3][idx] ? mapped[idx][0] : '—'}
                  </td>
                  <td>{v}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex flex-wrap items-center justify-between">
            <button type="button" className="study-action" onClick={() => move(frame - 1)}>
              <ChevronLeft size={16} aria-hidden />
              {t('study.prevStep')}
            </button>
            <span className="study-meta">{frame} / 4</span>
            <button
              type="button"
              disabled={frame === 4}
              className="study-action text-primary"
              onClick={() => move(frame + 1)}
            >
              {t('study.nextStep')}
              <ChevronRight size={16} aria-hidden />
            </button>
          </div>
        </>
      )}
    </section>
  )
}
