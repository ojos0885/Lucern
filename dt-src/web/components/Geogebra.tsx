'use client'

import React, { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { copyText } from '@/lib/clipboard'
import { parseGgbCommands, runGeoGebraCommand, type GeoGebraCommandAPI } from '@/lib/geogebra-commands'

interface GeogebraProps {
  script?: string
  /** A board the learner works on: GeoGebra's toolbar and input bar shown,
   *  labels draggable. Off for figures the tutor drew to be looked at. */
  editable?: boolean
  payload?: GeogebraPayload
  title?: string
  className?: string
  width?: number
  height?: number
  perspective?: string
}

export interface GeogebraPayload {
  app_name?: 'geometry' | 'graphing' | '3d' | 'classic' | string
  commands: string[]
  show_axes?: boolean
  show_grid?: boolean
  view?: {
    x_min: number
    x_max: number
    y_min: number
    y_max: number
  }
}

declare global {
  interface Window {
    GGBApplet?: new (
      params: Record<string, unknown>,
      html5: boolean
    ) => {
      inject: (containerId: string) => void
      remove?: () => void
    }
  }
}

const GGB_SCRIPT_SRC = 'https://www.geogebra.org/apps/deployggb.js'

const LOAD_TIMEOUT = 12_000
const INJECT_TIMEOUT = 20_000
const unusable = new WeakSet<HTMLScriptElement>()
let ggbLoader: { promise: Promise<void>; cancel: () => void; users: number } | null = null

function acquireGgbScript() {
  if (window.GGBApplet) return { promise: Promise.resolve(), release: () => {} }
  if (!ggbLoader) {
    const existing = Array.from(document.querySelectorAll<HTMLScriptElement>(`script[src="${GGB_SCRIPT_SRC}"]`))
      .find(node => !unusable.has(node) && node.dataset.ggbState !== 'failed')
    const script = existing ?? document.createElement('script')
    let cancel = () => {}
    const promise = new Promise<void>((resolve, reject) => {
      let settled = false
      const finish = (success: boolean) => {
        if (settled) return
        settled = true
        window.clearTimeout(timer)
        if (existing) {
          script.removeEventListener('load', onLoad)
          script.removeEventListener('error', onError)
        } else {
          script.onload = script.onerror = null
          script.dataset.ggbState = success ? 'ready' : 'failed'
        }
        if (success) {
          resolve()
        } else {
          unusable.add(script)
          if (!existing) script.remove()
          reject(new Error('GeoGebra script unavailable'))
        }
      }
      const onLoad = () => finish(typeof window.GGBApplet === 'function')
      const onError = () => finish(false)
      const timer = window.setTimeout(onError, LOAD_TIMEOUT)
      cancel = onError
      if (existing) {
        script.addEventListener('load', onLoad)
        script.addEventListener('error', onError)
      } else {
        script.dataset.ggbState = 'loading'
        script.onload = onLoad
        script.onerror = onError
        try {
          script.src = GGB_SCRIPT_SRC
          script.async = true
          document.head.appendChild(script)
        } catch {
          onError()
        }
      }
    })
    const request = { promise, cancel, users: 0 }
    ggbLoader = request
    const clear = () => { if (ggbLoader === request) ggbLoader = null }
    void promise.then(clear, clear)
  }
  const loader = ggbLoader
  loader.users++
  return {
    promise: loader.promise,
    release() {
      if (--loader.users === 0 && ggbLoader === loader) {
        ggbLoader = null
        loader.cancel()
      }
    },
  }
}

let containerCounter = 0

const Geogebra: React.FC<GeogebraProps> = ({
  script = '',
  editable = false,
  payload,
  title,
  className = '',
  width = 760,
  height = 480,
  perspective,
}) => {
  const { t } = useTranslation()
  const containerRef = useRef<HTMLDivElement | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [copyStatus, setCopyStatus] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [offlineFallback, setOfflineFallback] = useState(false)
  const [loading, setLoading] = useState(true)
  const [commandErrors, setCommandErrors] = useState<string[]>([])

  const parsedCommands = payload?.commands?.length
    ? payload.commands.map(String).filter(command => command.trim())
    : parseGgbCommands(script)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const target = document.createElement('div')
    target.id = `ggb-${++containerCounter}-${Date.now().toString(36)}`
    container.appendChild(target)
    let disposed = false
    let applet: InstanceType<NonNullable<Window['GGBApplet']>> | undefined
    let apiInstance: GeoGebraCommandAPI | undefined
    let timer: number | undefined
    let release: (() => void) | undefined
    const removed = new WeakSet<object>()
    const remove = (instance?: { remove?: () => void }) => {
      if (!instance?.remove || removed.has(instance)) return
      removed.add(instance)
      try { instance.remove() } catch { /* best-effort vendor cleanup */ }
    }
    const dispose = () => {
      if (disposed) return
      disposed = true
      window.clearTimeout(timer)
      release?.()
      remove(apiInstance?.remove ? apiInstance : applet)
      target.remove()
    }
    const fail = (reason?: unknown) => {
      if (disposed) return
      dispose()
      if (reason) setError(reason instanceof Error ? reason.message : String(reason))
      setLoading(false)
      setOfflineFallback(true)
    }
    setCopyStatus('')
    setLoading(true)
    setError(null)
    setOfflineFallback(false)
    setCommandErrors([])

    async function mount() {
      try {
        if (navigator.onLine === false) return fail()
        const loader = acquireGgbScript()
        release = loader.release
        await loader.promise
        if (disposed) return
        if (!window.GGBApplet) throw new Error('GeoGebra unavailable')
        const commands = payload?.commands?.length
          ? payload.commands.map(String).filter(command => command.trim())
          : parseGgbCommands(script)
        timer = window.setTimeout(() => fail(new Error('GeoGebra applet timed out')), INJECT_TIMEOUT)
        applet = new window.GGBApplet(
          {
            appName: payload?.app_name || 'geometry',
            width,
            height,
            perspective,
            preventFocus: true,
            showToolBar: editable,
            showAlgebraInput: editable,
            showMenuBar: false,
            showResetIcon: !editable,
            enableLabelDrags: editable,
            enableShiftDragZoom: true,
            useBrowserForJS: false,
            // The api passed in here lets us drive the applet
            // imperatively without going through a global. We feed each
            // command separately so one bad line doesn't abort the rest.
            appletOnLoad: (
              api: GeoGebraCommandAPI & {
                setAxesVisible?: (x: boolean, y: boolean) => void
                setGridVisible?: (visible: boolean) => void
                setCoordSystem?: (xMin: number, xMax: number, yMin: number, yMax: number) => void
              }
            ) => {
              if (disposed) return remove(api)
              window.clearTimeout(timer)
              apiInstance = api
              try {
                if (payload?.show_axes !== undefined)
                  api.setAxesVisible?.(payload.show_axes, payload.show_axes)
                if (payload?.show_grid !== undefined) api.setGridVisible?.(payload.show_grid)
                const view = payload?.view
                if (view && api.setCoordSystem) {
                  api.setCoordSystem(view.x_min, view.x_max, view.y_min, view.y_max)
                }
                const failures: string[] = []
                for (const cmd of commands) {
                  try {
                    if (!runGeoGebraCommand(api, cmd)) {
                      failures.push(cmd)
                      console.warn('[ggb] evalCommand returned false', { cmd })
                    }
                  } catch (err) {
                    failures.push(cmd)
                    console.warn('[ggb] evalCommand failed', { cmd, err })
                  }
                }
                setLoading(false)
                setCommandErrors(failures)
              } catch (err) {
                fail(err)
              }
            },
          },
          true
        )
        applet.inject(target.id)
      } catch (err) {
        fail(err)
      }
    }

    void mount()
    return dispose
  }, [script, payload, width, height, editable, perspective, attempt])

  return (
    <div
      className={`my-4 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] ${className}`}
    >
      {title ? (
        <div className="border-b border-[var(--border)] px-3 py-2 text-sm font-medium text-[var(--foreground)]">
          {title}
        </div>
      ) : null}
      {offlineFallback || error ? (
        <div
          data-testid="geogebra-offline-fallback"
          className="p-4 text-sm text-[var(--foreground)]"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2.5">
            <span className="font-medium text-[var(--foreground)]">
              {t('geogebraOffline.title')}
            </span>
            <span className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
              {t('geogebraOffline.badge')}
            </span>
          </div>
          <p className="mt-2.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
            {t('geogebraOffline.description')}
          </p>
          <div className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--card)] p-3">
            <div className="text-xs font-medium text-[var(--foreground)]">
              {t('geogebraOffline.commandsHeading', { count: parsedCommands.length })}
            </div>
            {parsedCommands.length > 0 ? (
              <pre className="mt-2 select-all whitespace-pre-wrap break-words font-mono text-xs text-[var(--muted-foreground)]">
                {parsedCommands.join('\n')}
              </pre>
            ) : (
              <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
                {t('geogebraOffline.noCommands')}
              </p>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="min-h-9 rounded-lg border border-[var(--border)] px-3 text-xs hover:bg-[var(--accent)]"
              onClick={() => setAttempt(n => n + 1)}
            >
              {t('Retry')}
            </button>
            {!!parsedCommands.length && (
              <button
                type="button"
                className="min-h-9 rounded-lg border border-[var(--border)] px-3 text-xs hover:bg-[var(--accent)]"
                onClick={() => void copyText(parsedCommands.join('\n')).then(
                  () => setCopyStatus(t('Copied')),
                  () => setCopyStatus(t('offlineOcr.copyFailed')),
                )}
              >
                {t('Copy')}
              </button>
            )}
            <span role="status" className="text-xs">{copyStatus}</span>
          </div>
          {error ? (
            <p className="mt-2 text-xs text-[var(--muted-foreground)]">
              {t('Failed to load GeoGebra')}: {error}
            </p>
          ) : null}
        </div>
      ) : (
        <>
          {commandErrors.length > 0 ? (
            <div
              role="alert"
              className="border-b border-[var(--border)] bg-destructive/5 px-3 py-2 text-[12px] leading-relaxed text-[var(--destructive,#dc2626)]"
            >
              <span className="font-medium">
                {t('GeoGebra rejected {{count}} command(s)', {
                  count: commandErrors.length,
                })}
                :
              </span>
              <ul className="mt-1 list-inside list-disc">
                {commandErrors.map(cmd => (
                  <li key={cmd} className="truncate font-mono text-[11px]">
                    {cmd}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      )}
      <div hidden={offlineFallback || !!error} className="relative" style={{ minHeight: height }}>
        {loading ? (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-[var(--muted-foreground)]">
            {t('Loading GeoGebra...')}
          </div>
        ) : null}
        <div ref={containerRef} className="ggb-applet-container" />
      </div>
    </div>
  )
}

export default Geogebra
