'use client'

import { useMemo } from 'react'
import 'katex/dist/katex.min.css'
import { MathErrorRescueCard } from '@/shared/ui/MathErrorRescueCard'
import { createKatexOptions, katex, normalizeExtendedLatex } from '@/lib/katex-config'

// Math nodes already contain LaTeX, not Markdown. Keeping the mode explicit also
// prevents a lone inline formula from being normalized into a display paragraph.
export default function NoteMath({
  formula,
  display = false,
}: {
  formula: string
  display?: boolean
}) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(normalizeExtendedLatex(formula),
        createKatexOptions({ displayMode: display, throwOnError: true }))
    } catch {
      return null
    }
  }, [formula, display])
  if (html === null) return <MathErrorRescueCard tex={formula} display={display} />
  return (
    <span
      className={display ? 'dt-note-formula display' : 'dt-note-formula'}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
}
