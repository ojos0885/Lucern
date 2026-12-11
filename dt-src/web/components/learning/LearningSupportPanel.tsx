'use client'

import { useState, type ReactNode } from 'react'

/** The summary stays still while optional content loads inside a bounded pane. */
export function LearningSupportPanel({ title, children }: { title: string; children: ReactNode }) {
  const [visited, setVisited] = useState(false)
  return (
    <details className="min-w-0 border-b border-border" onToggle={event => {
      if (event.currentTarget.open) setVisited(true)
    }}>
      <summary className="cursor-pointer rounded-lg py-3 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{title}</summary>
      <div className="h-72 overflow-y-auto overscroll-contain px-1 pb-3" role="region" aria-label={title} tabIndex={0}>
        {visited ? children : null}
      </div>
    </details>
  )
}
