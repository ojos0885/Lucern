'use client'

import { useCallback, useEffect, useRef, useState, type PointerEvent } from 'react'

/** Pointer capture keeps drag cleanup local, including cancel, removal, and unmount. */
export function ReadingPanelSeparator({
  label,
  width,
  min,
  max,
  direction,
  onResize,
  className = '',
}: {
  label: string
  width: number
  min: number
  max: number
  direction: 1 | -1
  onResize: (width: number, commit?: boolean) => void
  /** Where it sits in the workspace grid. */
  className?: string
}) {
  const drag = useRef<{
    id: number; x: number; width: number; element: HTMLDivElement
    latest: number; preview: number; frame: number | null
  } | null>(null)
  const [resizing, setResizing] = useState(false)
  const clamp = (next: number) => Math.round(Math.min(max, Math.max(min, next)))
  const finish = useCallback((event?: PointerEvent<HTMLDivElement>) => {
    const current = drag.current
    if (!current || (event && current.id !== event.pointerId)) return
    drag.current = null
    if (current.frame !== null) cancelAnimationFrame(current.frame)
    if (current.element.hasPointerCapture(current.id)) current.element.releasePointerCapture(current.id)
    if (current.latest !== current.width || current.preview !== current.width) onResize(current.latest, true)
    setResizing(false)
  }, [onResize])

  useEffect(() => {
    if (!resizing) return
    const blur = () => finish()
    window.addEventListener('blur', blur)
    const { cursor, userSelect } = document.body.style
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    return () => {
      window.removeEventListener('blur', blur)
      document.body.style.cursor = cursor
      document.body.style.userSelect = userSelect
    }
  }, [resizing, finish])

  useEffect(() => () => {
    const current = drag.current
    drag.current = null
    if (!current) return
    if (current.frame !== null) cancelAnimationFrame(current.frame)
    if (current.element.hasPointerCapture(current.id)) current.element.releasePointerCapture(current.id)
  }, [])

  return (
    <div
      data-reading-separator=""
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={Math.floor(max)}
      aria-valuenow={width}
      onPointerDown={event => {
        if (event.button !== 0 || drag.current) return
        event.preventDefault()
        event.currentTarget.focus()
        event.currentTarget.setPointerCapture(event.pointerId)
        drag.current = {
          id: event.pointerId, x: event.clientX, width, element: event.currentTarget,
          preview: width, latest: width, frame: null,
        }
        setResizing(true)
      }}
      onPointerMove={event => {
        const current = drag.current
        if (!current || current.id !== event.pointerId) return
        current.latest = clamp(current.width + direction * (event.clientX - current.x))
        if (current.frame !== null) return
        const preview = () => {
          if (current.preview === current.latest) return
          current.preview = current.latest
          onResize(current.preview, false)
        }
        // Respond to the first move immediately. While the pointer keeps
        // moving, consume only the most recent sample per animation frame.
        const flush = () => {
          if (drag.current !== current || current.preview === current.latest) {
            current.frame = null
            return
          }
          preview()
          current.frame = requestAnimationFrame(flush)
        }
        flush()
      }}
      onPointerUp={finish}
      onPointerCancel={finish}
      onLostPointerCapture={finish}
      onKeyDown={event => {
        const step = (event.shiftKey ? 40 : 10) * direction
        const next = { ArrowLeft: width - step, ArrowRight: width + step, Home: min, End: max }[
          event.key
        ]
        if (next === undefined) return
        event.preventDefault()
        onResize(clamp(next), true)
      }}
      className={`group/resize relative z-10 cursor-col-resize touch-none focus-visible:outline-2 focus-visible:outline-[var(--primary)] ${className}`}
    >
      {/* Invisible at rest — the panes' tones mark the edge — and a line
          only while the handle is being found or dragged. */}
      <span className="absolute inset-y-3 left-1/2 w-[3px] -translate-x-1/2 rounded-full bg-transparent transition-colors group-hover/resize:bg-[color-mix(in_srgb,var(--primary)_60%,transparent)] group-focus-visible/resize:bg-[var(--primary)] group-active/resize:bg-[var(--primary)]" />
    </div>
  )
}
